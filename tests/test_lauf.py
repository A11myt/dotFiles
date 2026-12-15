"""tests/lauf.py: Auswertung der unittest-Ausgabe und Auswahl der Module."""
import unittest

import _env  # noqa: F401  (Importpfad)
import lauf

OUT = """..s.F
======================================================================
FAIL: test_x (test_a.A.test_x)
----------------------------------------------------------------------

Slowest test durations
----------------------------------------------------------------------
1.250s     test_x (test_a.A.test_x)
0.010s     test_y (test_a.A.test_y)

----------------------------------------------------------------------
Ran 5 tests in 1.300s

FAILED (failures=1, errors=2, skipped=1)
"""


class Parse(unittest.TestCase):
    def test_fehlschlag(self):
        r = lauf.parse(OUT, 1)
        self.assertFalse(r["ok"])
        self.assertEqual((r["tests"], r["failures"], r["errors"], r["skipped"]), (5, 1, 2, 1))
        self.assertEqual(r["langsam"][0], {"s": 1.25, "test": "test_a.A.test_x"})
        self.assertNotIn("Slowest", lauf.DURATIONS.sub("", OUT))
        self.assertIn("Ran 5 tests", lauf.DURATIONS.sub("", OUT))

    def test_gruen_und_leer(self):
        self.assertTrue(lauf.parse("Ran 3 tests in 0.1s\n\nOK (skipped=2)\n", 0)["ok"])
        self.assertEqual(lauf.parse("Ran 3 tests in 0.1s\n\nOK (skipped=2)\n", 0)["skipped"], 2)
        self.assertTrue(lauf.parse("Ran 0 tests in 0.0s\n\nNO TESTS RAN\n", 5)["ok"])
        self.assertFalse(lauf.parse("Traceback …\nImportError", 1)["ok"])   # Modul lässt sich nicht laden

    def test_muster(self):
        self.assertIn("test_lauf.py", lauf.module_files(["lauf"]))
        self.assertEqual(lauf.module_files(["gibtsnichtxyz"]), [])
        self.assertEqual(lauf.main(["gibtsnichtxyz"]), 2)


if __name__ == "__main__":
    unittest.main()
