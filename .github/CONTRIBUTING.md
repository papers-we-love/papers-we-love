## Contributing Guidelines

We have a few guidelines in place to keep the repo clean and easy to navigate. We recommend that you follow these conventions in your pull request for a speedy merge. Repository admins review and merge pull requests.

### Follow the group's ethos

We want to help bring academic research closer to practitioners and we strive to:
* **Adhere to [Papers We Love Code of Conduct](https://github.com/papers-we-love/papers-we-love/blob/main/CODE_OF_CONDUCT.md)**.
* **Keep the quality of papers listed high:** Books, blogposts, and/or reference pdfs don't go through the same review process that academic papers do and we won't add them to this repo.
* **Help people understand why a paper is important:** We ask that you include with your commit an update to the directory README with a short justification of why you love this paper (for example: A paper might be interesting because it spawned a new domain, it was exceptionally well-written, or perhaps it was completely wrong about something.) The [distributed systems README](https://github.com/papers-we-love/papers-we-love/blob/main/distributed_systems/README.md) has many examples.

### Respect content licenses

* **We will only merge pull requests that contain research papers that allow digital distribution.** Papers whose copyright prohibits redistribution will not be accepted; for example [license 8](https://www.acm.org/publications/policies/copyright-policy-v8/) from the [ACM digital library](https://www.acm.org/publications/policies/copyright_policy).
* We encourage papers that do not allow digital distribution to be added to a README, with a link to the source URL, in the appropriate subject's folder. For example, [the distributed systems README](https://github.com/papers-we-love/papers-we-love/blob/main/distributed_systems/README.md).

### Link to a stable copy of the paper

* Link to the PDF itself, not to a landing page. A GitHub `/blob/` URL opens a file viewer; use the `raw.githubusercontent.com` form.
* When several copies exist, prefer the author's own site, then a university or publisher page, then a course copy. Use the Wayback Machine only as a last resort.
* Open the link and confirm that it serves the paper you mean before you submit it.
* Each pull request runs a check on its new and changed links. A PDF link must return a PDF. If the check fails on a link that works in your browser, say so in the pull request; some hosts refuse automated clients.

### Follow the README format

Every topic README follows [one format](README_FORMAT.md), and each pull request is checked against it.

* A paper is one line: `* [Title](url) - Authors (Year). Description.`
* A paper stored in this repository is `* [:scroll:](file.pdf) [Title](source-url) - Authors (Year). Description.` The :scroll: links to the file and the title links to where the file came from.
* Give the title and the authors as printed on the paper. With more than five authors, give the first followed by `et al.`
* The year is that of the earliest published version with the same title.
* Write the description yourself, in one to three sentences. Do not paste the abstract.
* Talks, books, implementations and other material that is not a paper go under a `## Related` heading.
* To check your change, run `python3 scripts/format_readmes.py path/to/README.md` and then `python3 scripts/lint_readmes.py path/to/README.md`.

### Follow our commit, naming, and directory-organization conventions

* Directory names are lowercase and separated by underscores (example: artificial_intelligence)
* Paper names are lowercase and separated by dashes (example: out-of-the-tar-pit.pdf). Use the full title when possible.
* If your pull request includes a binary file, like a `*.pdf` for example, please still include a link to the source URL in the appropriate subject's folder's README file and mark the entry with a :scroll: emoji, as the format above shows, so that readers can see the directory contains the file itself.
* A new topic directory needs a `README.md`, and its parent directory's README lists it under `## Subtopics`.
* Keep each pull request to one paper, topic, link repair, or script change. For a change that does not add a paper, replace the pull request template with a short description of what changed and why.
* Please rebase all multi-commit branches/PRs into 1 single commit.

### Copyright

The name "Papers We Love" and the logos for the organization are copyrighted, and under the ownership of Papers We Love Ltd, all rights reserved. When starting a chapter, please ask us on [Discord](https://discord.gg/Tu2VynkRWV) about using the name and logo.
