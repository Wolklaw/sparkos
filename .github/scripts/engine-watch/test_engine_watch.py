import unittest
from datetime import datetime, timezone

import engine_watch as w


def rel(version, chrome):
    return {"version": version, "chrome": chrome}


RELEASES = [
    rel("47.0.0-nightly.20261204", "160.0.0.0"),
    rel("46.0.0-alpha.1", "158.0.0.0"),
    rel("45.6.1", "156.0.8078.129"),
    rel("45.4.1", "156.0.8078.100"),
    rel("45.3.4", "156.0.8078.100"),
    rel("45.3.3", "156.0.8078.100"),
    rel("44.9.0", "154.0.1.5"),
    rel("43.1.0", "152.0.1.1"),
    rel("42.5.0", "150.0.1.1"),
]


class ParseTests(unittest.TestCase):
    def test_version(self):
        self.assertEqual(w.parse_version("45.3.3"), (45, 3, 3))
        self.assertLess(w.parse_version("45.9.0"), w.parse_version("45.10.0"))

    def test_rejects_prerelease(self):
        for bad in ("47.0.0-nightly.1", "153.8.0esr", "", "v1.2"):
            with self.assertRaises(ValueError):
                w.parse_version(bad)

    def test_time(self):
        self.assertEqual(w.parse_time("2026-12-05T02:59:46Z").hour, 2)
        self.assertEqual(w.parse_time("2026-12-05T03:07:42.255230496Z").minute, 7)
        self.assertEqual(w.parse_time("2026-12-02").day, 2)


class SootTests(unittest.TestCase):
    NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)

    def test_built_after_release(self):
        behind, _ = w.soot_status("2026-12-05T03:00:00Z", "161.0.1", "2026-12-02", self.NOW)
        self.assertFalse(behind)

    def test_built_before_release_is_behind_once_grace_passes(self):
        behind, _ = w.soot_status("2026-12-02T03:00:00Z", "161.0.1", "2026-12-02", self.NOW)
        self.assertTrue(behind)

    def test_inside_grace(self):
        now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
        behind, why = w.soot_status("2026-12-02T03:00:00Z", "161.0.1", "2026-12-02", now)
        self.assertFalse(behind)
        self.assertIn("next daily build", why)

    def test_old_image(self):
        behind, _ = w.soot_status("2026-11-01T03:00:00Z", "161.0.1", "2026-12-02", self.NOW)
        self.assertTrue(behind)


class ElectronTests(unittest.TestCase):
    def test_current(self):
        behind, _, newest, *_ = w.electron_status("45.6.1", RELEASES)
        self.assertFalse(behind)
        self.assertEqual(newest, "45.6.1")

    def test_patch_behind_with_newer_chromium(self):
        behind, reasons, newest, have, new = w.electron_status("45.3.3", RELEASES)
        self.assertTrue(behind)
        self.assertEqual((newest, have, new), ("45.6.1", "156.0.8078.100", "156.0.8078.129"))
        self.assertIn("Chromium", reasons[0])

    def test_newer_patch_with_same_chromium_is_fine(self):
        behind, *_ = w.electron_status("45.3.3", [
            rel("45.3.4", "156.0.8078.100"), rel("45.3.3", "156.0.8078.100"),
            rel("44.1.0", "x.0"), rel("43.1.0", "x.0")])
        self.assertFalse(behind)

    def test_unsupported_major(self):
        behind, reasons, *_ = w.electron_status("42.5.0", RELEASES)
        self.assertTrue(behind)
        self.assertIn("out of support", reasons[0])

    def test_oldest_supported_major_is_fine(self):
        behind, *_ = w.electron_status("43.1.0", RELEASES)
        self.assertFalse(behind)

    def test_prereleases_do_not_count_as_a_major(self):
        # 46 and 47 exist only as pre-releases, so 43 is still supported
        behind, reasons, *_ = w.electron_status("43.1.0", RELEASES)
        self.assertEqual(reasons, [])

    def test_unknown_version_is_reported(self):
        behind, reasons, *_ = w.electron_status("45.3.9", RELEASES)
        self.assertTrue(behind)
        self.assertIn("could not be compared", reasons[0])


if __name__ == "__main__":
    unittest.main()
