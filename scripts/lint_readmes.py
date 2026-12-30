#!/usr/bin/env python3
"""Check topic READMEs against the format in .github/README_FORMAT.md.

Usage:
    python3 scripts/lint_readmes.py [--summary] [README.md ...]

With no files, every topic README under the repository is checked, and a
topic directory with no README is reported. Each finding is printed as
`path:line: code message`. The exit status is 1 when there are findings.

`lint_text` is the whole check and reads nothing from disk: the caller tells
it which PDFs and subdirectories sit beside the README.
"""

import argparse
from collections import Counter
import os
import re
import subprocess
import sys
from typing import Callable, Iterable, List, NamedTuple, Optional, Set
from urllib.parse import unquote


class Finding(NamedTuple):
    line: int
    code: str
    message: str


MAX_AUTHORS = 5
SCROLL_MARKS = (":scroll:", "\U0001F4DC")

# A URL may hold one level of balanced parentheses, as in `x-(y)-z.pdf`.
_URL = r"[^()\s]+(?:\([^()\s]*\)[^()\s]*)*"
_LINK = r"\[.+?\]\(" + _URL + r"\)"
_HEADING = re.compile(r"(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"(\s*)([*+-]|\d+\.)\s+(.*)$")
_REFERENCE = re.compile(r"\[[^\]]+\]:\s*\S")
# A paragraph that opens with a link, after any emphasis or scroll marker.
_LOOSE_ENTRY = re.compile(r"(?:(?::scroll:|\U0001F4DC)\s*)?[*_]{0,3}\[[^\]]+\]\(")
_HTML = re.compile(r"<[A-Za-z/!][^>]*>")
_CODE_SPAN = re.compile(r"`[^`]*`")
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
_HOSTED = re.compile(r"\[:scroll:\]\((?P<file>" + _URL + r")\) ")
_TITLE = re.compile(r"\[(?P<title>.+?)\]\((?P<url>" + _URL + r")\)")
_LOCAL_TARGET = re.compile(r"\]\((" + _URL + r")\)")
_TITLE_YEAR = re.compile(r"\((1[5-9]|20)\d{2}\)")
_YEAR = re.compile(r"\(\d{4}\)")
_CITATION = re.compile(r" - (?P<authors>\S.*?) \((?P<year>\d{4})\)(?P<tail>.*)$")
_EXTRAS = re.compile(r" \(" + _LINK + r"(?:, " + _LINK + r")*\)$")
_ENDS_SENTENCE = re.compile(r"[.!?][\"')\u201d\u2019]*$")
_SUBTOPIC = re.compile(r"\[.+?\]\((?P<dir>[^()/\s]+)/\)$")
_RELATED = re.compile(_LINK + r" - \S.*$")


def _is_local(url: str) -> bool:
    return not _SCHEME.match(url) and not url.startswith(("#", "//"))


def _paper_findings(rest: str, title: str) -> List[str]:
    """Codes for the text of a paper entry after its title link."""
    codes = []
    if _TITLE_YEAR.search(title):
        codes.append("title-year")
    if not rest:
        return codes + ["entry-bare"]
    if not _YEAR.search(rest):
        return codes + ["entry-year"]
    citation = _CITATION.match(rest)
    if not citation:
        return codes + ["entry-shape"]
    authors, tail = citation["authors"], citation["tail"]
    if len(re.split(r", | and ", authors)) > MAX_AUTHORS:
        codes.append("entry-authors")
    if tail in ("", "."):
        return codes + ["entry-description"]
    if not tail.startswith(". "):
        return codes + ["entry-shape"]
    description = _EXTRAS.sub("", tail[2:])
    if "](" in description:
        codes.append("entry-shape")
    elif not _ENDS_SENTENCE.search(description):
        codes.append("entry-description")
    return codes


_MESSAGES = {
    "h1-first": "the first line must be the `# Topic` heading",
    "h1-only": "only the first line may be a `#` heading",
    "heading-depth": "headings go no deeper than `###`",
    "heading-plain": "a heading is plain text: no link, emoji or HTML",
    "heading-spacing": "a heading needs a blank line before and after it",
    "bullet-marker": "bullets use `*`",
    "nested-bullet": "no nested bullets; fold the note into the entry",
    "list-blank-line": "no blank lines between entries in a list",
    "entry-multiline": "an entry is one line",
    "reference-link": "use inline links, not reference-style links",
    "html": "raw HTML is not used",
    "trailing-whitespace": "trailing whitespace",
    "final-newline": "the file must end with exactly one newline",
    "entry-unbulleted": "an entry is a `*` bullet, not a paragraph",
    "blockquote": "no blockquotes: a description goes on the entry's line",
    "entry-link": "an entry starts with `[Title](url)`",
    "entry-bare": "entry has no authors, year or description",
    "entry-year": "entry has no `(Year)`",
    "entry-shape": "entry is not `[Title](url) - Authors (Year). Description.`",
    "entry-description": "entry needs a description that ends with a full stop",
    "entry-authors": "more than five authors: give the first, then `et al.`",
    "title-year": "the year belongs after the authors, not in the title",
    "scroll-form": "a hosted paper is `[:scroll:](file.pdf) [Title](source-url)`;"
                   " `:scroll:` is used for nothing else",
    "scroll-missing-file": "the `:scroll:` link points to a file that does not exist",
    "scroll-source": "the title of a hosted paper must link to its source URL",
    "pdf-duplicate": "this PDF already has an entry",
    "subtopic-shape": "a subtopic entry is `[Name](existing_dir/)`",
    "related-shape": "a related entry is `[Name](url) - What it is.`",
}


def lint_text(text: str, pdfs: Iterable[str] = (), subdirs: Iterable[str] = (),
              file_exists: Callable[[str], bool] = lambda path: False) -> List[Finding]:
    """Return the format findings for one topic README.

    `pdfs` and `subdirs` are the names of the PDF files and subdirectories
    beside the README. `file_exists` answers for a path relative to it.
    Findings come in line order, followed by those about the directory.
    """
    found: List[Finding] = []

    def report(line: int, code: str, detail: str = "") -> None:
        found.append(Finding(line, code, _MESSAGES.get(code, "") + detail))

    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    subdirs = set(subdirs)
    linked_pdfs: Counter = Counter()
    listed_subdirs = set()
    seen_h1 = bool(lines) and lines[0].startswith("# ")
    if not seen_h1:
        report(1, "h1-first")

    section = "papers"
    in_fence = False
    previous = "start"  # kind of the line above: blank, heading, bullet, text
    bullet_before_gap = False

    for number, line in enumerate(lines, start=1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            previous = "text"
            continue
        if in_fence:
            continue
        if line != line.rstrip():
            report(number, "trailing-whitespace")
            line = line.rstrip()
        if not line.strip():
            if previous == "bullet":
                bullet_before_gap = number
            previous = "blank"
            continue

        heading = _HEADING.match(line)
        bullet = None if heading else _BULLET.match(line)
        if previous == "blank" and bullet_before_gap and bullet:
            report(bullet_before_gap, "list-blank-line")
        bullet_before_gap = False

        if heading:
            level, title = len(heading[1]), heading[2]
            if level == 1:
                if seen_h1 and number > 1:
                    report(number, "h1-only")
                seen_h1 = True
                section = "papers"
            elif level == 2:
                name = title.strip().lower()
                section = name if name in ("subtopics", "related") else "papers"
            elif level > 3:
                report(number, "heading-depth")
            if "](" in title or re.search(r":\w+:", title) or _HTML.search(title):
                report(number, "heading-plain")
            if previous not in ("blank", "start"):
                report(number, "heading-spacing")
            if number < len(lines) and lines[number].strip():
                report(number, "heading-spacing")
            previous = "heading"
            continue

        if _HTML.search(_CODE_SPAN.sub("", line)):
            report(number, "html")

        if not bullet:
            if _REFERENCE.match(line):
                report(number, "reference-link")
            elif line.lstrip().startswith(">"):
                report(number, "blockquote")
            elif previous != "bullet" and _LOOSE_ENTRY.match(line):
                report(number, "entry-unbulleted")
            elif previous == "bullet":
                report(number, "entry-multiline")
                previous = "text"
                continue
            previous = "text" if previous != "bullet" else "bullet"
            continue

        previous = "bullet"
        indent, marker, body = bullet.groups()
        if indent:
            report(number, "nested-bullet")
            continue
        if marker != "*":
            report(number, "bullet-marker")

        local_pdfs = {unquote(url) for url in _LOCAL_TARGET.findall(body)
                      if _is_local(url) and url.lower().endswith(".pdf")}
        for name in sorted(local_pdfs):
            linked_pdfs[name] += 1
            if linked_pdfs[name] == 2:
                report(number, "pdf-duplicate")

        hosted = _HOSTED.match(body)
        entry = body[hosted.end():] if hosted else body
        marked = any(mark in entry for mark in SCROLL_MARKS)
        for mark in SCROLL_MARKS:
            entry = entry.replace(mark + " ", "").replace(mark, "")
        link = _TITLE.match(entry)
        title_is_local_pdf = bool(link) and _is_local(link["url"]) \
            and link["url"].lower().endswith(".pdf")

        if hosted and not _is_local(hosted["file"]):
            report(number, "scroll-form")
        elif hosted and not file_exists(unquote(hosted["file"])):
            report(number, "scroll-missing-file")
        elif hosted and link and _is_local(link["url"]):
            report(number, "scroll-source")
        elif marked or (title_is_local_pdf and not hosted):
            report(number, "scroll-form")

        if section == "subtopics":
            subtopic = _SUBTOPIC.match(entry)
            if subtopic and subtopic["dir"] in subdirs:
                listed_subdirs.add(subtopic["dir"])
            else:
                report(number, "subtopic-shape")
        elif section == "related":
            if not (_RELATED.match(entry) and _ENDS_SENTENCE.search(_EXTRAS.sub("", entry))):
                report(number, "related-shape")
        elif not link:
            report(number, "entry-link")
        else:
            for code in _paper_findings(entry[link.end():], link["title"]):
                report(number, code)

    if text and not text.endswith("\n") or text.endswith("\n\n"):
        report(max(len(lines), 1), "final-newline")
    for name in sorted(set(pdfs) - set(linked_pdfs)):
        found.append(Finding(1, "pdf-unlisted", "%s has no entry in this README" % name))
    for name in sorted(subdirs - listed_subdirs):
        found.append(Finding(1, "subtopic-unlisted",
                             "%s/ is not listed under `## Subtopics`" % name))
    return found


def tracked_directories(root: str) -> Optional[Set[str]]:
    """Absolute paths of the directories that hold a file git tracks.

    None when `root` is not in a git work tree, in which case every directory
    counts. A directory git does not track (a build step's output, say) is not
    part of the collection and needs no README.
    """
    try:
        listing = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True,
                                 text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    tracked = set()
    for name in filter(None, listing.split("\0")):
        parent = os.path.dirname(os.path.join(os.path.abspath(root), name))
        while parent not in tracked and len(parent) > len(os.path.abspath(root)):
            tracked.add(parent)
            parent = os.path.dirname(parent)
    return tracked


def _children(directory: str, tracked: Optional[Set[str]] = None):
    """Names of the PDFs and visible subdirectories directly in `directory`."""
    pdfs, subdirs = [], []
    for entry in sorted(os.scandir(directory), key=lambda item: item.name):
        if entry.is_dir() and not entry.name.startswith("."):
            if tracked is None or os.path.abspath(entry.path) in tracked:
                subdirs.append(entry.name)
        elif entry.is_file() and entry.name.lower().endswith(".pdf"):
            pdfs.append(entry.name)
    return pdfs, subdirs


def topic_directories(root: str, tracked: Optional[Set[str]] = None) -> List[str]:
    """Every directory below `root` that should hold a topic README."""
    topics = []
    for current, dirs, _files in os.walk(root):
        dirs[:] = sorted(name for name in dirs if not name.startswith(".")
                         and not (current == root and name == "scripts")
                         and (tracked is None
                              or os.path.abspath(os.path.join(current, name)) in tracked))
        if current != root:
            topics.append(current)
    return topics


def lint_file(path: str, tracked: Optional[Set[str]] = None) -> List[Finding]:
    directory = os.path.dirname(path) or "."
    pdfs, subdirs = _children(directory, tracked)
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    return lint_text(text, pdfs=pdfs, subdirs=subdirs,
                     file_exists=lambda rel: os.path.isfile(os.path.join(directory, rel)))


def main(argv=None) -> int:
    default_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("files", nargs="*", help="README files, relative to the root")
    parser.add_argument("--root", default=default_root, help="repository root")
    parser.add_argument("--summary", action="store_true", help="print counts by code")
    args = parser.parse_args(argv)

    tracked = tracked_directories(args.root)
    results = []  # (relative path, Finding)
    if args.files:
        paths = [os.path.join(args.root, name) for name in args.files]
    else:
        paths = [os.path.join(topic, "README.md") for topic in topic_directories(args.root, tracked)]
    for path in paths:
        relative = os.path.relpath(path, args.root)
        if os.path.isfile(path):
            results.extend((relative, finding) for finding in lint_file(path, tracked))
        else:
            results.append((relative, Finding(1, "readme-missing",
                                              "this directory has no README.md")))

    if args.summary:
        counts = Counter(finding.code for _path, finding in results)
        for code, count in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
            print("%5d %s" % (count, code))
    else:
        for relative, finding in results:
            print("%s:%d: %s %s" % (relative, finding.line, finding.code, finding.message))
    return 1 if results else 0


if __name__ == "__main__":
    sys.exit(main())
