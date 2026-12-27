"""Offline tests for the classification of Lychee's JSON report."""

from datetime import date, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from check_lychee_report import Failure, annotations, exit_code, failures, report, verdict
from check_pdf_links import BASELINE_MAX_AGE_DAYS, parse_baseline


TODAY = date(2026, 12, 23)

# Output of `lychee --verbose --format json` 0.24.2 for a Markdown file with
# one link of each kind, reduced to the fields that are read (plus `duration`
# on one entry, as a field that is not).
REAL_SAMPLE = json.loads("""
{
  "total": 10, "unique": 10, "successful": 4, "unknown": 0, "unsupported": 0,
  "timeouts": 0, "redirects": 1, "remaps": 0, "excludes": 2, "errors": 4, "cached": 0,
  "success_map": {"sample.md": [
    {"url": "file:///work/exists.pdf", "status": {"text": "200 OK", "code": 200},
     "span": {"line": 8, "column": 1}},
    {"url": "http://arxiv.org/abs/1706.03762", "status": {"text": "200 OK", "code": 200},
     "redirects": {"origin": "http://arxiv.org/abs/1706.03762",
                   "redirects": [{"url": "https://arxiv.org/abs/1706.03762", "code": 301}]},
     "span": {"line": 9, "column": 1}},
    {"url": "https://arxiv.org/abs/1706.03762", "status": {"text": "200 OK", "code": 200},
     "span": {"line": 1, "column": 1}},
    {"url": "https://www.cs.williams.edu/~freund/OriginalJavaWhitepaper.pdf",
     "status": {"text": "200 OK", "code": 200}, "span": {"line": 6, "column": 1}}]},
  "error_map": {"sample.md": [
    {"url": "http://127.0.0.1:1/closed.pdf",
     "status": {"text": "Network error: Connection refused - server may be down or port blocked (error sending request for url (http://127.0.0.1:1/closed.pdf))",
                "details": "Connection refused - server may be down or port blocked"},
     "span": {"line": 4, "column": 1}},
    {"url": "https://github.com/papers-we-love/papers-we-love/blob/main/nope-nope.md",
     "status": {"text": "Rejected status code: 404 Not Found", "code": 404},
     "span": {"line": 2, "column": 1}, "duration": {"secs": 0, "nanos": 121416583}},
    {"url": "file:///work/missing-paper.pdf",
     "status": {"text": "File not found. Check if file exists and path is correct",
                "details": "File not found. Check if file exists and path is correct"},
     "span": {"line": 7, "column": 1}},
    {"url": "https://www2.math.upenn.edu/~ghrist/preprints/ATSN.pdf",
     "status": {"text": "Rejected status code: 403 Forbidden", "code": 403},
     "span": {"line": 3, "column": 1}}]},
  "timeout_map": {},
  "suggestion_map": {},
  "redirect_map": {"sample.md": [
    {"origin": "http://arxiv.org/abs/1706.03762",
     "redirects": [{"url": "https://arxiv.org/abs/1706.03762", "code": 301}]}]},
  "excluded_map": {"sample.md": [
    {"url": "mailto:someone@example.org",
     "status": {"text": "Excluded", "details": "This is due to your 'exclude' values"},
     "span": {"line": 10, "column": 1}}]},
  "duration": {"secs": 12, "nanos": 929486833},
  "detailed_stats": true
}
""")

BLOCKED = "https://example.test/blocked"
MISSING = "https://example.test/missing"
SLOW = "https://example.test/slow"
REFUSED = "https://example.test/refused"


def http_error(url, code, line=1):
    return {"url": url, "status": {"text": f"Rejected status code: {code} Whatever", "code": code},
            "span": {"line": line, "column": 1}}


def other_error(url, details, line=1):
    return {"url": url, "status": {"text": f"Network error: {details} ({url})",
                                   "details": details},
            "span": {"line": line, "column": 1}}


def timeout(url, line=1):
    return {"url": url, "status": {"text": "Timeout", "details": "Request timed out"},
            "span": {"line": line, "column": 1}}


def ok(url, line=1):
    return {"url": url, "status": {"text": "200 OK", "code": 200},
            "span": {"line": line, "column": 1}}


