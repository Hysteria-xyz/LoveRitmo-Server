if __package__ in (None, ""):  # ejecutado como archivo: la raiz del repositorio da acceso a los paquetes
    import sys as _sys, pathlib as _pathlib; _sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parents[1]))
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cliente import first_run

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
