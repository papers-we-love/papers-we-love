"""Offline tests; the HTTP fixture serves synthetic bytes, not real PDFs."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from check_pdf_links import (BACKOFF, BASELINE_MAX_AGE_DAYS, MAX_ATTEMPTS, MAX_REDIRECTS,
                             MAX_RETRY_AFTER, MAX_URL_DISPLAY, BaselineEntry, Result, check,
                             display_header, display_url, exit_code, is_known, normalize_url,
                             parse_baseline, parse_retry_after, pdf_targets, probe,
                             read_targets, report, retry_delay, unused_entries, verdict)
from prepare_link_report import REPORT_LIMIT, combine_reports, read_report


class SelectionTests(unittest.TestCase):
    def test_select_pdf_paths_and_explicit_urls(self):
        extensionless = "https://example.test/download/123"
        self.assertEqual(pdf_targets([
            "https://example.test/Paper.PDF#page=10",
            "https://example.test/Paper.PDF",
            "https://example.test/a%2Epdf?x=1#section",
            "https://example.test/a%2Epdf?x=2",
            "https://example.test/page?file=paper.pdf",
            "https://example.test/paper.pdf.html",
            "file:///repo/paper.pdf",
            "ftp://example.test/paper.pdf",
            "https://user:password@example.test/paper.pdf",
            extensionless,
        ], [extensionless]), sorted([
            "https://example.test/Paper.PDF",
            "https://example.test/a%2Epdf?x=1",
            "https://example.test/a%2Epdf?x=2",
            extensionless,
        ]))
        self.assertEqual(pdf_targets([], [extensionless]), [])
        self.assertEqual(pdf_targets([], [extensionless], include_explicit=True),
                         [extensionless])

    def test_repository_pdf_routes_and_viewers(self):
        # Real URL patterns from languages-theory, bioinformatics, and
        # data_structures. Keep legitimate paper viewers and abstracts out.
        viewer = ("https://github.com/papers-we-love/papers-we-love/blob/main/"
                  "languages-theory/fundamental-concepts-in-programming-languages.pdf")
        arxiv = "https://arxiv.org/pdf/1809.07858"
        citeseerx = ("http://citeseerx.ist.psu.edu/viewdoc/download"
                     "?doi=10.1.1.14.8917&rep=rep1&type=pdf")
        raw = "https://raw.githubusercontent.com/owner/repo/main/paper.pdf"
        old_arxiv = "https://export.arxiv.org/pdf/cond-mat/9901234v2"
        self.assertEqual(pdf_targets([
            viewer, viewer + "?raw=true", raw, arxiv, old_arxiv, citeseerx,
            "https://arxiv.org/abs/1809.07858",
            "https://arxiv.org/pdf/", "https://example.test/pdf/1809.07858",
            "http://citeseerx.ist.psu.edu/viewdoc/summary?type=pdf",
            "https://example.test/viewdoc/download?type=pdf",
        ]), sorted([viewer + "?raw=true", raw, arxiv, old_arxiv, citeseerx]))

    def test_read_generated_targets_and_lychee_dump(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "targets"
            path.write_text("# comment\n- <https://example.test/a.pdf?x=1&y=2>\n"
                            "https://example.test/b.pdf\n", encoding="utf-8")
            self.assertEqual(list(read_targets(path)), [
                "https://example.test/a.pdf?x=1&y=2",
                "https://example.test/b.pdf",
            ])


class HTTPFixture(BaseHTTPRequestHandler):
    requests = []
    hits = {}

    def log_message(self, *args):
        pass

    def do_GET(self):
        request_range = self.headers.get("Range")
        self.requests.append((self.path, request_range, self.headers.get("Accept-Encoding")))
        self.hits[self.path] = self.hits.get(self.path, 0) + 1
        first = self.hits[self.path] == 1
        if self.path == "/down.pdf" or (first and self.path in ("/flaky.pdf",
                                                                "/recovering-to-html.pdf")):
            # Transient outage: /flaky.pdf recovers to a PDF, /down.pdf never does.
            self.send_response(503)
            self.send_header("Retry-After", "7")
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path in ("/redirect-signed.pdf", "/redirect-credentialed.pdf"):
            self.send_response(302)
            self.send_header("Location", {
                "/redirect-signed.pdf": "/landing?page=2&token=hunter2&X-Amz-Signature=abc123",
                "/redirect-credentialed.pdf": "http://user:hunter2@127.0.0.1:1/x.pdf",
            }[self.path])
            self.end_headers()
            return
        if self.path == "/redirect.pdf":
            # A redirect may lead to an extensionless PDF endpoint.
            self.send_response(302)
            self.send_header("Location", "/download")
            self.end_headers()
            return
        if self.path == "/redirect-to-html.pdf":
            self.send_response(302)
            self.send_header("Location", "/html.pdf")
            self.end_headers()
            return
        if self.path == "/bad-redirect.pdf":
            self.send_response(302)
            self.send_header("Location", "file:///etc/passwd")
            self.end_headers()
            return
        if self.path == "/loop.pdf":
            self.send_response(302)
            self.send_header("Location", "/loop.pdf")
            self.end_headers()
            return
        if self.path in ("/missing.pdf", "/gone.pdf", "/forbidden.pdf"):
            self.send_error({"/missing.pdf": 404, "/gone.pdf": 410,
                             "/forbidden.pdf": 403}[self.path])
            return
        if self.path == "/range-rejected.pdf" and request_range:
            self.send_response(416)
            self.end_headers()
            return
        if self.path == "/encoded.pdf":
            self.send_response(200)
            self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            return
        if self.path == "/wrong-range.pdf":
            self.send_response(206)
            self.send_header("Content-Range", "bytes 10-14/100")
            self.end_headers()
            return
        if self.path in ("/partial.pdf", "/truncated-range.pdf", "/invalid-range.pdf"):
            self.send_response(206)
            content_range, length = {
                "/partial.pdf": ("bytes 0-2/100", "3"),
                "/truncated-range.pdf": ("bytes 0-4/100", "5"),
                "/invalid-range.pdf": ("bytes 0-4/3", "5"),
            }[self.path]
            self.send_header("Content-Range", content_range)
            self.send_header("Content-Length", length)
            self.end_headers()
            self.wfile.write(b"%PD")
            return
        if self.path == "/truncated-response.pdf":
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b"%PD")
            return
        html = b"<html>Not a PDF</html>"
        if self.path == "/html.pdf":
            body, content_type = html, "application/pdf"
        elif self.path == "/short.pdf":
            body, content_type = b"%PDF", "application/pdf"
        elif (self.path.startswith("/landing") or self.path == "/recovering-to-html.pdf"
              or (first and self.path == "/maintenance.pdf")):
            # /maintenance.pdf serves an HTTP 200 maintenance page once.
            body, content_type = html, "text/html; charset=utf-8"
        elif self.path == "/no-type-html.pdf":
            body, content_type = html, None
        elif self.path == "/hostile-type.pdf":
            body, content_type = html, "text/html`|<b>@octocat"
        elif self.path == "/no-type.pdf":
            body, content_type = b"%PDF-1.7\nsynthetic contents\n", None
        else:
            body, content_type = b"%PDF-1.7\nsynthetic contents\n", "application/octet-stream"
        # Non-PDF bodies, /ignore.pdf and /range-rejected.pdf deliberately ignore Range.
        if request_range and body.startswith(b"%PDF-") and self.path != "/ignore.pdf":
            self.send_response(206)
            self.send_header("Content-Range", f"bytes 0-4/{len(body)}")
            body = body[:5]
        else:
            self.send_response(200)
        if content_type is not None:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # The client never needs the rest of a response.


class FixtureCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), HTTPFixture)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        HTTPFixture.requests.clear()
        HTTPFixture.hits.clear()


class ProbeTests(FixtureCase):
    def test_pdf_with_misleading_content_type_and_range(self):
        result = probe(self.base + "/valid.pdf")
        self.assertEqual(result.status, "valid")
        self.assertEqual(HTTPFixture.requests, [("/valid.pdf", "bytes=0-4", "identity")])

    def test_server_ignores_range(self):
        self.assertEqual(probe(self.base + "/ignore.pdf").status, "valid")

    def test_html_and_truncated_signature(self):
        for path in ("/html.pdf", "/short.pdf"):
            with self.subTest(path=path):
                self.assertEqual(probe(self.base + path).status, "mismatch")

    def test_redirect_to_extensionless_pdf_and_non_http_redirect(self):
        self.assertEqual(probe(self.base + "/redirect.pdf").status, "valid")
        self.assertEqual([r[0] for r in HTTPFixture.requests], ["/redirect.pdf", "/download"])
        self.assertEqual(probe(self.base + "/bad-redirect.pdf").status, "unavailable")
        self.assertEqual(HTTPFixture.requests[-1][0], "/bad-redirect.pdf")

    def test_redirect_to_html_is_a_format_mismatch(self):
        # Regression for #895: a formerly direct PDF redirects to an HTML page.
        result = probe(self.base + "/redirect-to-html.pdf")
        self.assertEqual(result.status, "mismatch")
        self.assertEqual([r[0] for r in HTTPFixture.requests],
                         ["/redirect-to-html.pdf", "/html.pdf"])

    def test_insufficient_and_truncated_responses_are_unavailable(self):
        for path in ("/partial.pdf", "/truncated-response.pdf",
                     "/truncated-range.pdf", "/invalid-range.pdf"):
            with self.subTest(path=path):
                self.assertEqual(probe(self.base + path).status, "unavailable")

    def test_cli_checks_selected_pdf_and_explicit_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            targets = root / "targets.md"
            expected = root / "expected.txt"
            report_path = root / "report.md"
            expected.write_text(self.base + "/download\n", encoding="utf-8")
            command = [sys.executable, str(Path(__file__).with_name("check_pdf_links.py")),
                       "--input", str(targets), "--expected-file", str(expected),
                       "--include-expected", "--report", str(report_path)]
            targets.write_text(f"- <{self.base}/valid.pdf>\n", encoding="utf-8")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("2 verified, 0 broken, 0 unverifiable", report_path.read_text())
            targets.write_text(f"- <{self.base}/redirect-to-html.pdf>\n", encoding="utf-8")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            rendered = report_path.read_text()
            self.assertIn("1 verified, 1 broken, 0 unverifiable", rendered)
            # The step summary (report file) and the job log (stdout) both
            # carry the diagnostics.
            for output in (rendered, result.stdout):
                self.assertIn(f"final URL: `{self.base}/html.pdf` after 1 redirect", output)
                self.assertIn("HTTP status: 200", output)
                self.assertIn(f"attempts: {MAX_ATTEMPTS}, all identical", output)

    def test_redirect_limit(self):
        self.assertEqual(probe(self.base + "/loop.pdf").status, "unavailable")
        self.assertEqual(len(HTTPFixture.requests), MAX_REDIRECTS + 1)

    def test_range_rejection_falls_back_to_bounded_get(self):
        self.assertEqual(probe(self.base + "/range-rejected.pdf").status, "valid")
        self.assertEqual([r[1] for r in HTTPFixture.requests], ["bytes=0-4", None])

    def test_http_error_encoding_and_wrong_range_distinct_from_mismatch(self):
        for path in ("/missing.pdf", "/encoded.pdf", "/wrong-range.pdf"):
            with self.subTest(path=path):
                self.assertEqual(probe(self.base + path).status, "unavailable")

    def test_body_read_is_limited_to_five_bytes(self):
        class Response(BytesIO):
            status, headers = 200, {}
            def read(self, size=-1):
                self.read_size = size
                return super().read(size)

        response = Response(b"%PDF-1.7" + b"x" * 100_000)
        opener = Mock()
        opener.open.return_value = response
        self.assertEqual(probe("https://example.test/paper.pdf", opener=opener).status, "valid")
        self.assertEqual(response.read_size, 5)
        self.assertTrue(response.closed)


class DiagnosticsTests(FixtureCase):
    def line(self, result):
        """The single report line describing a failed result."""
        lines = [l for l in report([result]).splitlines() if l.startswith("- <")]
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith(f"- <{result.url}>: {result.detail} ("))
        self.assertTrue(lines[0].endswith(")"))
        return lines[0]

    def test_redirect_to_html_reports_final_url_status_type_and_signature(self):
        result = probe(self.base + "/redirect-to-html.pdf")
        self.assertEqual((result.status, result.final_url, result.redirects),
                         ("mismatch", self.base + "/html.pdf", 1))
        self.assertEqual((result.http_status, result.content_type, result.signature),
                         (200, "application/pdf", "absent"))
        line = self.line(result)
        self.assertIn(f"final URL: `{self.base}/html.pdf` after 1 redirect", line)
        self.assertIn("HTTP status: 200", line)
        # A misleading Content-Type is reported, never trusted.
        self.assertIn("Content-Type: `application/pdf`", line)
        self.assertIn("signature: absent", line)

    def test_missing_content_type(self):
        result = probe(self.base + "/no-type-html.pdf")
        self.assertEqual((result.status, result.content_type), ("mismatch", None))
        line = self.line(result)
        self.assertIn("final URL: unchanged", line)
        self.assertIn("Content-Type: none", line)
        self.assertEqual(probe(self.base + "/no-type.pdf").status, "valid")

    def test_http_errors_report_status_and_transience(self):
        missing = probe(self.base + "/missing.pdf")
        self.assertEqual((missing.http_status, missing.signature, missing.transient),
                         (404, "not checked", False))
        self.assertIn("HTTP status: 404", self.line(missing))
        down = probe(self.base + "/down.pdf")
        self.assertEqual((down.http_status, down.transient, down.retry_after),
                         (503, True, 7))
        self.assertIn("Content-Type: `text/html`", self.line(down))

    def test_network_failure_reports_no_http_status(self):
        result = probe("http://127.0.0.1:1/closed.pdf", timeout=2)
        self.assertEqual((result.status, result.http_status, result.transient),
                         ("unavailable", None, True))
        self.assertIn("HTTP status: none", self.line(result))

    def test_remote_fields_are_sanitized_and_redacted(self):
        signed = self.line(probe(self.base + "/redirect-signed.pdf"))
        self.assertIn("/landing?page=2&token=REDACTED&X-Amz-Signature=REDACTED`", signed)
        credentialed = probe(self.base + "/redirect-credentialed.pdf")
        self.assertEqual(credentialed.status, "unavailable")
        self.assertIn("final URL: `http://127.0.0.1:1/x.pdf` after 1 redirect",
                      self.line(credentialed))
        hostile = self.line(probe(self.base + "/hostile-type.pdf"))
        self.assertIn("Content-Type: `text/html???b??octocat`", hostile)
        for line in (signed, self.line(credentialed)):
            self.assertNotIn("hunter2", line)
            self.assertNotIn("abc123", line)

    def test_display_helpers_neutralize_markup_and_bound_length(self):
        shown = display_url("https://e.test/a\x07::error::x`y <b>|@octocat#frag?k=1")
        self.assertEqual(shown, "https://e.test/a%07::error::x%60y%20%3Cb%3E%7C@octocat")
        long = display_url("https://e.test/" + "a" * 5000)
        self.assertEqual(len(long), MAX_URL_DISPLAY)
        self.assertTrue(long.endswith("…"))
        self.assertEqual(display_url("https://e.test/x?api_key=s3cret&q=pdf&sig=&empty"),
                         "https://e.test/x?api_key=REDACTED&q=pdf&sig=&empty")
        self.assertEqual(display_header(None), "none")
        self.assertEqual(display_header("  "), "none")
        self.assertEqual(display_header("text/html\r\n::warning::x"), "`text/html????warning??x`")
        self.assertEqual(len(display_header("a" * 5000)), 82)


class RetryTests(FixtureCase):
    def run_check(self, path):
        sleeps = []
        return check(self.base + path, sleep=sleeps.append), sleeps

    def test_transient_failure_followed_by_valid_pdf(self):
        result, sleeps = self.run_check("/flaky.pdf")
        self.assertEqual(result.status, "valid")
        self.assertEqual(result.history, ("HTTP 503", "PDF signature"))
        self.assertEqual(sleeps, [7])  # Retry-After exceeds the first backoff.

    def test_temporary_maintenance_page_followed_by_valid_pdf(self):
        result, sleeps = self.run_check("/maintenance.pdf")
        self.assertEqual(result.status, "valid")
        self.assertEqual(HTTPFixture.hits["/maintenance.pdf"], 2)
        self.assertEqual(sleeps, [BACKOFF])

    def test_persistent_mismatch_is_reproduced_then_reported(self):
        result, sleeps = self.run_check("/html.pdf")
        self.assertEqual(result.status, "mismatch")
        self.assertEqual(HTTPFixture.hits["/html.pdf"], MAX_ATTEMPTS)
        self.assertEqual(sleeps, [BACKOFF * 2 ** n for n in range(MAX_ATTEMPTS - 1)])
        self.assertIn(f"attempts: {MAX_ATTEMPTS}, all identical)", report([result]))

    def test_retry_exhaustion_stays_unavailable(self):
        result, sleeps = self.run_check("/down.pdf")
        self.assertEqual((result.status, result.http_status), ("unavailable", 503))
        self.assertEqual(HTTPFixture.hits["/down.pdf"], MAX_ATTEMPTS)
        self.assertEqual(sleeps, [7] * (MAX_ATTEMPTS - 1))  # No sleep after the last attempt.
        rendered = report([result])
        self.assertIn("### Unverifiable", rendered)
        self.assertNotIn("### Broken", rendered)
        self.assertIn(f"attempts: {MAX_ATTEMPTS}, all identical)", rendered)

    def test_outage_then_mismatch_shows_each_attempt(self):
        result, _ = self.run_check("/recovering-to-html.pdf")
        self.assertEqual(result.status, "mismatch")
        mismatch = "response does not begin with %PDF-"
        self.assertIn(f"attempts: {MAX_ATTEMPTS} (HTTP 503; {mismatch}; {mismatch}))",
                      report([result]))

    def test_permanent_errors_are_not_retried(self):
        for path in ("/missing.pdf", "/bad-redirect.pdf", "/loop.pdf", "/encoded.pdf"):
            with self.subTest(path=path):
                result, sleeps = self.run_check(path)
                self.assertEqual(result.status, "unavailable")
                self.assertEqual(sleeps, [])
                self.assertIn("attempts: 1)", report([result]))
        self.assertEqual(HTTPFixture.hits["/missing.pdf"], 1)

    def test_retry_delay_is_bounded(self):
        self.assertEqual([retry_delay(n, None) for n in (1, 2, 3)],
                         [BACKOFF, 2 * BACKOFF, 4 * BACKOFF])
        self.assertEqual(retry_delay(1, 0), BACKOFF)
        self.assertEqual(retry_delay(1, 10 ** 6), MAX_RETRY_AFTER)
        self.assertEqual(retry_delay(1, float("inf")), MAX_RETRY_AFTER)
        self.assertLessEqual(retry_delay(MAX_ATTEMPTS, None), MAX_RETRY_AFTER)

    def test_parse_retry_after(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(parse_retry_after("7", now), 7)
        self.assertEqual(parse_retry_after(format_datetime(now + timedelta(seconds=30),
                                                           usegmt=True), now), 30)
        self.assertEqual(parse_retry_after(format_datetime(now - timedelta(days=1),
                                                           usegmt=True), now), 0)
        self.assertEqual(parse_retry_after("9" * 5000, now), float("inf"))
        for value in (None, "", "-5", "1.5", "soon"):
            with self.subTest(value=value):
                self.assertIsNone(parse_retry_after(value, now))


class ReportTests(unittest.TestCase):
    def test_distinct_failure_classes(self):
        rendered = report([
            Result("https://example.test/valid.pdf", "valid", "PDF signature"),
            Result("https://example.test/html.pdf", "mismatch", "response does not begin with %PDF-"),
            Result("https://example.test/down.pdf", "unavailable", "HTTP 503"),
        ])
        self.assertIn("1 verified, 1 broken, 1 unverifiable", rendered)
        self.assertNotIn("valid.pdf", rendered)
        broken, unverifiable = rendered.split("### Unverifiable")
        self.assertIn("### Broken", broken)
        self.assertIn("html.pdf", broken)
        self.assertNotIn("down.pdf", broken)
        self.assertIn("down.pdf", unverifiable)

    def test_not_found_is_listed_as_broken(self):
        rendered = report([
            Result("https://example.test/missing.pdf", "unavailable", "HTTP 404", http_status=404),
            Result("https://example.test/blocked.pdf", "unavailable", "HTTP 403", http_status=403),
        ])
        self.assertIn("0 verified, 1 broken, 1 unverifiable", rendered)
        broken, unverifiable = rendered.split("### Unverifiable")
        self.assertIn("- <https://example.test/missing.pdf>: HTTP 404 (", broken)
        self.assertIn("- <https://example.test/blocked.pdf>: HTTP 403 (", unverifiable)

    def test_sections_appear_only_when_populated(self):
        rendered = report([Result("https://example.test/valid.pdf", "valid", "PDF signature")])
        self.assertNotIn("###", rendered)


def unavailable(detail, http_status=None, **fields):
    return Result("https://example.test/paper.pdf", "unavailable", detail,
                  http_status=http_status, **fields)


VALID = Result("https://example.test/paper.pdf", "valid", "PDF signature")
MISMATCH = Result("https://example.test/paper.pdf", "mismatch",
                  "response does not begin with %PDF-", http_status=200)
BLOCKED = unavailable("HTTP 403", 403)
NOT_FOUND = unavailable("HTTP 404", 404)


class VerdictTests(FixtureCase):
    def test_signature_is_verified_and_non_pdf_is_broken(self):
        self.assertEqual(verdict(VALID), "verified")
        self.assertEqual(verdict(MISMATCH), "broken")

    def test_only_not_found_and_gone_are_definitive_http_errors(self):
        for code in (404, 410):
            with self.subTest(code=code):
                self.assertEqual(verdict(unavailable(f"HTTP {code}", code)), "broken")
        for code in (400, 401, 403, 405, 408, 429, 451, 500, 502, 503, 504, 520):
            with self.subTest(code=code):
                self.assertEqual(verdict(unavailable(f"HTTP {code}", code)), "unverifiable")

    def test_no_definite_answer_is_unverifiable(self):
        for result in (unavailable("URLError", transient=True),
                       unavailable("TimeoutError", transient=True),
                       unavailable("unexpected HTTP 202", 202),
                       unavailable("too many redirects", 302),
                       unavailable("server returned encoded content", 200),
                       unavailable("response ended before signature could be verified", 206,
                                   transient=True),
                       unavailable("non-HTTP(S) or credentialed URL")):
            with self.subTest(detail=result.detail):
                self.assertEqual(verdict(result), "unverifiable")

    def test_verdicts_of_real_responses(self):
        for path, expected in (("/valid.pdf", "verified"), ("/html.pdf", "broken"),
                               ("/redirect-to-html.pdf", "broken"),
                               ("/missing.pdf", "broken"), ("/gone.pdf", "broken"),
                               ("/forbidden.pdf", "unverifiable"),
                               ("/loop.pdf", "unverifiable"),
                               ("/encoded.pdf", "unverifiable")):
            with self.subTest(path=path):
                self.assertEqual(verdict(probe(self.base + path)), expected)
        self.assertEqual(verdict(probe("http://127.0.0.1:1/closed.pdf", timeout=2)),
                         "unverifiable")

    def test_exit_code_fails_on_broken(self):
        self.assertEqual(exit_code([]), 0)
        self.assertEqual(exit_code([VALID]), 0)
        self.assertEqual(exit_code([VALID, MISMATCH]), 1)
        self.assertEqual(exit_code([VALID, NOT_FOUND]), 1)
        self.assertEqual(exit_code([VALID, BLOCKED, MISMATCH], fail_on_unverifiable=True), 1)

    def test_exit_code_fails_on_unverifiable_only_when_asked(self):
        self.assertEqual(exit_code([VALID, BLOCKED]), 0)
        self.assertEqual(exit_code([VALID, BLOCKED], fail_on_unverifiable=True), 1)
        self.assertEqual(exit_code([VALID], fail_on_unverifiable=True), 0)

    def run_cli(self, *paths, flags=()):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "expected.txt").touch()
            (root / "targets.md").write_text(
                "".join(f"- <{self.base}{path}>\n" for path in paths), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("check_pdf_links.py")),
                 "--input", str(root / "targets.md"), "--expected-file",
                 str(root / "expected.txt"), "--report", str(root / "report.md"), *flags],
                capture_output=True, text=True)
            return result, (root / "report.md").read_text(encoding="utf-8")

    def test_cli_passes_with_a_warning_when_a_target_is_unverifiable(self):
        result, rendered = self.run_cli("/valid.pdf", "/forbidden.pdf")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1 verified, 0 broken, 1 unverifiable", rendered)
        self.assertIn(f"- <{self.base}/forbidden.pdf>: HTTP 403 (", rendered)
        self.assertIn("Result: passed, with 1 unverifiable target", rendered)

    def test_cli_fails_on_unverifiable_when_asked(self):
        result, rendered = self.run_cli("/valid.pdf", "/forbidden.pdf",
                                        flags=("--fail-on-unverifiable",))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Result: failed, with 1 unverifiable target", rendered)

    def test_cli_fails_on_not_found_and_gone(self):
        result, rendered = self.run_cli("/valid.pdf", "/missing.pdf", "/gone.pdf",
                                        "/forbidden.pdf")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("1 verified, 2 broken, 1 unverifiable", rendered)
        self.assertIn("Result: failed, with 2 broken targets", rendered)

    def test_cli_reports_a_clean_pass(self):
        result, rendered = self.run_cli("/valid.pdf")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Result: passed.", rendered)


TODAY = date(2026, 12, 23)


def at(url, result):
    """`result` as if it had been obtained for `url`."""
    return Result(url, result.status, result.detail, http_status=result.http_status)


def baseline_of(*urls, added=TODAY, reason="blocks automated clients"):
    return {url: BaselineEntry(url, added, reason) for url in urls}


class BaselineParseTests(unittest.TestCase):
    def test_entries_comments_and_fragments(self):
        parsed = parse_baseline(
            "# URL, date added, reason\n"
            "\n"
            "https://example.test/a.pdf 2026-12-23 returns 403 to GitHub runners\n"
            "https://example.test/b.pdf#page=2\t2025-01-31\tTLS chain incomplete\n")
        self.assertEqual(parsed, {
            "https://example.test/a.pdf": BaselineEntry(
                "https://example.test/a.pdf", date(2026, 12, 23),
                "returns 403 to GitHub runners"),
            "https://example.test/b.pdf": BaselineEntry(
                "https://example.test/b.pdf", date(2025, 1, 31), "TLS chain incomplete"),
        })
        self.assertEqual(parse_baseline(""), {})

    def test_malformed_lines_name_their_line_number(self):
        valid = "https://example.test/a.pdf 2026-12-23 blocked\n"
        for line, problem in (
                ("https://example.test/b.pdf", "date"),
                ("https://example.test/b.pdf 2026-12-23", "reason"),
                ("https://example.test/b.pdf 2026-13-01 blocked", "date"),
                ("https://example.test/b.pdf 23/12/2026 blocked", "date"),
                ("ftp://example.test/b.pdf 2026-12-23 blocked", "URL"),
                ("https://user:secret@example.test/b.pdf 2026-12-23 blocked", "URL"),
                ("https://example.test/a.pdf 2026-12-24 listed twice", "duplicate"),
                ("https://example.test/a.pdf#other 2026-12-24 listed twice", "duplicate")):
            with self.subTest(line=line):
                with self.assertRaises(ValueError) as caught:
                    parse_baseline(valid + "# comment\n" + line + "\n")
                self.assertIn("line 3", str(caught.exception))
                self.assertIn(problem, str(caught.exception))
                self.assertNotIn("secret", str(caught.exception))

    def test_committed_baseline_is_well_formed(self):
        path = Path(__file__).with_name("link_baseline.txt")
        entries = parse_baseline(path.read_text(encoding="utf-8"))
        # A contributor's local date can be a day ahead of the runner's.
        latest = date.today() + timedelta(days=1)
        for entry in entries.values():
            self.assertLessEqual(entry.added, latest)

    def test_urls_are_normalized_as_lychee_reports_them(self):
        for written, reported in (
                ("HTTPS://Example.TEST/Paper.pdf", "https://example.test/Paper.pdf"),
                ("https://example.test:443/a.pdf", "https://example.test/a.pdf"),
                ("http://example.test:80/a.pdf", "http://example.test/a.pdf"),
                ("https://example.test:8443/a.pdf", "https://example.test:8443/a.pdf"),
                ("http://example.test:443/a.pdf", "http://example.test:443/a.pdf"),
                ("https://example.test", "https://example.test/"),
                ("https://example.test?x=1", "https://example.test/?x=1"),
                ("https://example.test/a.pdf?Q=A#frag", "https://example.test/a.pdf?Q=A"),
                ("http://[::1]:8080/a.pdf", "http://[::1]:8080/a.pdf")):
            with self.subTest(written=written):
                self.assertEqual(normalize_url(written), reported)
                self.assertEqual(normalize_url(reported), reported)

    def test_entries_are_keyed_by_normalized_url(self):
        parsed = parse_baseline("HTTPS://Example.TEST:443/Paper.pdf 2026-12-23 blocked\n")
        self.assertEqual(list(parsed), ["https://example.test/Paper.pdf"])
        with self.assertRaises(ValueError) as caught:
            parse_baseline("https://example.test/a.pdf 2026-12-23 blocked\n"
                           "https://EXAMPLE.test:443/a.pdf 2026-12-23 blocked\n")
        self.assertIn("line 2: duplicate", str(caught.exception))


class BaselineTriageTests(unittest.TestCase):
    known = "https://example.test/known.pdf"
    new = "https://example.test/new.pdf"

    def test_baselined_unverifiable_target_passes_a_strict_check(self):
        results = [VALID, at(self.known, BLOCKED)]
        self.assertEqual(exit_code(results, True), 1)
        self.assertEqual(exit_code(results, True, baseline_of(self.known)), 0)
        self.assertEqual(exit_code(results, True, {}), 1)

    def test_known_means_unverifiable_and_listed(self):
        baseline = baseline_of(self.known)
        self.assertTrue(is_known(at(self.known, BLOCKED), baseline))
        self.assertFalse(is_known(at(self.new, BLOCKED), baseline))
        self.assertFalse(is_known(at(self.known, BLOCKED), None))
        for other in (VALID, MISMATCH, NOT_FOUND):
            with self.subTest(detail=other.detail):
                self.assertFalse(is_known(at(self.known, other), baseline))

    def test_entry_matches_a_target_spelled_differently(self):
        baseline = parse_baseline("https://Example.TEST/known.pdf 2026-12-23 blocked\n")
        for spelling in (self.known, "HTTPS://EXAMPLE.test:443/known.pdf"):
            with self.subTest(spelling=spelling):
                results = [at(spelling, BLOCKED)]
                self.assertTrue(is_known(results[0], baseline))
                self.assertEqual(exit_code(results, True, baseline), 0)
                self.assertIn("(1 in the baseline)", report(results, True, baseline, TODAY))
        # The path stays case-sensitive.
        self.assertFalse(is_known(at("https://example.test/KNOWN.pdf", BLOCKED), baseline))
        recovered = report([at("HTTPS://EXAMPLE.test/known.pdf", VALID)], True, baseline, TODAY)
        self.assertIn("### Baseline entries to review", recovered)

    def test_unused_entries_are_those_no_input_url_matches(self):
        baseline = {**baseline_of(self.known), **baseline_of(self.new),
                    **baseline_of("https://example.test/landing")}
        unused = unused_entries(baseline, ["HTTPS://Example.test/known.pdf#page=2",
                                           "https://example.test/landing",
                                           "https://example.test/other.pdf"])
        self.assertEqual(unused, [baseline[self.new]])
        self.assertEqual(unused_entries(baseline, []), list(baseline.values()))
        self.assertEqual(unused_entries({}, [self.known]), [])

    def test_unused_entries_are_reported_without_failing(self):
        baseline = baseline_of(self.known, added=date(2026, 6, 1), reason="returned 403")
        rendered = report([VALID], True, baseline, TODAY, unused=list(baseline.values()))
        self.assertIn("### Baseline entries to review", rendered)
        self.assertIn(f"- `{self.known}`: not linked from any checked file; remove the entry "
                      "(added 2026-06-01: `returned 403`)", rendered)
        self.assertIn("Result: passed.", rendered)
        self.assertNotIn("not linked", report([VALID], True, baseline, TODAY))

    def test_unused_entry_url_cannot_inject_markup(self):
        hostile = BaselineEntry("https://example.test/a`b<c>|@octocat.pdf", TODAY, "blocked")
        line = next(l for l in report([VALID], True, {}, TODAY, unused=[hostile]).splitlines()
                    if l.startswith("- "))
        self.assertTrue(line.startswith("- `https://example.test/a%60b%3Cc%3E%7C@octocat.pdf`: "),
                        line)

    def test_baseline_covers_exact_urls_only(self):
        results = [at(self.known, BLOCKED), at(self.new, BLOCKED)]
        self.assertEqual(exit_code(results, True, baseline_of(self.known)), 1)
        self.assertEqual(exit_code(results, False, baseline_of(self.known)), 0)

    def test_baseline_never_excuses_a_broken_target(self):
        for broken in (MISMATCH, NOT_FOUND):
            for strict in (False, True):
                with self.subTest(detail=broken.detail, strict=strict):
                    self.assertEqual(exit_code([at(self.known, broken)], strict,
                                               baseline_of(self.known)), 1)

    def test_known_targets_are_counted_but_not_listed(self):
        rendered = report([VALID, at(self.known, BLOCKED), at(self.new, BLOCKED)], True,
                          baseline_of(self.known), TODAY)
        self.assertIn("1 verified, 0 broken, 2 unverifiable (1 in the baseline).", rendered)
        self.assertIn(f"- <{self.new}>: HTTP 403 (", rendered)
        self.assertNotIn(self.known, rendered)
        self.assertIn("Result: failed, with 1 unverifiable target not in the baseline.",
                      rendered)

    def test_only_known_targets_is_a_clean_strict_pass(self):
        rendered = report([VALID, at(self.known, BLOCKED)], True, baseline_of(self.known), TODAY)
        self.assertIn("1 unverifiable (1 in the baseline).", rendered)
        self.assertNotIn("###", rendered)
        self.assertIn("Result: passed.", rendered)

    def test_report_without_a_baseline_is_unchanged(self):
        rendered = report([at(self.new, BLOCKED)], True)
        self.assertIn("0 verified, 0 broken, 1 unverifiable.", rendered)
        self.assertIn("Result: failed, with 1 unverifiable target.", rendered)
        self.assertNotIn("baseline", rendered)

    def test_recovered_entry_is_suggested_for_removal_without_failing(self):
        baseline = baseline_of(self.known, added=date(2026, 6, 1), reason="returned 403")
        results = [at(self.known, VALID)]
        rendered = report(results, True, baseline, TODAY, ci=True)
        self.assertEqual(exit_code(results, True, baseline), 0)
        self.assertIn("### Baseline entries to review", rendered)
        self.assertIn(f"- <{self.known}>: now verified; remove the entry "
                      "(added 2026-06-01: `returned 403`)", rendered)
        self.assertIn("Result: passed.", rendered)

    def test_removal_waits_for_the_reachability_check(self):
        # Both checks read the baseline; an entry may still excuse the other one.
        results = [at(self.known, VALID)]
        baseline = baseline_of(self.known)
        unknown = report(results, True, baseline, TODAY, ci=True, still_failing=None)
        self.assertIn(f"- <{self.known}>: verified by this check; remove the entry if the "
                      "link reachability check reaches it too (", unknown)
        self.assertNotIn("now verified", unknown)
        # Spelled differently, as a README may spell it.
        failing = report(results, True, baseline, TODAY, ci=True,
                         still_failing=[self.known.replace("https://", "HTTPS://") + "#top"])
        self.assertNotIn("Baseline entries to review", failing)
        shouting = self.known.replace("https://", "HTTPS://")
        self.assertNotIn("Baseline entries to review",
                         report([at(shouting, VALID)], True, baseline, TODAY, ci=True,
                                still_failing=[self.known]))
        other = report(results, True, baseline, TODAY, ci=True, still_failing=[self.new])
        self.assertIn(f"- <{self.known}>: now verified; remove the entry (", other)

    def test_entry_the_reachability_check_needs_still_ages(self):
        old = TODAY - timedelta(days=BASELINE_MAX_AGE_DAYS + 1)
        rendered = report([at(self.known, VALID)], True, baseline_of(self.known, added=old),
                          TODAY, ci=True, still_failing=[self.known])
        self.assertIn(f"listed for more than {BASELINE_MAX_AGE_DAYS} days", rendered)
        self.assertNotIn("remove the entry", rendered)

    def test_recovery_outside_ci_does_not_advise_removal(self):
        # Entries exist because a link works from a desk but not from a runner.
        rendered = report([at(self.known, VALID)], True, baseline_of(self.known), TODAY)
        self.assertIn(f"- <{self.known}>: verified from this network; keep the entry unless "
                      "CI verifies it too (added 2026-12-23: `blocks automated clients`)",
                      rendered)
        self.assertNotIn("remove the entry", rendered)

    def test_broken_entry_is_listed_as_broken_and_for_removal(self):
        rendered = report([at(self.known, NOT_FOUND)], True, baseline_of(self.known), TODAY)
        broken, review = rendered.split("### Baseline entries to review")
        self.assertIn("### Broken", broken)
        self.assertIn(f"- <{self.known}>: HTTP 404 (", broken)
        self.assertIn(f"- <{self.known}>: now broken; replace the link and remove the entry "
                      "(added 2026-12-23: `blocks automated clients`)", review)

    def test_old_entries_are_flagged_for_a_recheck(self):
        limit = timedelta(days=BASELINE_MAX_AGE_DAYS)
        old, recent = "https://example.test/old.pdf", "https://example.test/recent.pdf"
        baseline = {**baseline_of(old, added=TODAY - limit - timedelta(days=1)),
                    **baseline_of(recent, added=TODAY - limit)}
        results = [at(old, BLOCKED), at(recent, BLOCKED)]
        rendered = report(results, True, baseline, TODAY)
        self.assertEqual(exit_code(results, True, baseline), 0)
        self.assertIn(f"- <{old}>: listed for more than {BASELINE_MAX_AGE_DAYS} days; "
                      "check it from another network (added 2025-12-22: "
                      "`blocks automated clients`)", rendered)
        self.assertNotIn(recent, rendered)

    def test_entries_for_unchecked_urls_are_ignored(self):
        rendered = report([VALID], True, baseline_of(self.known, added=date(2020, 1, 1)), TODAY)
        self.assertNotIn("baseline", rendered.lower())

    def test_reason_cannot_inject_markup(self):
        baseline = baseline_of(self.known, reason="see `x` <b>@octocat</b> [l](http://e.test) |")
        line = next(l for l in report([at(self.known, VALID)], True, baseline, TODAY).splitlines()
                    if l.startswith("- <"))
        reason = line.split("(added 2026-12-23: ", 1)[1]
        self.assertRegex(reason, r"^`[^`<>\[\]|@]*`\)$")
        self.assertIn("octocat", reason)


class BaselineCliTests(FixtureCase):
    def run_cli(self, baseline, *paths, flags=("--fail-on-unverifiable",), ci=None,
                unreachable=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            if unreachable is not None:
                (root / "unreachable.txt").write_text(unreachable, encoding="utf-8")
                flags = (*flags, "--reachability-failures", str(root / "unreachable.txt"))
            (root / "expected.txt").touch()
            (root / "baseline.txt").write_text(baseline, encoding="utf-8")
            (root / "targets.md").write_text(
                "".join(f"- <{self.base}{path}>\n" for path in paths), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("check_pdf_links.py")),
                 "--input", str(root / "targets.md"), "--expected-file",
                 str(root / "expected.txt"), "--report", str(root / "report.md"),
                 "--baseline", str(root / "baseline.txt"), *flags],
                capture_output=True, text=True,
                env={k: v for k, v in {**os.environ, "GITHUB_ACTIONS": ci}.items()
                     if v is not None})
            report_path = root / "report.md"
            return result, report_path.read_text(encoding="utf-8") if report_path.exists() else ""

    def entry(self, path):
        return f"{self.base}{path} {date.today().isoformat()} fixture refuses clients\n"

    def test_baselined_target_passes_the_strict_check(self):
        result, rendered = self.run_cli(self.entry("/forbidden.pdf"), "/valid.pdf",
                                        "/forbidden.pdf")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1 unverifiable (1 in the baseline).", rendered)
        self.assertIn("Result: passed.", rendered)

    def test_empty_baseline_still_fails_the_strict_check(self):
        result, rendered = self.run_cli("# no entries\n", "/valid.pdf", "/forbidden.pdf")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Result: failed, with 1 unverifiable target not in the baseline.",
                      rendered)

    def test_baselined_target_that_is_gone_fails(self):
        result, rendered = self.run_cli(self.entry("/gone.pdf"), "/gone.pdf")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("now broken; replace the link and remove the entry", rendered)

    def test_malformed_baseline_is_a_usage_error(self):
        result, rendered = self.run_cli("not-a-url 2026-12-23 reason\n", "/valid.pdf")
        self.assertEqual(result.returncode, 2)
        self.assertIn("line 1", result.stderr)
        self.assertEqual(rendered, "")
        self.assertEqual(HTTPFixture.requests, [])

    def test_removal_is_advised_only_on_github_actions(self):
        baseline = self.entry("/valid.pdf")
        for ci, advice in (("true", "verified by this check; remove the entry if"),
                           (None, "verified from this network; keep the entry"),
                           ("false", "verified from this network; keep the entry")):
            with self.subTest(ci=ci):
                result, rendered = self.run_cli(baseline, "/valid.pdf", ci=ci)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(advice, rendered)

    def test_reachability_failures_decide_the_removal_advice(self):
        baseline = self.entry("/valid.pdf")
        result, rendered = self.run_cli(baseline, "/valid.pdf", ci="true", unreachable="")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("now verified; remove the entry", rendered)
        result, rendered = self.run_cli(baseline, "/valid.pdf", ci="true",
                                        unreachable=f"{self.base}/valid.pdf\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("remove the entry", rendered)
        self.assertIn("Result: passed.", rendered)

    def test_unused_entries_are_reported_and_not_probed(self):
        baseline = self.entry("/forbidden.pdf") + self.entry("/gone.pdf")
        result, rendered = self.run_cli(
            baseline, "/valid.pdf", "/forbidden.pdf",
            flags=("--fail-on-unverifiable", "--report-unused-baseline"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(r[0] for r in HTTPFixture.requests),
                         ["/forbidden.pdf", "/valid.pdf"])
        self.assertIn(f"- `{self.base}/gone.pdf`: not linked from any checked file", rendered)
        self.assertNotIn(f"`{self.base}/forbidden.pdf`", rendered)
        result, rendered = self.run_cli(baseline, "/valid.pdf", "/forbidden.pdf")
        self.assertNotIn("not linked", rendered)
        # Probing every entry does not make an unlinked one count as linked.
        result, rendered = self.run_cli(
            baseline, "/valid.pdf", "/forbidden.pdf",
            flags=("--report-unused-baseline", "--include-baseline"))
        self.assertIn(f"- `{self.base}/gone.pdf`: not linked from any checked file", rendered)

    def test_baseline_entries_are_checked_only_on_request(self):
        baseline = self.entry("/forbidden.pdf") + self.entry("/landing")
        result, rendered = self.run_cli(baseline, "/valid.pdf")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([r[0] for r in HTTPFixture.requests], ["/valid.pdf"])
        HTTPFixture.requests.clear()
        result, rendered = self.run_cli(baseline, "/valid.pdf",
                                        flags=("--fail-on-unverifiable", "--include-baseline"))
        self.assertEqual(result.returncode, 0, result.stderr)
        # /landing is not an expected PDF, so it is not this checker's to probe.
        self.assertEqual(sorted(r[0] for r in HTTPFixture.requests),
                         ["/forbidden.pdf", "/valid.pdf"])
        self.assertIn("Checked 2 expected PDF targets", rendered)


class AuditReportTests(unittest.TestCase):
    run_url = "https://example.test/actions/runs/123"
    lychee = "## Summary\n\nLink summary\n\n## Errors per input\n"
    pdf = "## PDF signature check\n\nPDF summary\n\n### Format mismatches\n"

    def test_both_summaries_survive_large_reports(self):
        # Use multibyte text to exercise the UTF-8 byte limit.
        rendered = combine_reports(self.lychee + "- ☃ link failed\n" * 5000,
                                   self.pdf + "- ☃ PDF failed\n" * 5000, self.run_url)
        self.assertIn("Link summary", rendered)
        self.assertIn("PDF summary", rendered)
        self.assertEqual(rendered.count("Report truncated;"), 2)
        self.assertLessEqual(len(rendered.split("\n\n[Full workflow output]")[0].encode("utf-8")),
                             REPORT_LIMIT)
        self.assertIn(self.run_url, rendered)

    def test_short_report_receives_space_when_other_is_large(self):
        rendered = combine_reports(self.lychee + "- link failed\n" * 8000,
                                   self.pdf + "- important PDF failure", self.run_url)
        self.assertIn("- important PDF failure", rendered)
        self.assertEqual(rendered.count("Report truncated;"), 1)

    def test_pdf_only_and_missing_reports(self):
        rendered = combine_reports(None, self.pdf, self.run_url)
        self.assertIn("PDF summary", rendered)
        self.assertNotIn("Link summary", rendered)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            missing = root / "missing.md"
            self.assertIn("Check failed before producing a report",
                          read_report(missing, "PDF signature check"))
            missing.touch()
            self.assertIn("Check failed before producing a report",
                          read_report(missing, "PDF signature check"))
            pdf = root / "pdf.md"
            pdf.write_text(self.pdf + "- important PDF failure", encoding="utf-8")
            issue = root / "lychee" / "issue.md"
            result = subprocess.run([
                sys.executable, str(Path(__file__).with_name("prepare_link_report.py")),
                "--pdf-report", str(pdf), "--run-url", self.run_url, "--output", str(issue),
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("- important PDF failure", issue.read_text(encoding="utf-8"))

    def test_pdf_diagnostics_survive_in_audit_issue(self):
        results = [Result(f"https://example.test/{n}.pdf", "mismatch",
                          "response does not begin with %PDF-",
                          final_url=f"https://example.test/landing/{n}", redirects=1,
                          http_status=200, content_type="text/html", signature="absent",
                          history=("response does not begin with %PDF-",) * 3)
                   for n in range(2000)]
        diagnostics = ("(final URL: `https://example.test/landing/0` after 1 redirect; "
                       "HTTP status: 200; Content-Type: `text/html`; signature: absent; "
                       "attempts: 3, all identical)")
        rendered = combine_reports(self.lychee + "- link failed\n" * 8000,
                                   report(results), self.run_url)
        self.assertIn(f"- <https://example.test/0.pdf>: response does not begin with %PDF- "
                      f"{diagnostics}", rendered)
        # Truncation drops whole failures; it never separates a URL from its diagnostics.
        self.assertEqual(rendered.count("Report truncated;"), 2)
        failures = [l for l in rendered.splitlines() if l.startswith("- <")]
        self.assertGreater(len(failures), 10)
        for line in failures:
            self.assertTrue(line.endswith("attempts: 3, all identical)"), line)


if __name__ == "__main__":
    unittest.main()
