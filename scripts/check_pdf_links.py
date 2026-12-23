"""Check the signature of expected remote PDFs without parsing the documents."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
import http.client
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import (parse_qs, quote, unquote, urldefrag, urljoin, urlsplit,
                          urlunsplit)
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


SIGNATURE = b"%PDF-"
REDIRECTS = {301, 302, 303, 307, 308}
MAX_REDIRECTS = 5
TIMEOUT = 10
WORKERS = 8
# Retry policy. A target costs at most MAX_ATTEMPTS probes and
# MAX_ATTEMPTS - 1 sleeps of at most MAX_RETRY_AFTER seconds each.
MAX_ATTEMPTS = 3
BACKOFF = 1  # seconds before the second attempt; doubles per attempt
MAX_RETRY_AFTER = 30
# HTTP statuses that describe a temporary condition rather than a dead URL.
TRANSIENT_HTTP = {408, 425, 429, 500, 502, 503, 504}
# HTTP statuses by which a server states that the document is not there.
# Every other error (403, 405, 5xx, ...) may be a bot block or an outage.
BROKEN_HTTP = {404, 410}
MAX_URL_DISPLAY = 300
MAX_HEADER_DISPLAY = 80
MAX_REASON_DISPLAY = 120
# Query parameters whose values are replaced before a redirect target is
# reported: signed CDN URLs carry short-lived credentials in them.
SENSITIVE_QUERY = re.compile(r"token|secret|sig|pass|pwd|auth|cred|session|key|jwt|policy",
                             re.IGNORECASE)


@dataclass(frozen=True)
class Result:
    """Outcome of checking one target.

    `status` is "valid", "mismatch" (a response arrived and is not a PDF) or
    "unavailable" (no response could be verified). `detail`, `signature` and
    `history` hold only fixed strings, HTTP status codes and exception class
    names. `final_url` and `content_type` are remotely supplied: render them
    only through display_url() and display_header().
    """
    url: str
    status: str
    detail: str
    final_url: str | None = None
    redirects: int = 0
    http_status: int | None = None
    content_type: str | None = None
    signature: str = "not checked"  # "present", "absent" or "not checked"
    transient: bool = False  # an unavailable result that a retry may resolve
    retry_after: float | None = None  # seconds requested by the server
    history: tuple = ()  # detail of each attempt, oldest first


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


def parse_retry_after(value, now):
    """Seconds requested by a Retry-After header, or None if absent/invalid.

    Accepts delay-seconds or an HTTP-date relative to `now` (aware datetime).
    """
    value = (value or "").strip()
    if re.fullmatch(r"[0-9]+", value):
        return int(value) if len(value) <= 9 else float("inf")
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - now).total_seconds())


def retry_delay(attempt, retry_after):
    """Seconds to wait after failed attempt number `attempt` (from 1).

    Exponential backoff, extended to the server's Retry-After when that is
    longer, and never more than MAX_RETRY_AFTER.
    """
    delay = BACKOFF * 2 ** (attempt - 1)
    if retry_after is not None:
        delay = max(delay, retry_after)
    return min(delay, MAX_RETRY_AFTER)


def probe(url, timeout=TIMEOUT, opener=None):
    """Return a valid/mismatch/unavailable result for one bounded probe."""
    opener = opener or build_opener(ProxyHandler({}), NoRedirect())
    current = url
    use_range = True
    redirects = 0

    def result(status, detail, headers=None, http_status=None, **fields):
        headers = headers if headers is not None else {}
        return Result(url, status, detail, final_url=current, redirects=redirects,
                      http_status=http_status, content_type=headers.get("Content-Type"),
                      retry_after=parse_retry_after(headers.get("Retry-After"),
                                                    datetime.now(timezone.utc)),
                      **fields)

    while True:
        if not is_http_url(current):
            return result("unavailable", "non-HTTP(S) or credentialed URL")
        headers = {
            "Accept-Encoding": "identity",
            "User-Agent": "PapersWeLove-PDF-Link-Check/1.0",
        }
        if use_range:
            headers["Range"] = "bytes=0-4"
        try:
            with opener.open(Request(current, headers=headers), timeout=timeout) as response:
                def unavailable(detail, transient=False):
                    return result("unavailable", detail, response.headers, response.status,
                                  transient=transient)

                if response.status not in (200, 206):
                    return unavailable(f"unexpected HTTP {response.status}")
                if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                    return unavailable("server returned encoded content")
                if response.status == 206:
                    content_range = response.headers.get("Content-Range", "")
                    match = re.fullmatch(r"bytes 0-([0-9]+)/(?:([0-9]+)|\*)", content_range)
                    if not match:
                        return unavailable("invalid or nonzero-start Content-Range")
                    end = int(match[1])
                    if match[2] is not None and end >= int(match[2]):
                        return unavailable("invalid Content-Range")
                    if end < len(SIGNATURE) - 1:
                        return unavailable("partial response does not cover PDF signature")
                # A 200 response may ignore Range. Read just the signature,
                # then close the response; never parse or save the document.
                prefix = response.read(len(SIGNATURE))
                if prefix == SIGNATURE:
                    return result("valid", "PDF signature", response.headers, response.status,
                                  signature="present")
                if len(prefix) < len(SIGNATURE):
                    # HTTPResponse.read(n) can return fewer than n bytes on
                    # premature EOF without raising IncompleteRead. Retry
                    # if the server promised more bytes than it delivered.
                    length = response.headers.get("Content-Length")
                    if response.status == 206 or (length is not None and int(length) > len(prefix)):
                        return unavailable("response ended before signature could be verified",
                                           transient=True)
                return result("mismatch", "response does not begin with %PDF-",
                              response.headers, response.status, signature="absent")
        except HTTPError as error:
            code = error.code
            error_headers = error.headers
            location = error_headers.get("Location")
            error.close()
            if code in REDIRECTS and location:
                if redirects >= MAX_REDIRECTS:
                    return result("unavailable", "too many redirects", error_headers, code)
                try:
                    target = urljoin(current, location)
                except ValueError:
                    return result("unavailable", "invalid redirect URL", error_headers, code)
                current = target
                redirects += 1
                continue
            if code == 416 and use_range:
                # Some origins reject byte ranges, even though a normal GET
                # works. The fallback still reads only five bytes.
                use_range = False
                continue
            return result("unavailable", f"HTTP {code}", error_headers, code,
                          transient=code in TRANSIENT_HTTP)
        except ValueError as error:
            # Malformed URL or header values: the same request fails the same way.
            return result("unavailable", type(error).__name__)
        except (URLError, OSError, http.client.HTTPException) as error:
            # Timeouts, resets and DNS or TLS failures.
            return result("unavailable", type(error).__name__, transient=True)


def should_retry(result):
    """Retry transient failures, and non-PDF responses in case they are a
    temporary page served with HTTP 200. Valid and permanent results are final."""
    return result.status == "mismatch" or (result.status == "unavailable" and result.transient)


def check(url, probe=probe, sleep=time.sleep):
    """Probe `url` up to MAX_ATTEMPTS times; return the last result with the
    detail of every attempt in `history`.

    A mismatch is only reported after the final attempt still returned a
    non-PDF response; `history` shows whether every attempt agreed.
    """
    history = []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        result = probe(url)
        history.append(result.detail)
        if attempt == MAX_ATTEMPTS or not should_retry(result):
            break
        sleep(retry_delay(attempt, result.retry_after))
    return replace(result, history=tuple(history))


# A baseline entry older than this is flagged for a check from another
# network: a host that refuses the runner looks the same once it is dead.
BASELINE_MAX_AGE_DAYS = 365


@dataclass(frozen=True)
class BaselineEntry:
    """A target known to be unverifiable from CI, and why."""
    url: str
    added: date
    reason: str


DEFAULT_PORTS = {"http": 80, "https": 443}


def normalize_url(url):
    """Spell `url` the way Lychee reports it, so that a URL copied from a
    README matches the extracted target.

    Lower-cases the scheme and host, drops a default port, userinfo and the
    fragment, and gives an empty path a slash. The path and query keep their
    case and encoding. Raises ValueError for an invalid port.
    """
    parts = urlsplit(urldefrag(url).url)
    scheme = parts.scheme  # urlsplit() lower-cases it, and the host
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    if parts.port not in (None, DEFAULT_PORTS.get(scheme)):
        host = f"{host}:{parts.port}"
    return urlunsplit((scheme, host, parts.path or "/", parts.query, ""))


def baseline_entry(url, baseline):
    """The entry of `baseline` that covers `url`, or None."""
    try:
        return (baseline or {}).get(normalize_url(url))
    except ValueError:
        return None


def unused_entries(baseline, urls):
    """Entries of `baseline` that none of `urls` refers to, in file order.

    Only meaningful when `urls` is every link of the collection.
    """
    used = {entry.url for entry in (baseline_entry(url, baseline) for url in urls)
            if entry is not None}
    return [entry for entry in baseline.values() if entry.url not in used]


def parse_baseline(text):
    """Parse baseline text into {normalized url: BaselineEntry}.

    Each entry is one line: URL, date added (YYYY-MM-DD) and a reason,
    separated by whitespace. Blank lines and lines starting with # are
    skipped. Keys and entry URLs are spelled as normalize_url() returns
    them; look entries up with baseline_entry(). Raises ValueError naming
    the line number, never the line's content.
    """
    entries = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        fields = line.split(None, 2)
        try:
            url = normalize_url(fields[0]) if is_http_url(fields[0]) else None
        except ValueError:
            url = None
        if url is None:
            raise ValueError(f"line {number}: URL must be HTTP(S) without userinfo")
        try:
            added = date.fromisoformat(fields[1])
        except (IndexError, ValueError):
            raise ValueError(f"line {number}: missing or invalid date (YYYY-MM-DD)") from None
        if len(fields) < 3:
            raise ValueError(f"line {number}: missing reason")
        if url in entries:
            raise ValueError(f"line {number}: duplicate URL")
        entries[url] = BaselineEntry(url, added, fields[2])
    return entries


def verdict(result):
    """Classify a result as "verified", "broken" or "unverifiable".

    Broken means the server gave a definite answer that is not the PDF: a
    non-PDF body, or a BROKEN_HTTP status. Unverifiable covers every result
    that may differ from another network or on another day.
    """
    if result.status == "valid":
        return "verified"
    if result.status == "mismatch" or result.http_status in BROKEN_HTTP:
        return "broken"
    return "unverifiable"


def is_known(result, baseline):
    """Whether `result` is unverifiable and `baseline` lists its URL.

    The baseline never covers a broken target.
    """
    return verdict(result) == "unverifiable" and baseline_entry(result.url, baseline) is not None


def exit_code(results, fail_on_unverifiable=False, baseline=None):
    """1 if any target is broken or, when asked, unverifiable and not in
    `baseline`; otherwise 0."""
    for result in results:
        outcome = verdict(result)
        if outcome == "broken" or (outcome == "unverifiable" and fail_on_unverifiable
                                   and not is_known(result, baseline)):
            return 1
    return 0


def display_url(url, limit=MAX_URL_DISPLAY):
    """Render a remotely supplied URL for a Markdown code span.

    Drops userinfo and the fragment, redacts values of SENSITIVE_QUERY
    parameters, percent-encodes everything outside a conservative URL
    alphabet (control characters, whitespace, backticks, Markdown and HTML
    punctuation, non-ASCII) and bounds the length.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return "invalid URL"
    pairs = []
    for pair in parts.query.split("&"):
        name, separator, value = pair.partition("=")
        if value and SENSITIVE_QUERY.search(unquote(name)):
            value = "REDACTED"
        pairs.append(name + separator + value)
    text = f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}{parts.path}"
    if parts.query:
        text += "?" + "&".join(pairs)
    text = quote(text, safe=":/?&=%+,;@[]~")
    return text if len(text) <= limit else text[:limit - 1] + "…"


