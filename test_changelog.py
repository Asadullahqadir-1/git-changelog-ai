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


def test_new_version_goes_above_the_older_ones():
    first = changelog.add_to("", "## v1\n\n- one")
    assert first == "# Changelog\n\n## v1\n\n- one\n"
    assert changelog.add_to(first, "## v2\n\n- two") == "# Changelog\n\n## v2\n\n- two\n\n## v1\n\n- one\n"
    assert changelog.add_to("# Notes\n\nHello\n", "## v1") == "# Notes\n\nHello\n\n## v1\n"


def test_save_adds_a_version_only_once(tmp_path, monkeypatch):
    output = tmp_path / "CHANGELOG.md"
    monkeypatch.setattr(changelog, "read_commits", lambda *a: [("a1", "feat: dark mode")])
    monkeypatch.setattr("sys.argv", ["changelog.py", "v1", "v2", "--save", str(output)])
    changelog.main()
    assert "- Dark mode (a1)" in output.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="already has"):
        changelog.main()


def test_no_ai_sorts_by_prefix_and_never_calls_the_model(monkeypatch, capsys):
    monkeypatch.setattr(changelog, "ask_json", lambda *a: pytest.fail("the model should not be called"))
    monkeypatch.setattr(changelog, "read_commits", lambda *a: [("a1", "fix: crash"), ("b2", "tidy things")])
    monkeypatch.setattr("sys.argv", ["changelog.py", "v1", "--no-ai"])
    changelog.main()
    out = capsys.readouterr().out
    assert "### Fixed\n\n- Crash (a1)" in out and "### Behind the scenes\n\n- tidy things (b2)" in out


def test_latest_finds_the_tag_before(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def git(*command):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *command], check=True, capture_output=True)
    git("init")
    git("commit", "--allow-empty", "-m", "one")
    with pytest.raises(ValueError, match="no earlier tag"):
        changelog.latest_tag("HEAD")
    git("tag", "v1")
    git("commit", "--allow-empty", "-m", "two")
    git("tag", "v2")
    git("commit", "--allow-empty", "-m", "three")
    assert (changelog.latest_tag("HEAD"), changelog.latest_tag("v2")) == ("v2", "v1")


@pytest.mark.parametrize("remote", ["git@github.com:me/app.git", "https://github.com/me/app", "https://me:secret@github.com/me/app.git",
                                    "ssh://git@github.com:22/me/app.git"])
def test_commits_are_linked_and_passwords_are_never_shown(tmp_path, monkeypatch, remote):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init"], check=True, capture_output=True)
    subprocess.run(["git", "remote", "add", "origin", remote], check=True)
    assert changelog.web_address() == "https://github.com/me/app"


def test_links_and_folders_without_a_site(tmp_path, monkeypatch):
    assert changelog.add_links("- Crash (a1)", [("a1", "x")], "https://h.com/m/a") == "- Crash ([a1](https://h.com/m/a/commit/a1))"
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init"], check=True, capture_output=True)
    with pytest.raises(ValueError, match="needs a remote"):
        changelog.web_address()


@pytest.fixture
def history(tmp_path, monkeypatch):
    """A real repository. Call it to make a commit, with an author and a file if they matter."""
    monkeypatch.chdir(tmp_path)

    def commit(message, author="Sara", file="a.txt"):
        path = tmp_path / file
        path.parent.mkdir(exist_ok=True)
        path.write_text(message)
        subprocess.run(["git", "add", "."], check=True)
        subprocess.run(["git", "-c", f"user.name={author}", "-c", "user.email=t@example.com", "commit", "-m", message], check=True, capture_output=True)
    subprocess.run(["git", "init"], check=True, capture_output=True)
    commit("start")
    subprocess.run(["git", "tag", "v1"], check=True)
    return commit


def test_only_commits_in_one_folder(history):
    history("feat: new page", file="web/page.html")
    history("feat: new api", file="api/main.py")
    assert [s for _, s in read_commits("v1", "HEAD", "web")] == ["feat: new page"]
    assert len(read_commits("v1", "HEAD")) == 2


def test_people_are_thanked_but_bots_are_not(history, monkeypatch, capsys):
    for author, message in (("Ali", "fix: one"), ("Hina", "fix: two"), ("Hina", "fix: three"), ("dependabot[bot]", "chore: four")):
        history(message, author)
    assert changelog.people("v1", "HEAD") == ["Hina", "Ali"]
    monkeypatch.setattr("sys.argv", ["changelog.py", "v1", "--no-ai", "--thanks"])
    changelog.main()
    assert capsys.readouterr().out.endswith("### Thanks\n\nHina, Ali\n")


def test_internal_work_is_counted_but_not_listed():
    text = write_changelog([("a1", "feat: search"), ("b2", "test: more tests"), ("c3", "chore: tidy")], "v2", ai=False, users=True)
    assert text == "## v2\n\n### New\n\n- Search (a1)\n\n2 internal change(s) are not listed."


def test_scopes_are_kept_when_asked():
    commits = [("a1", "fix(login): stop crash"), ("b2", "fix: typo"), ("c3", "feat( api )!: new address")]
    text = write_changelog(commits, "v2", ai=False, scopes=True)
    assert "- **login:** Stop crash (a1)\n- Typo (b2)" in text and "- **api:** New address (c3)" in text
    assert "**" not in write_changelog(commits, "v2", ai=False)


def test_issue_numbers_are_linked_on_github_only():
    text = "- Stop crash (#12) (a1)\n- Colour &#39; abc#5"
    linked = changelog.add_links(text, [("a1", "x")], "https://github.com/me/app")
    assert "([#12](https://github.com/me/app/issues/12))" in linked and linked.endswith("&#39; abc#5")
    assert "issues" not in changelog.add_links(text, [("a1", "x")], "https://git.example.com/me/app")


def test_security_fixes_come_before_new_features():
    text = write_changelog([("a1", "feat: search"), ("b2", "security: check the file type"), ("c3", "deps: update pillow")], "v2", ai=False)
    assert text.index("### Security\n\n- Check the file type (b2)") < text.index("### New") < text.index("### Behind the scenes")


def test_breaking_changes_without_a_known_prefix_are_listed():
    commits = [("a1", changelog.mark_breaking("Drop Python 3.9", "BREAKING CHANGE: needs 3.11")), ("b2", "api!: remove login")]
    text = write_changelog(commits, "v2", ai=False, users=True)
    assert "### Breaking changes" in text and "- Drop Python 3.9 (a1)" in text and "- Remove login (b2)" in text
    assert changelog.mark_breaking("feat!: x", "BREAKING CHANGE: y") == "feat!: x"


def test_thanks_only_those_who_changed_the_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git = lambda who, *a: subprocess.run(["git", "-c", f"user.name={who}", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)
    git("Ali", "init")
    git("Ali", "commit", "--allow-empty", "-m", "first")
    for who, folder in (("Ali", "app"), ("Hina", "docs")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "a.txt").write_text("x")
        git(who, "add", ".")
        git(who, "commit", "-m", "work")
    assert changelog.people("HEAD~2", "HEAD", "app") == ["Ali"]


def test_next_version():
    suggest = changelog.next_version
    assert suggest("v1.2.3", ["fix: a", "tidy"]) == "v1.2.4"
    assert suggest("v1.2.3", ["fix: a", "feat(login): b"]) == "v1.3.0"
    assert suggest("1.2", ["feat!: a"]) == "2.0.0" and suggest("v0.4.1", ["feat!: a"]) == "v0.5.0"
    with pytest.raises(ValueError, match="--next"):
        suggest("main", ["fix: a"])
