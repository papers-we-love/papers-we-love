"""Offline tests for extracting README entries to JSON and applying them back."""

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from lint_readmes import lint_text, topic_directories
import sqlite3

from readme_entries import (apply, extract, format_authors, load_nautilus, load_site_json,
                            seed, year_from)


def doc(*lines):
    return "# Topic\n\n" + "\n".join(lines) + "\n"


def one(line, *more, pdfs=()):
    """The single entry extracted from a README whose list is `line`, `more`."""
    data = extract(doc(line, *more), pdfs=pdfs)
    assert len(data["entries"]) == 1, data
    return data["entries"][0]


def fields(entry):
    return {k: entry[k] for k in ("title", "url", "hosted", "authors", "year", "description")}


BLANK = {"title": "A Paper", "url": "https://example.org/a.pdf", "hosted": None,
         "authors": None, "year": None, "description": None}


class Extract(unittest.TestCase):
    def test_bare_link(self):
        entry = one("* [A Paper](https://example.org/a.pdf)")
        self.assertEqual(fields(entry), BLANK)
        self.assertEqual((entry["line"], entry["original"], entry["kind"], entry["text"],
                          entry["notes"], entry["extras"]),
                         (3, "* [A Paper](https://example.org/a.pdf)", "paper", "", [], []))

    def test_year_in_title_moves_to_year(self):
        entry = one("* [A Paper (1999)](https://example.org/a.pdf)")
        self.assertEqual(fields(entry), dict(BLANK, year=1999))

    def test_by_authors_and_year(self):
        entry = one("* [A Paper](https://example.org/a.pdf) by Ada Lovelace and B. C (1843)")
        self.assertEqual(fields(entry), dict(BLANK, authors="Ada Lovelace and B. C", year=1843))
        self.assertEqual(entry["text"], "")

    def test_by_authors_year_and_description(self):
        entry = one("* [A Paper](https://example.org/a.pdf) by Ada Lovelace (1843) - It matters.")
        self.assertEqual(fields(entry), dict(BLANK, authors="Ada Lovelace", year=1843,
                                             description="It matters."))

    def test_canonical_entry_round_trips(self):
        line = ("* [:scroll:](a.pdf) [A Paper](https://example.org/a.pdf) - Ada Lovelace (1843)."
                " It matters. ([Code](https://example.org/c), [Video](https://example.org/v))")
        entry = one(line, pdfs=("a.pdf",))
        self.assertEqual(fields(entry), dict(BLANK, hosted="a.pdf", authors="Ada Lovelace",
                                             year=1843, description="It matters."))
        self.assertEqual(entry["extras"], [{"label": "Code", "url": "https://example.org/c"},
                                           {"label": "Video", "url": "https://example.org/v"}])
        self.assertEqual(apply(doc(line), extract(doc(line), pdfs=("a.pdf",)),
                               file_exists=lambda p: True), (doc(line), [], 1))

    def test_unrecognised_text_is_kept_for_the_editor(self):
        entry = one("* [A Paper](https://example.org/a.pdf) - a classic, see chapter 2")
        self.assertEqual(fields(entry), BLANK)
        self.assertEqual(entry["text"], "- a classic, see chapter 2")

    def test_bare_scroll_on_local_file_needs_a_source(self):
        entry = one("* :scroll: [A Paper](a-paper.pdf)", pdfs=("a-paper.pdf",))
        self.assertEqual(fields(entry), dict(BLANK, url=None, hosted="a-paper.pdf"))

    def test_local_pdf_without_marker_is_hosted(self):
        entry = one("* [A Paper](a%20paper.pdf)", pdfs=("a paper.pdf",))
        self.assertEqual(fields(entry), dict(BLANK, url=None, hosted="a%20paper.pdf"))

    def test_bare_scroll_on_external_link_is_flagged(self):
        entry = one("* :scroll: [A Paper](https://example.org/a.pdf)")
        self.assertEqual(fields(entry), BLANK)
        self.assertTrue(entry["marked_hosted"])
        self.assertFalse(one("* [A Paper](https://example.org/a.pdf)")["marked_hosted"])

    def test_scroll_link_to_a_url_is_kept_as_an_extra(self):
        entry = one("* [:scroll:](https://web.archive.org/a.pdf) [A Paper](https://example.org/a.pdf)")
        self.assertEqual(fields(entry), BLANK)
        self.assertTrue(entry["marked_hosted"])
        self.assertEqual(entry["extras"],
                         [{"label": "Stored copy", "url": "https://web.archive.org/a.pdf"}])

    def test_nested_lines_are_notes(self):
        data = extract(doc("* [A Paper](https://example.org/a.pdf)", "  * By Ada.",
                           "    * [ASCII](https://example.org/a.txt)",
                           "* [B](https://example.org/b.pdf)"))
        self.assertEqual([e["notes"] for e in data["entries"]],
                         [["  * By Ada.", "    * [ASCII](https://example.org/a.txt)"], []])
        self.assertEqual([e["line"] for e in data["entries"]], [3, 6])

    def test_indented_paragraph_after_a_blank_line_belongs_to_the_entry(self):
        data = extract(doc("* [A Paper](https://example.org/a.pdf)", "", "  Why it matters.",
                           "  More.", "", "  Second paragraph.", "", "Not indented.", "",
                           "* [B](https://example.org/b.pdf)", "", "## Next"))
        self.assertEqual([e["notes"] for e in data["entries"]],
                         [["", "  Why it matters.", "  More.", "", "  Second paragraph."], []])

    def test_subtopics_and_related_sections_are_skipped(self):
        data = extract(doc("* [A Paper](https://example.org/a.pdf)", "", "## Subtopics", "",
                           "* [Child](child/)", "", "## Related", "", "### Talks", "",
                           "* [Talk](https://example.org/t) - A talk.", "", "## More", "",
                           "* [B](https://example.org/b.pdf)"))
        self.assertEqual([e["title"] for e in data["entries"]], ["A Paper", "B"])
        self.assertEqual(data["unparsed"], [])

    def test_bullets_that_are_not_entries_are_listed(self):
        data = extract(doc("* Some prose with [a link](https://example.org).", "  * nested",
                           "1. [Numbered](https://example.org/n.pdf)"))
        self.assertEqual(data["entries"], [])
        self.assertEqual(data["unparsed"],
                         [{"line": 3, "original": "* Some prose with [a link](https://example.org)."}])

    def test_local_link_that_is_not_a_pdf_is_not_an_entry(self):
        data = extract(doc("* [Judea Pearl](judea_pearl/) folder"))
        self.assertEqual((data["entries"], [u["line"] for u in data["unparsed"]]), ([], [3]))

    def test_fenced_code_is_skipped(self):
        data = extract(doc("```", "* [X](https://example.org/x.pdf)", "```"))
        self.assertEqual((data["entries"], data["unparsed"]), ([], []))

    def test_unlisted_pdfs(self):
        data = extract(doc("* [:scroll:](a.pdf) [A](https://example.org/a.pdf)",
                           "* :scroll: [B](b%20c.pdf)"), pdfs=("a.pdf", "b c.pdf", "orphan.pdf"))
        self.assertEqual(data["unlisted_pdfs"], ["orphan.pdf"])


