# Scripts

Scripts for working with repository content.

## Download Utility
A convenience script to download papers. This will scrape the README.md files for URLs containing links to pdfs and download them to their respective directories.

The download utility is idempotent and can be run multiple times safely. It
requires Wget and the standard `cksum` and `link` utilities. It publishes files
atomically without replacing existing files. It also downloads extensionless
arXiv PDF links and links listed in `scripts/pdf_link_targets.txt`, adding
`.pdf` to the local filename. Only links in the selected topics are fetched.

When different URL directories would produce the same filename in one topic,
the downloader prefixes each name with the `cksum` of its URL directory.
For example, the two `candea.pdf` papers in `crash_only` keep distinct names
even if you reorder the links. Any older, unprefixed copy is left untouched.

The comparison includes the scheme and host. Two links to the same paper
can therefore produce separate copies if one uses HTTP and the other HTTPS,
or if only one host includes `www.`. Use a consistent URL for each paper.
If Wget fails, the downloader warns on standard error and continues with
the remaining links.

### Usage
Open your favourite terminal and run:

```bash
$ ./scripts/download.sh
```


Optionally, to download specific topics specify their directories as arguments:

```bash
$ ./scripts/download.sh android concurrency
```

## PDF link verification

The Lychee workflow also checks the signatures of expected remote PDFs.
For pull requests and pushes, it reuses the new/modified link targets selected
by the changed-link checker. The scheduled and manually dispatched audit
checks the full Markdown corpus.

URLs whose decoded path ends in `.pdf` (case-insensitive), arXiv's
`/pdf/<paper-id>` routes, and CiteSeerX's `/viewdoc/download?…&type=pdf`
routes are expected to return PDF bytes. GitHub's `/blob/` viewer URLs are
checked only for reachability, unless they request raw content with
`?raw=true`. For other known direct PDF URLs, add the exact URL to
`scripts/pdf_link_targets.txt`, one per line. Do not list abstract or other
landing pages there. Editing this list triggers checks of all listed URLs;
the full audit includes them too. URL fragments are ignored and queries are
preserved.

The checker requests bytes 0–4 and reads only the first five response bytes,
even if a server ignores the Range header. It verifies the `%PDF-` signature
rather than relying on Content-Type or HTTP success alone. It follows at most
five redirects and uses a 10-second socket timeout. This is a signature
check, not a complete PDF validation or verification of the paper's identity.

### Verdicts

Every target gets one of three verdicts:

| Verdict | Meaning | Pull request / push | Audit |
|---|---|---|---|
| Verified | The response begins with `%PDF-`. | pass | pass |
| Broken | The server answered, and the answer is not the PDF: a non-PDF response, or HTTP 404 or 410. | fail | fail |
| Unverifiable | No definite answer: any other HTTP error (403, 405, 5xx, …), a timeout, or a network or TLS failure. | warn | fail |

An unverifiable target is often a host that refuses automated clients or
GitHub's runners while the link works in a browser, so it does not block a
pull request. It is listed in the workflow summary; open the link by hand
before merging. The scheduled audit passes `--fail-on-unverifiable`, so it
fails on these targets unless the baseline lists them. The manual previews
only warn. The audit issue preserves both the Lychee and PDF failure
summaries when truncating large reports.

### Baseline of unverifiable links

`scripts/link_baseline.txt` records links that CI cannot verify although
they work for readers. Both the PDF signature check and the link
reachability check (below) read it. Each entry is one line: the URL, the
date it was added and the reason.

```
https://example.org/paper.pdf 2026-12-23 returns 403 to GitHub runners; opens in a browser
```

- Open the link by hand before listing it. Prefer replacing a link with a
  copy that CI can verify.
- An entry covers one URL, not other links on the same host. Scheme and
  host match in any case and a default port is ignored; the path and query
  must match exactly, and `http` and `https` are different URLs.
- An entry only excuses an unverifiable result. A listed link that returns
  HTTP 404 or 410, or a non-PDF response, still fails every check.
- Listed targets that are still unverifiable are counted in the summary
  (`2 unverifiable (1 in the baseline)`) and not listed again.

The report's `### Baseline entries to review` section names entries that no
longer describe their target. These reminders do not fail a check:

- Now verified. On GitHub Actions the advice is to remove the entry. On any
  other network a listed link is expected to verify, so the advice is to
  keep it unless CI verifies it too.
- Now broken: replace the link and remove the entry.
- Listed for more than 365 days: check the link from another network, since
  a dead host can look like a blocked one.
- Not linked from any checked file: remove the entry. Only the audit and the
  `full` preview report this, because only they read every link. They do
  not probe such an entry, so a link that no README contains cannot fail
  the audit.

Editing the baseline checks every expected PDF it lists, so a pull request
that adds an entry shows that link's current state.
The file is malformed if a line lacks a field, has an invalid date or
repeats a URL; the checker then stops with a usage error before making any
request.

