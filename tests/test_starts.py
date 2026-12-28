"""The closing section of an act that starts in steps, on small invented sentences."""
from __future__ import annotations

from types import SimpleNamespace
import unittest

from fazan.starts import apart, names


def act(*closing: str, title: str = "Inkrafttreten") -> list[SimpleNamespace]:
    return [SimpleNamespace(title="Boote", lines=["Boote sind zu melden."]), SimpleNamespace(title=title, lines=closing)]


class Steps(unittest.TestCase):
    def test_the_sections_that_a_sentence_names(self) -> None:
        for said, key, named in (
            ("§ 15 Absatz 2 Satz 2 bis 4 tritt am 1. Januar 2025 in Kraft", "15", True), ("§ 15 Absatz 2 Satz 2 bis 4 tritt am 1. Januar 2025 in Kraft", "2", False), ("§ 15 Absatz 2 Satz 2 bis 4 tritt am 1. Januar 2025 in Kraft", "1", False),
            ("Die §§ 5 bis 9 treten in Kraft", "7", True), ("§ 5a tritt in Kraft", "5", False), ("§ 5a tritt in Kraft", "5a", True), ("Artikel 3 Absatz 4, 5 und 6 treten in Kraft", "6", True),
            ("Les articles 2 et 4bis entrent en vigueur", "4bis", True), ("Dieses Gesetz tritt am 5. Mai 2020 in Kraft", "5", False), ("Gli articoli 3 e 4 entrano in vigore", "4", True),
        ):
            self.assertEqual(names(said, key), named, (said, key))

    def test_a_section_that_starts_later(self) -> None:
        for later in ("Dieses Gesetz tritt am 1. März 2020 in Kraft. Abweichend von Satz 1 tritt § 5 am 1. Januar 2022 in Kraft.", "Artikel 5 tritt am 1. Januar 2022 in Kraft. Alle übrigen Bestimmungen treten am 1. März 2020 in Kraft."):
            self.assertTrue(apart(act(later), "5", "20210601")[0], later)
            self.assertEqual(apart(act(later), "5", "20220101"), ("", "20220101"))
            self.assertFalse(apart(act(later), "6", "20210601")[0], later)

    def test_a_section_without_a_day_of_its_own(self) -> None:
        self.assertTrue(apart(act("Dieses Gesetz tritt mit Ausnahme von § 5 am 1. März 2020 in Kraft."), "5", "20250101")[0])
        self.assertTrue(apart(act("Dieses Gesetz tritt am 1. März 2020 in Kraft.", "§ 5 tritt gleichzeitig mit dem Hafengesetz in Kraft."), "5", "20250101")[0])

    def test_what_is_no_start_of_its_own(self) -> None:
        for said in ("Dieses Gesetz tritt am 1. März 2020 in Kraft.", "§ 5 tritt am Tag nach der Verkündung in Kraft.", "Dieses Gesetz untersteht nach Art. 5 der Verfassung dem Referendum und tritt am Tag nach der Kundmachung in Kraft.", "§ 5 tritt am 31. Dezember 2030 außer Kraft."):
            self.assertEqual(apart(act(said), "5", "20250101")[0], "", said)


if __name__ == "__main__":
    unittest.main()