def filled(text, pdfs=(), **changes):
    data = extract(text, pdfs=pdfs)
    for entry in data["entries"]:
        entry.update({"authors": "Ada Lovelace", "year": 1843, "description": "It matters."})
        entry.update(changes)
    return data


class Apply(unittest.TestCase):
    LINE = "* [A Paper](https://example.org/a.pdf)"
    DONE = "* [A Paper](https://example.org/a.pdf) - Ada Lovelace (1843). It matters."

    def run_apply(self, text, data, exists=lambda p: True):
        return apply(text, data, file_exists=exists, max_year=2026)

    def test_complete_record_is_rendered(self):
        self.assertEqual(self.run_apply(doc(self.LINE), filled(doc(self.LINE))),
                         (doc(self.DONE), [], 1))

    def test_incomplete_record_is_left_alone(self):
        for missing in ("authors", "year", "description"):
            with self.subTest(missing=missing):
                text = doc(self.LINE, "* [B](https://example.org/b.pdf)")
                data = filled(text)
                data["entries"][0][missing] = None
                new, problems, applied = self.run_apply(text, data)
                self.assertEqual((new.splitlines()[2], problems, applied), (self.LINE, [], 1))
                self.assertIn("[B](https://example.org/b.pdf) - Ada", new)

    def test_year_in_title_ends_up_after_the_authors(self):
        text = doc("* [A Paper (1999)](https://example.org/a.pdf)")
        data = extract(text)
        data["entries"][0].update(authors="A. B", description="Why.")
        self.assertEqual(self.run_apply(text, data)[0],
                         doc("* [A Paper](https://example.org/a.pdf) - A. B (1999). Why."))

    def test_hosted_paper_gets_its_source(self):
        text = doc("* :scroll: [A Paper](a.pdf)")
        data = filled(text, pdfs=("a.pdf",))
        self.assertEqual(self.run_apply(text, data), (text, [], 0))  # no source yet
        data["entries"][0]["url"] = "https://example.org/a.pdf"
        self.assertEqual(self.run_apply(text, data)[0], doc(
            "* [:scroll:](a.pdf) [A Paper](https://example.org/a.pdf) - Ada Lovelace (1843). It matters."))

    def test_marked_external_entry_can_be_paired_or_unmarked(self):
        text = doc("* :scroll: [A Paper](https://example.org/a.pdf)")
        self.assertEqual(self.run_apply(text, filled(text))[0], doc(self.DONE))
        paired = self.run_apply(text, filled(text, hosted="odd-name.pdf"))[0]
        self.assertIn("* [:scroll:](odd-name.pdf) [A Paper](https://example.org/a.pdf) - ", paired)

    BLOB = "https://github.com/papers-we-love/papers-we-love/blob/main/topic/a.pdf"

    def test_link_to_the_repository_copy_becomes_the_stored_file(self):
        text = doc("* [:scroll:](%s) [A Paper](https://example.org/a.pdf)" % self.BLOB)
        data = filled(text, hosted="a.pdf", extras=[])
        self.assertEqual(self.run_apply(text, data), (doc(
            "* [:scroll:](a.pdf) [A Paper](https://example.org/a.pdf) - Ada Lovelace (1843). It matters."),
            [], 1))

    def test_other_scroll_urls_may_not_be_dropped(self):
        for scroll, hosted in ((self.BLOB, "b.pdf"), (self.BLOB, None),
                               ("https://web.archive.org/a.pdf", "a.pdf")):
            with self.subTest(scroll=scroll, hosted=hosted):
                text = doc("* [:scroll:](%s) [A Paper](https://example.org/a.pdf)" % scroll)
                new, problems, applied = self.run_apply(text, filled(text, hosted=hosted, extras=[]))
                self.assertEqual((new, applied), (text, 0))
                self.assertIn("line 3: links ", problems[0])

    def test_notes_are_replaced_and_extras_rendered(self):
        text = doc(self.LINE, "  * By Ada.", "  * [ASCII](https://example.org/a.txt)",
                   "* [B](https://example.org/b.pdf)")
        data = filled(text)
        data["entries"][0]["extras"] = [{"label": "ASCII", "url": "https://example.org/a.txt"}]
        new, problems, applied = self.run_apply(text, data)
        self.assertEqual(problems, [])
        self.assertEqual(new, doc(
            self.DONE + " ([ASCII](https://example.org/a.txt))",
            "* [B](https://example.org/b.pdf) - Ada Lovelace (1843). It matters."))

    def test_paragraph_notes_are_replaced_too(self):
        text = doc(self.LINE, "", "  Why it matters.", "", "## Next", "", "* [B](https://example.org/b.pdf)")
        data = extract(text)
        data["entries"][0].update(authors="Ada Lovelace", year=1843, description="It matters.")
        self.assertEqual(self.run_apply(text, data), (
            doc(self.DONE, "", "## Next", "", "* [B](https://example.org/b.pdf)"), [], 1))

    def test_related_entry_moves_to_a_new_related_section(self):
        text = doc("## Papers", "", self.LINE, "* [A talk](https://example.org/t)", "",
                   "## Subtopics", "", "* [Child](child/)")
        data = extract(text)
        data["entries"][1].update(kind="related", description="A talk about it.")
        new, problems, applied = self.run_apply(text, data)
        self.assertEqual((problems, applied), ([], 1))
        self.assertEqual(new, doc("## Papers", "", self.LINE, "", "## Subtopics", "",
                                  "* [Child](child/)", "", "## Related", "",
                                  "* [A talk](https://example.org/t) - A talk about it."))

    def test_related_entries_keep_their_order(self):
        text = doc("* [One](https://example.org/1)", self.LINE, "* [Two](https://example.org/2)")
        data = extract(text)
        for index in (0, 2):
            data["entries"][index].update(kind="related", description="A talk.")
        self.assertEqual(self.run_apply(text, data)[0], doc(
            self.LINE, "", "## Related", "", "* [One](https://example.org/1) - A talk.",
            "* [Two](https://example.org/2) - A talk."))

    def test_related_entry_joins_an_existing_related_section(self):
        text = doc("* [A talk](https://example.org/t)", "", "## Related", "",
                   "* [Old](https://example.org/o) - Old.", "", "## After", "", self.LINE)
        data = extract(text)
        data["entries"][0].update(kind="related", description="A talk.")
        new = self.run_apply(text, data)[0]
        self.assertEqual(new, doc("## Related", "", "* [Old](https://example.org/o) - Old.",
                                  "* [A talk](https://example.org/t) - A talk.", "",
                                  "## After", "", self.LINE))

    def test_applied_entries_pass_the_linter(self):
        text = doc("* :scroll: [A (1990)](a.pdf)", "  * note", "* [B](https://example.org/b.pdf) by X",
                   "* [C](https://example.org/c)")
        data = filled(text, pdfs=("a.pdf",))
        data["entries"][0]["url"] = "https://example.org/a.pdf"
        data["entries"][2]["kind"] = "related"
        new, problems, applied = self.run_apply(text, data)
        self.assertEqual((problems, applied), ([], 3))
        self.assertEqual(lint_text(new, pdfs=("a.pdf",), file_exists=lambda p: True), [])


