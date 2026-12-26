"""Usage: python changelog.py FROM [TO]      for example: python changelog.py v1.0 v1.1"""
import re
import subprocess
import sys
from typing import Literal

from pydantic import BaseModel

from llm import ask_json, run_cli

SECTIONS = {"breaking": "Breaking changes", "feature": "New", "fix": "Fixed", "other": "Behind the scenes"}
PREFIXES = {"feat": "feature", "fix": "fix", "docs": "other", "chore": "other", "refactor": "other",
            "test": "other", "ci": "other", "build": "other", "style": "other", "perf": "feature"}


class Entry(BaseModel):
    id: int
    kind: Literal["breaking", "feature", "fix", "other"]
    text: str


class Entries(BaseModel):
    items: list[Entry]


def read_commits(start: str, end: str) -> list[tuple[str, str]]:
    """Return the short hash and subject of each commit. A breaking change is marked with "!"."""
    if start.startswith("-") or end.startswith("-"):
        raise ValueError("Give tag, branch or commit names.")
    result = subprocess.run(["git", "log", "--no-merges", "-z", "--format=%H%x01%h%x01%s%x01%b", f"{start}..{end}", "--"],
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


def mark_breaking(subject: str, body: str) -> str:
    """The standard also allows a "BREAKING CHANGE:" line in the message body. Move that mark to the subject."""
    m = re.match(r"(\w+(?:\([^)]*\))?):", subject)
    if m and re.search(r"^BREAKING[ -]CHANGE:", body, re.MULTILINE):
        return subject[:m.end() - 1] + "!" + subject[m.end() - 1:]
    return subject


def from_prefix(subject: str) -> tuple[str, str] | None:
    """Commits written as 'feat: ...' or 'fix(login): ...' already say what they are."""
    m = re.match(r"(\w+)(?:\([^)]*\))?(!)?: *(.+)", subject)
    if not m or m[1].lower() not in PREFIXES:
        return None
    return ("breaking" if m[2] else PREFIXES[m[1].lower()]), m[3][0].upper() + m[3][1:]


def write_changelog(commits: list[tuple[str, str]], title: str) -> str:
    entries: dict[int, tuple[str, str]] = {}
    unclear = []
    for i, (_, subject) in enumerate(commits):
        known = from_prefix(subject)
        if known:
            entries[i] = known
        else:
            unclear.append(i)
    for start in range(0, len(unclear), 30):
        batch = unclear[start:start + 30]
        listing = "\n".join(f"{i}: {commits[i][1]}" for i in batch)
        reply = ask_json("Sort each commit by kind and rewrite it as one plain sentence for users. "
                         "Keep the id. Add nothing that the commit does not say.", listing, Entries)
        entries.update({e.id: (e.kind, e.text.strip()) for e in reply.items if e.id in batch and e.text.strip()})
    lines = [f"## {title}"]
    for kind, heading in SECTIONS.items():
        # A commit the model forgot keeps its original text under the last heading.
        chosen = [(i, entries.get(i, ("other", commits[i][1]))) for i in range(len(commits))]
        rows = [f"- {text} ({commits[i][0]})" for i, (k, text) in chosen if k == kind]
        if rows:
            lines += ["", f"### {heading}", "", *rows]
    return "\n".join(lines)


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    start, end = sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else "HEAD"
    commits = read_commits(start, end)
    if not commits:
        raise ValueError("There are no commits in that range.")
    print(write_changelog(commits, end if end != "HEAD" else f"Changes since {start}"))


if __name__ == "__main__":
    run_cli(main)
