"""Usage: python changelog.py FROM [TO]      for example: python changelog.py v1.0 v1.1
Add --save CHANGELOG.md to put the new part at the top of that file.
Add --no-ai to sort by prefixes such as "feat:" and "fix:" only, without a model.
Use latest instead of FROM to start at the newest tag.
Add --only app to list only commits that changed that folder or file.
Add --thanks to name everyone who took part.
Add --users to leave out what users do not notice, such as tests and tidying.
Add --scopes to start "fix(login): ..." with the word login.
Add --next to see which version number should come next, worked out from "feat:", "fix:" and "!".
Add --links to link every commit, and numbers such as #12, to its page on GitHub, GitLab or a similar site."""
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from llm import ask_json, run_cli

SECTIONS = {"breaking": "Breaking changes", "security": "Security", "feature": "New", "fix": "Fixed", "other": "Behind the scenes"}
PREFIXES = {"security": "security", "sec": "security", "deps": "other", "feat": "feature", "fix": "fix", "docs": "other", "chore": "other", "refactor": "other",
            "test": "other", "ci": "other", "build": "other", "style": "other", "perf": "feature"}


class Entry(BaseModel):
    id: int
    kind: Literal["breaking", "security", "feature", "fix", "other"]
    text: str


class Entries(BaseModel):
    items: list[Entry]


