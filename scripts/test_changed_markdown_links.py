"""Regression tests; all extraction tests are offline (Lychee --dump only)."""

from pathlib import Path
import shutil
import subprocess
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

    def test_pr_merge_parent_ignores_links_already_changed_on_main(self):
        self.put("README.md", "http://example.invalid/already-on-main\n")
        stale_base = self.commit()
        git(self.root, "branch", "-M", "main")
        git(self.root, "checkout", "-qb", "pr")
        self.put("scripts/tool.sh", "#!/bin/bash\n")
        self.commit()

        # Main advances after the PR opens, while its event base SHA is stale.
        git(self.root, "checkout", "-q", "main")
        self.put("README.md", "https://example.invalid/already-on-main\n")
        actual_base = self.commit()
        git(self.root, "merge", "--no-ff", "--no-edit", "pr")

        self.assertEqual(select_links(self.root, stale_base, fixture_extract), {
            "README.md": {"https://example.invalid/already-on-main"},
        })
        parent = base_tree(self.root, "HEAD^1", False)
        self.assertEqual(parent, actual_base)
        self.assertEqual(select_links(self.root, parent, fixture_extract), {})

        # A later PR update introduces a real link, which must still be checked.
        previous_merge = git(self.root, "rev-parse", "HEAD").strip().decode("ascii")
        git(self.root, "checkout", "-q", "pr")
        self.put("topic/README.md", "https://example.invalid/new-paper\n")
        self.commit()
        git(self.root, "checkout", "-q", "main")
        git(self.root, "merge", "--no-ff", "--no-edit", "pr")
        parent = base_tree(self.root, "HEAD^1", False)
        self.assertEqual(parent, previous_merge)
        self.assertEqual(select_links(self.root, parent, fixture_extract), {
            "topic/README.md": {"https://example.invalid/new-paper"},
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
        # Lychee deliberately excludes RFC 2606 reserved example domains.
        # These non-reserved fixture hosts are never contacted by --dump.
        self.put("topic with spaces/README.md", """[Existing](https://pwl-fixture.net/broken)

[Paper][paper]

[paper]: https://pwl-fixture.net/replaced
""")
        base = self.commit()
        self.put("topic with spaces/README.md", """[Renamed label](https://pwl-fixture.net/broken)

[Paper][paper]

[Local](<local paper.pdf>)

[paper]: <https://pwl-fixture.net/file_(1).pdf?x=1&y=2#page=3>
""")
        self.commit()
        expected = {
            "https://pwl-fixture.net/file_(1).pdf?x=1&y=2#page=3",
            (self.root / "topic with spaces/local paper.pdf").as_uri(),
        }
        selected = select_links(self.root, base)
        self.assertEqual(selected, {"topic with spaces/README.md": expected})
        output = self.root / "targets.md"
        write_links(output, selected)
        self.assertEqual(extract_urls(self.root, "targets.md", output.read_bytes()), expected)

    def test_generated_input_checks_local_targets_offline(self):
        self.put("paper.pdf", "fixture")
        output = self.root / "targets.md"
        for target, expected in (("paper.pdf", 0), ("missing.pdf", 2)):
            with self.subTest(target=target):
                write_links(output, {"README.md": {(self.root / target).as_uri()}})
                result = subprocess.run(
                    ["lychee", "--offline", "--no-progress", "--", str(output)],
                    cwd=self.root, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
