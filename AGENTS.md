# AGENTS.md

## Repository purpose

Papers We Love is a curated directory of academic computer-science papers.
Most changes add or correct entries in topic-level `README.md` files; a smaller
set of papers is hosted in the repository. This is not an application project:
there is no package manager or build. `scripts/` holds the downloader, the
link checkers and the README format tools, each with tests that CI runs.

## Layout

- The root `README.md` explains the collection and points contributors to the
  project policies.
- Each topic directory owns a `README.md` index. Some topics have nested
  subtopics; keep an entry with the most specific appropriate topic.
- Hosted papers live beside the topic index. `scripts/download.sh` retrieves
  linked PDFs but is not part of a normal documentation-change check.
- `.github/CONTRIBUTING.md` is the source of truth for contribution policy;
  `.github/PULL_REQUEST_TEMPLATE.md` lists the information expected in a PR.
- `.github/README_FORMAT.md` defines the layout of every topic README. CI
  fails on any departure from it.

## Editing paper indexes

- Write every entry in the shape `.github/README_FORMAT.md` gives:
  `* [Title](url) - Authors (Year). Description.` on one line. Keep the
  README's existing sections and the order of its entries, and leave unrelated
  entries alone.
- Add an academic paper, not a book, blog post, or general reference. Material
  that is not a paper goes under `## Related`.
- Give the title as printed on the paper, and the authors as printed; with
  more than five, give the first followed by `et al.`
- The year is that of the earliest published version with the same title. A
  preliminary conference version or a dated public technical report counts,
  and so does online publication ahead of print. A one-page abstract or an
  internal report does not.
- Write the description in your own words, one to three sentences on why the
  paper matters. Do not paste the abstract. Keep a contributor's own wording
  when editing an entry, correcting only typos and factual errors.
- Prefer a stable, direct source link and verify that the link reaches the
  intended paper before submitting it.
- Link to the PDF itself. A GitHub `/blob/` URL returns an HTML viewer; use
  the `raw.githubusercontent.com` form.
- When several copies exist, prefer the author's own site, then a university
  or publisher page, then a course copy. Use the Wayback Machine only as a
  last resort, when the original address is dead, and then in its raw form
  (`web.archive.org/web/<timestamp>id_/<url>`): the plain form serves an HTML
  wrapper.
- Write a repository-hosted paper as
  `* [:scroll:](file.pdf) [Title](source-url) - Authors (Year). Description.`
  The title links to the source the file came from. Every PDF in a topic
  directory has exactly one entry in that directory's README.
- A directory with subdirectories lists each under `## Subtopics`, and every
  topic directory has a README.
- Respect copyright: only add a paper file when its license permits digital
  redistribution. Otherwise, link to the canonical external source instead.
- Name new topic directories in lowercase with underscores; name paper files
  in lowercase with dashes and use the full title where practical.

## Scripts and validation

- After changing the downloader, run `bash -n scripts/download.sh`,
  `python3 scripts/test_download_urls.py` and `bash scripts/test_download.sh`.
- After editing a topic README, run `python3 scripts/format_readmes.py <file>`
  and then `python3 scripts/lint_readmes.py <file>`. CI runs the linter and
  `format_readmes.py --check` over every topic README.
- After changing a README format tool, run `python3 scripts/test_lint_readmes.py`,
  `python3 scripts/test_format_readmes.py` and
  `python3 scripts/test_readme_entries.py`.
- After changing a link checker, run `python3 scripts/test_check_pdf_links.py`,
  `python3 scripts/test_check_lychee_report.py` and
  `python3 scripts/test_changed_markdown_links.py`.
- `scripts/link_baseline.txt` lists links known to be unverifiable from CI
  (`URL YYYY-MM-DD reason`). Add to it only for a link confirmed working by
  hand; never to silence a broken link.
- CI checks changed links with Lychee and checks that expected PDF links
  return PDF bytes. Each link is verified, broken or unverifiable; see
  `scripts/README.md`. For edited entries,
  manually validate new or changed URLs; run a local Lychee check when it is
  available rather than treating a successful Markdown parse as link
  validation.
- Inspect `git diff --check` and the focused diff before handoff. Confirm that
  each hosted-paper link resolves to the file committed alongside its README.
- Do not run `./scripts/download.sh` as a routine check: it traverses the
  collection, downloads network resources, and can create many PDF files.
  Use it only when deliberately refreshing a clearly scoped topic.

## Change hygiene

- Keep each contribution focused on a paper, topic, link repair, or script
  maintenance task.
- Do not modify or remove existing PDFs merely because a downloader finds a
  different copy.
- Follow the Code of Conduct and keep PRs ready to squash into one commit, per
  the contribution guide.
