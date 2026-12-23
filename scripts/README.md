# Scripts

Scripts for working with repository content.

## Download Utility
A convenience script to download papers. This will scrape the README.md files for URLs containing links to pdfs and download them to their respective directories.

The download utility is idempotent and can be run multiple times safely. It requires Wget and the system `link` utility for atomic, no-clobber publication.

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
five redirects and uses a 10-second socket timeout. A format mismatch and
an unavailable target both fail the check, but are reported separately. The
audit issue preserves both the Lychee and PDF failure summaries when
truncating large reports. This is a signature check, not a
complete PDF validation or verification of the paper's identity.

Each target gets at most three attempts. Transient failures are retried:
timeouts and other network errors, HTTP 408, 425, 429, 500, 502, 503 and
504, and transfers that end before the promised signature bytes arrive. A
non-PDF response is retried too, in case it is a temporary maintenance page
served with HTTP 200. Other failures, such as HTTP 403/404 or a redirect
loop, are final after one attempt. The wait between attempts starts at one
second and doubles; a longer `Retry-After` is honored up to 30 seconds. The
result of the last attempt is the one reported.

### Reading a failure

Every failure is one line in the workflow summary and the audit issue:

```
- <https://example.org/paper.pdf>: response does not begin with %PDF- (final URL: `https://example.org/landing` after 1 redirect; HTTP status: 200; Content-Type: `text/html`; signature: absent; attempts: 3, all identical)
```

- A mismatch with `all identical` attempts is reproducible: the URL now
  serves something else, typically a landing page, and needs replacing.
- `attempts: 1` on an unavailable target means a permanent answer such as
  HTTP 404; the URL is most likely obsolete.
- Several attempts ending in a timeout, HTTP 5xx or 429, or attempts that
  disagree (each is then listed), point to a transient problem or bot
  protection. Re-run before replacing the link.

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

### GitHub Actions preview

The `lychee` workflow can be dispatched manually on a selected branch.
Choose `smoke` to check representative topics or `full` to check the entire
collection, including explicitly declared PDF targets. Both previews use
read-only permissions and report results in the workflow summary; they
never create issues. The `audit` scope retains the regular issue-reporting
audit on the default branch and runs a read-only smoke test on other branches.
