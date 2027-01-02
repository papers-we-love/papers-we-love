#!/usr/bin/env python3
"""Move topic README entries to JSON and back, for filling in what is missing.

Usage:
    python3 scripts/readme_entries.py extract topic/README.md --output entries.json
    python3 scripts/readme_entries.py apply topic/README.md entries.json

`extract` writes one record per paper entry, with the authors, year and
description it could read from the line and `null` for the rest. An editor
fills in the nulls. `apply` rewrites each entry whose record is complete as

    * [:scroll:](hosted) [Title](url) - Authors (Year). Description. ([Label](url))

and leaves the others as they are. A record is refused, and reported, if it
would drop or invent a link, change an external URL, or does not fit the
format. `apply` exits 1 when any record was refused.

Record fields an editor may change:
    kind         "paper", or "related" for anything that is not a paper; a
                 related entry moves to `## Related` and needs no authors or year
    title        the title as published
    url          the source URL; fill it in only where it is null
    hosted       the PDF stored beside the README; add it only where it is null
    authors      "A. One, B. Two and C. Three", or "A. One et al." beyond five
    year         a number
    description  one to three sentences, ending with a full stop
    extras       [{"label": "Code", "url": ...}] for links found in notes or text
`line`, `original` and `notes` identify the entry and must not be changed.
`text` is what followed the link and could not be placed; `marked_hosted`
says the entry had a `:scroll:` but links to no stored file.
"""

import argparse
from datetime import date
import json
import os
import re
import sys
import unicodedata
from typing import Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import unquote

from lint_readmes import MAX_AUTHORS, _children

MIN_YEAR = 1800
_URL = r"[^()\s]+(?:\([^()\s]*\)[^()\s]*)*"
_LINK = re.compile(r"\[(?P<label>.+?)\]\((?P<url>" + _URL + r")\)")
_ANY_TARGET = re.compile(r"\]\((" + _URL + r")\)")
_AUTOLINK = re.compile(r"<(https?://[^<>\s]+)>", re.IGNORECASE)
_BARE_URL = re.compile(r"(?<![\w(<\[/=])https?://[^\s<>()\[\]]+")
_HOSTED = re.compile(r"\[:scroll:\]\((?P<file>" + _URL + r")\) ")
_MARKER = re.compile(r"(?::scroll:|\U0001F4DC)\s*")
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:")
_TITLE_YEAR = re.compile(r"\s*\(((?:1[5-9]|20)\d{2})\)")
_LINKS = r"\[.+?\]\(" + _URL + r"\)"
_CANONICAL = re.compile(r"- (?P<authors>\S.*?) \((?P<year>\d{4})\)\. (?P<description>.+?)"
                        r"(?: \((?P<extras>" + _LINKS + r"(?:, " + _LINKS + r")*)\))?$")
_BY = re.compile(r"by (?P<authors>\S.*?) \((?P<year>\d{4})\)(?: - (?P<description>\S.*))?$")
_ONLY_YEAR = re.compile(r"\((?P<year>\d{4})\)$")
_ENDS_SENTENCE = re.compile(r"[.!?][\"')\u201d\u2019]*$")
_REPO_BLOB = re.compile(r"https://github\.com/papers-we-love/papers-we-love/blob/")
_SECTION = re.compile(r"(#{1,6})\s+(.*?)\s*$")


def _is_local(url: str) -> bool:
    return not _SCHEME.match(url)


def _parse_entry(body: str) -> Optional[Dict]:
    """Fields of the entry whose text after `* ` is `body`, or None if it is not one."""
    hosted = marked = None
    stored_elsewhere = []
    match = _HOSTED.match(body)
    if match:
        hosted, body = match["file"], body[match.end():]
        if not _is_local(hosted):  # a `:scroll:` that links to a URL, not to a stored file
            stored_elsewhere = [{"label": "Stored copy", "url": hosted}]
            hosted, marked = None, True
    else:
        marker = _MARKER.match(body)
        marked, body = bool(marker), body[marker.end():] if marker else body
    link = _LINK.match(body)
    if not link:
        return None
    title, url = link["label"], link["url"]
    if _is_local(url):
        if not hosted and not url.lower().endswith(".pdf"):
            return None
        hosted, url = hosted or url, None
    entry = {"kind": "paper", "title": title, "url": url, "hosted": hosted, "authors": None,
             "year": None, "description": None, "extras": stored_elsewhere, "text": "",
             "marked_hosted": bool(marked and url and not hosted)}
    in_title = _TITLE_YEAR.search(title)
    if in_title:
        entry["year"] = int(in_title[1])
        entry["title"] = (title[:in_title.start()] + title[in_title.end():]).strip()
    rest = body[link.end():].strip()
    found = _CANONICAL.match(rest) or _BY.match(rest) or _ONLY_YEAR.match(rest)
    if found:
        fields = found.groupdict()
        entry["year"] = int(fields["year"])
        entry["authors"] = fields.get("authors")
        entry["description"] = fields.get("description")
        entry["extras"] = stored_elsewhere + [{"label": extra["label"], "url": extra["url"]}
                           for extra in _LINK.finditer(fields.get("extras") or "")]
    else:
        entry["text"] = rest
    return entry


