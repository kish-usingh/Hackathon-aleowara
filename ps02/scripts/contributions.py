#!/usr/bin/env python3
"""Print commits and files touched per author from git log (facts only, no interpretation)."""
from __future__ import annotations

import subprocess
import sys
from collections import defaultdict
from pathlib import Path


def collect_contributions(repo_dir: Path | None = None) -> dict[str, dict[str, list[str]]]:
    cwd = str(repo_dir or Path(__file__).resolve().parent.parent)
    out = subprocess.check_output(
        ["git", "log", "--pretty=format:COMMIT|%an <%ae>|%h|%s", "--name-only"],
        cwd=cwd,
        text=True,
    )
    authors: dict[str, dict[str, list[str]]] = defaultdict(lambda: {"commits": [], "files": []})
    cur_author: str | None = None
    for raw in out.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("COMMIT|"):
            _, author, sha, subj = line.split("|", 3)
            cur_author = author
            authors[cur_author]["commits"].append(f"{sha} {subj}")
        elif cur_author is not None:
            if line not in authors[cur_author]["files"]:
                authors[cur_author]["files"].append(line)
    for data in authors.values():
        data["files"].sort()
    return dict(authors)


def main() -> int:
    authors = collect_contributions()
    if not authors:
        print("No git commits found.")
        return 0
    print(f"Authors in git log: {len(authors)}\n")
    for author, data in sorted(authors.items()):
        print(f"=== {author} ({len(data['commits'])} commit(s), {len(data['files'])} file(s) touched) ===")
        print("Commits:")
        for c in data["commits"]:
            print(f"  - {c}")
        print("Files touched:")
        for f in data["files"]:
            print(f"  - {f}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
