"""Select new link targets per changed Markdown file using Lychee's parser.

Read Git blobs (not diff hunks): a changed reference definition can affect a
link elsewhere in the document. The comparison performs no network requests.
"""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile


REGULAR_MODES = {b"100644", b"100755"}


def git(root, *args, **kwargs):
    return subprocess.run(
        ["git", "-C", str(root), *args],
        check=True, stdout=subprocess.PIPE, **kwargs,
    ).stdout


def base_tree(root, base, allow_missing):
    try:
        return git(
            root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}",
            stderr=subprocess.DEVNULL,
        ).strip().decode("ascii")
    except subprocess.CalledProcessError:
        if not allow_missing:
            raise ValueError(f"Cannot find the base commit: {base!r}") from None
        # A first/force push may have no reachable previous commit. Treat all
        # current Markdown as new, rather than silently skipping the check.
        return git(root, "hash-object", "-w", "-t", "tree", "--stdin", input=b"").strip().decode("ascii")


def changed_files(root, base):
    """Yield (old blob, old path, new blob, new path) for regular .md files."""
    raw = git(
        root, "diff", "--raw", "--no-abbrev", "-z", "--find-renames",
        "--diff-filter=ACMRT", base, "HEAD", "--", "*.md",
    )
    fields = iter(raw.split(b"\0"))
    for header in fields:
        if not header:
            break
        old_mode, new_mode, old_oid, new_oid, status = header[1:].split()
        old_path = os.fsdecode(next(fields))
        new_path = os.fsdecode(next(fields)) if status[:1] in (b"R", b"C") else old_path
        if new_mode not in REGULAR_MODES or not new_path.endswith(".md"):
            continue
        # A copy is a new entry in a different file. For a rename, compare
        # with the prior path so a relative target changed by the move is new.
        if old_mode not in REGULAR_MODES or status[:1] == b"C" or not old_path.endswith(".md"):
            old_oid = None
        yield old_oid, old_path, new_oid, new_path


def extract_urls(root, path, content):
    """Use a complete Markdown blob and the real source path as its base URL."""
    with tempfile.TemporaryDirectory(prefix="pwl-link-input-") as tmp:
        source = Path(tmp) / "source.md"
        source.write_bytes(content)
        result = subprocess.run(
            ["lychee", "--dump", "--no-progress", "--base-url",
             (root / path).as_uri(), "--", str(source)],
            cwd=root, check=True, stdout=subprocess.PIPE, text=True,
        )
    # Without --verbose, --dump emits one resolved URI per line. Its own
    # exclusions and normalization apply to both revisions identically.
    return set(result.stdout.splitlines()) - {""}


def select_links(root, base, extract=extract_urls):
    """Return the new unique targets per file, with their source paths."""
    selected = {}
    for old_oid, old_path, new_oid, new_path in changed_files(root, base):
        after = extract(root, new_path, git(root, "cat-file", "blob", new_oid.decode("ascii")))
        before = set()
        if old_oid is not None:
            before = extract(root, old_path, git(root, "cat-file", "blob", old_oid.decode("ascii")))
        if added := after - before:
            selected[new_path] = added
    return selected


def write_links(output, selected):
    # Explicit autolinks keep punctuation, query parameters, and absolute
    # file URIs intact when Lychee parses this list. Deduplicate across files.
    targets = set().union(*selected.values())
    output.write_text("".join(f"- <{url}>\n" for url in sorted(targets)), encoding="utf-8")
    return len(targets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-missing-base", action="store_true")
    args = parser.parse_args()
    root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").decode().rstrip("\n"))
    base = base_tree(root, args.base, args.allow_missing_base)
    selected = select_links(root, base)
    for path, urls in sorted(selected.items()):
        print(f"Changed targets in {path!r}:")
        for url in sorted(urls):
            print(f"  {url}")
    print(f"Selected {write_links(args.output, selected)} unique link targets.")


if __name__ == "__main__":
    main()