def _notes(following: List[str]) -> List[str]:
    """The lines that belong to an entry: indented ones, and blank lines between them."""
    notes: List[str] = []
    for line in following:
        if line.strip() and not line[0].isspace():
            break
        notes.append(line)
    while notes and not notes[-1].strip():
        notes.pop()
    return notes


def extract(text: str, pdfs: Iterable[str] = ()) -> Dict:
    """Return the paper entries of a README as records, with what could not be parsed.

    `pdfs` are the names of the PDF files beside the README.
    """
    lines = text.split("\n")
    entries, unparsed = [], []
    section, in_fence = "papers", False
    for index, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        heading = None if in_fence else _SECTION.match(line)
        if heading and len(heading[1]) <= 2:
            name = heading[2].lower()
            section = name if name in ("subtopics", "related") else "papers"
        if in_fence or section != "papers" or not line.startswith("* "):
            continue
        entry = _parse_entry(line[2:])
        if entry is None:
            unparsed.append({"line": index + 1, "original": line})
            continue
        notes = _notes(lines[index + 1:])
        entries.append({"line": index + 1, "original": line, "notes": notes, **entry})
    listed = {unquote(target) for target in _ANY_TARGET.findall(text) if _is_local(target)}
    return {"entries": entries, "unparsed": unparsed,
            "unlisted_pdfs": sorted(name for name in pdfs if name not in listed)}


def _is_complete(record: Dict) -> bool:
    needed = ("title", "url", "description") if record.get("kind") == "related" \
        else ("title", "url", "authors", "year", "description")
    return all(record.get(key) is not None for key in needed)


def _render(record: Dict) -> str:
    extras = ", ".join("[%s](%s)" % (extra["label"], extra["url"]) for extra in record["extras"])
    tail = record["description"] + (" (%s)" % extras if extras else "")
    link = "[%s](%s)" % (record["title"], record["url"])
    if record["kind"] == "related":
        return "* %s - %s" % (link, tail)
    scroll = "[:scroll:](%s) " % record["hosted"] if record["hosted"] else ""
    return "* %s%s - %s (%d). %s" % (scroll, link, record["authors"], record["year"], tail)


def _problem(record: Dict, baseline: Optional[Dict], file_exists: Callable[[str], bool],
             max_year: int) -> Optional[str]:
    """Why a complete record may not be applied, as `code explanation`, or None."""
    if baseline is None or record.get("original") != baseline["original"] \
            or record.get("notes") != baseline["notes"]:
        return "stale the README no longer has this entry on this line; extract again"
    if record.get("kind") not in ("paper", "related"):
        return "kind must be \"paper\" or \"related\""
    title, url, hosted = record["title"], record["url"], record.get("hosted")
    if not isinstance(title, str) or not title.strip() or "\n" in title or "](" in title \
            or _TITLE_YEAR.search(title):
        return "title must be one line of text with no year in parentheses"
    if not isinstance(url, str) or not re.match(r"https?://", url) \
            or not re.fullmatch(_URL, url) or (baseline["url"] and url != baseline["url"]):
        return "url must be an absolute URL, and an existing external URL may not change"
    if baseline["hosted"] and hosted != baseline["hosted"]:
        return "hosted may not change or drop the stored file already linked"
    if hosted and (not isinstance(hosted, str) or not _is_local(hosted)
                   or not file_exists(unquote(hosted))):
        return "hosted must name a PDF that exists beside the README"
    description = record["description"]
    if record["kind"] == "paper":
        year, authors = record["year"], record["authors"]
        if type(year) is not int or not MIN_YEAR <= year <= max_year:
            return "year must be a number from %d to %d" % (MIN_YEAR, max_year)
        if not isinstance(authors, str) or not authors.strip() or re.search(r"[()\n]", authors) \
                or authors.lower().startswith("by ") \
                or len(re.split(r", | and ", authors)) > MAX_AUTHORS:
            return "authors must be names, at most %d, or the first and `et al.`" % MAX_AUTHORS
    if not isinstance(description, str) or "\n" in description or "](" in description \
            or not _ENDS_SENTENCE.search(description.strip()):
        return "description must be one line with no links, ending with a full stop"
    source = "\n".join([baseline["original"]] + baseline["notes"])
    # A URL written out in a note, not as a Markdown link, is a link of the entry too.
    before = set(_ANY_TARGET.findall(source)) | set(_AUTOLINK.findall(source)) \
        | {bare.rstrip(".,;:!?*_") for bare in _BARE_URL.findall(source)}
    rendered = _render(record)
    after = set(_ANY_TARGET.findall(rendered)) | set(_AUTOLINK.findall(rendered))
    allowed_new = {url if not baseline["url"] else None, hosted if not baseline["hosted"] else None}
    # A link to this repository's own copy may give way to the stored file it names.
    dropped = {link for link in before - after
               if not (hosted and _REPO_BLOB.match(link) and link.endswith("/" + hosted))}
    invented = (after - before) - allowed_new
    if dropped or invented:
        return "links every link of the entry and its notes must be kept, and none added: " \
            + ", ".join(sorted(dropped | invented))
    return None


