"""Combine failed link checks into a bounded audit issue body."""

import argparse
from pathlib import Path


REPORT_LIMIT = 60000
TRUNCATION = "\n\nReport truncated; see the full workflow output."


def byte_length(text):
    return len(text.encode("utf-8"))


def truncate(text, budget):
    if byte_length(text) <= budget:
        return text
    prefix = text.encode("utf-8")[:budget - byte_length(TRUNCATION)].decode("utf-8", errors="ignore")
    # Don't finish with half a URL or a broken Markdown table row.
    return prefix.rpartition("\n")[0].rstrip() + TRUNCATION


def combine_reports(lychee, pdf, run_url):
    """Reserve space for each failing check; lend spare space to the other."""
    sections = []
    if lychee is not None:
        sections.append(lychee.split("\n## Redirects per input", 1)[0].rstrip())
    if pdf is not None:
        sections.append(pdf.rstrip())
    if len(sections) == 2:
        # Reserve equal space initially, then give any unused space from a
        # short report to the other. Account for the separator as well.
        total = REPORT_LIMIT - 2
        half = total // 2
        budgets = [half + max(0, half - byte_length(sections[1])),
                   half + max(0, half - byte_length(sections[0]))]
    else:
        budgets = [REPORT_LIMIT]
    report = "\n\n".join(truncate(section, budget) for section, budget in zip(sections, budgets))
    return f"{report}\n\n[Full workflow output]({run_url})\n"


def read_report(path, title):
    if path is None:
        return None
    if path.is_file():
        content = path.read_text(encoding="utf-8")
        if content.strip():
            return content
    return f"## {title}\n\nCheck failed before producing a report; see workflow logs."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lychee-report", type=Path)
    parser.add_argument("--pdf-report", type=Path)
    parser.add_argument("--run-url", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.lychee_report is None and args.pdf_report is None:
        parser.error("at least one failed check report is required")
    rendered = combine_reports(read_report(args.lychee_report, "Link reachability check"),
                               read_report(args.pdf_report, "PDF signature check"), args.run_url)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rendered, encoding="utf-8")


if __name__ == "__main__":
    main()
