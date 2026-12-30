"""Offline tests for the mechanical topic README formatter."""

from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from format_readmes import format_text, title_from_directory
from lint_readmes import lint_text, topic_directories


E1 = "* [One](https://example.org/1.pdf)"
E2 = "* [Two](https://example.org/2.pdf) by A. Author (1999)"


def fmt(*lines, directory="some_topic", pdfs=()):
    return format_text("\n".join(lines) + "\n", directory=directory, pdfs=pdfs)


def out(*lines):
    return "\n".join(lines) + "\n"


class Whitespace(unittest.TestCase):
    def test_already_formatted_text_is_unchanged(self):
        text = out("# Some Topic", "", "Intro.", "", "## Section", "", E1, E2)
        self.assertEqual(format_text(text, directory="some_topic"), text)

    def test_trailing_whitespace_is_removed(self):
        self.assertEqual(fmt("# Some Topic  ", "", E1 + " \t"), out("# Some Topic", "", E1))

    def test_file_ends_with_exactly_one_newline(self):
        for ending in ("", "\n", "\n\n\n"):
            with self.subTest(ending=ending):
                self.assertEqual(format_text("# T\n\n" + E1 + ending, directory="t"),
                                 out("# T", "", E1))

    def test_leading_and_repeated_blank_lines_are_collapsed(self):
        self.assertEqual(fmt("", "", "# Some Topic", "", "", "", "Intro.", "", "", E1),
                         out("# Some Topic", "", "Intro.", "", E1))

    def test_fenced_code_is_left_alone(self):
        text = out("# Some Topic", "", "```", "- a", "", "", "## not a heading", "[x](y)", "```")
        self.assertEqual(format_text(text, directory="some_topic"), text)

    def test_empty_text_gets_a_title(self):
        self.assertEqual(format_text("", directory="some_topic"), "# Some Topic\n")


class Headings(unittest.TestCase):
    def test_lone_h2_title_is_promoted(self):
        self.assertEqual(fmt("## Any Name", E1), out("# Any Name", "", E1))

    def test_indented_heading_is_recognised(self):
        self.assertEqual(fmt(" ## Any Name", "", E1), out("# Any Name", "", E1))

    def test_sections_move_up_with_the_title(self):
        self.assertEqual(fmt("## Any Name", "", "### Part", "", E1, "", "#### Sub", "", E2),
                         out("# Any Name", "", "## Part", "", E1, "", "### Sub", "", E2))

    def test_title_at_the_same_level_as_sections_is_found_by_directory_name(self):
        self.assertEqual(fmt("## Some Topic", "", "## Part", "", E1),
                         out("# Some Topic", "", "## Part", "", E1))

    def test_first_heading_that_is_a_section_gets_a_title_above_it(self):
        self.assertEqual(fmt("### Rendering", E1, "", "### Modeling", E2),
                         out("# Some Topic", "", "## Rendering", "", E1, "", "## Modeling", "", E2))

    def test_later_h1_headings_become_sections(self):
        self.assertEqual(fmt("## Some Topic", "", E1, "", "# Part", E2, "", "## Sub", "", E1),
                         out("# Some Topic", "", E1, "", "## Part", "", E2, "", "### Sub", "", E1))

    def test_sections_deeper_than_needed_move_up(self):
        self.assertEqual(fmt("# Some Topic", "", "### Part", "", E1),
                         out("# Some Topic", "", "## Part", "", E1))

    def test_setext_title(self):
        self.assertEqual(fmt(" Some Topic ", "====", E1, "## Part", E2),
                         out("# Some Topic", "", E1, "", "## Part", "", E2))

    def test_setext_h2(self):
        self.assertEqual(fmt("# Some Topic", "", "Part", "----", E1),
                         out("# Some Topic", "", "## Part", "", E1))

    def test_missing_title_comes_from_the_directory_name(self):
        for directory, title in (("time_series", "Time Series"),
                                 ("domain-specific-languages", "Domain Specific Languages"),
                                 ("faults_and_verification", "Faults and Verification"),
                                 ("languages/haskell", "Haskell")):
            with self.subTest(directory=directory):
                self.assertEqual(fmt("Important papers.", "", E1, directory=directory),
                                 out("# " + title, "", "Important papers.", "", E1))

    def test_heading_gets_blank_lines_around_it(self):
        self.assertEqual(fmt("# Some Topic", E1, "## Part", E2),
                         out("# Some Topic", "", E1, "", "## Part", "", E2))

    def test_heading_text_spacing_is_normalised(self):
        self.assertEqual(fmt("#   Some Topic", "", "##Part", "", E1),
                         out("# Some Topic", "", "##Part", "", E1))


