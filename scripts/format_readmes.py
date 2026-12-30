#!/usr/bin/env python3
"""Apply the mechanical parts of .github/README_FORMAT.md to topic READMEs.

Usage:
    python3 scripts/format_readmes.py [--check] [README.md ...]

With no files, every topic README is formatted in place and the paths that
changed are printed. `--check` writes nothing and exits 1 if any would change.

Only layout is touched: headings, bullets, blank lines, whitespace, and the
`:scroll:` marker where the stored PDF can be identified by name. No word or
link is removed, and none is added except a missing title. Authors, years and
descriptions are not this tool's job; `lint_readmes.py` lists what is left.
"""

import argparse
import os
import re
import sys
from typing import Iterable, List
from urllib.parse import quote, unquote

from lint_readmes import _children, topic_directories

_SMALL_WORDS = {"and", "of", "the", "in", "for", "to", "a", "an", "on"}
_ATX = re.compile(r" {0,3}(#{1,6})\s+(.*?)\s*$")
_BULLET = re.compile(r"(\s*)([*+-])\s+(\S.*)$")
_NUMBERED = re.compile(r"\s*\d+\.\s")
_RULE = re.compile(r"\s*([-*_]\s*){3,}$")
_REFERENCE = re.compile(r"\s*\[[^\]]+\]:\s*\S")
_URL = r"[^()\s]+(?:\([^()\s]*\)[^()\s]*)*"
_LINK_PARAGRAPH = re.compile(r"\[.+?\]\(" + _URL + r"\)")
_BARE_SCROLL = re.compile(
    r"\* (?::scroll:|\U0001F4DC) (\[(?P<title>.+?)\]\((?P<url>" + _URL + r")\).*)$")
_SCROLL_NO_SPACE = re.compile(r"(\* \[:scroll:\]\(" + _URL + r"\))(?=\[)")
_LOCAL_PDF = re.compile(r"\]\(([^()\s:]+\.pdf)\)", re.IGNORECASE)
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")


def title_from_directory(directory: str) -> str:
    """`languages/domain-specific-languages` -> `Domain Specific Languages`."""
    words = re.split(r"[_\-\s]+", os.path.basename(directory.rstrip("/")))
    return " ".join(word if index and word in _SMALL_WORDS else word[:1].upper() + word[1:]
                    for index, word in enumerate(words) if word)


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _paper_key(text: str) -> str:
    """Key for matching a title to a file name; a year in parentheses is dropped."""
    return _key(re.sub(r"\((1[5-9]|20)\d{2}\)", "", text))


def _is_fence(line: str) -> bool:
    return line.lstrip().startswith("```")


class _Line:
    """One line with its kind. `code` lines are never changed."""

    __slots__ = ("text", "kind", "level")

    def __init__(self, text: str, kind: str, level: int = 0):
        self.text, self.kind, self.level = text, kind, level


def _classify(raw: List[str]) -> List[_Line]:
    lines: List[_Line] = []
    in_fence = False
    for text in raw:
        if _is_fence(text):
            in_fence = not in_fence
            lines.append(_Line(text, "code"))
        elif in_fence:
            lines.append(_Line(text, "code"))
        elif not text:
            lines.append(_Line("", "blank"))
        elif re.fullmatch(r" {0,3}(=+|-{2,})", text) and lines and lines[-1].kind == "text":
            above = lines[-1]
            above.kind, above.level = "heading", 1 if "=" in text else 2
            above.text = above.text.strip()
        elif _ATX.match(text):
            hashes, title = _ATX.match(text).groups()
            lines.append(_Line(title, "heading", len(hashes)))
        elif _RULE.match(text):
            lines.append(_Line(text, "rule"))
        elif _BULLET.match(text):
            indent, _marker, body = _BULLET.match(text).groups()
            indent = "" if len(indent) == 1 else indent
            lines.append(_Line(indent + "* " + body, "bullet", len(indent)))
        elif _NUMBERED.match(text) or _REFERENCE.match(text):
            lines.append(_Line(text, "other"))
        else:
            lines.append(_Line(text, "text"))
    return lines


def _fix_headings(lines: List[_Line], directory: str) -> None:
    """Make the title the only level-1 heading, with sections directly below it."""
    headings = [line for line in lines if line.kind == "heading"]
    first = next((line for line in lines if line.kind != "blank"), None)
    title = None
    if first is not None and first.kind == "heading":
        named_for_directory = _key(first.text) == _key(os.path.basename(directory.rstrip("/")))
        alone = all(other.level > first.level for other in headings if other is not first)
        if named_for_directory or alone:
            title = first
    if title is None:
        title = _Line(title_from_directory(directory), "heading", 1)
        lines.insert(0, title)
    sections = [line for line in headings if line is not title]
    if sections:
        shift = 2 - min(line.level for line in sections)
        for line in sections:
            line.level = min(line.level + shift, 6)
    title.level = 1


