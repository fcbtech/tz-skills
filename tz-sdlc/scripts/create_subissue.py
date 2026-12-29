#!/usr/bin/env python3
"""Create an SOP-compliant sub-issue in fcbtech/pm. Needs only the standard library and `gh`."""

import argparse
import datetime
import json
import pathlib
import re
import subprocess
import sys
import tempfile
from typing import Any

ORG = "fcbtech"
REPO = "pm"
PM = f"{ORG}/{REPO}"
PROJECT_NUMBER = 86
ASSETS = pathlib.Path(__file__).resolve().parent.parent / "assets"

TYPE_BY_SUBTYPE = {
    "dev": "task",
    "qa": "task",
    "qa-bug": "bug",
    "production-bug": "bug",
    "suggestion": "bug",
}
PRIORITIES = ["Urgent", "High", "Medium", "Low"]
STATUSES = ["Backlog", "Todo"]
POINTS = ["1", "2", "4", "8"]

COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
DETAIL_RE = re.compile(r"^- \*\*(.+?):\*\*[ \t]*(.*)$", re.MULTILINE)

CONTEXT_QUERY = """
query($org:String!, $repo:String!, $project:Int!, $parent:Int!) {
  repository(owner:$org, name:$repo) { issue(number:$parent) { number title state } }
  organization(login:$org) {
    projectV2(number:$project) {
      id
      fields(first:100) { nodes { ... on ProjectV2SingleSelectField { id name options { id name } } } }
    }
    issueFields(first:100) { nodes {
      ... on IssueFieldSingleSelect { id name options { id name } }
      ... on IssueFieldDate { id name }
    } }
    issueTypes(first:50) { nodes { name } }
  }
}"""

ISSUE_QUERY = """
query($org:String!, $repo:String!, $number:Int!) {
  repository(owner:$org, name:$repo) { issue(number:$number) {
    id url
    issueType { name }
    parent { number }
    labels(first:50) { nodes { name } }
    assignees(first:50) { nodes { login } }
    projectItems(first:50) { nodes {
      project { number }
      fieldValueByName(name:"Status") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
    } }
    issueFieldValues(first:50) { nodes {
      ... on IssueFieldSingleSelectValue { name field { ... on IssueFieldSingleSelect { name } } }
      ... on IssueFieldDateValue { value field { ... on IssueFieldDate { name } } }
    } }
  } }
}"""

ADD_TO_PROJECT = """
mutation($project:ID!, $issue:ID!) {
  addProjectV2ItemById(input:{projectId:$project, contentId:$issue}) { item { id } }
}"""

SET_STATUS = """
mutation($project:ID!, $item:ID!, $field:ID!, $option:String!) {
  updateProjectV2ItemFieldValue(
    input:{projectId:$project, itemId:$item, fieldId:$field, value:{singleSelectOptionId:$option}}
  ) { projectV2Item { id } }
}"""

SET_ISSUE_FIELDS = """
mutation($issue:ID!, $fields:[IssueFieldCreateOrUpdateInput!]!) {
  setIssueFieldValue(input:{issueId:$issue, issueFields:$fields}) { clientMutationId }
}"""


class SubIssueError(Exception):
    pass


# ---------------------------------------------------------------- pure logic


def sections(markdown: str) -> dict[str, str]:
    """Map each `## ` heading to its text, ignoring headings inside code fences."""
    found: dict[str, list[str]] = {}
    current: list[str] | None = None
    in_fence = False
    for line in COMMENT_RE.sub("", markdown).splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        if not in_fence and line.startswith("## "):
            current = found.setdefault(line[3:].strip().lower(), [])
        elif current is not None:
            current.append(line)
    return {heading: "\n".join(lines).strip() for heading, lines in found.items()}


def body_errors(body: str, template: str) -> list[str]:
    errors: list[str] = []
    if "<!--" in body:
        errors.append("description still has template comments: remove every <!-- ... -->")
    written = sections(body)
    for heading, template_text in sections(template).items():
        if heading not in written:
            errors.append(f"description is missing the section '## {heading.capitalize()}'")
            continue
        if not written[heading]:
            errors.append(f"description section '## {heading.capitalize()}' is empty")
            continue
        details = {name.lower(): value.strip() for name, value in DETAIL_RE.findall(written[heading])}
        for name, _ in DETAIL_RE.findall(template_text):
            if not details.get(name.lower()):
                errors.append(f"description needs a value for '- **{name}:**' (use 'Not known yet' if unknown)")
    return errors


def value_errors(args: argparse.Namespace) -> list[str]:
    errors: list[str] = []
    is_task = TYPE_BY_SUBTYPE[args.subtype] == "task"
    if not args.title.strip():
        errors.append("--title is empty")
    if args.points and not is_task:
        errors.append("--points applies to tasks only (dev, qa)")
    if args.status == "Todo" and not args.assignee:
        errors.append("--status Todo needs --assignee")
    if args.status == "Todo" and is_task and not args.points:
        errors.append("--status Todo needs --points for a task")
    if args.due:
        try:
            if datetime.date.fromisoformat(args.due).isoformat() != args.due:
                raise ValueError
        except ValueError:
            errors.append("--due must be a real date as YYYY-MM-DD")
    return errors


