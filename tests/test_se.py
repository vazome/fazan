"""Offline tests for fazan/se.py, on a small invented act in the form of the parliament's open data."""
from __future__ import annotations

import json
import unittest

from fazan import se
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from tests.country import CountryCase

TEXT = """1 kap. Inledande bestämmelser

Lagens syfte

1 § Denna lag gäller uthyrning av
cyklar.

2 § gäller inte för lån mellan vänner.

2 § Med hyresvärd avses den som hyr ut cyklar.
Lag (2020:903).

Avtalet

Priset

3 § Hyresvärden ska ange

1. priset per timme, och

2. priset per dygn. Lag (2021:905).
Underrubrik

3 a § Har upphävts genom lag (2015:77).

4 § /Upphör att gälla U:2027-01-01/
Cykeln ska ha lås.

4 § /Träder i kraft I:2027-01-01/
Cykeln ska ha lås och lyse. Lag (2026:906).

5 § /Träder i kraft I:den dag som regeringen bestämmer/
Cykeln ska ha hjälm. Lag (2026:907).

6 § Har upphävts genom lag (2015:77).

6 § Kommunen utövar tillsyn. Lag (2022:908).

/Kapitlet träder i kraft I:2027-02-01/
1 a kap. Elcyklar

1 § En elcykel ska vara registrerad.
Lag (2026:909).

2 kap. Skadestånd

1 § Den som skadar en cykel ska ersätta förhandlings-
arbetet. Lag (2023:910).


Övergångsbestämmelser

2005:901

Denna lag träder i kraft den 1 januari 2006.

2020:903

1. Denna lag träder i kraft den 1 juli 2020.

2. Äldre bestämmelser gäller för avtal som har ingåtts före ikraftträdandet.

2022:908

Denna lag träder i kraft den 1 maj 2022 i fråga om 2 § och i övrigt den 1 oktober 2022.
"""