def display_header(value, limit=MAX_HEADER_DISPLAY):
    """Render a remotely supplied header value as a code span, or "none"."""
    value = (value or "").strip()
    if not value:
        return "none"
    return "`" + re.sub(r"[^A-Za-z0-9.+/;=_ -]", "?", value[:limit]) + "`"


def display_text(value, limit=MAX_REASON_DISPLAY):
    """Render free text from the baseline file as a code span."""
    return "`" + re.sub(r"[^A-Za-z0-9.,:;+/=_()' -]", "?", value[:limit]) + "`"


def diagnostics(result):
    """One-line summary: final URL, HTTP status, Content-Type, signature, attempts."""
    if result.redirects and result.final_url is not None:
        plural = "" if result.redirects == 1 else "s"
        final = f"`{display_url(result.final_url)}` after {result.redirects} redirect{plural}"
    else:
        final = "unchanged"
    history = result.history or (result.detail,)
    attempts = str(len(history))
    if len(history) > 1:
        attempts += (", all identical" if len(set(history)) == 1
                     else f" ({'; '.join(history)})")
    status = "none" if result.http_status is None else int(result.http_status)
    return (f"final URL: {final}; HTTP status: {status}; "
            f"Content-Type: {display_header(result.content_type)}; "
            f"signature: {result.signature}; attempts: {attempts}")