To see what the baseline hides, run the full check locally without
`--baseline` (see below); results from a home or office network often
differ from a runner's.

Each target gets at most three attempts. Transient failures are retried:
timeouts and other network errors, HTTP 408, 425, 429, 500, 502, 503 and
504, and transfers that end before the promised signature bytes arrive. A
non-PDF response is retried too, in case it is a temporary maintenance page
served with HTTP 200, and is only called broken if the last attempt is still
not a PDF. Other failures, such as HTTP 403/404 or a redirect loop, are
final after one attempt. The wait between attempts starts at one
second and doubles; a longer `Retry-After` is honored up to 30 seconds. The
result of the last attempt is the one reported.

### Reading a failure

Every broken or unverifiable target is one line in the workflow summary and
the audit issue, under `### Broken` or `### Unverifiable`. The summary ends
with a `Result:` line stating whether the check passed:

```
- <https://example.org/paper.pdf>: response does not begin with %PDF- (final URL: `https://example.org/landing` after 1 redirect; HTTP status: 200; Content-Type: `text/html`; signature: absent; attempts: 3, all identical)
```

- Broken, with `all identical` attempts: the URL now serves something else,
  typically a landing page, and needs replacing.
- Broken, with HTTP 404 or 410: the URL is obsolete and needs replacing.
- Unverifiable, with `attempts: 1`: a permanent refusal such as HTTP 403,
  usually bot protection. Check the link in a browser.
- Unverifiable, with several attempts ending in a timeout, HTTP 5xx or 429,
  or attempts that disagree (each is then listed): a transient problem.
  Re-run before replacing the link.

The final URL and Content-Type come from the remote server. They are shown
as code, with credentials removed, the values of token-like query
parameters replaced by `REDACTED`, unusual characters escaped and the
length bounded. Response bodies are never logged.

To test locally (no external requests):

```sh
python3 scripts/test_check_pdf_links.py
```

To check all expected PDFs using Lychee's extracted Markdown links:

```sh
lychee --dump --no-progress -- '**/*.md' > /tmp/pwl-links.txt
python3 scripts/check_pdf_links.py --input /tmp/pwl-links.txt \
  --expected-file scripts/pdf_link_targets.txt --include-expected \
  --report /tmp/pwl-pdf-report.md
```

Add `--baseline scripts/link_baseline.txt --report-unused-baseline
--fail-on-unverifiable` to run the audit's check. The verdict is your
network's, not a runner's: listed links that verify for you are reported as
"verified from this network", which is no reason to remove their entries.

```sh
python3 scripts/check_pdf_links.py --input /tmp/pwl-links.txt \
  --expected-file scripts/pdf_link_targets.txt --include-expected \
  --baseline scripts/link_baseline.txt --report-unused-baseline \
  --fail-on-unverifiable --report /tmp/pwl-pdf-report.md
```

### GitHub Actions preview

The `lychee` workflow can be dispatched manually on a selected branch.
Choose `smoke` to check representative topics or `full` to check the entire
collection, including explicitly declared PDF targets. Both previews use
read-only permissions and report results in the workflow summary; they
never create issues. The `audit` scope retains the regular issue-reporting
audit on the default branch and runs a read-only smoke test on other branches.

## Link reachability check

Lychee checks that every link in the Markdown files can be reached, and
that links to files in this repository resolve. Lychee itself fails for any
link it cannot reach, so the workflow has it write a JSON report and
`scripts/check_lychee_report.py` decides the outcome with the verdicts of
the PDF check:

| Verdict | Meaning | Pull request / push | Audit |
|---|---|---|---|
| Broken | HTTP 404 or 410, or a failing link that is not a remote HTTP(S) URL, such as a missing file of this repository. | fail | fail |
| Unverifiable | Any other HTTP error, a timeout, or a network or TLS failure. | warn | fail, unless the baseline lists the link |

Links in the baseline are counted in the summary and not listed. For audit
runs each failing link is followed by the files and lines that contain it.
The report's `### Baseline entries to review` section covers the listed
links that the PDF check does not: it leaves expected PDFs to that check,
which reads the document rather than the HTTP status.

Where unverifiable links only warn, the classifier also prints a GitHub
Actions warning for each one outside the baseline (the first nine by name),
so that they show on the run and the pull request although the check is
green. A link that never worked, such as a mistyped host name, looks the
same to the check as a host that blocks it: open such links in a browser
before merging.

Both checks share the baseline, so an entry may be needed by one of them
only. The audit passes Lychee's failing links to the PDF check
(`--failures-output`, `--reachability-failures`), which then does not
suggest removing an entry that Lychee still relies on. Without that list
the PDF check words its advice conditionally: "remove the entry if the
link reachability check reaches it too".

