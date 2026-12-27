"""Replay the pinned blind data offline without consulting the private labels."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import corpus


class Replay(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cc"), "needs a C11 compiler")
    def test_capture(self):
        for case in ("R17", "R18", "R19"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                corpus.stage(case, root)
                subprocess.run([sys.executable, "adapter/link.py"], cwd=root,
                               check=True, timeout=30)
                for hall, count in (("west", 1536), ("east", 4608)):
                    data = subprocess.check_output(
                        [sys.executable, "adapter/feed.py", hall], cwd=root, timeout=15)
                    result = subprocess.check_output(
                        ["./play"], input=data, cwd=root, timeout=15).decode().splitlines()
                    self.assertEqual(len(result), count)
                    observed = {}
                    for row in (root / hall / "bridge.log").read_text().splitlines():
                        _, ticket, frame, *_ = row.split()
                        self.assertNotIn(ticket, observed)
                        observed[ticket] = frame
                    self.assertEqual(len(observed), count)
                    output = dict(line.split(" ", 1) for line in result)
                    self.assertEqual(set(output), set(observed.values()))
                    sampled = (root / hall / "trace.log").read_text().splitlines()
                    self.assertGreater(len(sampled), count // 5)
                    for line in sampled:
                        ticket, values = line.split(" ", 1)
                        self.assertEqual(output[observed[ticket]], values)