class Bullets(unittest.TestCase):
    def test_dash_and_plus_markers_become_asterisks(self):
        self.assertEqual(fmt("# Some Topic", "", "- [One](https://example.org/1.pdf)",
                             "+ [One](https://example.org/1.pdf)", "  - A note."),
                         out("# Some Topic", "", E1, E1, "  * A note."))

    def test_horizontal_rule_is_not_a_bullet(self):
        text = out("# Some Topic", "", "Intro.", "", "- - -", "", "* * *", "", E1)
        self.assertEqual(format_text(text, directory="some_topic"), text)

    def test_numbered_list_is_left_alone(self):
        text = out("# Some Topic", "", "1. [One](https://example.org/1.pdf)")
        self.assertEqual(format_text(text, directory="some_topic"), text)

    def test_one_space_indent_and_wide_gap_are_removed(self):
        self.assertEqual(fmt("# Some Topic", "", " " + E1, "*   [Two](https://example.org/2.pdf)"),
                         out("# Some Topic", "", E1, "* [Two](https://example.org/2.pdf)"))

    def test_blank_lines_between_entries_are_removed(self):
        self.assertEqual(fmt("# Some Topic", "", E1, "", E2, "", "", E1),
                         out("# Some Topic", "", E1, E2, E1))

    def test_blank_line_between_list_and_paragraph_is_kept(self):
        text = out("# Some Topic", "", E1, "", "A paragraph.", "", E2)
        self.assertEqual(format_text(text, directory="some_topic"), text)

    def test_continuation_lines_are_joined_to_the_entry(self):
        self.assertEqual(fmt("# Some Topic", "", "* [A Title:", "  Wrapped](https://example.org/1.pdf)",
                             "It matters.", "Really.", E2),
                         out("# Some Topic", "", "* [A Title: Wrapped](https://example.org/1.pdf)"
                             " It matters. Really.", E2))

    def test_lines_under_a_nested_bullet_are_joined_to_that_bullet(self):
        self.assertEqual(fmt("# Some Topic", "", E1, "  * A note", "    that wraps.", E2),
                         out("# Some Topic", "", E1, "  * A note that wraps.", E2))

    def test_reference_definition_is_not_joined(self):
        text = out("# Some Topic", "", "* [One][1]", "[1]: https://example.org/1.pdf")
        self.assertEqual(format_text(text, directory="some_topic"), text)

    def test_paragraphs_that_are_one_link_become_entries(self):
        self.assertEqual(fmt("# Some Topic", "", "[One](https://example.org/1.pdf)", "",
                             "[Two](https://example.org/2.pdf) by A. Author (1999)"),
                         out("# Some Topic", "", E1, E2))

    def test_prose_that_starts_with_a_link_is_not_an_entry(self):
        text = out("# Some Topic", "", "[One](https://example.org/1.pdf) is a paper", "we like.",
                   "", E1)
        self.assertEqual(format_text(text, directory="some_topic"), text)


class HostedPapers(unittest.TestCase):
    EXTERNAL = "* :scroll: [A Paper: Part 1](https://example.org/a.pdf) by A (1999)"

    def test_marker_is_paired_with_the_unlisted_pdf_of_the_same_name(self):
        for name in ("a-paper-part-1.pdf", "A_Paper_Part_1.pdf", "a paper part 1 (1999).pdf"):
            with self.subTest(name=name):
                want = "* [:scroll:](%s) [A Paper: Part 1](https://example.org/a.pdf) by A (1999)" \
                    % name.replace(" ", "%20")
                self.assertEqual(fmt("# Some Topic", "", self.EXTERNAL, pdfs=(name, "other.pdf")),
                                 out("# Some Topic", "", want))

    def test_unicode_marker_is_paired_too(self):
        got = fmt("# Some Topic", "", self.EXTERNAL.replace(":scroll:", "\U0001F4DC"),
                  pdfs=("a-paper-part-1.pdf",))
        self.assertIn("* [:scroll:](a-paper-part-1.pdf) [A Paper", got)

    def test_year_in_the_title_is_ignored_when_matching(self):
        got = fmt("# Some Topic", "", "* :scroll: [A Paper (1999)](https://example.org/a.pdf)",
                  pdfs=("a-paper.pdf",))
        self.assertEqual(got, out("# Some Topic", "",
                                  "* [:scroll:](a-paper.pdf) [A Paper (1999)](https://example.org/a.pdf)"))

    def test_no_pairing_without_exactly_one_match(self):
        text = out("# Some Topic", "", self.EXTERNAL)
        for pdfs in ((), ("something-else.pdf",), ("a-paper-part-1.pdf", "A_Paper_Part_1.pdf")):
            with self.subTest(pdfs=pdfs):
                self.assertEqual(format_text(text, directory="some_topic", pdfs=pdfs), text)

    def test_no_pairing_with_a_pdf_that_already_has_an_entry(self):
        text = out("# Some Topic", "", self.EXTERNAL,
                   "* [:scroll:](a-paper-part-1.pdf) [Other](https://example.org/o.pdf)")
        self.assertEqual(format_text(text, directory="some_topic", pdfs=("a-paper-part-1.pdf",)),
                         text)

    def test_marker_on_a_local_file_is_left_for_the_source_url(self):
        text = out("# Some Topic", "", "* :scroll: [A Paper](a-paper.pdf)")
        self.assertEqual(format_text(text, directory="some_topic", pdfs=("a-paper.pdf",)), text)

    def test_space_between_scroll_link_and_title(self):
        self.assertEqual(
            fmt("# Some Topic", "", "* [:scroll:](a.pdf)[A](https://example.org/a.pdf)", pdfs=("a.pdf",)),
            out("# Some Topic", "", "* [:scroll:](a.pdf) [A](https://example.org/a.pdf)"))