def apply(text: str, data: Dict, file_exists: Callable[[str], bool] = lambda path: False,
          max_year: int = 9999) -> Tuple[str, List[str], int]:
    """Rewrite the entries of `text` whose records in `data` are complete.

    Returns the new text, the refused records as `line N: code explanation`,
    and the number of records applied. Refused and incomplete records leave
    their entries untouched.
    """
    lines = text.split("\n")
    baselines = {entry["line"]: entry for entry in extract(text)["entries"]}
    problems, related, applied = [], [], 0
    for record in sorted(data["entries"], key=lambda item: item.get("line", 0), reverse=True):
        if not _is_complete(record):
            continue
        problem = _problem(record, baselines.get(record.get("line")), file_exists, max_year)
        if problem:
            problems.append("line %s: %s" % (record.get("line"), problem))
            continue
        applied += 1
        start, end = record["line"] - 1, record["line"] + len(record["notes"])
        if record["kind"] == "related":
            related.insert(0, _render(record))
            lines[start:end] = []
        else:
            lines[start:end] = [_render(record)]
    if related:
        lines = _add_related(lines, related)
    return "\n".join(_collapse_blank_lines(lines)), sorted(problems, key=_line_number), applied


def _line_number(problem: str) -> int:
    digits = re.match(r"line (\d+)", problem)
    return int(digits[1]) if digits else 0


def _add_related(lines: List[str], related: List[str]) -> List[str]:
    """Append `related` to the `## Related` section, creating it at the end if absent."""
    start = next((i for i, line in enumerate(lines) if re.fullmatch(r"## +Related\s*", line)), None)
    if start is None:
        body = [line for line in lines]
        while body and not body[-1].strip():
            body.pop()
        return body + ["", "## Related", ""] + related + [""]
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"##? ", lines[i])), len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    if end == start + 1:
        related = [""] + related
    return lines[:end] + related + lines[end:]


def _collapse_blank_lines(lines: List[str]) -> List[str]:
    out: List[str] = []
    in_fence = False
    for line in lines:
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        if not in_fence and not line.strip() and out and not out[-1].strip():
            continue
        out.append(line)
    return out


_NOT_A_NAME = {"not stated", "unknown", "n/a", "anonymous", "various"}


def format_authors(names: Iterable[str]) -> Optional[str]:
    """`["A B", "C D", "E F"]` -> `"A B, C D and E F"`; beyond five, `"A B et al."`.

    Returns None when there are no names or one of them is not a plain name.
    """
    cleaned = _clean_names(names)
    if not cleaned or any("," in name or re.search(r"\d", name) or name.lower() in _NOT_A_NAME
                          for name in cleaned):
        return None
    if len(cleaned) > MAX_AUTHORS:
        return cleaned[0] + " et al."
    if len(cleaned) == 1:
        return cleaned[0]
    return ", ".join(cleaned[:-1]) + " and " + cleaned[-1]