class ApplyRefusals(unittest.TestCase):
    LINE = Apply.LINE

    def problems(self, text=None, pdfs=(), exists=lambda p: True, edit=None, **changes):
        text = text or doc(self.LINE)
        data = filled(text, pdfs=pdfs, **changes)
        if edit:
            edit(data["entries"][0])
        new, problems, applied = apply(text, data, file_exists=exists, max_year=2026)
        self.assertEqual((new, applied), (text, 0), "a refused record must not be applied")
        return [problem.split(": ", 1)[1].split(" ")[0] for problem in problems]

    def problems_ok(self, **changes):
        text = doc(self.LINE)
        return apply(text, filled(text, **changes), max_year=2026)[1]

    def test_problem_names_the_line(self):
        text = doc(self.LINE)
        _new, problems, _n = apply(text, filled(text, year=1000), max_year=2026)
        self.assertTrue(problems[0].startswith("line 3: year "), problems)

    def test_readme_changed_since_extract(self):
        self.assertEqual(self.problems(original="* [Other](https://example.org/a.pdf)"), ["stale"])
        self.assertEqual(self.problems(notes=["  * gone"]), ["stale"])
        self.assertEqual(self.problems(line=99), ["stale"])

    def test_year_out_of_range_or_not_a_number(self):
        for year in (1000, 2027, "1999", 1999.5, True):
            with self.subTest(year=year):
                self.assertEqual(self.problems(year=year), ["year"])

    def test_authors(self):
        for authors in ("", "  ", "A, B, C, D, E and F", "by Ada", "Ada (ed.)"):
            with self.subTest(authors=authors):
                self.assertEqual(self.problems(authors=authors), ["authors"])
        self.assertEqual(self.problems_ok(authors="A, B, C, D and E"), [])

    def test_description(self):
        for description in ("", "No full stop", "Has a [link](https://example.org).", "Two\nlines."):
            with self.subTest(description=description):
                self.assertEqual(self.problems(description=description), ["description"])

    def test_title(self):
        for title in ("", "A Paper (1999)", "A ]( Paper", "Two\nlines"):
            with self.subTest(title=title):
                self.assertEqual(self.problems(title=title), ["title"])

    def test_external_url_may_not_change(self):
        self.assertEqual(self.problems(url="https://example.org/other.pdf"), ["url"])

    def test_source_url_must_be_absolute(self):
        text = doc("* :scroll: [A Paper](a.pdf)")
        for url in ("a.pdf", "example.org/a.pdf", "https://example.org/a b.pdf"):
            with self.subTest(url=url):
                self.assertEqual(self.problems(text, pdfs=("a.pdf",), url=url), ["url"])

    def test_hosted_file_must_exist_and_may_not_be_swapped(self):
        self.assertEqual(self.problems(hosted="missing.pdf", exists=lambda p: False), ["hosted"])
        text = doc("* :scroll: [A Paper](a.pdf)")
        self.assertEqual(self.problems(text, pdfs=("a.pdf",), url="https://example.org/a.pdf",
                                       hosted="b.pdf"), ["hosted"])
        self.assertEqual(self.problems(text, pdfs=("a.pdf",), url="https://example.org/a.pdf",
                                       hosted=None), ["hosted"])

    def test_no_link_may_be_dropped_or_invented(self):
        text = doc(self.LINE, "  * [ASCII](https://example.org/a.txt)")
        self.assertEqual(self.problems(text), ["links"])  # the note's link is not in extras
        self.assertEqual(self.problems(extras=[{"label": "New", "url": "https://example.org/new"}]),
                         ["links"])

    def test_bare_url_in_a_note_counts_as_a_link_of_the_entry(self):
        text = doc(self.LINE, "", "    See https://example.org/glitch.pdf, the follow-up.")
        self.assertEqual(self.problems(text), ["links"])  # dropping it is refused
        kept = [{"label": "Follow-up", "url": "https://example.org/glitch.pdf"}]
        self.assertEqual(apply(text, filled(text, extras=kept), max_year=2026)[1:], ([], 1))

    def test_autolink_in_a_note_must_be_kept_in_full(self):
        url = "https://example.org/code(v2)"
        text = doc(self.LINE, "  See <%s>." % url)
        self.assertEqual(self.problems(text), ["links"])
        kept = [{"label": "Code", "url": url}]
        self.assertEqual(apply(text, filled(text, extras=kept), max_year=2026)[1:], ([], 1))

    def test_new_autolink_in_a_description_is_refused(self):
        self.assertEqual(self.problems(description="See <https://example.org/new>."), ["links"])

    def test_emphasis_closing_after_a_bare_url_is_not_part_of_it(self):
        text = doc(self.LINE, "", "    *Available: https://example.org/glitch.pdf*")
        kept = [{"label": "Copy", "url": "https://example.org/glitch.pdf"}]
        self.assertEqual(apply(text, filled(text, extras=kept), max_year=2026)[1:], ([], 1))

    def test_url_inside_an_archive_link_is_not_a_second_link(self):
        archived = "https://web.archive.org/web/2020/https://example.org/a.txt"
        text = doc(self.LINE, "  * [Copy](%s)" % archived)
        data = filled(text, extras=[{"label": "Copy", "url": archived}])
        self.assertEqual(apply(text, data, max_year=2026)[1:], ([], 1))

    def test_unknown_kind(self):
        self.assertEqual(self.problems(kind="book"), ["kind"])

    def test_one_bad_record_does_not_block_the_others(self):
        text = doc(self.LINE, "* [B](https://example.org/b.pdf)")
        data = filled(text)
        data["entries"][0]["year"] = 1000
        new, problems, applied = apply(text, data, max_year=2026)
        self.assertEqual((len(problems), applied), (1, 1))
        self.assertEqual(new.splitlines()[2:], [self.LINE,
                         "* [B](https://example.org/b.pdf) - Ada Lovelace (1843). It matters."])