The classifier is written for the JSON of Lychee 0.24.2, the version the
workflow pins. If a report lacks the expected fields, or counts failures
that it does not list, the classifier stops with a usage error rather than
reporting a clean run. Check its tests against real output when changing
the pinned version.

To test locally (no external requests):

```sh
python3 scripts/test_check_lychee_report.py
```

To run the check as the audit does:

```sh
lychee --verbose --max-retries 4 --no-progress --format json \
  --output /tmp/pwl-lychee.json -- '**/*.md'
python3 scripts/check_lychee_report.py --input /tmp/pwl-lychee.json \
  --baseline scripts/link_baseline.txt --expected-file scripts/pdf_link_targets.txt \
  --fail-on-unverifiable --report /tmp/pwl-lychee-report.md \
  --failures-output /tmp/pwl-lychee-failures.txt
```

Lychee exits with status 2 when a link fails; that is expected, and the
classifier's exit status is the verdict.

## README format check

`lint_readmes.py` checks topic READMEs against
[the format](../.github/README_FORMAT.md). It reads only the repository: no
network.

```bash
python3 scripts/lint_readmes.py                    # every topic README
python3 scripts/lint_readmes.py --summary          # counts by finding code
python3 scripts/lint_readmes.py datastores/README.md
```

CI runs it over every topic README on each pull request and push to `main`,
together with `format_readmes.py --check`, and fails on any finding.

Each finding is printed as `path:line: code message`, and the exit status is 1
when there are any. Findings about the directory itself, such as a PDF with no
entry or a subdirectory that is not listed, are reported on line 1. With no
files named, a topic directory that has no README is reported too.

Run `python3 scripts/test_lint_readmes.py` after changing it.

### Formatter

`format_readmes.py` applies the mechanical parts of the format in place:
heading levels and spacing, bullet markers, blank lines, whitespace, and
entries wrapped over several lines. It also turns a bare `:scroll:` into a link
to the stored PDF when exactly one unlisted PDF in the directory has the
entry's title as its name.

```bash
python3 scripts/format_readmes.py                  # every topic README
python3 scripts/format_readmes.py --check          # write nothing; exit 1 if any would change
python3 scripts/format_readmes.py datastores/README.md
```

It removes no word or link and adds none, except a title taken from the
directory name when a README has no title. Authors, years, descriptions and
source URLs are not its job: run the linter afterwards to see what is left.

Run `python3 scripts/test_format_readmes.py` after changing it. Those tests
also format every README in the repository in memory and check that nothing
is lost and that a second run changes nothing.

### Filling in entries

`readme_entries.py` is for the part the formatter cannot do: authors, years,
descriptions and source URLs. It moves a README's entries to JSON, where they
are filled in, and writes the complete ones back in the format.

```bash
python3 scripts/readme_entries.py extract datastores/README.md --output entries.json
# fill in the null fields in entries.json
python3 scripts/readme_entries.py apply datastores/README.md entries.json
```

`extract` reads what it can from each line, such as a year in the title or
`by Authors (Year)`, and leaves the rest `null`. Text it could not place is in
`text`, and nested bullets under an entry are in `notes`. It also lists bullets
that are not entries (`unparsed`) and PDFs with no entry (`unlisted_pdfs`).

`extract` can also fill authors and years from two metadata sources:

```bash
python3 scripts/readme_entries.py extract datastores/README.md --output entries.json \
    --seed-json ../papers-we-love.github.io/data/json/papers --seed-db nautilus.db
```

- `--seed-json` is the `data/json/papers` directory of the website repository
  (branch `middleman`). It is tried first.
- `--seed-db` is `nautilus.db` in this repository, a 2018 snapshot. It fills
  what the first source lacks.

A record is matched by title, then URL, then stored file name. Values already
in the README are kept. Each seeded record gains three fields:

- `seeded` says which source each filled field came from.
- `conflicts` lists where the README or the sources disagree. Check these
  against the paper before relying on the value.
- `reference` holds the source's abstract and summary, to write a description
  from. Do not copy them into a README.

The website lists authors alphabetically, so its author list is used only for
a single author, or when `nautilus.db` names the same people and so supplies
the order. Otherwise `authors` stays `null` and `conflicts` says the order is
unknown.

`apply` rewrites an entry only when its record is complete, and leaves the
others as they are, so a file can be done in several passes. It refuses a
record, reports it, and exits 1 if the record would:

- drop a link that was in the entry or its notes, or add one that was not;
- change an external URL, or change or remove a stored file's link;
- name a stored file that does not exist;
- have a year outside 1800 to this year, more than five authors, or a
  description that is not one line ending with a full stop.

Setting `"kind": "related"` on a record moves that entry to `## Related`,
where authors and year are not needed. The field list is in the script's
docstring.

Run `python3 scripts/test_readme_entries.py` after changing it.
