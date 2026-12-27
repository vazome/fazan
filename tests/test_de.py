"""Offline tests for fazan/de.py, on a small invented act in the form of the files of Gesetze im Internet."""
from __future__ import annotations

import io
import unittest
import zipfile

from fazan import de
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from tests.country import CountryCase


def norm(number: str, title: str, content: str, foot: str = "") -> str:
    return f'<norm><metadaten><jurabk>FahrrVG</jurabk><enbez>{number}</enbez><titel format="parat">{title}</titel></metadaten><textdaten><text format="XML"><Content>{content}</Content></text><fussnoten>{foot}</fussnoten></textdaten></norm>'


def state(kind: str, words: str) -> str:
    return f'<standangabe checked="ja"><standtyp>{kind}</standtyp><standkommentar>{words}</standkommentar></standangabe>'


BODY = "".join([
    norm("§ 1", "Zweck", "<P>(1) <SUP>1</SUP>Das Gesetz regelt die Miete von Fahrrädern. <SUP>2</SUP>Es gilt auch für Räder bis 2 m<SUP>2</SUP> Grundfläche.</P>"),
    norm("§ 2a", "Preis", '<P>Der Vermieter nennt</P><P><DL><DT>1.</DT><DD><LA>den Preis je Stunde,</LA></DD><DT>2.</DT><DD><LA>den Preis je Tag:<DL><DT>a)</DT><DD><LA>werktags,</LA></DD></DL></LA></DD></DL></P>', "<Content><P>(+++ § 2a: Zur Anwendung vgl. § 9 +++)</P></Content>"),
    norm("§ 3", "(weggefallen)", "<P/>"),
    norm("(XXXX) §§ 4 bis 6", "(weggefallen)", "<P/>"),
])