def lychee(errors=(), timeouts=(), successes=(), source="topic/README.md", excludes=0):
    """A Lychee report for one source file."""
    def as_map(entries):
        return {source: list(entries)} if entries else {}
    errors, timeouts, successes = list(errors), list(timeouts), list(successes)
    return {"total": len(errors) + len(timeouts) + len(successes) + excludes,
            "successful": len(successes), "errors": len(errors), "timeouts": len(timeouts),
            "excludes": excludes, "error_map": as_map(errors), "timeout_map": as_map(timeouts),
            "success_map": as_map(successes)}


def baseline_of(*urls, added=TODAY, reason="blocks automated clients"):
    return parse_baseline("".join(f"{url} {added.isoformat()} {reason}\n" for url in urls))


def bullets(rendered):
    return [line for line in rendered.splitlines() if line.startswith("- ")]


class FailureTests(unittest.TestCase):
    def test_real_lychee_output(self):
        found = failures(REAL_SAMPLE)
        self.assertEqual([(f.url, f.detail, verdict(f)) for f in found], [
            ("file:///work/missing-paper.pdf",
             "`File not found. Check if file exists and path is correct`", "broken"),
            ("http://127.0.0.1:1/closed.pdf",
             "`Connection refused - server may be down or port blocked`", "unverifiable"),
            ("https://github.com/papers-we-love/papers-we-love/blob/main/nope-nope.md",
             "HTTP 404", "broken"),
            ("https://www2.math.upenn.edu/~ghrist/preprints/ATSN.pdf", "HTTP 403",
             "unverifiable"),
        ])
        self.assertEqual(found[2].locations, (("sample.md", 2),))
        self.assertEqual(exit_code(found), 1)

    def test_errors_and_timeouts_are_both_failures(self):
        found = failures(lychee(errors=[http_error(BLOCKED, 403)], timeouts=[timeout(SLOW)]))
        self.assertEqual([(f.url, f.detail) for f in found],
                         [(BLOCKED, "HTTP 403"), (SLOW, "timeout")])

    def test_one_failure_per_url_with_every_location(self):
        data = lychee(errors=[http_error(BLOCKED, 403, line=9), http_error(BLOCKED, 403, line=2)],
                      source="b/README.md")
        data["error_map"]["a/README.md"] = [http_error(BLOCKED, 403, line=5),
                                            http_error(MISSING, 404, line=6)]
        found = failures(data)
        self.assertEqual([f.url for f in found], [BLOCKED, MISSING])
        self.assertEqual(found[0].locations,
                         (("a/README.md", 5), ("b/README.md", 2), ("b/README.md", 9)))

    def test_definite_failure_survives_a_block_at_another_location(self):
        for code in (404, 410):
            for first, second in ((403, code), (code, 403)):
                with self.subTest(first=first, second=second):
                    data = lychee(errors=[http_error(MISSING, first, line=2)],
                                  source="a/README.md")
                    data["error_map"]["b/README.md"] = [http_error(MISSING, second, line=5)]
                    data["errors"] = 2
                    found = failures(data)
                    self.assertEqual(len(found), 1)
                    self.assertEqual(found[0].locations, (("a/README.md", 2), ("b/README.md", 5)))
                    self.assertEqual(found[0].detail, f"HTTP {code}")
                    self.assertEqual(exit_code(found), 1)

    def test_no_failures(self):
        self.assertEqual(failures(lychee(successes=[ok(BLOCKED)])), [])

    def test_unexpected_shapes_are_rejected(self):
        valid = lychee(errors=[http_error(BLOCKED, 403)])
        for name, broken in (
                ("not an object", []),
                ("no error map", {k: v for k, v in valid.items() if k != "error_map"}),
                ("no timeout map", {k: v for k, v in valid.items() if k != "timeout_map"}),
                ("map is a list", {**valid, "error_map": []}),
                ("entries are not a list", {**valid, "error_map": {"a.md": {}}}),
                ("entry without url", {**valid, "error_map": {"a.md": [{"status": {}}]}}),
                ("entry without status", {**valid, "error_map": {"a.md": [{"url": BLOCKED}]}}),
                ("url is not text", {**valid, "error_map": {"a.md": [http_error(7, 403)]}}),
                ("code is not a number",
                 {**valid, "error_map": {"a.md": [http_error(BLOCKED, "403")]}}),
                ("errors counted but none listed", {**valid, "error_map": {}}),
                ("timeouts counted but none listed", {**lychee(), "timeouts": 2})):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    failures(broken)