def read_commits(start: str, end: str, place: str = "") -> list[tuple[str, str]]:
    """Return the short hash and subject of each commit. A breaking change is marked with "!"."""
    if start.startswith("-") or end.startswith("-"):
        raise ValueError("Give tag, branch or commit names.")
    result = subprocess.run(["git", "log", "--no-merges", "-z", "--format=%H%x01%h%x01%s%x01%b", f"{start}..{end}", "--", *([f":(top){place}"] if place else [])],
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError((result.stderr.strip() or "git failed").splitlines()[0])
    records = [record.split("\x01", 3) for record in result.stdout.split("\0") if record]
    present, cancelled = {full for full, *_ in records}, set()
    for full, _, _, body in records:  # newest first, so reverting a revert brings the first commit back
        undone = re.search(r"^This reverts commit ([0-9a-f]{40})", body, re.MULTILINE)
        if undone and undone[1] in present and full not in cancelled:
            cancelled |= {full, undone[1]}
    return [(name, mark_breaking(subject, body)) for full, name, subject, body in records if full not in cancelled]


def people(start: str, end: str, place: str = "") -> list[str]:
    """Everyone who wrote a commit, in the order of their number of commits. Bots are left out."""
    result = subprocess.run(["git", "shortlog", "-sn", "--no-merges", f"{start}..{end}", "--", *([f":(top){place}"] if place else [])],
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
    names = [line.split("\t", 1)[1].strip() for line in result.stdout.splitlines() if "\t" in line]
    return [name for name in names if not name.endswith("[bot]")]


def latest_tag(end: str) -> str:
    """The newest tag before the end, so that "latest v1.1" does not start at v1.1 itself."""
    for commit in (end, f"{end}^") if end != "HEAD" else (end,):
        result = subprocess.run(["git", "describe", "--tags", "--abbrev=0", commit, "--"], capture_output=True, text=True, encoding="utf-8")
        if result.returncode == 0 and result.stdout.strip() != end:
            return result.stdout.strip()
    raise ValueError("There is no earlier tag. Name a commit to start from.")


def web_address() -> str:
    """The address of the project's web page, from git@github.com:me/app.git or https://github.com/me/app.git"""
    result = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True, encoding="utf-8")
    # Anything before @ is left out, because it can be a user name with a password
    m = re.fullmatch(r"(?:https?://|ssh://)?(?:[^@/]+@)?([\w.-]+)(?::\d+)?[:/]/*(.+?)(?:\.git)?/?", result.stdout.strip())
    if result.returncode or not m or "." not in m[1]:
        raise ValueError("--links needs a remote called origin on a site such as GitHub.")
    return f"https://{m[1]}/{m[2]}"


def add_links(text: str, commits: list[tuple[str, str]], site: str) -> str:
    for name, _ in commits:
        text = text.replace(f" ({name})", f" ([{name}]({site}/commit/{name}))")
    # GitHub opens the pull request if the number is not an issue. Other sites use different addresses.
    if site.startswith("https://github.com/"):
        text = re.sub(r"(?<![\w&/#\[])#(\d+)\b", rf"[#\1]({site}/issues/\1)", text)
    return text


def mark_breaking(subject: str, body: str) -> str:
    """The standard also allows a "BREAKING CHANGE:" line in the message body. Move that mark to the subject."""
    if not re.search(r"^BREAKING[ -]CHANGE:", body, re.MULTILINE) or re.match(r"\w+(?:\([^)]*\))?!:", subject):
        return subject
    m = re.match(r"\w+(?:\([^)]*\))?:", subject)
    return f"{subject[:m.end() - 1]}!{subject[m.end() - 1:]}" if m else f"breaking!: {subject}"


def scope(subject: str) -> str:
    m = re.match(r"\w+\(([^)]+)\)!?:", subject)
    return f"**{m[1].strip()}:** " if m and m[1].strip() else ""


def from_prefix(subject: str) -> tuple[str, str] | None:
    """Commits written as 'feat: ...' or 'fix(login): ...' already say what they are."""
    m = re.match(r"(\w+)(?:\([^)]*\))?(!)?: *(.+)", subject)
    if not m or (m[1].lower() not in PREFIXES and not m[2]):
        return None
    return ("breaking" if m[2] else PREFIXES[m[1].lower()]), m[3][0].upper() + m[3][1:]


def write_changelog(commits: list[tuple[str, str]], title: str, ai: bool = True, users: bool = False, scopes: bool = False) -> str:
    entries: dict[int, tuple[str, str]] = {}
    unclear = []
    for i, (_, subject) in enumerate(commits):
        known = from_prefix(subject)
        if known:
            entries[i] = known
        else:
            unclear.append(i)
    for start in range(0, len(unclear) if ai else 0, 30):
        batch = unclear[start:start + 30]
        listing = "\n".join(f"{i}: {commits[i][1]}" for i in batch)
        reply = ask_json("Sort each commit by kind and rewrite it as one plain sentence for users. "
                         "Keep the id. Add nothing that the commit does not say.", listing, Entries)
        entries.update({e.id: (e.kind, e.text.strip()) for e in reply.items if e.id in batch and e.text.strip()})
    lines = [f"## {title}"]
    for kind, heading in SECTIONS.items():
        # A commit that nobody sorted, or that the model forgot, keeps its original text under the last heading.
        chosen = [(i, entries.get(i, ("other", commits[i][1]))) for i in range(len(commits))]
        rows = [f"- {scope(commits[i][1]) if scopes and i in entries else ''}{text} ({commits[i][0]})" for i, (k, text) in chosen if k == kind]
        if kind == "other" and users and rows:
            # Say how many, so that a commit is never lost without a word
            lines += ["", f"{len(rows)} internal change(s) are not listed."]
        elif rows:
            lines += ["", f"### {heading}", "", *rows]
    return "\n".join(lines)


def next_version(tag: str, subjects: list[str]) -> str:
    """Semantic versioning: a breaking change raises the first number, a feature the second, anything else the third.
    Before 1.0 a breaking change raises the second number."""
    m = re.fullmatch(r"(v?)(\d+)\.(\d+)(?:\.(\d+))?", tag)
    if not m:
        raise ValueError(f"--next needs to start from a version such as v1.2.0, not {tag}.")
    major, minor, patch = (int(n or 0) for n in m.groups()[1:])
    breaking = any((from_prefix(s) or ("",))[0] == "breaking" for s in subjects)
    if breaking and major:
        major, minor, patch = major + 1, 0, 0
    elif breaking or any(re.match(r"feat(\(|:)", s, re.IGNORECASE) for s in subjects):
        minor, patch = minor + 1, 0
    else:
        patch += 1
    return f"{m[1]}{major}.{minor}.{patch}"


def add_to(old: str, new: str) -> str:
    """Put the new part above the older versions, below any title and introduction."""
    if not old.strip():
        return f"# Changelog\n\n{new}\n"
    first = re.search(r"^## ", old, re.MULTILINE)
    at = first.start() if first else len(old)
    return f"{old[:at].rstrip()}\n\n{new}\n\n{old[at:]}".strip() + "\n"


def main():
    args, output = [a for a in sys.argv[1:] if a not in ("--no-ai", "--links", "--thanks", "--users", "--scopes", "--next")], None
    if len(args) > 2 and args[-2] == "--save":
        args, output = args[:-2], Path(args[-1])
    place = ""
    if len(args) > 2 and args[-2] == "--only":
        args, place = args[:-2], args[-1]
    if len(args) not in (1, 2):
        sys.exit(__doc__)
    start, end = args[0], args[1] if len(args) == 2 else "HEAD"
    if end.startswith("-"):
        raise ValueError("Give tag, branch or commit names.")
    if start == "latest":
        start = latest_tag(end)
    site = web_address() if "--links" in sys.argv else None
    commits = read_commits(start, end, place)
    if not commits:
        raise ValueError("There are no commits in that range.")
    if "--next" in sys.argv:
        print(next_version(start, [subject for _, subject in commits]))
        return
    title = end if end != "HEAD" else f"Changes since {start}"
    old = output.read_text(encoding="utf-8") if output and output.exists() else ""
    if f"## {title}" in old.splitlines():
        raise ValueError(f"{output} already has a part called {title}.")
    text = write_changelog(commits, title, ai="--no-ai" not in sys.argv, users="--users" in sys.argv, scopes="--scopes" in sys.argv)
    if site:
        text = add_links(text, commits, site)
    if "--thanks" in sys.argv and (names := people(start, end, place)):
        text += "\n\n### Thanks\n\n" + ", ".join(names)
    if output:
        new = output.with_suffix(".tmp")
        new.write_text(add_to(old, text), encoding="utf-8")
        os.replace(new, output)
        print(f"Added {title} to {output}. Read it before you publish.")
    else:
        print(text)


if __name__ == "__main__":
    run_cli(main)
