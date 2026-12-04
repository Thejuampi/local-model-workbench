import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_workbench import load_script

kernel = load_script("kernel")


class VersionSelectionTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.cache = Path(sandbox.name) / "cache"
        self.active = Path(sandbox.name) / kernel.MODULE
        self.active.write_bytes(b"stable")
        versions = {key: {"sha256": hashlib.sha256(key.encode()).hexdigest()} for key in ("stable", "candidate")}
        fixture = patch.object(kernel, "VERSIONS", versions)
        fixture.start()
        self.addCleanup(fixture.stop)
        kernel.save(self.cache, b"candidate")

    def test_select_then_restore_exact_original(self):
        kernel.select(self.cache, self.active, "candidate")
        self.assertEqual(self.active.read_bytes(), b"candidate")
        kernel.select(self.cache, self.active, "stable")
        self.assertEqual(self.active.read_bytes(), b"stable")

    def test_reject_unrecognized_installed_or_corrupt_cached_module(self):
        kernel.cache_path(self.cache, "candidate").write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            kernel.select(self.cache, self.active, "candidate")
        self.assertEqual(self.active.read_bytes(), b"stable")
        self.active.write_bytes(b"another-installation")
        with self.assertRaises(ValueError):
            kernel.select(self.cache, self.active, "stable")
        self.assertEqual(self.active.read_bytes(), b"another-installation")