def wanted_fields(args: argparse.Namespace) -> dict[str, str]:
    fields = {"Subtype": args.subtype, "Priority": args.priority}
    if args.points:
        fields["Story Points"] = args.points
    if args.due:
        fields["Due Date"] = args.due
    return fields


def field_inputs(wanted: dict[str, str], definitions: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """Turn field names and values into setIssueFieldValue input, using live ids."""
    inputs: list[dict[str, str]] = []
    for name, value in wanted.items():
        definition = definitions.get(name)
        if not definition:
            raise SubIssueError(f"GitHub has no issue field named '{name}'")
        if "options" not in definition:
            inputs.append({"fieldId": definition["id"], "dateValue": value})
        elif value in definition["options"]:
            inputs.append({"fieldId": definition["id"], "singleSelectOptionId": definition["options"][value]})
        else:
            raise SubIssueError(f"field '{name}' has no option '{value}'. It has: {', '.join(definition['options'])}")
    return inputs


def index_fields(nodes: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for node in nodes:
        if not node:
            continue
        indexed[node["name"]] = {"id": node["id"]}
        if "options" in node:
            indexed[node["name"]]["options"] = {option["name"]: option["id"] for option in node["options"]}
    return indexed


def summarize(issue: dict[str, Any]) -> dict[str, Any]:
    items = [i for i in issue["projectItems"]["nodes"] if i["project"]["number"] == PROJECT_NUMBER]
    fields = {
        node["field"]["name"]: node.get("name") or node.get("value")
        for node in issue["issueFieldValues"]["nodes"]
        if node.get("field")
    }
    return {
        "type": (issue["issueType"] or {}).get("name"),
        "parent": (issue["parent"] or {}).get("number"),
        "labels": [n["name"] for n in issue["labels"]["nodes"]],
        "assignees": [n["login"] for n in issue["assignees"]["nodes"]],
        "in_project": bool(items),
        "status": ((items[0]["fieldValueByName"] or {}).get("name")) if items else None,
        "fields": fields,
    }


def mismatches(args: argparse.Namespace, actual: dict[str, Any]) -> list[str]:
    expected: dict[str, tuple[Any, Any]] = {
        "type": (TYPE_BY_SUBTYPE[args.subtype], actual["type"]),
        "parent": (args.parent, actual["parent"]),
        "status": (args.status, actual["status"]),
    }
    for name, value in wanted_fields(args).items():
        expected[name] = (value, actual["fields"].get(name))
    problems = [f"{name}: wanted {want}, found {got}" for name, (want, got) in expected.items() if want != got]
    if args.uat and "uat" not in actual["labels"]:
        problems.append("label uat is missing")
    present = {login.lower() for login in actual["assignees"]}
    problems += [f"assignee {login} is missing" for login in args.assignee if login.lower() not in present]
    return problems


# ---------------------------------------------------------------- GitHub


def gh(args: list[str], stdin: str | None = None) -> str:
    try:
        result = subprocess.run(["gh", *args], input=stdin, capture_output=True, text=True)
    except FileNotFoundError as error:
        raise SubIssueError("gh is not installed: https://cli.github.com") from error
    if result.returncode != 0:
        raise SubIssueError(f"gh {' '.join(args[:2])} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def gql(query: str, variables: dict[str, Any]) -> dict[str, Any]:
    payload = json.dumps({"query": query, "variables": variables})
    return json.loads(gh(["api", "graphql", "--input", "-"], stdin=payload))["data"]


def load_context(parent: int) -> dict[str, Any]:
    data = gql(CONTEXT_QUERY, {"org": ORG, "repo": REPO, "project": PROJECT_NUMBER, "parent": parent})
    organization = data["organization"]
    if not organization["projectV2"]:
        raise SubIssueError(f"cannot read Project {PROJECT_NUMBER}: run `gh auth refresh -s project`")
    return {
        "parent": data["repository"]["issue"],
        "project_id": organization["projectV2"]["id"],
        "project_fields": index_fields(organization["projectV2"]["fields"]["nodes"]),
        "issue_fields": index_fields(organization["issueFields"]["nodes"]),
        "types": [node["name"] for node in organization["issueTypes"]["nodes"]],
    }


def load_issue(number: int) -> dict[str, Any]:
    return gql(ISSUE_QUERY, {"org": ORG, "repo": REPO, "number": number})["repository"]["issue"]


def create_issue(args: argparse.Namespace, body: str) -> int:
    with tempfile.TemporaryDirectory() as folder:
        body_path = pathlib.Path(folder) / "body.md"
        body_path.write_text(body, encoding="utf-8")
        command = ["issue", "create", "-R", PM, "--title", args.title, "--body-file", str(body_path)]
        command += ["--type", TYPE_BY_SUBTYPE[args.subtype], "--parent", str(args.parent)]
        for login in args.assignee:
            command += ["--assignee", login]
        if args.uat:
            command += ["--label", "uat"]
        url = gh(command).strip().splitlines()[-1]
    return int(url.rsplit("/", 1)[-1])


def repair_issue(args: argparse.Namespace) -> None:
    """Fill in what `gh issue create` normally sets, without moving an issue off another parent."""
    actual = summarize(load_issue(args.resume))
    if actual["parent"] not in (None, args.parent):
        raise SubIssueError(f"#{args.resume} already belongs to #{actual['parent']}, not #{args.parent}")
    command = ["issue", "edit", str(args.resume), "-R", PM, "--type", TYPE_BY_SUBTYPE[args.subtype]]
    if actual["parent"] is None:
        command += ["--parent", str(args.parent)]
    for login in args.assignee:
        command += ["--add-assignee", login]
    if args.uat:
        command += ["--add-label", "uat"]
    gh(command)


def apply_fields(number: int, args: argparse.Namespace, context: dict[str, Any], inputs: list[dict[str, str]]) -> None:
    issue_id = load_issue(number)["id"]
    project_id = context["project_id"]
    added = gql(ADD_TO_PROJECT, {"project": project_id, "issue": issue_id})
    gql(SET_ISSUE_FIELDS, {"issue": issue_id, "fields": inputs})
    status = context["project_fields"]["Status"]
    gql(
        SET_STATUS,
        {
            "project": project_id,
            "item": added["addProjectV2ItemById"]["item"]["id"],
            "field": status["id"],
            "option": status["options"][args.status],
        },
    )


# ---------------------------------------------------------------- CLI


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=int, required=True, help="fcbtech/pm issue number")
    parser.add_argument("--subtype", choices=list(TYPE_BY_SUBTYPE), required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--body-file", type=pathlib.Path, required=True, help="filled copy of assets/<subtype>.md")
    parser.add_argument("--priority", choices=PRIORITIES, required=True)
    parser.add_argument("--status", choices=STATUSES, default="Backlog")
    parser.add_argument("--assignee", action="append", default=[], help="login or @me; repeatable")
    parser.add_argument("--points", choices=POINTS, help="tasks only")
    parser.add_argument("--due", help="YYYY-MM-DD")
    parser.add_argument("--uat", action="store_true", help="raised during UAT testing")
    parser.add_argument("--resume", type=int, metavar="NUMBER", help="finish an issue that was only partly set up")
    parser.add_argument("--dry-run", action="store_true", help="check everything and create nothing")
    return parser


def run(args: argparse.Namespace) -> None:
    try:
        body = args.body_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise SubIssueError(f"cannot read --body-file: {error}") from error
    template = (ASSETS / f"{args.subtype}.md").read_text(encoding="utf-8")
    errors = value_errors(args) + body_errors(body, template)
    if errors:
        raise SubIssueError("nothing was created:\n- " + "\n- ".join(errors))

    context = load_context(args.parent)
    parent = context["parent"]
    if parent["state"] != "OPEN":
        raise SubIssueError(f"parent #{args.parent} is closed: {parent['title']}")
    issue_type = TYPE_BY_SUBTYPE[args.subtype]
    if issue_type not in context["types"]:
        raise SubIssueError(f"GitHub has no issue type '{issue_type}'")
    if args.status not in context["project_fields"].get("Status", {}).get("options", {}):
        raise SubIssueError(f"Project {PROJECT_NUMBER} has no Status '{args.status}'")
    inputs = field_inputs(wanted_fields(args), context["issue_fields"])
    if "@me" in args.assignee:
        me = gh(["api", "user", "--jq", ".login"]).strip()
        args.assignee = [me if login == "@me" else login for login in args.assignee]

    if args.dry_run:
        print("DRY RUN - nothing was created or changed")
        print(f"Title: {args.title}\nParent: #{args.parent} {parent['title']}\nType: {issue_type}")
        print(f"Status: {args.status}\nAssignees: {', '.join(args.assignee) or 'none'}")
        print(f"Labels: {'uat' if args.uat else 'none'}")
        for name, value in wanted_fields(args).items():
            print(f"{name}: {value}")
        print(f"\n{body.strip()}")
        return

    number = args.resume or create_issue(args, body)
    try:
        if args.resume:
            repair_issue(args)
        apply_fields(number, args, context, inputs)
        issue = load_issue(number)
        actual = summarize(issue)
        problems = mismatches(args, actual)
        if problems:
            raise SubIssueError("values read back do not match:\n- " + "\n- ".join(problems))
    except (SubIssueError, KeyError, TypeError, ValueError) as error:
        raise SubIssueError(
            f"{error}\n{PM}#{number} exists but is not fully set up. "
            f"Run the same command with --resume {number}; do not create it again."
        ) from error
    print(f"{'Updated' if args.resume else 'Created'} {issue['url']}")
    print(json.dumps(actual, indent=2))


def main() -> int:
    try:
        run(build_parser().parse_args())
    except SubIssueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
