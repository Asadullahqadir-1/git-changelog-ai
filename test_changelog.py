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
