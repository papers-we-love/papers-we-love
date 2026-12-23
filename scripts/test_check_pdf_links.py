"""Offline tests; the HTTP fixture serves synthetic bytes, not real PDFs."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from check_pdf_links import MAX_REDIRECTS, Result, check, pdf_targets, probe, read_targets, report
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

    def log_message(self, *args):
        pass

    def do_GET(self):
        request_range = self.headers.get("Range")
        self.requests.append((self.path, request_range, self.headers.get("Accept-Encoding")))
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
        if self.path == "/missing.pdf":
            self.send_error(404)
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
        if self.path == "/html.pdf":
            body, content_type = b"<html>Not a PDF</html>", "application/pdf"
        elif self.path == "/short.pdf":
            body, content_type = b"%PDF", "application/pdf"
        else:
            body, content_type = b"%PDF-1.7\nsynthetic contents\n", "application/octet-stream"
        # /ignore.pdf and /range-rejected.pdf deliberately ignore Range.
        if request_range and self.path not in ("/ignore.pdf", "/html.pdf", "/short.pdf"):
            self.send_response(206)
            self.send_header("Content-Range", f"bytes 0-4/{len(body)}")
            body = body[:5]
        else:
            self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # The client never needs the rest of a response.


class ProbeTests(unittest.TestCase):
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
            self.assertIn("2 verified, 0 format mismatches", report_path.read_text())
            targets.write_text(f"- <{self.base}/redirect-to-html.pdf>\n", encoding="utf-8")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("1 verified, 1 format mismatches", report_path.read_text())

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


class ReportTests(unittest.TestCase):
    def test_retry_unavailable_but_not_mismatch(self):
        url = "https://example.test/a.pdf"
        unavailable = Result(url, "unavailable", "HTTP 503")
        valid = Result(url, "valid", "PDF signature")
        mismatch = Result(url, "mismatch", "response does not begin with %PDF-")
        with patch("check_pdf_links.probe", side_effect=[unavailable, valid]) as call, \
                patch("check_pdf_links.time.sleep"):
            self.assertEqual(check(url), valid)
            self.assertEqual(call.call_count, 2)
        with patch("check_pdf_links.probe", return_value=mismatch) as call:
            self.assertEqual(check(url), mismatch)
            self.assertEqual(call.call_count, 1)

    def test_distinct_failure_classes(self):
        rendered = report([
            Result("https://example.test/valid.pdf", "valid", "PDF signature"),
            Result("https://example.test/html.pdf", "mismatch", "response does not begin with %PDF-"),
            Result("https://example.test/down.pdf", "unavailable", "HTTP 503"),
        ])
        self.assertIn("1 verified, 1 format mismatches, 1 unavailable", rendered)
        self.assertIn("### Format mismatches", rendered)
        self.assertIn("### Could not verify", rendered)
        self.assertNotIn("valid.pdf", rendered)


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

    def test_lychee_redirect_details_are_not_included(self):
        rendered = combine_reports(self.lychee + "\n## Redirects per input\nredirect details",
                                   None, self.run_url)
        self.assertIn("Link summary", rendered)
        self.assertNotIn("redirect details", rendered)


if __name__ == "__main__":
    unittest.main()