def candidate(**fields):
    base = {"title": "A Paper", "authors": ["Ada Lovelace", "Charles Babbage"], "year": 1843,
            "date": "1843", "abstract": "An abstract.", "summary": "A summary.",
            "url": None, "directory": "topic", "filename": None, "authors_ordered": True}
    return dict(base, **fields)


class Seeding(unittest.TestCase):
    TEXT = doc("* [A Paper](https://example.org/a.pdf)")

    def seeded(self, *sources, text=None, pdfs=(), directory="topic"):
        return seed(extract(text or self.TEXT, pdfs=pdfs), list(sources),
                    directory=directory)["entries"][0]

    def test_authors_and_year_come_from_the_source(self):
        entry = self.seeded(("site-json", [candidate()]))
        self.assertEqual((entry["authors"], entry["year"]), ("Ada Lovelace and Charles Babbage", 1843))
        self.assertEqual(entry["seeded"], {"authors": "site-json", "year": "site-json"})
        self.assertEqual(entry["conflicts"], [])
        self.assertEqual(entry["reference"], {
            "source": "site-json", "matched_by": "title", "date": "1843",
            "authors": ["Ada Lovelace", "Charles Babbage"],
            "abstract": "An abstract.", "summary": "A summary."})
        self.assertIsNone(entry["description"])

    def test_title_match_ignores_case_and_punctuation(self):
        entry = self.seeded(("site-json", [candidate(title="a paper!")]))
        self.assertEqual(entry["year"], 1843)

    def test_unmatched_entry_is_marked_unseeded(self):
        entry = self.seeded(("site-json", [candidate(title="Another Paper")]))
        self.assertEqual((entry["authors"], entry["year"], entry["seeded"], entry["conflicts"],
                          entry["reference"]), (None, None, {}, [], None))

    def test_match_by_url_ignores_scheme_and_www(self):
        entry = self.seeded(("site-json", [candidate(title="Other", url="http://www.example.org/a.pdf")]))
        self.assertEqual((entry["year"], entry["reference"]["matched_by"]), (1843, "url"))

    def test_match_by_stored_file_needs_the_same_directory(self):
        text = doc("* :scroll: [Odd Title](a%20b.pdf)")
        hit = candidate(title="Other", filename="a b.pdf")
        entry = self.seeded(("site-json", [hit]), text=text, pdfs=("a b.pdf",))
        self.assertEqual((entry["year"], entry["reference"]["matched_by"]), (1843, "file"))
        entry = self.seeded(("site-json", [dict(hit, directory="elsewhere")]), text=text,
                            pdfs=("a b.pdf",))
        self.assertEqual(entry["seeded"], {})

    def test_duplicate_titles_are_resolved_by_directory_or_not_at_all(self):
        here, there = candidate(year=1900), candidate(year=1950, directory="other")
        self.assertEqual(self.seeded(("site-json", [there, here]))["year"], 1900)
        self.assertEqual(self.seeded(("site-json", [there, here]), directory="third")["seeded"], {})
        self.assertEqual(self.seeded(("site-json", [there]), directory="third")["year"], 1950)
        self.assertEqual(self.seeded(("site-json", [here, dict(here, year=1901)]))["seeded"], {})

    def test_values_already_in_the_readme_win_and_disagreement_is_flagged(self):
        text = doc("* [A Paper (1850)](https://example.org/a.pdf)")
        entry = self.seeded(("site-json", [candidate()]), text=text)
        self.assertEqual((entry["year"], entry["seeded"]), (1850, {"authors": "site-json"}))
        self.assertEqual(entry["conflicts"], ["year: README has 1850, site-json has 1843"])

    def test_agreement_with_the_readme_is_not_a_conflict(self):
        text = doc("* [A Paper](https://example.org/a.pdf) by Someone Else (1843)")
        entry = self.seeded(("site-json", [candidate()]), text=text)
        self.assertEqual((entry["authors"], entry["year"], entry["seeded"], entry["conflicts"]),
                         ("Someone Else", 1843, {}, []))

    def test_second_source_fills_what_the_first_lacks(self):
        entry = self.seeded(("site-json", [candidate(authors=[], abstract="", summary="")]),
                            ("nautilus-db", [candidate(year=None, abstract="Old abstract.")]))
        self.assertEqual(entry["seeded"], {"authors": "nautilus-db", "year": "site-json"})
        self.assertEqual(entry["conflicts"], [])
        self.assertEqual(entry["reference"]["source"], "site-json")
        self.assertEqual(entry["reference"]["abstract"], "Old abstract.")

    def test_sources_that_disagree_are_flagged_and_the_first_wins(self):
        entry = self.seeded(("site-json", [candidate()]),
                            ("nautilus-db", [candidate(year=1900, authors=["M. Nakura", "T. Ohta"])]))
        self.assertEqual((entry["year"], entry["authors"]), (1843, "Ada Lovelace and Charles Babbage"))
        self.assertEqual(entry["conflicts"], [
            "year: site-json has 1843, nautilus-db has 1900",
            "authors: site-json and nautilus-db name different people"])

    def test_a_shorter_list_of_the_same_people_is_not_a_conflict(self):
        entry = self.seeded(("site-json", [candidate(authors=["Giuseppe DeCandia", "Anton Dign\u00f6s"])]),
                            ("nautilus-db", [candidate(authors=["A. Dignos", "G. Decandia", "W. Vogels"])]))
        self.assertEqual(entry["conflicts"], [])

    def unordered(self, **fields):
        return candidate(authors_ordered=False, **fields)

    def test_alphabetised_list_with_one_author_is_used(self):
        entry = self.seeded(("site-json", [self.unordered(authors=["Ada Lovelace"])]))
        self.assertEqual((entry["authors"], entry["conflicts"]), ("Ada Lovelace", []))

    def test_alphabetised_list_is_not_used_without_the_real_order(self):
        entry = self.seeded(("site-json", [self.unordered()]))
        self.assertEqual((entry["authors"], entry["seeded"]), (None, {"year": "site-json"}))
        self.assertEqual(entry["conflicts"],
                         ["authors: order unknown, site-json lists them alphabetically"])
        self.assertEqual(entry["reference"]["authors"], ["Ada Lovelace", "Charles Babbage"])

    def test_alphabetised_list_takes_its_order_from_another_source(self):
        entry = self.seeded(
            ("site-json", [self.unordered(authors=["Ada Lovelace", "Charles Babbage", "Zed Q. Young"])]),
            ("nautilus-db", [candidate(authors=["Z. Young", "ada lovelace", "C. Babbage"])]))
        self.assertEqual(entry["authors"], "Zed Q. Young, Ada Lovelace and Charles Babbage")
        self.assertEqual(entry["seeded"]["authors"], "site-json, ordered by nautilus-db")
        self.assertEqual(entry["conflicts"], [])

    def test_order_is_not_borrowed_from_a_different_set_of_people(self):
        for other in (["C. Babbage", "A. Lovelace", "W. Vogels"], ["M. Nakura", "T. Ohta"],
                      ["A. Lovelace"]):
            with self.subTest(other=other):
                entry = self.seeded(("site-json", [self.unordered()]),
                                    ("nautilus-db", [candidate(authors=other)]))
                self.assertIsNone(entry["authors"])
                self.assertIn("authors: order unknown, site-json lists them alphabetically",
                              entry["conflicts"])
        different = self.seeded(("site-json", [self.unordered()]),
                                ("nautilus-db", [candidate(authors=["M. Nakura", "T. Ohta"])]))
        self.assertIn("authors: site-json and nautilus-db name different people",
                      different["conflicts"])

    def test_order_is_not_borrowed_from_another_alphabetised_list(self):
        entry = self.seeded(("site-json", [self.unordered()]),
                            ("other-json", [self.unordered(authors=["C. Babbage", "A. Lovelace"])]))
        self.assertIsNone(entry["authors"])

    def test_ordered_source_is_used_when_the_first_has_no_authors(self):
        entry = self.seeded(("site-json", [self.unordered(authors=[])]),
                            ("nautilus-db", [candidate()]))
        self.assertEqual(entry["seeded"]["authors"], "nautilus-db")

    def test_seeded_record_can_be_applied_once_described(self):
        data = seed(extract(self.TEXT), [("site-json", [candidate()])], directory="topic")
        data["entries"][0]["description"] = "It matters."
        self.assertEqual(apply(self.TEXT, data, max_year=2026), (doc(
            "* [A Paper](https://example.org/a.pdf) - Ada Lovelace and Charles Babbage (1843)."
            " It matters."), [], 1))

    def test_format_authors(self):
        for names, want in (
            (["A B"], "A B"), (["A B", "C D"], "A B and C D"),
            (["A B", "C D", "E F"], "A B, C D and E F"),
            (["A", "B", "C", "D", "E"], "A, B, C, D and E"),
            (["A B", "C", "D", "E", "F", "G"], "A B et al."),
            (["Xi (Stephen) Chen", " Bo  Li "], "Xi Chen and Bo Li"),
            ([], None), (["", "  "], None), (["Smith, John"], None), (["Not stated"], None),
        ):
            with self.subTest(names=names):
                self.assertEqual(format_authors(names), want)

    def test_year_from(self):
        for text, want in (("2006", 2006), ("December 1, 2013; CACM, volume 56, pages 101–109", 2013),
                           ("2018-10-15", 2018), (1999, 1999), ("Not stated", None), ("", None),
                           (None, None), ("pages 1900-12000", 1900), ("in 12013", None), (0, None)):
            with self.subTest(text=text):
                self.assertEqual(year_from(text), want)


