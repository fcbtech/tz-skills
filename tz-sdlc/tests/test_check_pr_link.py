import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import check_pr_link as hook  # noqa: E402

FCB = "gh pr create -R fcbtech/tz-skills --title x"


@pytest.fixture(autouse=True)
def parents(monkeypatch):
    known = {10: 1, 20: None}

    def parent_of(number):
        if number not in known:
            raise RuntimeError("no such issue")
        return known[number]

    monkeypatch.setattr(hook, "parent_of", parent_of)


@pytest.mark.parametrize(
    "command",
    [
        "gh pr create --fill",
        "cd /x && gh pr create --title a",
        "git push\ngh pr new --title a",
        "URL=$(gh pr create --title a)",
        'URL="$(gh pr create --title "a b")"',
        "GH_TOKEN=x gh pr create",
        "gh pr create \\\n  --title a",
        "cat > b.md <<'EOF'\ndon't\nEOF\ngh pr create --body-file b.md",
        "gh api repos/fcbtech/a/pulls -f title=x",
        "gh api -X POST repos/fcbtech/a/pulls --input b.json",
        "if true; then gh pr create; fi",
        "timeout 60 gh pr create --fill",
        "env X=1 gh pr create --fill",
        "! gh pr create --fill",
        "git push && command gh pr create",
        "/opt/homebrew/bin/gh pr create --fill",
        "bash -c 'gh pr create --fill'",
        'bash -lc "cd a && gh pr create --fill"',
    ],
)
def test_detects_pr_creation(command):
    assert hook.creates_pr(command)


@pytest.mark.parametrize(
    "command",
    [
        "gh pr view 1",
        "gh pr create --help",
        "grep -rn 'gh pr create' docs",
        'git commit -m "docs: explain\ngh pr create"',
        "cat > a.md <<'EOF'\ngh pr create --fill\nEOF",
        "gh api repos/fcbtech/a/pulls",
        "gh api repos/fcbtech/a/pulls/3/comments -f body=x",
        "gh issue create --title x",
        "echo gh pr create",
        "bash -c 'gh pr view 1'",
    ],
)
def test_ignores_other_commands(command):
    assert not hook.creates_pr(command)


@pytest.mark.parametrize(
    "body,blocked",
    [
        ("Closes fcbtech/pm#10", False),
        ("Part of fcbtech/pm#10", False),
        ("Fixes https://github.com/fcbtech/pm/issues/10", False),
        ("Closes fcbtech/pm#20", True),
        ("Closes fcbtech/pm#20, Closes fcbtech/pm#10", False),
        ("Closes fcbtech/pm#99", True),
        ("See fcbtech/pm#10", True),
        ("Closes #10", True),
        ("nothing", True),
    ],
)
def test_link_rules(body, blocked):
    assert bool(hook.problem(f'{FCB} --body "{body}"', "/")) is blocked


def test_reads_body_file_relative_to_cd(tmp_path):
    (tmp_path / "b.md").write_text("Closes fcbtech/pm#10")
    assert hook.problem(f"cd {tmp_path} && {FCB} --body-file b.md", "/") is None
    assert hook.problem(f'{FCB} --body "$(cat {tmp_path}/b.md)"', "/") is None
    assert hook.problem(f"{FCB} --body-file {tmp_path}/missing.md", "/")


def test_heredoc_body_in_same_command_counts():
    assert hook.problem(f"cat > b.md <<'EOF'\nCloses fcbtech/pm#10\nEOF\n{FCB} --body-file b.md", "/") is None


def test_other_owners_are_left_alone():
    assert hook.problem("gh pr create -R someone/repo --fill", "/") is None


def test_unknown_repo_is_checked(tmp_path):
    assert hook.problem("gh pr create --fill", str(tmp_path))
