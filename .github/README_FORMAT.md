# Topic README format

Every topic directory has a `README.md` in this format.
`scripts/lint_readmes.py` checks it.

## File layout

```markdown
# Topic Name

Optional introduction: one or two short paragraphs.

## Optional Section

* [Title](url) - Authors (Year). Description.
* [:scroll:](hosted-file.pdf) [Title](source-url) - Authors (Year). Description.

## Subtopics

* [Subtopic Name](subtopic_dir/)

## Related

* [Anything that is not a paper](url) - What it is.
```

- The first line is the only `#` heading. Sections use `##`, and `###` inside
  a section. A heading is plain text: no link, no emoji, no HTML.
- Bullets use `*`. An entry is one line, and it is a bullet: not a paragraph that
  opens with a link, and not followed by a blockquote. There are no blank lines between
  entries in a list and no nested bullets under a paper.
- Links are inline. Reference-style links and raw HTML are not used.
- One blank line before and after each heading. No trailing whitespace. The
  file ends with one newline.
- The order of sections and of entries is the maintainers' choice. Tools do
  not sort them.

## Paper entries

```markdown
* [Title](url) - Authors (Year). Description.
```

- **Title** is the paper's title as published, with no year, author or file
  type in it. The link follows the rules in the contributing guide: the PDF
  itself, from the most stable source.
- **Authors** are full names as printed on the paper, separated by commas,
  with `and` before the last. With more than five authors, give the first
  followed by `et al.`
- **Year** is the year of first publication, four digits, in parentheses.
- **Description** is one to three sentences on why the paper matters. It ends
  with a full stop.
- Further links for the same paper follow the description in one pair of
  parentheses: `([Code](url), [Video](url))`.

## Hosted papers

```markdown
* [:scroll:](hosted-file.pdf) [Title](source-url) - Authors (Year). Description.
```

- `:scroll:` marks a paper stored in this repository, and only that. It links
  to the file; the title links to the source the file came from.
- Every PDF in a topic directory has exactly one entry in that directory's
  README, and every `:scroll:` link points to a file that exists.

## Subtopics and other material

- A directory with subdirectories lists each one under `## Subtopics`.
- Implementations, talks, books and other material that is not a paper go
  under `## Related`, as `* [Name](url) - What it is.` Authors and year are
  optional there.