class Loaders(unittest.TestCase):
    def test_site_json(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "one.json").write_text(json.dumps({
                "title": "A Paper", "authors": ["Ada Lovelace"],
                "publication_date": "July 7, 1843; Notes", "abstract": "Abs.", "summary": "Sum.",
                "raw_url": "https://example.org/a.pdf", "source_type": "external",
                "filepath": "topic/sub/README.md", "filename": "A Paper"}))
            Path(root, "two.json").write_text(json.dumps({
                "title": "Stored", "authors": None, "publication_date": "",
                "raw_url": "https://raw.githubusercontent.com/x/y/refs/heads/main/topic/s.pdf",
                "source_type": "pdf", "filepath": "topic/s.pdf", "filename": "s.pdf"}))
            Path(root, "untitled.json").write_text(json.dumps({"title": "", "authors": []}))
            Path(root, "notes.txt").write_text("ignored")
            got = sorted(load_site_json(root), key=lambda c: c["title"])
        self.assertEqual(got, [
            {"title": "A Paper", "authors": ["Ada Lovelace"], "year": 1843,
             "date": "July 7, 1843; Notes", "abstract": "Abs.", "summary": "Sum.",
             "url": "https://example.org/a.pdf", "directory": "topic/sub", "filename": None,
             "authors_ordered": False},
            {"title": "Stored", "authors": [], "year": None, "date": "", "abstract": "",
             "summary": "", "url": None, "directory": "topic", "filename": "s.pdf",
             "authors_ordered": False}])

    def test_nautilus(self):
        with tempfile.TemporaryDirectory() as root:
            path = str(Path(root, "n.db"))
            db = sqlite3.connect(path)
            db.executescript("""
                create table papers (id integer primary key, title, year, abstract, directory);
                create table authors (id integer primary key, name);
                create table authorspapers (id integer primary key, author_id, paper_id);
                create table files (id integer primary key, paper_id, filename, directory);
                create table links (id integer primary key, paper_id, url);
                insert into papers values (1, 'A Paper', 1843, 'Abs.', 'topic/'),
                                          (2, 'No Year', 0, null, 'other/');
                insert into authors values (1, 'Charles Babbage'), (2, 'Ada Lovelace');
                insert into authorspapers values (1, 2, 1), (2, 1, 1);
                insert into files values (1, 1, 'a.pdf', 'topic/');
                insert into links values (1, 1, 'http://example.org/a.pdf'), (2, null, 'http://x');
            """)
            db.commit()
            db.close()
            got = load_nautilus(path)
        self.assertEqual(got, [
            {"title": "A Paper", "authors": ["Ada Lovelace", "Charles Babbage"], "year": 1843,
             "date": "1843", "abstract": "Abs.", "summary": "", "url": "http://example.org/a.pdf",
             "directory": "topic", "filename": "a.pdf", "authors_ordered": True},
            {"title": "No Year", "authors": [], "year": None, "date": "", "abstract": "",
             "summary": "", "url": None, "directory": "other", "filename": None,
             "authors_ordered": True}])