class VerdictTests(unittest.TestCase):
    def verdict_of(self, entry, timeouts=False):
        data = lychee(timeouts=[entry]) if timeouts else lychee(errors=[entry])
        (failure,) = failures(data)
        return verdict(failure)

    def test_only_not_found_and_gone_are_definitive_http_errors(self):
        for code in (404, 410):
            with self.subTest(code=code):
                self.assertEqual(self.verdict_of(http_error(MISSING, code)), "broken")
        for code in (400, 401, 403, 405, 429, 500, 502, 503, 520, 999):
            with self.subTest(code=code):
                self.assertEqual(self.verdict_of(http_error(BLOCKED, code)), "unverifiable")

    def test_network_failures_and_timeouts_are_unverifiable(self):
        self.assertEqual(self.verdict_of(other_error(REFUSED, "Connection refused")),
                         "unverifiable")
        self.assertEqual(self.verdict_of(other_error(REFUSED, "SSL certificate not trusted")),
                         "unverifiable")
        self.assertEqual(self.verdict_of(timeout(SLOW), timeouts=True), "unverifiable")

    def test_anything_that_is_not_a_remote_link_is_broken(self):
        # A missing repository file is ours to fix; no host can be blocking it.
        for url in ("file:///work/topic/missing-paper.pdf", "ftp://example.test/paper.pdf",
                    "mailto:someone@example.test", "not a url"):
            with self.subTest(url=url):
                self.assertEqual(self.verdict_of(other_error(url, "File not found")), "broken")

    def test_exit_code(self):
        blocked = failures(lychee(errors=[http_error(BLOCKED, 403)]))
        missing = failures(lychee(errors=[http_error(MISSING, 404)]))
        self.assertEqual(exit_code([]), 0)
        self.assertEqual(exit_code([], True), 0)
        self.assertEqual(exit_code(blocked), 0)
        self.assertEqual(exit_code(blocked, True), 1)
        self.assertEqual(exit_code(missing), 1)
        self.assertEqual(exit_code(blocked + missing), 1)

    def test_baseline_excuses_unverifiable_links_only(self):
        blocked = failures(lychee(errors=[http_error("https://Example.TEST/blocked", 403)]))
        missing = failures(lychee(errors=[http_error(MISSING, 404)]))
        self.assertEqual(exit_code(blocked, True, baseline_of(BLOCKED)), 0)
        self.assertEqual(exit_code(blocked, True, baseline_of(MISSING)), 1)
        self.assertEqual(exit_code(blocked, True, {}), 1)
        for strict in (False, True):
            self.assertEqual(exit_code(missing, strict, baseline_of(MISSING)), 1)


