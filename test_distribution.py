import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import first_run

class DistributionTests(unittest.TestCase):
    def test_empty_installation_is_rejected_without_writing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): first_run.validate_game(d)
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_unknown_executable_is_rejected_without_modification(self):
        with tempfile.TemporaryDirectory() as d:
            exe=Path(d)/"LoveRitmo.exe";exe.write_bytes(b"unsupported")
            with self.assertRaises(ValueError): first_run.validate_game(d)
            self.assertEqual(exe.read_bytes(), b"unsupported")

    def test_clean_checkout_requires_setup_before_launcher_import(self):
        with tempfile.TemporaryDirectory() as d, patch.object(first_run,"BASE",Path(d)):
            self.assertFalse(first_run.ready())

if __name__ == "__main__": unittest.main()
