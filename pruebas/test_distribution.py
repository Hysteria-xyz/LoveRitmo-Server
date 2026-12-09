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

class DisplayTests(unittest.TestCase):
    def test_every_resolution_has_a_launcher_entry_and_a_valid_shape(self):
        from cliente.display_adapter import SIZES, WIDE
        from cliente.launcher_app import RESOLUTIONS
        self.assertEqual(set(RESOLUTIONS.values()), set(SIZES))
        for key in WIDE:
            width, height = SIZES[key]
            self.assertTrue(width * 3 > height * 4 and width * 5 <= height * 12, key)

    def test_screen_and_monitor_modes_limit_the_choices(self):
        from cliente.display_adapter import fits_screen
        modes = {(1920, 1080), (1600, 900), (1280, 720)}
        self.assertTrue(fits_screen("900p", (1920, 1080), modes))
        self.assertFalse(fits_screen("1440p", (1920, 1080), modes))       # mayor que la pantalla
        self.assertFalse(fits_screen("1050p-16x10", (1920, 1080), modes))  # el monitor no tiene ese modo

    def test_settings_keep_fps_when_only_the_resolution_changes(self):
        from cliente.display_adapter import save_settings, load_settings
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(load_settings(d), {"resolution": "original", "fps": "libre"})
            save_settings(d, "900p", "vsync")
            save_settings(d, "1080p")
            self.assertEqual(load_settings(d), {"resolution": "1080p", "fps": "vsync"})
            with self.assertRaises(ValueError):
                save_settings(d, "900p", "turbo")

if __name__ == "__main__": unittest.main()