class Germany(CountryCase):
    module, act, article = de, "de/fahrrvg", "2a"
    url = "https://www.gesetze-im-internet.de/fahrrvg/xml.zip"

    def setUp(self) -> None:
        super().setUp()
        self.put(state("Stand", "Zuletzt geändert durch Art. 3 G v. 14.6.2021 I 1762"))

    def put(self, states: str, body: str = BODY, built: str = "20261201215511", proof: str = "Textnachweis ab: 1.1.2006", files: int = 1) -> None:
        first = f"<norm><metadaten><jurabk>FahrrVG</jurabk><amtabk>FahrrVG</amtabk><ausfertigung-datum manuell=\"ja\">2005-06-01</ausfertigung-datum><langue>Fahrradvermietungsgesetz</langue>{states}</metadaten><textdaten><fussnoten><Content><P>(+++ {proof} +++)</P></Content></fussnoten></textdaten></norm>"
        held = io.BytesIO()
        with zipfile.ZipFile(held, "w") as out:
            for n in range(files):
                out.writestr(f"BJNR{n}.xml", f'<?xml version="1.0" encoding="UTF-8" ?><!DOCTYPE dokumente SYSTEM "https://www.gesetze-im-internet.de/dtd/1.01/gii-norm.dtd">\n<dokumente builddate="{built}" doknr="BJNR0">{first}{body}</dokumente>')
        self.site[self.url] = held.getvalue()

    def ends(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code)
        return stop.exception.reason

    def test_todays_words(self) -> None:
        record, saved = self.run_law("text", self.act, "--article", "§ 2a Abs. 1")
        self.assertEqual((record["act_status"], record["official"], record["unmerged_changes"], record["article"], record["citation_url"]), ("in_force", True, [], "§ 2a", "https://www.gesetze-im-internet.de/fahrrvg/__2a.html"))
        self.assertIn("### §2a — § 2a: Preis [text of the act since 20261225]\nDer Vermieter nennt\n1. den Preis je Stunde,\n2. den Preis je Tag:\na) werktags,\n\n>", saved)
        self.assertIn("note, not law] (+++ § 2a: Zur Anwendung", saved)
        _, saved = self.run_law("text", self.act, "--article", "1")
        self.assertIn("(1) Das Gesetz regelt die Miete von Fahrrädern. Es gilt auch für Räder bis 2 m^2 Grundfläche.", saved)

    def test_todays_words_are_never_taken_for_an_earlier_day(self) -> None:
        for day in ("2021-06-13", "2021-06-15", "2026-11-30"):  # before the last change, and after it: its start is not known
            record, saved = self.compare(day)
            self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"), day)
            self.assertEqual(saved.count("den Preis je Stunde"), 1)
        record, _ = self.run_law("text", self.act, "--article", "2a")
        self.assertTrue(self.check(f'"den Preis je Stunde" [§ 2a]({self.file(record)}#day1)', "2026-11-30").startswith("blocked"))

    def test_a_day_is_proven_when_the_file_was_made_or_the_act_was_not_changed_for_ten_years(self) -> None:
        self.assertEqual(self.compare("2026-12-01")[0]["decision"], "same")
        self.put(state("Stand", "Zuletzt geändert durch Art. 3 G v. 14.6.2010 I 1762"))
        self.assertEqual(self.compare("2019-01-01")[0]["decision"], "incomplete")
        record, saved = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "same")
        self.assertIn("it is taken as started: say so in the answer", saved)
        self.put("")
        self.assertEqual(self.compare("2006-01-01")[0]["decision"], "same")
        self.assertEqual(self.compare("2005-12-31")[0]["decision"], "incomplete")

    def test_a_change_that_the_text_does_not_have(self) -> None:
        self.put(state("Hinweis", "Änderung durch Art. 2 G v. 1.12.2026 I Nr. 408 mWv 10.12.2026 noch nicht berücksichtigt"))
        self.assertIn("the text of the source does not hold it", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "2a"))
        self.put(state("Hinweis", "Änderung durch Art. 2 G v. 1.12.2026 I Nr. 408 mWv 1.1.2027 noch nicht berücksichtigt"))
        self.assertEqual(self.run_law("text", self.act, "--article", "2a")[0]["act_status"], "in_force")
        self.put(state("Hinweis", "Änderung durch Art. 2 G v. 1.12.2026 I Nr. 408 noch nicht berücksichtigt"))
        self.assertIn("gives no day for its start", str(self.run_law("text", self.act, "--article", "2a")[0]["gaps"]))

    def test_the_start_of_the_last_act_proves_no_earlier_day(self) -> None:
        # An act passed before it can have started after it, and the head does not name that one.
        self.put(state("Stand", "Zuletzt geändert durch Art. 3 G v. 1.3.2024 I Nr. 62 mWv 5.3.2024"))
        self.assertEqual(self.compare("2024-06-01")[0]["decision"], "incomplete")
        self.assertEqual(self.compare("2026-12-01")[0]["decision"], "same")

    def test_a_change_that_the_source_has_not_finished(self) -> None:
        self.put(state("Hinweis", "Änderung durch Art. 1 G v. 14.11.2026 I Nr. 383 textlich nachgewiesen, dokumentarisch noch nicht abschließend bearbeitet"))
        record, _ = self.run_law("text", self.act, "--article", "2a")
        self.assertEqual(record["act_status"], "in_force")
        self.assertIn("has not finished its work", str(record["gaps"]))

    def test_an_act_that_has_not_started_is_not_todays_law(self) -> None:
        self.put("", proof="Textnachweis ab: 1.4.2027")
        self.assertIn("after that day", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "2a"))

    def test_a_state_that_is_not_understood_proves_nothing_earlier(self) -> None:
        self.put(state("Stand", "Etwas ganz Neues"))
        self.assertEqual(self.compare("2010-01-01")[0]["decision"], "incomplete")

    def test_repealed_provisions_and_a_whole_act(self) -> None:
        self.assertEqual(self.run_law("text", self.act, "--article", "3")[0]["act_status"], "not_in_force")
        record, saved = self.run_law("text", self.act)
        self.assertIsNone(record["article"])
        self.assertIn("§ 1: Zweck", saved)
        self.assertIn("§§ 4 bis 6", saved)

    def test_numbers_and_search(self) -> None:
        for said in ("de/fahrrvg", "https://www.gesetze-im-internet.de/fahrrvg/", "http://www.gesetze-im-internet.de/fahrrvg/__2a.html"):
            self.assertEqual((recognise(said).id, recognise(said).source), (self.act, "de"), said)
        self.assertEqual(self.run_law("text", "https://www.gesetze-im-internet.de/fahrrvg/__2a.html")[0]["article"], "§ 2a")
        toc = f"{de.SITE}gii-toc.xml"
        item = "<item><title>{}</title><link>http://www.gesetze-im-internet.de/{}/xml.zip</link></item>".format
        self.site[toc] = f"<items>{item('Gesetz zur Änderung des Fahrradvermietungsgesetzes', 'x')}{item('Fahrradvermietungsgesetz', 'fahrrvg')}</items>".encode()
        self.assertEqual([r["id"] for r in self.search("Fahrradvermietungsgesetz")], ["de/fahrrvg", "de/x"])
        self.assertEqual([r["id"] for r in self.search("FahrrVG")], ["de/fahrrvg"])
        self.site[toc] = b"<html>error"
        with self.assertRaises(SystemExit) as stop:
            self.search("Fahrrad")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)

    def test_nothing_there_and_a_broken_answer_are_told_apart(self) -> None:
        self.ends(EXIT_NOT_FOUND, "text", "de/gibtsnicht")
        self.ends(EXIT_NOT_FOUND, "text", self.act, "--article", "99")
        self.ends(EXIT_USAGE, "text", "BOE-A-1994-26003")
        self.put("", body="")
        self.assertIn("no text", self.ends(EXIT_UPSTREAM, "text", self.act))
        self.put("", files=2)
        self.ends(EXIT_UPSTREAM, "text", self.act)
        self.put("", built="")
        self.assertIn("when it was made", self.ends(EXIT_UPSTREAM, "text", self.act))
        for body in (b"", b"<html>Wartung</html>", b"PK\x03\x04broken"):
            self.site[self.url] = body
            self.ends(EXIT_UPSTREAM, "text", self.act)


if __name__ == "__main__":
    unittest.main()