def urls(text):
    return sorted(re.findall(r"\]\(([^)\s]+)", text))


def words(text):
    """The text as words, without the marks the formatter may add or change."""
    text = text.replace("\U0001F4DC", ":scroll:")
    text = re.sub(r"\[:scroll:\]\([^)\s]+\)", ":scroll: ", text)
    text = re.sub(r"(?m)^\s*(#+|[*+-]|=+|-+)(\s|$)", " ", text)
    return text.split()


class RepositoryReadmes(unittest.TestCase):
    """Properties that must hold for every README the formatter is run on."""

    ROOT = Path(__file__).resolve().parent.parent

    def cases(self):
        for directory in topic_directories(str(self.ROOT)):
            path = Path(directory, "README.md")
            if path.is_file():
                pdfs = sorted(p.name for p in Path(directory).glob("*.pdf"))
                relative = str(Path(directory).relative_to(self.ROOT))
                yield relative, path.read_text(encoding="utf-8"), pdfs

    def test_there_are_readmes_to_check(self):
        self.assertGreater(len(list(self.cases())), 50)

    def test_formatting_twice_changes_nothing_more(self):
        for directory, text, pdfs in self.cases():
            with self.subTest(directory=directory):
                once = format_text(text, directory=directory, pdfs=pdfs)
                self.assertEqual(format_text(once, directory=directory, pdfs=pdfs), once)

    def test_no_word_or_link_is_lost_or_invented(self):
        for directory, text, pdfs in self.cases():
            with self.subTest(directory=directory):
                after = format_text(text, directory=directory, pdfs=pdfs)
                before_urls, after_urls = urls(text), urls(after)
                added = [u for u in after_urls if u not in before_urls]
                self.assertEqual([u for u in before_urls if u not in after_urls], [])
                self.assertTrue(all(u.endswith(".pdf") and "/" not in u for u in added), added)
                title = title_from_directory(directory).split()
                self.assertIn(words(after), (words(text), title + words(text)))

    def test_layout_findings_are_gone(self):
        fixed = {"h1-first", "h1-only", "heading-spacing", "list-blank-line", "entry-multiline",
                 "trailing-whitespace", "final-newline"}
        for directory, text, pdfs in self.cases():
            with self.subTest(directory=directory):
                after = format_text(text, directory=directory, pdfs=pdfs)
                left = {f.code for f in lint_text(after, pdfs=pdfs, file_exists=lambda p: True)}
                self.assertEqual(left & fixed, set())


class CommandLine(unittest.TestCase):
    SCRIPT = Path(__file__).with_name("format_readmes.py")
    MESSY = "## Topic\n" + E1 + "\n\n" + E2 + "  \n"
    TIDY = "# Topic\n\n" + E1 + "\n" + E2 + "\n"

    def run_cli(self, root, *args):
        return subprocess.run([sys.executable, str(self.SCRIPT), "--root", root, *args],
                              capture_output=True, text=True, check=False)

    def test_rewrites_topic_readmes_in_place(self):
        with tempfile.TemporaryDirectory() as root:
            for name in ("topic", "scripts", "tidy"):
                Path(root, name).mkdir()
            Path(root, "README.md").write_text(self.MESSY)
            Path(root, "scripts", "README.md").write_text(self.MESSY)
            Path(root, "topic", "README.md").write_text(self.MESSY)
            Path(root, "tidy", "README.md").write_text(self.TIDY)
            result = self.run_cli(root)
            self.assertEqual((result.returncode, result.stdout.split()), (0, ["topic/README.md"]),
                             result.stderr)
            self.assertEqual(Path(root, "topic", "README.md").read_text(), self.TIDY)
            self.assertEqual(Path(root, "README.md").read_text(), self.MESSY)
            self.assertEqual(Path(root, "scripts", "README.md").read_text(), self.MESSY)

    def test_check_reports_without_writing(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "topic").mkdir()
            Path(root, "topic", "README.md").write_text(self.MESSY)
            result = self.run_cli(root, "--check")
            self.assertEqual((result.returncode, result.stdout.split()), (1, ["topic/README.md"]))
            self.assertEqual(Path(root, "topic", "README.md").read_text(), self.MESSY)

    def test_named_file_and_pairing_with_pdfs_on_disk(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "topic").mkdir()
            Path(root, "other").mkdir()
            Path(root, "topic", "one.pdf").write_text("")
            Path(root, "topic", "README.md").write_text(
                "# Topic\n\n* :scroll: [One](https://example.org/1.pdf)\n")
            Path(root, "other", "README.md").write_text(self.MESSY)
            result = self.run_cli(root, "topic/README.md")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(Path(root, "topic", "README.md").read_text(),
                             "# Topic\n\n* [:scroll:](one.pdf) [One](https://example.org/1.pdf)\n")
            self.assertEqual(Path(root, "other", "README.md").read_text(), self.MESSY)


if __name__ == "__main__":
    unittest.main()