def urls(text):
    return sorted(set(re.findall(r"\]\(([^()\s]+(?:\([^()\s]*\)[^()\s]*)*)\)", text)))


class RepositoryReadmes(unittest.TestCase):
    ROOT = Path(__file__).resolve().parent.parent

    def cases(self):
        for directory in topic_directories(str(self.ROOT)):
            path = Path(directory, "README.md")
            if path.is_file():
                yield (str(Path(directory).relative_to(self.ROOT)),
                       path.read_text(encoding="utf-8"),
                       sorted(p.name for p in Path(directory).glob("*.pdf")))

    def test_most_entries_are_extracted(self):
        entries = sum(len(extract(text, pdfs)["entries"]) for _d, text, pdfs in self.cases())
        self.assertGreater(entries, 500)

    def test_extract_then_apply_refuses_nothing_and_keeps_every_link(self):
        for directory, text, pdfs in self.cases():
            with self.subTest(directory=directory):
                new, problems, _applied = apply(text, extract(text, pdfs),
                                                file_exists=lambda p: True, max_year=2026)
                self.assertEqual(problems, [])
                self.assertEqual([u for u in urls(text) if u not in urls(new)], [])

    def test_filled_in_entries_have_no_entry_findings(self):
        for directory, text, pdfs in self.cases():
            with self.subTest(directory=directory):
                data = extract(text, pdfs)
                for entry in data["entries"]:
                    for key, value in (("authors", "Ada Lovelace"), ("year", 1843),
                                       ("description", "It matters."),
                                       ("url", "https://example.org/source.pdf")):
                        if entry[key] is None:
                            entry[key] = value
                    entry["extras"] = [{"label": "Link", "url": url}
                                       for url in urls("\n".join(entry["notes"]))] or entry["extras"]
                new, problems, applied = apply(text, data, file_exists=lambda p: True,
                                               max_year=2026)
                kept = [p for p in problems if ": links " not in p and ": authors " not in p]
                self.assertEqual(kept, [])
                lines = new.splitlines()
                bad = [f for f in lint_text(new, pdfs=pdfs, file_exists=lambda p: True)
                       if f.code.startswith(("entry-", "title-", "scroll-"))
                       and " - Ada Lovelace (1843)" in lines[f.line - 1]]
                self.assertEqual(bad, [])


