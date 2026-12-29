---
name: tz-sdlc
description: Create a sub-issue in fcbtech/pm that follows the TranZact SDLC SOP - real parent link, issue type, Subtype, Priority, Story Points, Status, Due Date, assignee, uat label, Project 86 and a complete description. Use when the user asks to create a sub-issue, child issue, pm ticket, dev task, QA task, QA bug, production bug or suggestion under an epic or another pm issue. Also use before opening any pull request in an fcbtech repo, because every PR must link to a sub-issue.
compatibility: Requires Python 3.10+, network access, and gh 2.94+ signed in with the repo, project and read:org scopes.
---

# SDLC sub-issue

Creates one sub-issue in `fcbtech/pm` per the [SDLC SOP](https://outline.letstranzact.com/doc/sdlc-sop-GWLmvtHEK1). Run commands from this skill's directory.

## Steps

1. **Get the parent.** Use the issue the user gave, or the one the work already names. If there is neither, always ask the user, listing likely open parents. Never guess, and never create an issue without a parent. If you are a subagent, stop and return the question.
2. **Look for a duplicate:** `gh issue list -R fcbtech/pm --state all --search "<keywords>"`. If one exists, show it and stop.
3. **Pick the subtype** from the table. The script derives the issue type from it.
4. **Write the description.** Copy `assets/<subtype>.md` to a temporary file and fill every section from what the user said, the code or the PR. Write `Not known yet` for a fact nobody has. Do not invent causes, numbers or impact. Leave out secrets and customer personal data.
5. **Collect the values.** Ask, in one question, for any required value the user has not given. Do not choose the priority yourself: suggest one and let the user confirm.
6. **Dry run**, then create by running the same command without `--dry-run`. If the user asked only for a draft, stop after the dry run.
7. **Report** the issue link and the values the script read back.

```sh
python3 scripts/create_subissue.py --parent 1234 --subtype dev \
  --title "Inventory: add batch filter to the stock report" --body-file /tmp/body.md \
  --priority High --status Todo --assignee @me --points 4 --dry-run
```

## Before opening a pull request

Every PR in an fcbtech repo must link to a sub-issue that has a parent.

1. If the work already has a sub-issue, use it. Otherwise create one with the steps above, including asking for the parent.
2. Start the PR description with `Closes fcbtech/pm#<number>`. Use `Part of fcbtech/pm#<number>` when more PRs are needed to finish the issue. PM automation ignores `Part of`, so update that issue's fields yourself.
3. Write a description file in one command and run `gh pr create` in a later one.

`scripts/check_pr_link.py` enforces this as a Claude Code hook and blocks a PR that is not linked. To set it up, add this to `hooks.PreToolUse` in `~/.claude/settings.json`, keeping any hooks already there:

```json
{
  "matcher": "Bash",
  "hooks": [
    { "type": "command", "command": "python3 \"$HOME/.claude/skills/tz-sdlc/scripts/check_pr_link.py\"", "timeout": 60 }
  ]
}
```

## Subtype

| Subtype | Issue type | Use for |
|---|---|---|
| `dev` | task | Implementation work, usually with a PR |
| `qa` | task | Test execution, verification or sign-off |
| `qa-bug` | bug | Bug found before production, or during QA/UAT |
| `production-bug` | bug | Bug found in production |
| `suggestion` | bug | Business or product suggestion |

## Values

| Flag | Rule |
|---|---|
| `--priority` | Required. `Urgent` blocks production or a release, `High` is needed this sprint, `Medium` is for an upcoming sprint, `Low` is nice to have |
| `--status` | `Backlog` (default, not planned) or `Todo` (planned). `Todo` needs an assignee, and points if it is a task |
| `--points` | Tasks only: `1` under 1 hour, `2` about 2 hours, `4` half a day, `8` one day. Split anything larger into more sub-issues |
| `--assignee` | GitHub login or `@me`. Repeat for more than one |
| `--due` | `YYYY-MM-DD`, set at sprint planning |
| `--uat` | Adds the `uat` label. Only for issues raised during UAT |

## Do not set at creation

- `ok-tested`: QA adds it after testing.
- `Review State` and `QA State`: these follow PR and QA events.
- Dev, QA, UAT and Release dates, and `Release Stage`: epics only.
- Investment Area (`ia-*`): the SOP lists it, but `fcbtech/pm` has no label or field for it. Tell the user if they ask for it.

## If it fails part way

The script checks everything it can before creating. If a later step fails, it prints the issue number. Fix the cause and run the same command with `--resume <number>`, which finishes that issue instead of creating a second one. `--resume` does not change the title or description.