def year_from(value) -> Optional[int]:
    """The first four-digit year from 1500 to 2099 in a date written any way."""
    found = re.search(r"(?<!\d)(1[5-9]\d{2}|20\d{2})(?!\d)", str(value)) \
        if isinstance(value, (str, int)) and not isinstance(value, bool) else None
    return int(found[1]) if found else None


def _key(text: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _url_key(url: Optional[str]) -> str:
    return re.sub(r"^https?://(www\.)?", "", url or "").rstrip("/")


def _match(entry: Dict, candidates: List[Dict], directory: str):
    """The candidate for `entry` and how it was matched, or (None, None)."""
    same_title = [c for c in candidates if _key(c["title"]) == _key(entry["title"])]
    if len(same_title) > 1:
        same_title = [c for c in same_title if c["directory"] == directory]
    if len(same_title) == 1:
        return same_title[0], "title"
    if entry["url"]:
        for candidate in candidates:
            if candidate["url"] and _url_key(candidate["url"]) == _url_key(entry["url"]):
                return candidate, "url"
    if entry["hosted"]:
        for candidate in candidates:
            if candidate["filename"] == unquote(entry["hosted"]) \
                    and candidate["directory"] == directory:
                return candidate, "file"
    return None, None


def _clean_names(names: Iterable[str]) -> List[str]:
    cleaned = [" ".join(re.sub(r"\([^)]*\)", " ", name).split())
               for name in names or [] if isinstance(name, str)]
    return [name for name in cleaned if name]


def _surnames(names: Iterable[str]) -> List[str]:
    """Last word of each name, lower case and without accents, for comparing sources."""
    plain = (unicodedata.normalize("NFKD", name) for name in _clean_names(names))
    return ["".join(c for c in name if not unicodedata.combining(c)).split()[-1].lower()
            for name in plain]


def _in_paper_order(found: Dict, others: List[Tuple[str, Dict]]):
    """A source's author names in the order printed on the paper, if that is known.

    Returns `(names, source the order was taken from or None)`; names is None
    when the order is unknown. A source that lists authors alphabetically is
    trusted for one author, or when an ordered source names exactly the same
    people; that one then supplies the order and this one the spelling.
    """
    names = _clean_names(found["authors"])
    if found["authors_ordered"] or len(names) == 1:
        return names, None
    mine = _surnames(names)
    for other_name, other in others:
        theirs = _surnames(other["authors"])
        if other["authors_ordered"] and sorted(theirs) == sorted(mine) \
                and len(set(mine)) == len(mine):
            return [names[mine.index(surname)] for surname in theirs], other_name
    return None, None


def seed(data: Dict, sources: List[Tuple[str, List[Dict]]], directory: str = "") -> Dict:
    """Fill the null authors and years of extracted records from metadata sources.

    `sources` are `(name, candidates)` pairs, most trusted first; a candidate
    has title, authors, authors_ordered (false if the source lists them
    alphabetically), year, date, abstract, summary, url, directory and filename. `directory` is the README's directory from the repository root.
    Each record gains `seeded` (field -> source name), `conflicts` (where the
    README or the sources disagree) and `reference` (text to write a
    description from, never to copy). Values already in the README are kept.
    """
    entries = []
    for entry in data["entries"]:
        entry = dict(entry, seeded={}, conflicts=[], reference=None)
        matches = [(name, *_match(entry, candidates, directory)) for name, candidates in sources]
        matches = [(name, found, how) for name, found, how in matches if found]
        if matches:
            name, found, how = matches[0]
            def first(field: str):
                return next((m[field] for _n, m, _h in matches if m[field]), found[field])

            entry["reference"] = {"source": name, "matched_by": how, "date": first("date"),
                                  "authors": first("authors"), "abstract": first("abstract"),
                                  "summary": first("summary")}
        with_year = [(name, found["year"]) for name, found, _how in matches if found["year"]]
        with_authors = [(name, found) for name, found, _how in matches
                        if format_authors(found["authors"])]
        if entry["year"] is not None:
            entry["conflicts"] += ["year: README has %d, %s has %d" % (entry["year"], name, year)
                                   for name, year in with_year if year != entry["year"]]
        elif with_year:
            entry["year"], entry["seeded"]["year"] = with_year[0][1], with_year[0][0]
        entry["conflicts"] += ["year: %s has %d, %s has %d" % (*with_year[0], name, year)
                               for name, year in with_year[1:] if year != with_year[0][1]]
        if with_authors:
            name, found = with_authors[0]
            ordered, order_from = _in_paper_order(found, with_authors[1:])
            if entry["authors"] is None and ordered:
                entry["authors"] = format_authors(ordered)
                entry["seeded"]["authors"] = "%s, ordered by %s" % (name, order_from) \
                    if order_from else name
            elif entry["authors"] is None:
                entry["conflicts"].append(
                    "authors: order unknown, %s lists them alphabetically" % name)
            people = set(_surnames(found["authors"]))
            entry["conflicts"] += [
                "authors: %s and %s name different people" % (name, other_name)
                for other_name, other in with_authors[1:]
                if not (people <= set(_surnames(other["authors"]))
                        or people >= set(_surnames(other["authors"])))]
        entry["seeded"] = dict(sorted(entry["seeded"].items()))
        entries.append(entry)
    return dict(data, entries=entries)


def load_site_json(path: str) -> List[Dict]:
    """Candidates from the website repository's `data/json/papers` directory."""
    candidates = []
    for name in sorted(os.listdir(path)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(path, name), encoding="utf-8") as handle:
            record = json.load(handle)
        if not record.get("title"):
            continue
        stored = record.get("source_type") == "pdf"
        filepath = record.get("filepath") or ""
        candidates.append({
            "title": record["title"], "authors": record.get("authors") or [],
            "year": year_from(record.get("publication_date")),
            "date": record.get("publication_date") or "",
            "abstract": record.get("abstract") or "", "summary": record.get("summary") or "",
            "url": None if stored else record.get("raw_url") or None,
            "directory": os.path.dirname(filepath),
            "filename": os.path.basename(filepath) if stored else None,
            "authors_ordered": False})  # the site lists authors alphabetically
    return candidates


def load_nautilus(path: str) -> List[Dict]:
    """Candidates from `nautilus.db`, the 2018 metadata database in this repository."""
    import sqlite3
    db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    try:
        def first(table: str, column: str, paper: int) -> Optional[str]:
            row = db.execute("select %s from %s where paper_id = ? order by id limit 1"
                             % (column, table), (paper,)).fetchone()
            return row[0] if row else None

        candidates = []
        for paper, title, year, abstract, directory in db.execute(
                "select id, title, year, abstract, directory from papers order by id"):
            authors = [row[0] for row in db.execute(
                "select a.name from authorspapers ap join authors a on a.id = ap.author_id"
                " where ap.paper_id = ? order by ap.id", (paper,))]
            year = year_from(year)
            candidates.append({
                "title": title, "authors": authors, "year": year,
                "date": str(year) if year else "", "abstract": abstract or "", "summary": "",
                "url": first("links", "url", paper), "directory": (directory or "").strip("/"),
                "filename": first("files", "filename", paper), "authors_ordered": True})
        return candidates
    finally:
        db.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    extractor = commands.add_parser("extract", help="write a README's entries as JSON")
    extractor.add_argument("readme")
    extractor.add_argument("--output", help="file to write; standard output if omitted")
    extractor.add_argument("--seed-json", metavar="DIR",
                           help="the website repository's data/json/papers directory")
    extractor.add_argument("--seed-db", metavar="FILE", help="nautilus.db")
    extractor.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(
        __file__))), help="repository root, for matching sources by directory")
    applier = commands.add_parser("apply", help="rewrite the entries whose records are complete")
    applier.add_argument("readme")
    applier.add_argument("data")
    args = parser.parse_args(argv)

    directory = os.path.dirname(os.path.abspath(args.readme))
    with open(args.readme, encoding="utf-8") as handle:
        text = handle.read()
    if args.command == "extract":
        data = {"readme": args.readme, **extract(text, pdfs=_children(directory)[0])}
        sources = [(name, load(path)) for name, load, path in (
            ("site-json", load_site_json, args.seed_json),
            ("nautilus-db", load_nautilus, args.seed_db)) if path]
        if sources:
            data = seed(data, sources, os.path.relpath(directory, os.path.abspath(args.root)))
        dumped = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        if args.output:
            with open(args.output, "w", encoding="utf-8") as handle:
                handle.write(dumped)
        else:
            sys.stdout.write(dumped)
        return 0

    with open(args.data, encoding="utf-8") as handle:
        data = json.load(handle)
    new, problems, applied = apply(
        text, data, file_exists=lambda rel: os.path.isfile(os.path.join(directory, rel)),
        max_year=date.today().year)
    if new != text:
        with open(args.readme, "w", encoding="utf-8") as handle:
            handle.write(new)
    print("applied %d of %d records; %d refused" % (applied, len(data["entries"]), len(problems)))
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

