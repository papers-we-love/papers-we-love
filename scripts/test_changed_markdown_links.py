"""Regression tests; all extraction tests are offline (Lychee --dump only)."""

from pathlib import Path
import shutil
import tempfile
import unittest
from urllib.parse import urljoin

from changed_markdown_links import base_tree, extract_urls, git, select_links, write_links


def fixture_extract(root, path, content):
    """Simple test double to exercise Git selection without the Lychee binary."""
    return {urljoin((root / path).as_uri(), token) for token in content.decode().splitlines() if token}


class GitFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "test@example.invalid")
        git(self.root, "config", "user.name", "Test")

    def put(self, path, content):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")

    def commit(self):
        git(self.root, "add", "--all")
        git(self.root, "commit", "-qm", "fixture")
        return git(self.root, "rev-parse", "HEAD").strip().decode("ascii")


class GitSelectionTests(GitFixture):
    def test_changed_and_new_targets_only(self):
        self.put("a/README.md", "https://old.invalid/broken\nhttps://old.invalid/replace\nhttps://old.invalid/deleted\n")
        self.put("delete.md", "https://old.invalid/remove-file\n")
        self.put("unmodified.md", "https://other.invalid/untouched\n")
        base = self.commit()
        self.put("a/README.md", "https://old.invalid/broken\nhttps://new.invalid/replacement\n")
        (self.root / "delete.md").unlink()
        self.put("new topic/odd; name\n.md", "https://old.invalid/broken\nlocal%20paper.pdf\n")
        self.put("ignore.txt", "https://other.invalid/not-markdown\n")
        (self.root / "ignore-symlink.md").symlink_to("unmodified.md")
        self.commit()

        selected = select_links(self.root, base, fixture_extract)
        self.assertEqual(selected, {
            "a/README.md": {"https://new.invalid/replacement"},
            "new topic/odd; name\n.md": {
                "https://old.invalid/broken", (self.root / "new topic/local paper.pdf").as_uri(),
            },
        })

    def test_rename_checks_only_relative_targets_that_change(self):
        self.put("old/README.md", "https://old.invalid/broken\npaper.pdf\n")
        base = self.commit()
        (self.root / "new").mkdir()
        (self.root / "old/README.md").rename(self.root / "new/README.md")
        self.commit()
        self.assertEqual(select_links(self.root, base, fixture_extract), {
            "new/README.md": {(self.root / "new/paper.pdf").as_uri()},
        })

    def test_missing_base_on_push_checks_all_but_pr_fails(self):
        self.put("README.md", "https://example.invalid/one\n")
        self.commit()
        missing = "0" * 40
        with self.assertRaises(ValueError):
            base_tree(self.root, missing, False)
        base = base_tree(self.root, missing, True)
        self.assertEqual(select_links(self.root, base, fixture_extract), {
            "README.md": {"https://example.invalid/one"},
        })

    def test_no_changes_and_deduplicated_output(self):
        self.put("README.md", "https://example.invalid/one\n")
        base = self.commit()
        self.assertEqual(select_links(self.root, base, fixture_extract), {})
        output = self.root / "targets.md"
        self.assertEqual(write_links(output, {}), 0)
        self.assertEqual(output.read_text(), "")
        self.assertEqual(write_links(output, {
            "a.md": {"https://example.invalid/one"},
            "b.md": {"https://example.invalid/one", "https://example.invalid/two"},
        }), 2)
        self.assertEqual(output.read_text(), "- <https://example.invalid/one>\n- <https://example.invalid/two>\n")


@unittest.skipUnless(shutil.which("lychee"), "Lychee not installed; run integration tests in CI")
class LycheeExtractionTests(GitFixture):
    # Reuse the temporary Git fixture, but verify Lychee's real parser, not a regex.
    def test_reference_definition_and_roundtrip(self):
        self.put("topic with spaces/README.md", """[Existing](https://old.invalid/broken)

[Paper][paper]

[paper]: https://old.invalid/replaced
""")
        base = self.commit()
        self.put("topic with spaces/README.md", """[Renamed label](https://old.invalid/broken)

[Paper][paper]

[Local](<local paper.pdf>)

[paper]: <https://example.invalid/file_(1).pdf?x=1&y=2#page=3>
""")
        self.commit()
        expected = {
            "https://example.invalid/file_(1).pdf?x=1&y=2#page=3",
            (self.root / "topic with spaces/local paper.pdf").as_uri(),
        }
        selected = select_links(self.root, base)
        self.assertEqual(selected, {"topic with spaces/README.md": expected})
        output = self.root / "targets.md"
        write_links(output, selected)
        self.assertEqual(extract_urls(self.root, "targets.md", output.read_bytes()), expected)


if __name__ == "__main__":
    unittest.main()
