"""Classify the failures in Lychee's JSON report as broken or unverifiable.

Lychee fails a run for any link it cannot reach. This reads its report
(`lychee --format json`, tested with 0.24.2) and applies the verdicts and
the baseline of check_pdf_links.py, so that a host refusing automated
clients is told apart from a dead link.
"""

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re

from check_pdf_links import (BROKEN_HTTP, baseline_entry, baseline_review, count, display_text,
                             display_url, is_http_url, parse_baseline, pdf_targets,
                             read_targets)


MAX_LOCATIONS = 3
# GitHub shows at most ten warnings for a step.
MAX_ANNOTATIONS = 9
# Characters that would end an autolink or start other Markdown.
UNSAFE_IN_AUTOLINK = re.compile(r"[\s<>`|\\]")


@dataclass(frozen=True)
class Failure:
    """A link Lychee could not confirm.

    `detail` is ready to render: a fixed string, or text from the report as
    a code span. `locations` are (source file, line) pairs as Lychee names
    them, sorted.
    """
    url: str
    detail: str
    code: int | None = None
    locations: tuple = ()


def entries(data, name):
    """Yield (source, entry) from one of the report's maps, validating shape."""
    mapping = data.get(name) if isinstance(data, dict) else None
    if not isinstance(mapping, dict):
        raise ValueError(f"report has no {name}")
    for source, items in mapping.items():
        if not isinstance(items, list):
            raise ValueError(f"{name} entries are not a list")
        for item in items:
            status = item.get("status") if isinstance(item, dict) else None
            if not isinstance(status, dict) or not isinstance(item.get("url"), str):
                raise ValueError(f"{name} entry lacks a url or status")
            yield source, item


def failures(data):
    """Unique failing links of a Lychee report, sorted by URL.

    Raises ValueError if the report is not shaped as expected, including a
    failure count without the failures themselves: a format this does not
    understand must not pass as a clean run.
    """
    found = {}
    for name in ("error_map", "timeout_map"):
        listed = 0
        for source, item in entries(data, name):
            listed += 1
            status = item["status"]
            code = status.get("code")
            if code is not None and (isinstance(code, bool) or not isinstance(code, int)):
                raise ValueError(f"{name} entry has a non-numeric status code")
            if name == "timeout_map":
                detail = "timeout"
            elif code is not None:
                detail = f"HTTP {code}"
            else:
                detail = display_text(str(status.get("details") or status.get("text") or "error"))
            span = item.get("span")
            line = span.get("line") if isinstance(span, dict) else None
            url = item["url"]
            previous = found.get(url)
            locations = (previous.locations if previous else ()) + (
                (str(source), line if isinstance(line, int) else 0),)
            # A block or timeout at one location must not hide a definite failure.
            if previous and (previous.code in BROKEN_HTTP or code not in BROKEN_HTTP):
                detail, code = previous.detail, previous.code
            found[url] = Failure(url, detail, code, locations)
        counted = data.get("errors" if name == "error_map" else "timeouts", 0)
        if counted and not listed:
            raise ValueError(f"report counts {name[:-4]}s but {name} is empty")
    return [Failure(f.url, f.detail, f.code, tuple(sorted(set(f.locations))))
            for _, f in sorted(found.items())]


def verified_urls(data):
    """Links Lychee reached. Its report lists them only when run with --verbose."""
    if not isinstance(data.get("success_map"), dict):
        return set()
    return {item["url"] for _, item in entries(data, "success_map")}


def verdict(failure):
    """Classify a failure as "broken" or "unverifiable".

    As in check_pdf_links.verdict(): HTTP 404 and 410 are definite answers.
    So is any failure of a link that is not a remote HTTP(S) URL, such as a
    missing file of this repository. Everything else may be a bot block or
    an outage.
    """
    if failure.code in BROKEN_HTTP or not is_http_url(failure.url):
        return "broken"
    return "unverifiable"


def is_listed(failure, baseline):
    """Whether the baseline lists the link. It excuses unverifiable links only."""
    return baseline_entry(failure.url, baseline) is not None


def exit_code(found, fail_on_unverifiable=False, baseline=None):
    """1 if any link is broken or, when asked, unverifiable and not in
    `baseline`; otherwise 0."""
    for failure in found:
        if verdict(failure) == "broken" or (fail_on_unverifiable
                                            and not is_listed(failure, baseline)):
            return 1
    return 0


def annotations(found, baseline, limit=MAX_ANNOTATIONS):
    """GitHub Actions warning commands for unverifiable links outside `baseline`.

    A check that only warns about these links stays green; the warnings put
    them on the run and the pull request. At most `limit` links are named.
    """
    def command(title, message):
        # The runner decodes these three escapes, and reads a command only at
        # the start of a line.
        for raw, escaped in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A")):
            message = message.replace(raw, escaped)
        return f"::warning title={title}::{message}"

    new = [f for f in found if verdict(f) == "unverifiable" and not is_listed(f, baseline)]
    lines = [command("Unverifiable link",
                     f"{display_url(f.url)} could not be verified ({f.detail}). "
                     "Check that it opens in a browser.") for f in new[:limit]]
    if len(new) > limit:
        lines.append(command("Unverifiable links",
                             f"{count(len(new) - limit, 'more link')} could not be verified; "
                             "see the job summary."))
    return lines


