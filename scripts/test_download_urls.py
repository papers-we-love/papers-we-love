"""Exercise the downloader against local HTTP fixtures, never external hosts."""

from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest


DOWNLOAD_SH = Path(__file__).resolve().with_name("download.sh")


class DownloadURLsTest(unittest.TestCase):
    def test_single_and_multiple_markdown_files(self):
        requests = []
        payload = b"%PDF-1.4\n% test fixture\n"

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                if self.path not in ("/one.pdf", "/two.pdf"):
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}"
                for multiple in (False, True):
                    with self.subTest(multiple_markdown_files=multiple):
                        with tempfile.TemporaryDirectory(prefix="pwl-download-") as tmp:
                            topic = Path(tmp) / "topic with spaces"
                            topic.mkdir()
                            first = f"[One]({base}/one.pdf)\n"
                            second = f"[Two]({base}/two.pdf)\n"
                            if multiple:
                                (topic / "README.md").write_text(first, encoding="utf-8")
                                (topic / "other notes.md").write_text(second, encoding="utf-8")
                            else:
                                (topic / "README.md").write_text(first + second, encoding="utf-8")

                            requests.clear()
                            command = ["bash", str(DOWNLOAD_SH), str(topic)]
                            subprocess.run(command, check=True, timeout=30)
                            self.assertEqual(Counter(requests), Counter(["/one.pdf", "/two.pdf"]))
                            for name in ("one.pdf", "two.pdf"):
                                self.assertEqual((topic / name).read_bytes(), payload)

                            requests.clear()
                            subprocess.run(command, check=True, timeout=30)
                            self.assertEqual(requests, [])
                            self.assertEqual(
                                sorted(p.name for p in topic.glob("*.pdf")),
                                ["one.pdf", "two.pdf"],
                            )
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
