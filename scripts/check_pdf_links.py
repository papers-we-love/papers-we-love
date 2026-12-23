"""Check the signature of expected remote PDFs without parsing the documents."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import http.client
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urldefrag, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


SIGNATURE = b"%PDF-"
REDIRECTS = {301, 302, 303, 307, 308}
MAX_REDIRECTS = 5
TIMEOUT = 10
WORKERS = 8


@dataclass(frozen=True)
class Result:
    url: str
    status: str
    detail: str


def is_http_url(url):
    try:
        parts = urlsplit(url)
        return (parts.scheme in {"http", "https"} and bool(parts.hostname)
                and parts.username is None and parts.password is None)
    except ValueError:
        return False


def read_targets(path):
    """Read Lychee's one-URI-per-line dump or our generated Markdown autolinks."""
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            if line.startswith("- <") and line.endswith(">"):
                line = line[3:-1]
            yield line


def is_expected_pdf(url):
    parts = urlsplit(url)
    host = parts.hostname
    path = unquote(parts.path)
    query = parse_qs(parts.query)
    # GitHub's blob URLs are intentional HTML viewers, including many of our
    # :scroll: entries. Raw URLs (including ?raw=true) are still direct PDFs.
    segments = path.split("/")
    if host in {"github.com", "www.github.com"} and len(segments) >= 5 and segments[3] == "blob":
        if "true" not in query.get("raw", []):
            return False
    if path.lower().endswith(".pdf"):
        return True
    # Recognize unambiguous direct-download routes already used in the repo;
    # do not infer PDF intent from arbitrary query strings or abstract URLs.
    if host in {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}:
        return bool(re.fullmatch(
            r"/pdf/(?:[0-9]{4}\.[0-9]{4,5}|[a-zA-Z][a-zA-Z0-9.-]*/[0-9]{7})(?:v[0-9]+)?/?",
            path,
        ))
    return (host == "citeseerx.ist.psu.edu" and path == "/viewdoc/download"
            and "pdf" in query.get("type", []))


def pdf_targets(urls, explicit=(), include_explicit=False):
    """Select expected direct PDFs, plus explicitly declared PDF targets.

    Ignore fragments (not sent to the server), but preserve distinct queries.
    Extensionless landing pages and query values merely containing '.pdf'
    do not imply that the returned representation must be a PDF.
    """
    expected = {urldefrag(url).url for url in explicit if is_http_url(url)}
    targets = set(expected) if include_explicit else set()
    for url in urls:
        if not is_http_url(url):
            continue
        url = urldefrag(url).url
        if url in expected or is_expected_pdf(url):
            targets.add(url)
    return sorted(targets)


class NoRedirect(HTTPRedirectHandler):
    # urllib's default redirect handler drains the response body before
    # following Location. Return the 3xx as HTTPError so we can close it
    # immediately, without reading potentially large intermediate bodies.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def probe(url, timeout=TIMEOUT, opener=None):
    """Return a valid/mismatch/unavailable result for one bounded probe."""
    opener = opener or build_opener(ProxyHandler({}), NoRedirect())
    current = url
    use_range = True
    redirects = 0

    while True:
        if not is_http_url(current):
            return Result(url, "unavailable", "non-HTTP(S) or credentialed URL")
        headers = {
            "Accept-Encoding": "identity",
            "User-Agent": "PapersWeLove-PDF-Link-Check/1.0",
        }
        if use_range:
            headers["Range"] = "bytes=0-4"
        try:
            with opener.open(Request(current, headers=headers), timeout=timeout) as response:
                if response.status not in (200, 206):
                    return Result(url, "unavailable", f"unexpected HTTP {response.status}")
                if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                    return Result(url, "unavailable", "server returned encoded content")
                if response.status == 206:
                    content_range = response.headers.get("Content-Range", "")
                    match = re.fullmatch(r"bytes 0-([0-9]+)/(?:([0-9]+)|\*)", content_range)
                    if not match:
                        return Result(url, "unavailable", "invalid or nonzero-start Content-Range")
                    end = int(match[1])
                    if match[2] is not None and end >= int(match[2]):
                        return Result(url, "unavailable", "invalid Content-Range")
                    if end < len(SIGNATURE) - 1:
                        return Result(url, "unavailable", "partial response does not cover PDF signature")
                # A 200 response may ignore Range. Read just the signature,
                # then close the response; never parse or save the document.
                prefix = response.read(len(SIGNATURE))
                if prefix == SIGNATURE:
                    return Result(url, "valid", "PDF signature")
                if len(prefix) < len(SIGNATURE):
                    # HTTPResponse.read(n) can return fewer than n bytes on
                    # premature EOF without raising IncompleteRead. Retry
                    # if the server promised more bytes than it delivered.
                    length = response.headers.get("Content-Length")
                    if response.status == 206 or (length is not None and int(length) > len(prefix)):
                        return Result(url, "unavailable", "response ended before signature could be verified")
                return Result(url, "mismatch", "response does not begin with %PDF-")
        except HTTPError as error:
            code = error.code
            location = error.headers.get("Location")
            error.close()
            if code in REDIRECTS and location:
                if redirects >= MAX_REDIRECTS:
                    return Result(url, "unavailable", "too many redirects")
                try:
                    current = urljoin(current, location)
                except ValueError:
                    return Result(url, "unavailable", "invalid redirect URL")
                redirects += 1
                continue
            if code == 416 and use_range:
                # Some origins reject byte ranges, even though a normal GET
                # works. The fallback still reads only five bytes.
                use_range = False
                continue
            return Result(url, "unavailable", f"HTTP {code}")
        except (URLError, OSError, http.client.HTTPException, ValueError) as error:
            return Result(url, "unavailable", type(error).__name__)


def check(url):
    # Retry connectivity failures once, but never retry verified non-PDF data.
    result = probe(url)
    if result.status == "unavailable":
        time.sleep(0.25)
        result = probe(url)
    return result


def report(results):
    counts = {status: sum(r.status == status for r in results)
              for status in ("valid", "mismatch", "unavailable")}
    lines = [
        "## PDF signature check",
        "",
        f"Checked {len(results)} expected PDF targets: "
        f"{counts['valid']} verified, {counts['mismatch']} format mismatches, "
        f"{counts['unavailable']} unavailable.",
        "",
    ]
    for status, title in (("mismatch", "Format mismatches"),
                          ("unavailable", "Could not verify")):
        failures = [r for r in results if r.status == status]
        if failures:
            lines.extend([f"### {title}", ""])
            for r in failures:
                # Only fixed diagnostic strings and HTTP status codes are
                # included; never place remotely supplied body text in CI logs.
                lines.append(f"- <{r.url}>: {r.detail}")
            lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--expected-file", required=True, type=Path)
    parser.add_argument("--include-expected", action="store_true",
                        help="also check declared targets when their list changes")
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    explicit = list(read_targets(args.expected_file))
    if any(not is_http_url(url) for url in explicit):
        parser.error("expected-file entries must be HTTP(S) URLs without userinfo")
    targets = pdf_targets(read_targets(args.input), explicit, args.include_expected)
    with ThreadPoolExecutor(max_workers=WORKERS) as workers:
        results = list(workers.map(check, targets))
    rendered = report(results)
    args.report.write_text(rendered, encoding="utf-8")
    print(rendered)
    # Unlike Lychee, success requires a verified prefix, not just a response.
    return 1 if any(r.status != "valid" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
