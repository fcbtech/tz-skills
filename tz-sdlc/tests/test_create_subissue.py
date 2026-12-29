import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import create_subissue as cs  # noqa: E402

DEFINITIONS = {
    "Subtype": {"id": "S", "options": {"dev": "S-dev"}},
    "Priority": {"id": "P", "options": {"High": "P-high"}},
    "Story Points": {"id": "SP", "options": {"4": "SP-4"}},
    "Due Date": {"id": "D"},
}


def parse(*extra: str, subtype: str = "dev"):
    base = ["--parent", "1", "--subtype", subtype, "--title", "T", "--body-file", "b.md", "--priority", "High"]
    return cs.build_parser().parse_args([*base, *extra])


def template(subtype: str) -> str:
    return (cs.ASSETS / f"{subtype}.md").read_text()


def filled(subtype: str) -> str:
    text = cs.COMMENT_RE.sub("Some text", template(subtype))
    return cs.DETAIL_RE.sub(r"- **\1:** Not known yet", text)


@pytest.mark.parametrize("subtype", list(cs.TYPE_BY_SUBTYPE))
def test_template_must_be_filled(subtype):
    assert cs.body_errors(template(subtype), template(subtype))
    assert cs.body_errors(filled(subtype), template(subtype)) == []


def test_body_reports_missing_empty_and_blank_detail():
    body = filled("production-bug").replace("- **Severity:** Not known yet", "- **Severity:**")
    body = body.replace("## Follow-up\nSome text", "").replace("## Fix\nSome text", "## Fix\n")
    errors = "\n".join(cs.body_errors(body, template("production-bug")))
    assert "Severity" in errors and "Follow-up" in errors and "'## Fix' is empty" in errors


def test_heading_inside_code_fence_is_not_a_section():
    assert list(cs.sections("## A\n```\n## B\n```\n")) == ["a"]


@pytest.mark.parametrize(
    "extra,subtype,expected",
    [
        ([], "dev", 0),
        (["--points", "4"], "qa-bug", 1),
        (["--status", "Todo"], "dev", 2),
        (["--status", "Todo", "--assignee", "a"], "qa-bug", 0),
        (["--status", "Todo", "--assignee", "a", "--points", "1"], "qa", 0),
        (["--due", "2026-02-30"], "dev", 1),
        (["--due", "20260203"], "dev", 1),
        (["--due", "2026-02-03"], "dev", 0),
    ],
)
def test_value_errors(extra, subtype, expected):
    assert len(cs.value_errors(parse(*extra, subtype=subtype))) == expected


def test_field_inputs():
    wanted = cs.wanted_fields(parse("--points", "4", "--due", "2026-02-03"))
    assert cs.field_inputs(wanted, DEFINITIONS) == [
        {"fieldId": "S", "singleSelectOptionId": "S-dev"},
        {"fieldId": "P", "singleSelectOptionId": "P-high"},
        {"fieldId": "SP", "singleSelectOptionId": "SP-4"},
        {"fieldId": "D", "dateValue": "2026-02-03"},
    ]
    with pytest.raises(cs.SubIssueError):
        cs.field_inputs({"Priority": "Nope"}, DEFINITIONS)
    with pytest.raises(cs.SubIssueError):
        cs.field_inputs({"Missing": "x"}, DEFINITIONS)


def test_mismatches():
    args = parse("--uat", "--assignee", "Alice")
    actual = {
        "type": "task",
        "parent": 1,
        "labels": ["uat"],
        "assignees": ["alice"],
        "in_project": True,
        "status": "Backlog",
        "fields": {"Subtype": "dev", "Priority": "High"},
    }
    assert cs.mismatches(args, actual) == []
    broken = {**actual, "parent": None, "labels": [], "assignees": [], "fields": {}}
    assert len(cs.mismatches(args, broken)) == 5


@pytest.fixture
def fake_run(monkeypatch, tmp_path):
    body = tmp_path / "b.md"
    body.write_text(filled("dev"))
    context = {
        "parent": {"number": 1, "title": "Epic", "state": "OPEN"},
        "project_fields": {"Status": {"id": "ST", "options": {"Backlog": "B", "Todo": "T"}}},
        "project_id": "PID",
        "issue_fields": DEFINITIONS,
        "types": ["task", "bug"],
    }
    monkeypatch.setattr(cs, "load_context", lambda parent: context)
    args = parse()
    args.body_file = body
    return args, context


def test_dry_run_creates_nothing(fake_run, monkeypatch, capsys):
    args, _ = fake_run
    args.dry_run = True
    monkeypatch.setattr(cs, "create_issue", lambda *a: pytest.fail("created an issue"))
    cs.run(args)
    assert "nothing was created" in capsys.readouterr().out


def test_closed_parent_stops_before_create(fake_run, monkeypatch):
    args, context = fake_run
    context["parent"]["state"] = "CLOSED"
    monkeypatch.setattr(cs, "create_issue", lambda *a: pytest.fail("created an issue"))
    with pytest.raises(cs.SubIssueError, match="closed"):
        cs.run(args)


@pytest.mark.parametrize("error", [cs.SubIssueError("boom"), TypeError("null reply"), KeyError("item")])
def test_failure_after_create_points_to_resume(fake_run, monkeypatch, error):
    args, _ = fake_run

    def fail(*_a):
        raise error

    monkeypatch.setattr(cs, "create_issue", lambda *a: 42)
    monkeypatch.setattr(cs, "apply_fields", fail)
    with pytest.raises(cs.SubIssueError, match="--resume 42"):
        cs.run(args)