def display_link(url):
    if is_http_url(url) and not UNSAFE_IN_AUTOLINK.search(url):
        return f"<{url}>"
    return f"`{display_url(url)}`"


def display_locations(locations):
    """Where the link is, or "" for a generated input whose path says nothing."""
    shown = [f"{display_text(f'{source}:{line}' if line else source)}"
             for source, line in locations
             if not PurePosixPath(source).is_absolute() and not PureWindowsPath(source).is_absolute()]
    if not shown:
        return ""
    text = ", ".join(shown[:MAX_LOCATIONS])
    if len(shown) > MAX_LOCATIONS:
        text += f" and {len(shown) - MAX_LOCATIONS} more"
    return f" ({text})"


def total(data, name):
    value = data.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"report has no {name} count")
    return value


def report(data, fail_on_unverifiable=False, baseline=None, today=None, ci=False,
           expected_pdfs=()):
    """Render the Markdown summary of a Lychee report.

    `fail_on_unverifiable` and `baseline` as for exit_code(); `today` and
    `ci` as for check_pdf_links.baseline_review(). Baseline entries for
    expected PDFs (see check_pdf_links.pdf_targets(); `expected_pdfs` are the
    declared ones) are not reviewed here: the PDF check does that from the
    document's signature.
    """
    found = failures(data)
    broken = [f for f in found if verdict(f) == "broken"]
    unverifiable = [f for f in found if verdict(f) == "unverifiable"]
    new = [f for f in unverifiable if not is_listed(f, baseline)]
    known = len(unverifiable) - len(new)
    verdicts = f"{len(broken)} broken, {len(unverifiable)} unverifiable"
    # Lychee counts checks across source files, but verdicts are per URL.
    failed_checks = total(data, "errors") + total(data, "timeouts")
    if failed_checks > len(found):
        listed = f", {known} in the baseline" if known else ""
        verdicts = f"{failed_checks} failed across {count(len(found), 'URL')} ({verdicts}{listed})"
    elif known:
        verdicts += f" ({known} in the baseline)"
    lines = [
        "## Link reachability check",
        "",
        f"Checked {total(data, 'total')} links: {total(data, 'successful')} reachable, "
        f"{verdicts}, {total(data, 'excludes')} excluded.",
        "",
    ]
    for group, title, note in (
            (broken, "Broken",
             "The link is gone: HTTP 404 or 410, or a missing file. Replace these links."),
            (new, "Unverifiable",
             "No definite answer: blocked, timed out or failing. The link may still "
             "work in a browser.")):
        if group:
            lines.extend([f"### {title}", "", note, ""])
            lines.extend(f"- {display_link(f.url)}: {f.detail}{display_locations(f.locations)}"
                         for f in group)
            lines.append("")
    outcomes = [(f.url, verdict(f)) for f in found]
    outcomes += [(url, "verified") for url in sorted(verified_urls(data))]
    review = baseline_review(
        [(url, outcome) for url, outcome in outcomes if not pdf_targets([url], expected_pdfs)],
        baseline, today, ci=ci)
    if review:
        lines.extend(["### Baseline entries to review", "", *review, ""])
    failed = exit_code(found, fail_on_unverifiable, baseline)
    causes = [count(len(broken), "broken link")] if broken else []
    if new and (fail_on_unverifiable or not failed):
        causes.append(count(len(new), "unverifiable link")
                      + ("" if baseline is None else " not in the baseline"))
    outcome = "failed" if failed else "passed"
    lines.extend([f"Result: {outcome}{', with ' + ' and '.join(causes) if causes else ''}.", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", required=True, type=Path,
                        help="report written by lychee --format json")
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--baseline", type=Path,
                        help="file of targets known to be unverifiable from CI")
    parser.add_argument("--expected-file", type=Path,
                        help="declared PDF targets, whose baseline entries the PDF check reviews")
    parser.add_argument("--fail-on-unverifiable", action="store_true",
                        help="also fail when a link gives no definite answer")
    parser.add_argument("--failures-output", type=Path,
                        help="write every failing URL here, one per line, for "
                             "check_pdf_links.py --reachability-failures")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
        baseline = (None if args.baseline is None
                    else parse_baseline(args.baseline.read_text(encoding="utf-8")))
        expected = [] if args.expected_file is None else list(read_targets(args.expected_file))
        rendered = report(data, args.fail_on_unverifiable, baseline,
                          datetime.now(timezone.utc).date(),
                          ci=os.environ.get("GITHUB_ACTIONS") == "true",
                          expected_pdfs=expected)
    except (OSError, ValueError) as error:
        # json.JSONDecodeError is a ValueError; its message quotes no input.
        parser.error(f"cannot use the Lychee report or baseline: {type(error).__name__}: "
                     f"{str(error)[:200]}")
    found = failures(data)
    args.report.write_text(rendered, encoding="utf-8")
    if args.failures_output is not None:
        args.failures_output.write_text("".join(f"{f.url}\n" for f in found), encoding="utf-8")
    print(rendered)
    if os.environ.get("GITHUB_ACTIONS") == "true" and not args.fail_on_unverifiable:
        print("\n".join(annotations(found, baseline)))
    return exit_code(found, args.fail_on_unverifiable, baseline)


if __name__ == "__main__":
    raise SystemExit(main())