class Sweden(CountryCase):
    module, act, article = se, "se/2005:901", "1:2"
    url = "https://data.riksdagen.se/dokument/sfs-2005-901.json"

    def setUp(self) -> None:
        super().setUp()
        self.put(TEXT)

    def put(self, text: str, number: str = "2005:901", published: str = "2026-10-17 04:36:02", **facts: str) -> None:
        doc = {"typ": "sfs", "beteckning": number, "titel": f"Lag ({number}) om cykeluthyrning", "subtitel": "t.o.m. SFS 2026:909", "publicerad": published, "text": text.replace("\n", "\r\n")}
        rows = [{"kod": k, "text": v} for k, v in {"utfardad": "2005-06-01", **facts}.items()]
        self.site[self.url] = json.dumps({"dokumentstatus": {"dokument": doc, "dokuppgift": {"uppgift": rows}}}).encode()

    def ends(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code)
        return stop.exception.reason

    def test_todays_words_without_the_headings_around_them(self) -> None:
        record, saved = self.run_law("text", self.act, "--article", "1 kap. 3 §")
        self.assertEqual((record["act_status"], record["official"], record["unmerged_changes"], record["article"]), ("in_force", True, [], "1 kap. 3 §"))
        self.assertIn("Hyresvärden ska ange\n1. priset per timme, och\n2. priset per dygn. Lag (2021:905).\n\n>", saved)
        self.assertNotIn("Underrubrik", saved)
        _, saved = self.run_law("text", self.act, "--article", "1:2")
        self.assertIn("### 1:2 — 1 kap. 2 § [in force since 20200701]\nMed hyresvärd avses den som hyr ut cyklar. Lag (2020:903).\n\n>", saved)

    def test_a_sentence_about_a_section_is_not_a_section(self) -> None:
        _, saved = self.run_law("text", self.act, "--article", "1:1")
        self.assertIn("Denna lag gäller uthyrning av cyklar.\n2 § gäller inte för lån mellan vänner.", saved)

    def test_the_words_are_proven_back_to_the_last_change_with_its_rules(self) -> None:
        record, saved = self.compare("2020-07-01")
        self.assertEqual((record["decision"], record["rules_found"]), ("same", 2))
        self.assertIn("## SFS-2020-903\n\n### SFS-2020-903 — Övergångsbestämmelser, SFS 2020:903\n1. Denna lag träder i kraft den 1 juli 2020.\n2. Äldre bestämmelser gäller", saved)
        self.assertNotIn("could not be read here", saved)
        record, _ = self.compare("2020-06-30")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))

    def test_a_change_without_a_start_blocks_and_the_act_has_a_start(self) -> None:
        self.assertEqual(self.compare("2023-01-01", article="1:3")[0]["decision"], "incomplete")
        self.assertEqual(self.compare("2026-11-01", article="1:3")[0]["decision"], "same")  # the source showed these words by then
        self.assertEqual(self.compare("2006-01-01", article="1:1")[0]["decision"], "same")
        self.assertEqual(self.compare("2005-12-31", article="1:1")[0]["act_status"]["day1"], "not_yet_in_force")

    def test_a_wording_that_is_still_to_come_is_not_todays(self) -> None:
        _, saved = self.run_law("text", self.act, "--article", "1:4")
        self.assertIn("\nCykeln ska ha lås.\n", saved)
        self.assertIn("note, not law] still to come, from 2027-01-01: SFS 2026:906: 'Cykeln ska ha lås och lyse.", saved)
        for article in ("1:5", "1a:1"):
            record, saved = self.run_law("text", self.act, "--article", article)
            self.assertEqual(record["act_status"], "not_yet_in_force", article)
            self.assertIn("[no words on this date]", saved)

    def test_once_its_day_has_come_the_new_wording_is_taken(self) -> None:
        self.put(TEXT.replace("2027-01-01", "2026-12-01"))
        record, saved = self.compare("2026-11-30", "2026-12-01", article="1:4")
        self.assertEqual((record["decision"], record["act_status"]["day1"], record["act_status"]["day2"]), ("incomplete", "unknown", "in_force"))
        self.assertIn("lås och lyse", saved)

    def test_repealed_sections_and_a_number_used_again(self) -> None:
        self.assertEqual(self.run_law("text", self.act, "--article", "1:3 a")[0]["act_status"], "not_in_force")
        record, saved = self.compare("2022-10-01", article="1:6")
        self.assertEqual(record["decision"], "same")
        self.assertIn("Kommunen utövar tillsyn", saved)
        self.assertIn("started in parts. The latest of its days is taken", saved)
        self.assertEqual(self.compare("2022-09-30", article="1:6")[0]["decision"], "incomplete")

    def test_a_repealed_act_was_the_law_until_its_end(self) -> None:
        self.put(TEXT, upphavd="2025-07-01 00:00:00", upphnr="SFS 2025:400")
        record, saved = self.compare("2025-06-30")
        self.assertEqual((record["decision"], record["act_status"]), ("choose", {"day1": "in_force", "today": "not_in_force"}))
        self.assertIn("repealed from 2025-07-01 by SFS 2025:400", saved)

    def test_an_act_that_has_not_started(self) -> None:
        for mark in ("2027-04-01", "den dag som regeringen bestämmer"):
            self.put(f"/Träder i kraft I:{mark}/\n1 § Cyklar ska registreras.\n\n2 § Kommunen för registret.")
            record, saved = self.run_law("text", self.act)
            self.assertEqual(record["act_status"], "not_yet_in_force")
            self.assertNotIn("Cyklar ska registreras", saved.split("---")[1].split("> [")[0])

    def test_a_word_cut_at_the_end_of_a_line_is_told(self) -> None:
        _, saved = self.run_law("text", self.act, "--article", "2:1")
        self.assertIn("ersätta förhandlings-arbetet.", saved)
        self.assertIn("their hyphen may not belong to them: förhandlings-arbetet", saved)

    def test_numbers_and_sections(self) -> None:
        for said in ("se/2005:901", "SFS 2005:901", "https://data.riksdagen.se/dokument/sfs-2005-901.html"):
            self.assertEqual((recognise(said).id, recognise(said).source), (self.act, "se"), said)
        self.assertIn("in more than one chapter: write 1:1, 1a:1, 2:1", self.ends(EXIT_USAGE, "text", self.act, "--article", "1"))
        self.assertEqual(self.run_law("text", self.act, "--article", "6 § första stycket")[0]["article"], "1 kap. 6 §")

    def test_search(self) -> None:
        rows = [{"beteckning": "1999:1", "titel": "Lag (1999:1) om bilar"}, {"beteckning": "2005:901", "titel": "Lag (2005:901) om cykeluthyrning"}]
        address = f"{se.DATA}dokumentlista/?sok=cykel&doktyp=sfs&sort=rel&sortorder=desc&utformat=json&p=1"
        self.site[address] = json.dumps({"dokumentlista": {"@traffar": "2", "@sidor": "1", "dokument": rows}}).encode()
        self.assertEqual([r["id"] for r in self.search("cykel")], ["se/2005:901"])
        self.site[address] = b"<html>error</html>"
        with self.assertRaises(SystemExit) as stop:
            self.search("cykel")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)

    def test_nothing_there_and_a_broken_answer_are_told_apart(self) -> None:
        self.ends(EXIT_NOT_FOUND, "text", "se/2005:999")
        self.ends(EXIT_NOT_FOUND, "text", self.act, "--article", "1:99")
        self.put(TEXT, number="2005:902")
        self.assertIn("another document", self.ends(EXIT_UPSTREAM, "text", self.act))
        self.put("")
        self.assertIn("no sections", self.ends(EXIT_UPSTREAM, "text", self.act))
        for body in (b"", b"<html>500</html>", b"{}", b"[]"):
            self.site[self.url] = body
            self.ends(EXIT_UPSTREAM, "text", self.act)

    def test_a_later_start_told_after_the_first_sentence(self) -> None:
        self.put(TEXT.replace("Denna lag träder i kraft den 1 maj 2022 i fråga om 2 § och i övrigt den 1 oktober 2022.", "1. Denna lag träder i kraft den 1 maj 2022.\n\n2. Bestämmelsen i 6 § träder i kraft den 1 oktober 2022."))
        self.assertEqual(self.compare("2022-06-01", article="1:6")[0]["decision"], "incomplete")
        self.assertEqual(self.compare("2022-10-01", article="1:6")[0]["decision"], "same")

    def test_the_number_of_the_next_act_right_under_the_rules_of_the_one_before(self) -> None:
        _, _, rules = se.sections(TEXT.replace("ingåtts före ikraftträdandet.\n\n2022:908\n", "ingåtts före ikraftträdandet.\n2022:908\n"))
        self.assertEqual(len(rules["2020:903"]), 2)
        self.assertIn("1 maj 2022", rules["2022:908"][0])


if __name__ == "__main__":
    unittest.main()
