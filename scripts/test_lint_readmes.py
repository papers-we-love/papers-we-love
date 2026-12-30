"""Offline tests for the topic README format linter."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from lint_readmes import lint_text


CLEAN = """\
# Topic Name

A short introduction.

## Section

* [A Paper](https://example.org/a.pdf) - Ada Lovelace (1843). Why it matters.
* [:scroll:](hosted-file.pdf) [Hosted](https://example.org/h.pdf) - A. One, B. Two and C. Three (1999). It is stored here. ([Code](https://example.org/code), [Video](https://example.org/v))

### Deeper

* [Another](https://example.org/b.pdf) - Grace Hopper (1952). Short. Two sentences!

## Subtopics

* [Sub Topic](sub_topic/)

## Related

* [A book](https://example.org/book) - Not a paper.
"""

ENTRY = "* [A Paper](https://example.org/a.pdf) - Ada Lovelace (1843). Why it matters."


def lint(text, pdfs=("hosted-file.pdf",), subdirs=("sub_topic",)):
    known = set(pdfs)
    return lint_text(text, pdfs=pdfs, subdirs=subdirs, file_exists=lambda path: path in known)


def codes(text, **kwargs):
    return [finding.code for finding in lint(text, **kwargs)]


def doc(*lines):
    """A README that is clean apart from `lines`, which form its one list."""
    return "# Topic\n\n" + "\n".join(lines) + "\n"


class CleanDocument(unittest.TestCase):
    def test_document_in_the_format_has_no_findings(self):
        self.assertEqual(lint(CLEAN), [])

    def test_minimal_document_has_no_findings(self):
        self.assertEqual(lint(doc(ENTRY), pdfs=(), subdirs=()), [])


class FileLayout(unittest.TestCase):
    def test_first_line_must_be_the_h1(self):
        found = lint("## Topic\n\n" + ENTRY + "\n", pdfs=(), subdirs=())
        self.assertEqual([(f.line, f.code) for f in found], [(1, "h1-first")])

    def test_missing_heading_is_reported_once(self):
        self.assertEqual(codes(ENTRY + "\n", pdfs=(), subdirs=()), ["h1-first"])

    def test_second_h1_is_reported_on_its_line(self):
        found = lint(doc(ENTRY) + "\n# Again\n\n" + ENTRY + "\n", pdfs=(), subdirs=())
        self.assertEqual([(f.line, f.code) for f in found], [(5, "h1-only")])

    def test_heading_deeper_than_three_levels(self):
        self.assertEqual(codes(doc("#### Deep", "", ENTRY), pdfs=(), subdirs=()), ["heading-depth"])

    def test_heading_with_link_emoji_or_html(self):
        for heading in ("## [Linked](https://example.org)", "## :scroll: Papers",
                        '## <a name="x"></a>Papers'):
            with self.subTest(heading=heading):
                self.assertIn("heading-plain", codes(doc(heading, "", ENTRY), pdfs=(), subdirs=()))

    def test_heading_needs_blank_line_before_and_after(self):
        text = "# Topic\n\n" + ENTRY + "\n## Section\n" + ENTRY + "\n"
        found = lint(text, pdfs=(), subdirs=())
        self.assertEqual([(f.line, f.code) for f in found],
                         [(4, "heading-spacing"), (4, "heading-spacing")])

    def test_h1_needs_blank_line_after(self):
        self.assertEqual(codes("# Topic\n" + ENTRY + "\n", pdfs=(), subdirs=()), ["heading-spacing"])

    def test_bullet_markers_other_than_asterisk(self):
        for marker in ("-", "+", "1."):
            with self.subTest(marker=marker):
                self.assertEqual(codes(doc(marker + ENTRY[1:]), pdfs=(), subdirs=()), ["bullet-marker"])

    def test_nested_bullet(self):
        self.assertEqual(codes(doc(ENTRY, "  * A note."), pdfs=(), subdirs=()), ["nested-bullet"])

    def test_blank_line_between_entries(self):
        found = lint(doc(ENTRY, "", ENTRY), pdfs=(), subdirs=())
        self.assertEqual([(f.line, f.code) for f in found], [(4, "list-blank-line")])

    def test_entry_continued_on_next_line(self):
        found = lint(doc(ENTRY, "More about it.", ENTRY), pdfs=(), subdirs=())
        self.assertEqual([(f.line, f.code) for f in found], [(4, "entry-multiline")])

    def test_paragraph_after_a_blank_line_is_allowed(self):
        self.assertEqual(lint(doc("Intro.", "", ENTRY), pdfs=(), subdirs=()), [])

    def test_entry_written_as_a_paragraph(self):
        found = lint(doc("[A Paper](https://example.org/a.pdf) - Ada Lovelace (1843). Why."),
                     pdfs=(), subdirs=())
        self.assertEqual([(f.line, f.code) for f in found], [(3, "entry-unbulleted")])

    def test_emphasised_or_scroll_marked_paragraph_entry(self):
        for start in ("**[A Paper](https://example.org/a.pdf)**", ":scroll: [A Paper](a.pdf)"):
            with self.subTest(start=start):
                self.assertEqual(codes(doc("Intro.", "", start), pdfs=(), subdirs=()),
                                 ["entry-unbulleted"])

    def test_link_inside_a_sentence_is_not_an_entry(self):
        text = doc("See [the guide](https://example.org/g) first.", "", ENTRY)
        self.assertEqual(lint(text, pdfs=(), subdirs=()), [])

    def test_blockquote(self):
        found = lint(doc(ENTRY, "", "> A note about it."), pdfs=(), subdirs=())
        self.assertEqual([(f.line, f.code) for f in found], [(5, "blockquote")])

    def test_quote_mark_inside_code_fence_is_not_a_blockquote(self):
        self.assertEqual(lint(doc("```", "> prompt", "```", "", ENTRY), pdfs=(), subdirs=()), [])

    def test_reference_style_link(self):
        text = doc("* [A Paper][a] - Ada Lovelace (1843). Why.", "", "[a]: https://example.org/a.pdf")
        self.assertIn("reference-link", codes(text, pdfs=(), subdirs=()))

    def test_raw_html(self):
        self.assertEqual(codes(doc("Intro <br> here.", "", ENTRY), pdfs=(), subdirs=()), ["html"])

    def test_angle_brackets_in_code_are_not_html(self):
        self.assertEqual(lint(doc("Use `<T>` here.", "", ENTRY), pdfs=(), subdirs=()), [])

    def test_fenced_code_is_not_checked(self):
        text = doc("```", "- [x](y)", "<b>", "```", "", ENTRY)
        self.assertEqual(lint(text, pdfs=(), subdirs=()), [])

    def test_trailing_whitespace(self):
        found = lint(doc(ENTRY + "  "), pdfs=(), subdirs=())
        self.assertEqual([(f.line, f.code) for f in found], [(3, "trailing-whitespace")])

    def test_missing_final_newline(self):
        self.assertEqual(codes(doc(ENTRY).rstrip("\n"), pdfs=(), subdirs=()), ["final-newline"])

    def test_extra_final_newlines(self):
        self.assertEqual(codes(doc(ENTRY) + "\n", pdfs=(), subdirs=()), ["final-newline"])

    def test_empty_file(self):
        self.assertEqual(codes("", pdfs=(), subdirs=()), ["h1-first"])


class PaperEntries(unittest.TestCase):
    def one(self, line, **kwargs):
        kwargs.setdefault("pdfs", ())
        kwargs.setdefault("subdirs", ())
        return codes(doc(line), **kwargs)

    def test_bullet_that_does_not_start_with_a_link(self):
        self.assertEqual(self.one("* Some prose about [a link](https://example.org)."), ["entry-link"])

    def test_bare_link(self):
        self.assertEqual(self.one("* [A Paper](https://example.org/a.pdf)"), ["entry-bare"])

    def test_missing_year(self):
        self.assertEqual(self.one("* [A Paper](https://example.org/a.pdf) - Ada Lovelace. Why."),
                         ["entry-year"])

    def test_year_present_but_wrong_shape(self):
        for line in (
            "* [A Paper](https://example.org/a.pdf) by Ada Lovelace (1843) - Why it matters.",
            "* [A Paper](https://example.org/a.pdf) (1843)",
            "* [A Paper](https://example.org/a.pdf) - (1843). Why it matters.",
            "* [A Paper](https://example.org/a.pdf) - Ada Lovelace (1843) Why it matters.",
            "* [A Paper](https://example.org/a.pdf) - Ada Lovelace (843). Why it matters.",
        ):
            with self.subTest(line=line):
                self.assertIn(self.one(line), (["entry-shape"], ["entry-year"]))
        self.assertEqual(
            self.one("* [A Paper](https://example.org/a.pdf) by Ada Lovelace (1843) - Why."),
            ["entry-shape"])

    def test_missing_description(self):
        for line in ("* [A Paper](https://example.org/a.pdf) - Ada Lovelace (1843).",
                     "* [A Paper](https://example.org/a.pdf) - Ada Lovelace (1843)"):
            with self.subTest(line=line):
                self.assertEqual(self.one(line), ["entry-description"])

    def test_description_without_final_stop(self):
        self.assertEqual(self.one(ENTRY.rstrip(".")), ["entry-description"])

    def test_more_than_five_authors(self):
        line = "* [A Paper](https://example.org/a.pdf) - A B, C D, E F, G H, I J and K L (1843). Why."
        self.assertEqual(self.one(line), ["entry-authors"])

    def test_five_authors_and_et_al_are_allowed(self):
        for authors in ("A B, C D, E F, G H and I J", "A B et al."):
            with self.subTest(authors=authors):
                line = "* [A Paper](https://example.org/a.pdf) - %s (1843). Why." % authors
                self.assertEqual(self.one(line), [])

    def test_year_in_title(self):
        line = "* [A Paper (1843)](https://example.org/a.pdf) - Ada Lovelace (1843). Why."
        self.assertEqual(self.one(line), ["title-year"])

    def test_title_with_brackets_and_parentheses(self):
        line = "* [Signal [& Collect] (Semantic) Web](https://example.org/a.pdf) - A B (2010). Why."
        self.assertEqual(self.one(line), [])

    def test_url_with_parentheses(self):
        line = "* [A Paper](https://example.org/a_(b)_c.pdf) - Ada Lovelace (1843). Why."
        self.assertEqual(self.one(line), [])
        hosted = "* [:scroll:](a-(b)-c.pdf) [A Paper](https://example.org/a.pdf) - A B (1843). Why."
        self.assertEqual(self.one(hosted, pdfs=("a-(b)-c.pdf",)), [])

    def test_extra_links_must_be_links_in_one_pair_of_parentheses(self):
        self.assertEqual(self.one(ENTRY + " ([Code](https://example.org/c))"), [])
        self.assertEqual(self.one(ENTRY + " - [Code](https://example.org/c)"), ["entry-shape"])

    def test_description_may_end_inside_parentheses_or_quotes(self):
        for tail in (' It is "robust."', " It works (mostly).", " Does it scale?"):
            with self.subTest(tail=tail):
                self.assertEqual(self.one(ENTRY + tail), [])


class HostedPapers(unittest.TestCase):
    HOSTED = "* [:scroll:](p.pdf) [A Paper](https://example.org/a.pdf) - Ada Lovelace (1843). Why."

    def one(self, line, pdfs=("p.pdf",)):
        return codes(doc(line), pdfs=pdfs, subdirs=())

    def test_hosted_entry_is_clean(self):
        self.assertEqual(self.one(self.HOSTED), [])

    def test_bare_scroll_marker(self):
        line = "* :scroll: [A Paper](p.pdf) - Ada Lovelace (1843). Why."
        self.assertEqual(self.one(line), ["scroll-form"])

    def test_unicode_scroll_marker(self):
        line = "* \U0001F4DC [A Paper](p.pdf) - Ada Lovelace (1843). Why."
        self.assertEqual(self.one(line), ["scroll-form"])

    def test_scroll_marker_on_external_file(self):
        line = self.HOSTED.replace("(p.pdf)", "(https://example.org/p.pdf)")
        self.assertEqual(self.one(line, pdfs=()), ["scroll-form"])

    def test_scroll_link_to_missing_file(self):
        self.assertEqual(self.one(self.HOSTED.replace("p.pdf", "q.pdf")),
                         ["scroll-missing-file", "pdf-unlisted"])

    def test_scroll_link_into_another_topic(self):
        line = self.HOSTED.replace("(p.pdf)", "(../other/p.pdf)")
        found = lint_text(doc(line), pdfs=(), subdirs=(),
                          file_exists=lambda path: path == "../other/p.pdf")
        self.assertEqual(found, [])

    def test_hosted_paper_without_source_url(self):
        line = "* [:scroll:](p.pdf) [A Paper](p.pdf) - Ada Lovelace (1843). Why."
        self.assertEqual(self.one(line), ["scroll-source"])

    def test_local_pdf_as_title_link_without_scroll(self):
        line = "* [A Paper](p.pdf) - Ada Lovelace (1843). Why."
        self.assertEqual(self.one(line), ["scroll-form"])

    def test_url_encoded_file_name(self):
        line = self.HOSTED.replace("p.pdf", "a%20b.pdf")
        self.assertEqual(self.one(line, pdfs=("a b.pdf",)), [])

    def test_pdf_in_directory_without_entry(self):
        found = lint(doc(ENTRY), pdfs=("orphan.pdf",), subdirs=())
        self.assertEqual([(f.line, f.code) for f in found], [(1, "pdf-unlisted")])
        self.assertIn("orphan.pdf", found[0].message)

    def test_pdf_listed_twice(self):
        found = lint(doc(self.HOSTED, self.HOSTED), pdfs=("p.pdf",), subdirs=())
        self.assertEqual([(f.line, f.code) for f in found], [(4, "pdf-duplicate")])


class SubtopicsAndRelated(unittest.TestCase):
    def test_subdirectory_not_listed(self):
        found = lint(doc(ENTRY), pdfs=(), subdirs=("child",))
        self.assertEqual([f.code for f in found], ["subtopic-unlisted"])
        self.assertIn("child", found[0].message)

    def test_subdirectory_listed_outside_the_subtopics_section(self):
        text = doc(ENTRY, "* [Child](child/)")
        self.assertIn("subtopic-unlisted", codes(text, pdfs=(), subdirs=("child",)))

    def test_subtopic_entry_shape(self):
        for line in ("* [Child](child/) - Papers.", "* [Child](https://example.org/)",
                     "* [Ghost](ghost/)", "* Child"):
            with self.subTest(line=line):
                text = doc("## Subtopics", "", "* [Child](child/)", line)
                self.assertEqual(codes(text, pdfs=(), subdirs=("child",)), ["subtopic-shape"])

    def test_subtopic_link_without_trailing_slash_is_reported(self):
        text = doc("## Subtopics", "", "* [Child](child)")
        self.assertEqual(codes(text, pdfs=(), subdirs=("child",)),
                         ["subtopic-shape", "subtopic-unlisted"])

    def test_related_entry_needs_no_authors_or_year(self):
        text = doc(ENTRY, "", "## Related", "", "* [A talk](https://example.org/t) - A talk.")
        self.assertEqual(lint(text, pdfs=(), subdirs=()), [])

    def test_related_entry_shape(self):
        for line in ("* [A talk](https://example.org/t)", "* A talk.",
                     "* [A talk](https://example.org/t) - A talk"):
            with self.subTest(line=line):
                text = doc("## Related", "", line)
                self.assertEqual(codes(text, pdfs=(), subdirs=()), ["related-shape"])

    def test_subsection_of_related_is_still_related(self):
        text = doc("## Related", "", "### Talks", "", "* [A talk](https://example.org/t) - A talk.")
        self.assertEqual(lint(text, pdfs=(), subdirs=()), [])

    def test_section_after_related_is_papers_again(self):
        text = doc("## Related", "", "* [A talk](https://example.org/t) - A talk.", "",
                   "## Papers", "", "* [A talk](https://example.org/t) - A talk.")
        self.assertEqual(codes(text, pdfs=(), subdirs=()), ["entry-year"])


class CommandLine(unittest.TestCase):
    SCRIPT = Path(__file__).with_name("lint_readmes.py")

    def run_cli(self, root, *args):
        return subprocess.run([sys.executable, str(self.SCRIPT), "--root", root, *args],
                              capture_output=True, text=True, check=False)

    def tree(self, root, files):
        for name, content in files.items():
            path = Path(root, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

    def test_clean_tree_exits_zero(self):
        with tempfile.TemporaryDirectory() as root:
            self.tree(root, {
                "README.md": "The collection README is not a topic README\n",
                "scripts/README.md": "not checked\n",
                ".github/x/README.md": "not checked\n",
                "topic/README.md": "# Topic\n\n" + HostedPapers.HOSTED + "\n\n## Subtopics\n\n"
                                   "* [Child](child/)\n",
                "topic/p.pdf": "",
                "topic/child/README.md": doc(ENTRY),
            })
            result = self.run_cli(root)
        self.assertEqual((result.returncode, result.stdout), (0, ""), result.stderr)

    def test_directories_git_does_not_track_are_not_topics(self):
        with tempfile.TemporaryDirectory() as root:
            self.tree(root, {"topic/README.md": doc(ENTRY),
                             "scratch/output.txt": "made by a build step\n",
                             "topic/cache/tmp.txt": "untracked too\n"})
            git = ["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@example.org"]
            subprocess.run(git + ["init", "-q"], check=True)
            subprocess.run(git + ["add", "topic/README.md"], check=True)
            result = self.run_cli(root)
        self.assertEqual((result.returncode, result.stdout), (0, ""), result.stderr)

    def test_tracked_directory_without_readme_is_still_reported(self):
        with tempfile.TemporaryDirectory() as root:
            self.tree(root, {"topic/README.md": doc(ENTRY), "other/notes.txt": "tracked\n"})
            git = ["git", "-C", root]
            subprocess.run(git + ["init", "-q"], check=True)
            subprocess.run(git + ["add", "."], check=True)
            result = self.run_cli(root)
        self.assertEqual(result.returncode, 1)
        self.assertIn("other/README.md:1: readme-missing", result.stdout)

    def test_findings_are_printed_with_path_and_line_and_exit_one(self):
        with tempfile.TemporaryDirectory() as root:
            self.tree(root, {"topic/README.md": doc("* [A Paper](https://example.org/a.pdf)"),
                             "topic/orphan.pdf": "",
                             "topic/child/x.pdf": ""})
            result = self.run_cli(root)
        self.assertEqual(result.returncode, 1)
        lines = result.stdout.splitlines()
        self.assertTrue(lines[0].startswith("topic/README.md:3: entry-bare "), lines)
        self.assertTrue(any(l.startswith("topic/README.md:1: pdf-unlisted") for l in lines), lines)
        self.assertTrue(any(l.startswith("topic/README.md:1: subtopic-unlisted") for l in lines), lines)
        self.assertTrue(any(l.startswith("topic/child/README.md:1: readme-missing") for l in lines), lines)

    def test_named_files_limit_the_check(self):
        with tempfile.TemporaryDirectory() as root:
            self.tree(root, {"a/README.md": doc("* [A Paper](https://example.org/a.pdf)"),
                             "b/README.md": doc(ENTRY)})
            bad = self.run_cli(root, "a/README.md")
            good = self.run_cli(root, "b/README.md")
        self.assertEqual((bad.returncode, good.returncode, good.stdout), (1, 0, ""))

    def test_summary_counts_findings_by_code(self):
        with tempfile.TemporaryDirectory() as root:
            self.tree(root, {"a/README.md": doc("* [A](https://example.org/a.pdf)",
                                                "* [B](https://example.org/b.pdf)")})
            result = self.run_cli(root, "--summary")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.split(), ["2", "entry-bare"])


if __name__ == "__main__":
    unittest.main()