class ReportTests(unittest.TestCase):
    def test_repeated_failures_count_checks_but_classify_each_url_once(self):
        data = lychee(errors=[http_error(MISSING, 404)], timeouts=[timeout(MISSING)],
                      successes=[ok(BLOCKED)], excludes=1)
        data["timeout_map"]["other/README.md"] = data["timeout_map"].pop("topic/README.md")
        rendered = report(data)
        self.assertIn("Checked 4 links: 1 reachable, 2 failed across 1 URL "
                      "(1 broken, 0 unverifiable), 1 excluded.", rendered)
        self.assertEqual(bullets(rendered), [
            f"- <{MISSING}>: HTTP 404 (`other/README.md:1`, `topic/README.md:1`)"])
        self.assertIn("Result: failed, with 1 broken link.", rendered)

    def test_repeated_blocked_link_counts_once_in_the_baseline(self):
        data = lychee(errors=[http_error(BLOCKED, 403), http_error(MISSING, 404)],
                      timeouts=[timeout(BLOCKED, line=3)])
        rendered = report(data, True, baseline_of(BLOCKED), TODAY)
        self.assertIn("3 failed across 2 URLs (1 broken, 1 unverifiable, 1 in the baseline)",
                      rendered)
        self.assertEqual(len(bullets(rendered)), 1)

    def test_summary_sections_and_result(self):
        rendered = report(lychee(
            errors=[http_error(BLOCKED, 403, line=3), http_error(MISSING, 404, line=4),
                    other_error(REFUSED, "Connection refused", line=5)],
            timeouts=[timeout(SLOW, line=6)], successes=[ok("https://example.test/fine")],
            excludes=2))
        self.assertTrue(rendered.startswith("## Link reachability check\n"))
        self.assertIn("Checked 7 links: 1 reachable, 1 broken, 3 unverifiable, 2 excluded.",
                      rendered)
        broken, unverifiable = rendered.split("### Unverifiable")
        self.assertEqual(bullets(broken), [f"- <{MISSING}>: HTTP 404 (`topic/README.md:4`)"])
        self.assertEqual(bullets(unverifiable), [
            f"- <{BLOCKED}>: HTTP 403 (`topic/README.md:3`)",
            f"- <{REFUSED}>: `Connection refused` (`topic/README.md:5`)",
            f"- <{SLOW}>: timeout (`topic/README.md:6`)",
        ])
        self.assertIn("### Broken", broken)
        self.assertIn("Result: failed, with 1 broken link.", rendered)

    def test_clean_run(self):
        rendered = report(lychee(successes=[ok(BLOCKED), ok(MISSING)]), True)
        self.assertIn("Checked 2 links: 2 reachable, 0 broken, 0 unverifiable, 0 excluded.",
                      rendered)
        self.assertNotIn("###", rendered)
        self.assertIn("Result: passed.", rendered)

    def test_unverifiable_links_warn_or_fail(self):
        data = lychee(errors=[http_error(BLOCKED, 403)], timeouts=[timeout(SLOW)])
        self.assertIn("Result: passed, with 2 unverifiable links.", report(data))
        self.assertIn("Result: failed, with 2 unverifiable links.", report(data, True))
        self.assertIn("Result: failed, with 2 unverifiable links not in the baseline.",
                      report(data, True, {}))

    def test_known_links_are_counted_but_not_listed(self):
        data = lychee(errors=[http_error(BLOCKED, 403)], timeouts=[timeout(SLOW)])
        rendered = report(data, True, baseline_of(BLOCKED), TODAY)
        self.assertIn("0 broken, 2 unverifiable (1 in the baseline), 0 excluded.", rendered)
        self.assertEqual(bullets(rendered), [f"- <{SLOW}>: timeout (`topic/README.md:1`)"])
        self.assertIn("Result: failed, with 1 unverifiable link not in the baseline.", rendered)
        rendered = report(data, True, baseline_of(BLOCKED, SLOW), TODAY)
        self.assertEqual(bullets(rendered), [])
        self.assertIn("Result: passed.", rendered)

    def test_locations(self):
        data = lychee(errors=[http_error(BLOCKED, 403, line=n) for n in (4, 3, 2, 1)])
        self.assertEqual(bullets(report(data)), [
            f"- <{BLOCKED}>: HTTP 403 (`topic/README.md:1`, `topic/README.md:2`, "
            "`topic/README.md:3` and 1 more)"])
        # The pull request check reads a generated list; its path says nothing.
        for source in ("/home/runner/work/_temp/changed-links.md", r"C:\temp\changed-links.md"):
            with self.subTest(source=source):
                generated = lychee(errors=[http_error(BLOCKED, 403)], source=source)
                self.assertEqual(bullets(report(generated)), [f"- <{BLOCKED}>: HTTP 403"])

    def test_remote_and_file_text_cannot_inject_markup(self):
        hostile = "https://example.test/a`b<c>|"
        rendered = report(lychee(
            errors=[other_error(hostile, "oops `x` <b>@octocat</b> [l](http://e.test) |"),
                    other_error("file:///work/a`b<c>.pdf", "File not found")],
            source="topic/`x`<b>@octocat/README.md"))
        self.assertEqual(bullets(rendered), [
            "- `file:///work/a%60b%3Cc%3E.pdf`: `File not found` "
            "(`topic/?x??b??octocat/README.md:1`)",
            "- `https://example.test/a%60b%3Cc%3E%7C`: "
            "`oops ?x? ?b??octocat?/b? ?l?(http://e.test) ?` "
            "(`topic/?x??b??octocat/README.md:1`)",
        ])


