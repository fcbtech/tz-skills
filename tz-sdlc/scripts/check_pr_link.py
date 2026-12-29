#!/usr/bin/env python3
"""Claude Code PreToolUse hook: block a new fcbtech PR that is not linked to an fcbtech/pm sub-issue."""

import json
import os
import pathlib
import re
import subprocess
import sys
from typing import Any, Dict, List, Optional

HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?^\s*\2\s*$", re.DOTALL | re.MULTILINE)
QUOTED_RE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", re.DOTALL)
SHELL_C_RE = re.compile(r"\b(?:ba|z)?sh\s+-\w*c\s+(?:'([^']*)'|\"((?:\\.|[^\"\\])*)\")", re.DOTALL)
# `gh` at the start of a command, by name or path, after optional wrappers and VAR=value assignments.
WRAPPER = r"(?:(?:!|env|command|exec|time|nohup|sudo|timeout\s+\S+|\w+=\S*)\s+)*"
GH = r"(?:^|[;&|(`\n]|\b(?:then|do|else)\s)\s*" + WRAPPER + r"(?:[\w./~-]*/)?gh\s+"
CREATE_RE = re.compile(GH + r"(?:(?:-R|--repo)[ =]\S+\s+)?pr\s+(?:create|new)\b([^\n;|&]*)")
API_RE = re.compile(GH + r"api\b[^\n;|&]*\brepos/([\w.-]+/[\w.-]+)/pulls(?![\w/?])([^\n;|&]*)")
API_WRITE_RE = re.compile(r"(?:^|\s)(?:-f|-F|--field|--raw-field|--input)\b|\bPOST\b")
REPO_RE = re.compile(r"(?:(?:^|\s)(?:-R|--repo)[ =]|\bGH_REPO=)['\"]?(?:https://github\.com/)?([\w.-]+)/[\w.-]+")
CD_RE = re.compile(r"(?:^|[;&|(\n])\s*cd\s+(\"[^\"]+\"|'[^']+'|[^\s;&|)]+)")
BODY_FILE_RE = re.compile(
    r"(?:--body-file[ =]|(?:^|\s)-F[ =]?|--input[ =]|\$\(\s*(?:cat\s+|<\s*))(\"[^\"]+\"|'[^']+'|[^\s;&|)]+)"
)
REF_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|implement(?:s|ed)?|part\s+of):?\s+"
    r"\[?(?:fcbtech/pm#|https?://github\.com/fcbtech/pm/issues/)(\d+)\b",
    re.IGNORECASE,
)
PARENT_QUERY = 'query($n:Int!){repository(owner:"fcbtech",name:"pm"){issue(number:$n){number parent{number}}}}'

HOW_TO_FIX = """
Before opening this PR:
1. If a sub-issue for this work already exists in fcbtech/pm, use it.
2. Otherwise create one with the tz-sdlc skill. If the user has not named the parent issue and it is not clear \
from the work, ask the user which parent to use. Never guess. If you are a subagent, stop and return that question.
3. Put `Closes fcbtech/pm#<number>` in the PR description, or `Part of fcbtech/pm#<number>` if more PRs are needed.
4. If the description is in a file, write the file in an earlier command so this check can read it.
Do not open the PR another way to avoid this check."""


def without_text(command: str) -> str:
    """Drop heredocs and quoted text, so a mention of `gh pr create` is not taken for a call."""
    bare = HEREDOC_RE.sub(r"<<\2\3\n", command).replace("\\\n", " ")
    bare = SHELL_C_RE.sub(lambda m: f"\n{m.group(1) or m.group(2) or ''}\n", bare)
    return QUOTED_RE.sub(lambda m: m.group(0) if "$(" in m.group(0) else '""', bare)


def creates_pr(command: str) -> bool:
    bare = without_text(command)
    for match in CREATE_RE.finditer(bare):
        if not re.search(r"(?:^|\s)(?:--help|-h)\b", match.group(1)):
            return True
    return any(API_WRITE_RE.search(m.group(0)) for m in API_RE.finditer(bare))


def working_dir(command: str, cwd: str) -> pathlib.Path:
    folder = pathlib.Path(cwd)
    for match in CD_RE.finditer(HEREDOC_RE.sub("\n", command)):
        folder = folder / os.path.expanduser(os.path.expandvars(match.group(1).strip("\"'")))
    return folder


def repo_owner(command: str, folder: pathlib.Path) -> Optional[str]:
    """Owner of the repo the PR goes to, or None when it cannot be worked out."""
    bare = HEREDOC_RE.sub("\n", command)
    match = REPO_RE.search(bare)
    if match:
        return match.group(1).lower()
    api = API_RE.search(bare)
    if api:
        return api.group(1).split("/")[0].lower()
    try:
        result = subprocess.run(
            ["git", "-C", str(folder), "remote", "-v"], capture_output=True, text=True, timeout=10, check=True
        )
    except (OSError, subprocess.SubprocessError):
        return None
    owners = {owner.lower() for owner in re.findall(r"github\.com[:/]([\w.-]+)/", result.stdout)}
    if "fcbtech" in owners:
        return "fcbtech"
    return owners.pop() if owners else None


def linked_issues(command: str, folder: pathlib.Path) -> List[int]:
    text = [command]
    for match in BODY_FILE_RE.finditer(command):
        path = folder / os.path.expanduser(os.path.expandvars(match.group(1).strip("\"'")))
        try:
            text.append(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            continue
    return sorted({int(number) for number in REF_RE.findall("\n".join(text))})


def parent_of(number: int) -> Optional[int]:
    result = subprocess.run(
        ["gh", "api", "graphql", "-f", f"query={PARENT_QUERY}", "-F", f"n={number}"],
        capture_output=True,
        text=True,
        timeout=20,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "gh failed")
    issue = json.loads(result.stdout)["data"]["repository"]["issue"]
    return (issue["parent"] or {}).get("number")


def problem(command: str, cwd: str) -> Optional[str]:
    """Why this command must be blocked, or None to let it run."""
    if not creates_pr(command):
        return None
    folder = working_dir(command, cwd)
    if repo_owner(command, folder) not in ("fcbtech", None):
        return None
    numbers = linked_issues(command, folder)
    if not numbers:
        return "This PR is not linked to an fcbtech/pm sub-issue."
    failures = []
    for number in numbers:
        try:
            if parent_of(number):
                return None
            failures.append(f"fcbtech/pm#{number} has no parent issue.")
        except (OSError, subprocess.SubprocessError, RuntimeError, ValueError, KeyError, TypeError) as error:
            failures.append(f"Could not check fcbtech/pm#{number}: {error}")
    return " ".join(failures)


def main() -> int:
    event: Dict[str, Any] = json.load(sys.stdin)
    reason = problem((event.get("tool_input") or {}).get("command") or "", event.get("cwd") or os.getcwd())
    if reason:
        decision = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason + HOW_TO_FIX,
        }
        print(json.dumps({"hookSpecificOutput": decision}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