def _link_paragraphs_to_bullets(lines: List[_Line]) -> None:
    """A paragraph that is one line starting with a link is an entry without a bullet."""
    for index, line in enumerate(lines):
        if line.kind != "text" or not _LINK_PARAGRAPH.match(line.text):
            continue
        above = lines[index - 1].kind if index else "blank"
        below = lines[index + 1].kind if index + 1 < len(lines) else "blank"
        if above in ("blank", "heading") and below in ("blank", "heading"):
            line.text, line.kind, line.level = "* " + line.text, "bullet", 0


def _join_continuations(lines: List[_Line]) -> List[_Line]:
    joined: List[_Line] = []
    for line in lines:
        above = joined[-1] if joined else None
        if line.kind == "text" and above and above.kind == "bullet":
            above.text += " " + line.text.strip()
        else:
            joined.append(line)
    return joined


def _pair_scrolls(lines: List[_Line], pdfs: Iterable[str]) -> None:
    listed = {unquote(target) for line in lines if line.kind != "code"
              for target in _LOCAL_PDF.findall(line.text)}
    free = [name for name in pdfs if name not in listed]
    for line in lines:
        if line.kind != "bullet" or line.level:
            continue
        line.text = _SCROLL_NO_SPACE.sub(r"\1 ", line.text)
        bare = _BARE_SCROLL.match(line.text)
        if not bare or not _SCHEME.match(bare["url"]):
            continue
        wanted = _paper_key(bare["title"])
        matches = [name for name in free if _paper_key(os.path.splitext(name)[0]) == wanted]
        if len(matches) == 1:
            free.remove(matches[0])
            line.text = "* [:scroll:](%s) %s" % (quote(matches[0], safe="()&,+'!~"), bare[1])


def _render(lines: List[_Line]) -> str:
    out: List[str] = []
    kinds: List[str] = []

    def emit(text: str, kind: str) -> None:
        out.append(text)
        kinds.append(kind)

    for index, line in enumerate(lines):
        if line.kind == "blank":
            following = next((l.kind for l in lines[index + 1:] if l.kind != "blank"), None)
            between_entries = kinds and kinds[-1] == "bullet" and following == "bullet"
            if kinds and kinds[-1] != "blank" and following and not between_entries:
                emit("", "blank")
            continue
        if line.kind == "heading":
            if kinds and kinds[-1] != "blank":
                emit("", "blank")
            emit("#" * line.level + " " + line.text, "heading")
            continue
        if kinds and kinds[-1] == "heading":
            emit("", "blank")
        emit(line.text, line.kind)
    return "\n".join(out) + "\n"


def format_text(text: str, directory: str = "", pdfs: Iterable[str] = ()) -> str:
    """Return `text` in the layout of the format, changing no words or links.

    `directory` is the README's directory, used for a missing title. `pdfs`
    are the names of the PDF files beside it.
    """
    lines = _classify([line.rstrip() if not _is_fence(line) else line
                       for line in text.split("\n")])
    _fix_headings(lines, directory)
    _link_paragraphs_to_bullets(lines)
    lines = _join_continuations(lines)
    _pair_scrolls(lines, list(pdfs))
    return _render(lines)


def main(argv=None) -> int:
    default_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("files", nargs="*", help="README files, relative to the root")
    parser.add_argument("--root", default=default_root, help="repository root")
    parser.add_argument("--check", action="store_true",
                        help="write nothing; exit 1 if a file would change")
    args = parser.parse_args(argv)

    if args.files:
        paths = [os.path.join(args.root, name) for name in args.files]
    else:
        paths = [os.path.join(topic, "README.md") for topic in topic_directories(args.root)]
    changed = 0
    for path in paths:
        if not os.path.isfile(path):
            continue
        directory = os.path.dirname(path)
        with open(path, encoding="utf-8") as handle:
            before = handle.read()
        after = format_text(before, directory=os.path.relpath(directory, args.root),
                            pdfs=_children(directory)[0])
        if after != before:
            changed += 1
            print(os.path.relpath(path, args.root))
            if not args.check:
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(after)
    return 1 if args.check and changed else 0


if __name__ == "__main__":
    sys.exit(main())
