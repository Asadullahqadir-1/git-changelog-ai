import subprocess

import pytest

import changelog
from changelog import Entries, Entry, from_prefix, read_commits, write_changelog


def test_prefixes():
    assert from_prefix("fix(login): stop crash") == ("fix", "Stop crash")
    assert from_prefix("feat!: new API") == ("breaking", "New API")
    assert from_prefix("Note: remember this") is None


def test_every_commit_appears_once_even_if_the_model_forgets(monkeypatch):
    commits = [("a1", "feat: dark mode"), ("b2", "made it faster"), ("c3", "tidy things")]
    monkeypatch.setattr(changelog, "ask_json", lambda *a: Entries(items=[
        Entry(id=1, kind="fix", text="Pages load faster."), Entry(id=99, kind="feature", text="Invented.")]))
    text = write_changelog(commits, "v2")
    assert "Invented" not in text and "- tidy things (c3)" in text
    assert all(text.count(f"({h})") == 1 for h, _ in commits)
    assert text.index("### New") < text.index("### Fixed") < text.index("### Behind")


def test_reads_a_real_repository(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)
    git("init")
    for message in ("first", "fix: a\tb"):
        git("commit", "--allow-empty", "-m", message)
    assert [s for _, s in read_commits("HEAD~1", "HEAD")] == ["fix: a\tb"]
    with pytest.raises(RuntimeError):
        read_commits("nothing", "HEAD")
    with pytest.raises(ValueError):
        read_commits("--output=x", "HEAD")


def test_breaking_change_in_the_message_body(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def git(*args):
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args], check=True, capture_output=True)
    git("init")
    git("commit", "--allow-empty", "-m", "start")
    git("tag", "v1")
    git("commit", "--allow-empty", "-m", "feat(api): new\tlogin", "-m", "Details.\n\nBREAKING CHANGE: old tokens stop working")
    git("commit", "--allow-empty", "-m", "fix: typo", "-m", "This is no BREAKING CHANGE: really")
    assert [s for _, s in changelog.read_commits("v1", "HEAD")] == ["fix: typo", "feat(api)!: new\tlogin"]


def test_a_commit_and_its_revert_are_both_left_out(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def git(*args):
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args], check=True, capture_output=True)

    def commit(text):
        (tmp_path / "a.txt").write_text(text)
        git("add", ".")
        git("commit", "-m", f"feat: {text}")
    git("init")
    commit("start")
    git("tag", "v1")
    commit("dark mode")
    git("revert", "--no-edit", "HEAD")
    commit("search")
    assert [s for _, s in read_commits("v1", "HEAD")] == ["feat: search"]
    git("tag", "v2")
    git("revert", "--no-edit", "HEAD")
    assert len(read_commits("v2", "HEAD")) == 1  # undoes something that was already released
    git("revert", "--no-edit", "HEAD")
    assert [s for _, s in read_commits("v1", "HEAD")] == ["feat: search"]