class AnnotationTests(unittest.TestCase):
    """Warnings GitHub shows on the run, for links that do not fail it."""

    def test_one_warning_per_unverifiable_link_outside_the_baseline(self):
        found = failures(lychee(
            errors=[http_error(BLOCKED, 403), http_error(MISSING, 404),
                    other_error(REFUSED, "dns error: no such host")],
            timeouts=[timeout(SLOW)]))
        self.assertEqual(annotations(found, baseline_of(SLOW)), [
            f"::warning title=Unverifiable link::{BLOCKED} could not be verified (HTTP 403). "
            "Check that it opens in a browser.",
            f"::warning title=Unverifiable link::{REFUSED} could not be verified "
            "(`dns error: no such host`). Check that it opens in a browser.",
        ])
        self.assertEqual(annotations([], None), [])

    def test_warnings_are_bounded(self):
        found = failures(lychee(errors=[http_error(f"https://example.test/{n:02}", 403)
                                        for n in range(12)]))
        lines = annotations(found, None, limit=3)
        self.assertEqual(len(lines), 4)
        self.assertIn("https://example.test/02 ", lines[2])
        self.assertEqual(lines[3], "::warning title=Unverifiable links::9 more links could "
                                   "not be verified; see the job summary.")
        self.assertEqual(len(annotations(found[:3], None, limit=3)), 3)

    def test_link_text_cannot_start_another_command(self):
        (line,) = annotations(failures(lychee(
            errors=[http_error("https://example.test/a%0A::error::x\n::error::y", 403)])), None)
        # The runner reads a command only at the start of a line.
        self.assertTrue(line.startswith("::warning title=Unverifiable link::"))
        self.assertNotIn("\n", line)
        self.assertNotIn("\r", line)
        # Percent signs are escaped for the runner, which decodes them once.
        self.assertIn("a%250A", line)


class BaselineReviewTests(unittest.TestCase):
    landing = "https://dl.example.test/doi/10.1145/1"
    pdf = "https://example.test/paper.pdf"
    declared = "https://example.test/download/7"

    def review(self, data, baseline, **options):
        rendered = report(data, True, baseline, TODAY, **options)
        if "### Baseline entries to review" not in rendered:
            return []
        return bullets(rendered.split("### Baseline entries to review")[1])

    def test_reachable_entry(self):
        data = lychee(successes=[ok(self.landing)])
        baseline = baseline_of(self.landing, added=date(2026, 6, 1), reason="returned 403")
        suffix = " (added 2026-06-01: `returned 403`)"
        self.assertEqual(self.review(data, baseline, ci=True),
                         [f"- <{self.landing}>: now verified; remove the entry{suffix}"])
        self.assertEqual(self.review(data, baseline), [
            f"- <{self.landing}>: verified from this network; keep the entry unless CI "
            f"verifies it too{suffix}"])
        self.assertIn("Result: passed.", report(data, True, baseline, TODAY, ci=True))

    def test_broken_entry(self):
        data = lychee(errors=[http_error(self.landing, 404)])
        lines = self.review(data, baseline_of(self.landing))
        self.assertEqual(len(lines), 1)
        self.assertIn("now broken; replace the link and remove the entry", lines[0])

    def test_old_entry(self):
        limit = timedelta(days=BASELINE_MAX_AGE_DAYS)
        data = lychee(errors=[http_error(self.landing, 403)])
        self.assertEqual(self.review(data, baseline_of(self.landing, added=TODAY - limit)), [])
        lines = self.review(data, baseline_of(self.landing,
                                              added=TODAY - limit - timedelta(days=1)))
        self.assertEqual(len(lines), 1)
        self.assertIn(f"listed for more than {BASELINE_MAX_AGE_DAYS} days", lines[0])

    def test_entries_the_pdf_check_reviews_are_left_to_it(self):
        # The PDF check reads the signature; "reachable" says less.
        data = lychee(successes=[ok(self.pdf), ok(self.declared), ok(self.landing)])
        baseline = baseline_of(self.pdf, self.declared, self.landing)
        lines = self.review(data, baseline, ci=True, expected_pdfs=[self.declared])
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith(f"- <{self.landing}>: "))
        self.assertEqual(len(self.review(data, baseline, ci=True)), 2)

    def test_entry_for_a_link_that_was_not_checked(self):
        self.assertEqual(self.review(lychee(successes=[ok(self.pdf)]),
                                     baseline_of(self.landing, added=date(2020, 1, 1))), [])