class CommandLine(unittest.TestCase):
    SCRIPT = Path(__file__).with_name("readme_entries.py")

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(self.SCRIPT), *args],
                              capture_output=True, text=True, check=False)

    def test_extract_then_apply(self):
        with tempfile.TemporaryDirectory() as root:
            readme, data_path = Path(root, "README.md"), Path(root, "entries.json")
            Path(root, "a.pdf").write_text("")
            Path(root, "orphan.pdf").write_text("")
            readme.write_text(doc("* :scroll: [A](a.pdf)", "* [B](https://example.org/b.pdf)"))
            result = self.run_cli("extract", str(readme), "--output", str(data_path))
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(data_path.read_text())
            self.assertEqual(data["unlisted_pdfs"], ["orphan.pdf"])
            data["entries"][0].update(url="https://example.org/a.pdf", authors="A. B", year=1990,
                                      description="Why.")
            data["entries"][1].update(authors="C. D", year=3000, description="Why.")
            data_path.write_text(json.dumps(data))
            result = self.run_cli("apply", str(readme), str(data_path))
            self.assertEqual(result.returncode, 1)
            self.assertIn("line 4: year ", result.stderr)
            self.assertIn("applied 1", result.stdout)
            self.assertEqual(readme.read_text(), doc(
                "* [:scroll:](a.pdf) [A](https://example.org/a.pdf) - A. B (1990). Why.",
                "* [B](https://example.org/b.pdf)"))

    def test_apply_checks_hosted_files_on_disk(self):
        with tempfile.TemporaryDirectory() as root:
            readme, data_path = Path(root, "README.md"), Path(root, "entries.json")
            readme.write_text(doc("* [B](https://example.org/b.pdf)"))
            self.run_cli("extract", str(readme), "--output", str(data_path))
            data = json.loads(data_path.read_text())
            data["entries"][0].update(authors="C. D", year=1990, description="Why.",
                                      hosted="nope.pdf")
            data_path.write_text(json.dumps(data))
            result = self.run_cli("apply", str(readme), str(data_path))
            self.assertEqual(result.returncode, 1)
            self.assertIn("line 3: hosted ", result.stderr)

    def test_extract_with_seed_sources(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "topic").mkdir()
            Path(root, "site").mkdir()
            readme = Path(root, "topic", "README.md")
            readme.write_text(doc("* [A Paper](https://example.org/a.pdf)", "* [:scroll:](b.pdf) [B](https://example.org/b.pdf)"))
            Path(root, "topic", "b.pdf").write_text("")
            Path(root, "site", "x.json").write_text(json.dumps({
                "title": "A Paper", "authors": ["Ada Lovelace"], "publication_date": "1843",
                "filepath": "topic/README.md", "source_type": "external"}))
            db = sqlite3.connect(str(Path(root, "n.db")))
            db.executescript("""
                create table papers (id integer primary key, title, year, abstract, directory);
                create table authors (id integer primary key, name);
                create table authorspapers (id integer primary key, author_id, paper_id);
                create table files (id integer primary key, paper_id, filename, directory);
                create table links (id integer primary key, paper_id, url);
                insert into papers values (1, 'Another Title', 1990, 'Abs.', 'topic/'),
                                          (2, 'A Paper', 1900, 'Abs.', 'topic/');
                insert into files values (1, 1, 'b.pdf', 'topic/');
            """)
            db.commit()
            db.close()
            result = self.run_cli("extract", str(readme), "--root", root,
                                  "--seed-json", str(Path(root, "site")),
                                  "--seed-db", str(Path(root, "n.db")))
            self.assertEqual(result.returncode, 0, result.stderr)
            first, second = json.loads(result.stdout)["entries"]
        self.assertEqual((first["authors"], first["year"], first["seeded"]),
                         ("Ada Lovelace", 1843, {"authors": "site-json", "year": "site-json"}))
        self.assertEqual(first["conflicts"], ["year: site-json has 1843, nautilus-db has 1900"])
        self.assertEqual((second["year"], second["seeded"], second["reference"]["matched_by"]),
                         (1990, {"year": "nautilus-db"}, "file"))

    def test_extract_prints_json_without_output_option(self):
        with tempfile.TemporaryDirectory() as root:
            readme = Path(root, "README.md")
            readme.write_text(doc("* [B](https://example.org/b.pdf)"))
            result = self.run_cli("extract", str(readme))
            self.assertEqual(json.loads(result.stdout)["entries"][0]["title"], "B")


if __name__ == "__main__":
    unittest.main()