def count(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


def baseline_review(outcomes, baseline, today, unused=(), ci=False, still_failing=()):
    """Report lines for baseline entries that no longer describe their target.

    `outcomes` are (url, "verified" | "broken" | "unverifiable") pairs. `ci`
    says whether the results come from the network the baseline
    describes. Elsewhere a listed link is expected to verify, so that is no
    reason to remove its entry.

    The baseline also serves the other link check. `still_failing` are the
    URLs that check could not confirm, whose entries are still needed, or
    None if its results are not known; removal is then advised only on
    condition.
    """
    needed = set()
    for url in still_failing or ():
        try:
            needed.add(normalize_url(url))
        except ValueError:
            pass
    def line(link, advice, entry):
        return (f"- {link}: {advice} "
                f"(added {entry.added.isoformat()}: {display_text(entry.reason)})")

    lines = []
    for url, outcome in outcomes:
        entry = baseline_entry(url, baseline)
        if entry is None:
            continue
        if outcome == "verified" and entry.url in needed:
            outcome = "unverifiable"
        if outcome == "verified":
            if not ci:
                advice = "verified from this network; keep the entry unless CI verifies it too"
            elif still_failing is None:
                advice = ("verified by this check; remove the entry if the link "
                          "reachability check reaches it too")
            else:
                advice = "now verified; remove the entry"
        elif outcome == "broken":
            advice = "now broken; replace the link and remove the entry"
        elif today is not None and (today - entry.added).days > BASELINE_MAX_AGE_DAYS:
            advice = (f"listed for more than {BASELINE_MAX_AGE_DAYS} days; "
                      "check it from another network")
        else:
            continue
        lines.append(line(f"<{url}>", advice, entry))
    for entry in unused:
        # Not a checked target, so its URL is rendered as text from a file.
        lines.append(line(f"`{display_url(entry.url)}`",
                          "not linked from any checked file; remove the entry", entry))
    return lines


def report(results, fail_on_unverifiable=False, baseline=None, today=None, unused=(),
           ci=False, still_failing=()):
    """Render the Markdown summary.

    `fail_on_unverifiable` and `baseline` as for exit_code(). Unverifiable
    targets in the baseline are counted, not listed. `today` (a date) enables
    the age check of baseline entries; `unused`, `ci` and `still_failing` as
    for baseline_review().
    """
    groups = {name: [r for r in results if verdict(r) == name]
              for name in ("verified", "broken", "unverifiable")}
    new = [r for r in groups["unverifiable"] if not is_known(r, baseline)]
    known = len(groups["unverifiable"]) - len(new)
    broken = len(groups["broken"])
    lines = [
        "## PDF signature check",
        "",
        f"Checked {len(results)} expected PDF targets: "
        f"{len(groups['verified'])} verified, {broken} broken, "
        f"{len(groups['unverifiable'])} unverifiable"
        f"{f' ({known} in the baseline)' if known else ''}.",
        "",
    ]
    for failures, title, note in (
            (groups["broken"], "Broken",
             "The server answered, and the answer is not the PDF. Replace these links."),
            (new, "Unverifiable",
             "No definite answer: blocked, timed out or failing. The link may still "
             "work in a browser.")):
        if failures:
            lines.extend([f"### {title}", "", note, ""])
            for r in failures:
                # One line per failure, so truncating a report never separates
                # a URL from its diagnostics. Remotely supplied fields pass
                # through display_url()/display_header(); body text is never
                # included.
                lines.append(f"- <{r.url}>: {r.detail} ({diagnostics(r)})")
            lines.append("")
    review = baseline_review([(r.url, verdict(r)) for r in results], baseline, today,
                             unused, ci, still_failing)
    if review:
        lines.extend(["### Baseline entries to review", "", *review, ""])
    failed = exit_code(results, fail_on_unverifiable, baseline)
    causes = [count(broken, "broken target")] if broken else []
    if new and (fail_on_unverifiable or not failed):
        causes.append(count(len(new), "unverifiable target")
                      + ("" if baseline is None else " not in the baseline"))
    outcome = "failed" if failed else "passed"
    lines.extend([f"Result: {outcome}{', with ' + ' and '.join(causes) if causes else ''}.", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--expected-file", required=True, type=Path)
    parser.add_argument("--include-expected", action="store_true",
                        help="also check declared targets when their list changes")
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--fail-on-unverifiable", action="store_true",
                        help="also fail when a target gives no definite answer")
    parser.add_argument("--baseline", type=Path,
                        help="file of targets known to be unverifiable from CI")
    parser.add_argument("--report-unused-baseline", action="store_true",
                        help="name baseline entries that no input link refers to; "
                             "only for an input holding every link")
    parser.add_argument("--include-baseline", action="store_true",
                        help="also check the expected PDFs listed in the baseline")
    parser.add_argument("--reachability-failures", type=Path,
                        help="URLs the link reachability check could not confirm, one per "
                             "line; their baseline entries are not suggested for removal")
    args = parser.parse_args()
    explicit = list(read_targets(args.expected_file))
    if any(not is_http_url(url) for url in explicit):
        parser.error("expected-file entries must be HTTP(S) URLs without userinfo")
    baseline = None
    if args.baseline is not None:
        try:
            baseline = parse_baseline(args.baseline.read_text(encoding="utf-8"))
        except ValueError as error:
            parser.error(f"{args.baseline}: {error}")
    linked = list(read_targets(args.input))
    urls = linked + list(baseline or {}) if args.include_baseline else linked
    targets = pdf_targets(urls, explicit, args.include_expected)
    with ThreadPoolExecutor(max_workers=WORKERS) as workers:
        results = list(workers.map(check, targets))
    unused = unused_entries(baseline or {}, linked) if args.report_unused_baseline else ()
    rendered = report(results, args.fail_on_unverifiable, baseline,
                      datetime.now(timezone.utc).date(), unused,
                      ci=os.environ.get("GITHUB_ACTIONS") == "true",
                      still_failing=(None if args.reachability_failures is None
                                     else list(read_targets(args.reachability_failures))))
    args.report.write_text(rendered, encoding="utf-8")
    print(rendered)
    return exit_code(results, args.fail_on_unverifiable, baseline)


if __name__ == "__main__":
    raise SystemExit(main())