class CliTests(unittest.TestCase):
    def test_unverifiable_links_are_annotated_only_where_they_do_not_fail(self):
        data = lychee(errors=[http_error(BLOCKED, 403)])
        result, _ = self.run_cli(data, ci="true")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"::warning title=Unverifiable link::{BLOCKED} ", result.stdout)
        for flags, ci in (((), None), (("--fail-on-unverifiable",), "true")):
            with self.subTest(flags=flags, ci=ci):
                result, _ = self.run_cli(data, *flags, ci=ci)
                self.assertNotIn("::warning", result.stdout)

    def test_failures_output_lists_every_failing_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "failing.txt"
            self.run_cli(lychee(errors=[http_error(MISSING, 404), http_error(BLOCKED, 403)],
                                timeouts=[timeout(SLOW)]), "--failures-output", str(out))
            self.assertEqual(out.read_text(encoding="utf-8").splitlines(),
                             [BLOCKED, MISSING, SLOW])
            self.run_cli(lychee(successes=[ok(BLOCKED)]), "--failures-output", str(out))
            self.assertEqual(out.read_text(encoding="utf-8"), "")
            out.unlink()
            result, _ = self.run_cli("not json", "--failures-output", str(out))
            self.assertEqual(result.returncode, 2)
            self.assertFalse(out.exists())

    def run_cli(self, content, *flags, baseline=None, ci=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lychee.json").write_text(
                content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
            command = [sys.executable, str(Path(__file__).with_name("check_lychee_report.py")),
                       "--input", str(root / "lychee.json"), "--report", str(root / "out.md"),
                       *flags]
            if baseline is not None:
                (root / "baseline.txt").write_text(baseline, encoding="utf-8")
                command += ["--baseline", str(root / "baseline.txt")]
            result = subprocess.run(
                command, capture_output=True, text=True,
                env={k: v for k, v in {**os.environ, "GITHUB_ACTIONS": ci}.items()
                     if v is not None})
            out = root / "out.md"
            return result, out.read_text(encoding="utf-8") if out.exists() else ""

    def test_unverifiable_warns_by_default_and_fails_when_asked(self):
        data = lychee(errors=[http_error(BLOCKED, 403)])
        result, rendered = self.run_cli(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Result: passed, with 1 unverifiable link.", rendered)
        self.assertEqual(result.stdout.strip(), rendered.strip())
        result, rendered = self.run_cli(data, "--fail-on-unverifiable")
        self.assertEqual(result.returncode, 1, result.stderr)

    def test_broken_fails(self):
        result, rendered = self.run_cli(REAL_SAMPLE)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Checked 10 links: 4 reachable, 2 broken, 2 unverifiable, 2 excluded.",
                      rendered)

    def test_baseline(self):
        data = lychee(errors=[http_error(BLOCKED, 403)])
        entry = f"{BLOCKED} 2026-12-01 blocks automated clients\n"
        result, rendered = self.run_cli(data, "--fail-on-unverifiable", baseline=entry)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1 unverifiable (1 in the baseline)", rendered)
        result, rendered = self.run_cli(data, "--fail-on-unverifiable", baseline="")
        self.assertEqual(result.returncode, 1, result.stderr)

    def test_removal_is_advised_only_on_github_actions(self):
        data = lychee(successes=[ok(BLOCKED)])
        entry = f"{BLOCKED} 2026-12-01 blocks automated clients\n"
        for ci, advice in (("true", "now verified; remove the entry"),
                           (None, "verified from this network; keep the entry")):
            with self.subTest(ci=ci):
                result, rendered = self.run_cli(data, baseline=entry, ci=ci)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(advice, rendered)

    def test_declared_pdfs_are_left_to_the_pdf_check(self):
        data = lychee(successes=[ok(BLOCKED)])
        entry = f"{BLOCKED} 2026-12-01 blocks automated clients\n"
        with tempfile.TemporaryDirectory() as tmp:
            expected = Path(tmp) / "expected.txt"
            expected.write_text(f"# declared\n{BLOCKED}\n", encoding="utf-8")
            result, rendered = self.run_cli(data, "--expected-file", str(expected),
                                            baseline=entry, ci="true")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Baseline entries to review", rendered)

    def test_unusable_input_is_a_usage_error(self):
        for name, content, baseline in (
                ("not JSON", "<html>rate limited</html>", None),
                ("empty", "", None),
                ("wrong shape", {"total": 1}, None),
                ("malformed baseline", lychee(), "not-a-url 2026-12-01 reason\n")):
            with self.subTest(name=name):
                result, rendered = self.run_cli(content, baseline=baseline)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(rendered, "")
                self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
