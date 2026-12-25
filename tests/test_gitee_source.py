"""Exercise the release mirror against two local Git repositories, without credentials."""
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import sync_gitee_source as mirror


class GiteeSourceTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True,
                                       stderr=subprocess.PIPE).strip()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Mirror test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "tag.gpgsign", "false")
        self.git("init", "--bare", "-q", "github.git")
        self.git("init", "--bare", "-q", "gitee.git")
        self.git("remote", "add", "origin", "github.git")
        self.git("commit", "--allow-empty", "-m", "base")
        self.old = self.git("rev-parse", "HEAD")
        self.git("push", "gitee.git", "main")
        self.git("commit", "--allow-empty", "-m", "release")
        self.sha = self.git("rev-parse", "HEAD")
        self.git("tag", "-a", "v1.0.10", "-m", "release")
        self.git("push", "origin", "main", "refs/tags/v1.0.10")
        self.git("tag", "v0.0.1", self.old)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)

    def sync(self, tag="v1.0.10", expected=None):
        with redirect_stdout(io.StringIO()):
            mirror.sync(tag, expected, remote="gitee.git")

    def remote(self, ref):
        return self.git("--git-dir=gitee.git", "rev-parse", ref)

    def test_new_tag_and_repeat_without_unrelated_history_or_tags(self):
        self.git("commit", "--allow-empty", "-m", "not released")
        self.sync(expected=self.sha)
        self.sync()
        self.assertEqual(self.remote("main"), self.sha)
        self.assertEqual(self.remote("v1.0.10"), self.git("rev-parse", "v1.0.10"))
        self.assertEqual(self.git("--git-dir=gitee.git", "tag", "-l"), "v1.0.10")

    def test_constrained_repair_and_unexpected_conflict(self):
        self.git("push", "gitee.git", self.old + ":refs/tags/v1.0.10")
        with self.assertRaisesRegex(RuntimeError, "already points"):
            self.sync()
        self.assertEqual(self.remote("main"), self.old)
        with patch.object(mirror, "REPAIR", ("v1.0.10", self.old, self.sha)):
            self.sync()
        self.assertEqual(self.remote("v1.0.10^{}"), self.sha)

    def test_dispatch_after_checkout_and_no_downgrade(self):
        self.git("push", "origin", self.old + ":refs/tags/v1.0.9")
        self.sync()
        self.sync("v1.0.9", self.old)
        self.assertEqual(self.remote("main"), self.sha)
        self.assertEqual(self.remote("v1.0.9"), self.old)

    def test_mismatched_build_and_divergence_stop_before_writes(self):
        with self.assertRaisesRegex(RuntimeError, "build commit"):
            self.sync(expected=self.old)
        with self.assertRaises(ValueError):
            self.sync("v1.0.10:refs/heads/main")
        self.assertEqual(self.remote("main"), self.old)
        self.git("switch", "-c", "other", self.old)
        self.git("commit", "--allow-empty", "-m", "unrelated change")
        self.git("push", "gitee.git", "other:main")
        with self.assertRaisesRegex(RuntimeError, "diverged"):
            self.sync()
        self.assertEqual(self.remote("main"), self.git("rev-parse", "other"))
        self.assertEqual(self.git("--git-dir=gitee.git", "tag", "-l"), "")
