"""Offline tests for fazan/ch_cantons.py, on small invented laws in the form of LexWork."""
from __future__ import annotations

import contextlib
import io
import json
import unittest
from unittest import mock

from fazan import ch_cantons, law as law_command
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.applicable import gap_id
from tests.country import CountryCase

SITE = "https://www.belex.sites.be.ch/api/de/texts_of_law/"
LAW = SITE + "999.1"
OLD, NEW = "Wer ein Boot vermietet, meldet dies der Gemeinde.", "Wer ein Boot vermietet, meldet dies dem Kanton."


def article(number: str, title: str, *paragraphs: str, symbol: str = "Art.", more: str = "") -> str:
    body = "".join(f"<div class='paragraph'><span class='number'>{n}</span><p><span class='text_content'>{words}</span></p></div><div class='paragraph_post'></div>" for n, words in enumerate(paragraphs, 1))
    return f"<div class='article'><div class='article_number'><span class='article_symbol'>{symbol}</span> <span class='number'>{number}</span></div><div class='article_title'>{title and f'<span class=title_text>{title}</span>' or '&hellip;'}</div></div>{body}{more}"


def level(n: int, title: str) -> str:
    return f"<div class='title level_{n}'><span class='number'>{n}</span> <span class='title_text'>{title}</span></div>"


def table(*rows: tuple[str, str, str, str, str]) -> str:
    """(decision, first day, element, kind, gazette)"""
    cells = "".join(f"<tr class='history_info_1'>{''.join(f'<td>{c}</td>' for c in row)}</tr>" for row in rows)
    return f"<div id='modification_table'><h1>&Auml;nderungstabelle</h1><table><tr><th>Beschluss</th><th>Inkrafttreten</th><th>Element</th><th>&Auml;nderung</th><th>Fundstelle</th></tr>{cells}</table></div>"


def page(*parts: str, foot: str = "", rows: str = "") -> str:
    return f"<div class='document'><h1 class='systematic_number'>999.1</h1><h1 class='title'>Bootsgesetz</h1>{''.join(parts)}</div><div class='footnotes'><ol>{foot}</ol></div>{rows}"


FIRST = ("04.05.2015", "01.01.2016", "Erlass", "Erstfassung", "15-001")
CHANGED = ("07.06.2021", "01.01.2022", "Art. 4 Abs. 1", "geändert", "21-050")
GONE = ("07.06.2021", "01.01.2022", "Art. 7", "aufgehoben", "21-050")
FINAL = level(2, "Übergangs- und Schlussbestimmungen")
SAVING = "Verträge, die vor dem 1. Januar 2022 geschlossen wurden, folgen Artikel 4 in der alten Fassung."
OLD_PAGE = page(level(1, "Vermietung"), article("4", "Meldung", OLD), article("7", "Gebühr", "Die Gebühr beträgt 20 Franken."), rows=table(FIRST))
FOOT = "<li><a class='footnote' href='#f1' id='f1_c' name='f1_c'>[1]</a> <span class='footnote_text'>BSG 999.2</span></li>"
NEW_PAGE = page(
    level(1, "Vermietung"),
    article("4", "Meldung", NEW + "<a class='footnote' href='#f1_c' id='f1'>[1]</a>&nbsp;<strong>*</strong>", "Er meldet:", more="<table class='enumeration_item'><tr><td class='number'>a</td><td class='left_col last'>die Zahl der Boote, h&ouml;chstens 10 m<sup>2</sup> gross,</td></tr><tr><td class='number'>&nbsp;</td><td class='number'>1.</td><td class='left_col last'>mit Motor.</td></tr></table><table class='enumeration_tabular'><tr><th>Boote</th><th>Franken</th></tr><tr><td>1</td><td>30</td></tr></table>"),
    article("4bis", "Aufsicht", "Der Kanton führt die Aufsicht."), article("7 <strong>*</strong>", ""), article("8–10 <strong>*</strong>", ""),
    FINAL, article("20", "Übergangsbestimmung der Änderung vom 07.06.2021", SAVING), article("21", "Änderung von Erlassen", "Artikel 4 des Hafengesetzes wird geändert."),
    foot=FOOT, rows=table(FIRST, CHANGED, GONE),
)
ACT = "vom 04.05.2015, in Kraft seit: 01.01.2016"


def version(number: int, said: str, text: bool = True, title: str = "Bootsgesetz", act: str = ACT) -> dict[str, object]:
    return {"id": number, "version_dates_str": said, "structured_document_id": number * 10 if text else None, "title": title, "original_dates_str": act}


V1 = version(1, "Version in Kraft von: 01.01.2016 bis: 31.12.2021 (Beschlussdatum: 04.05.2015)")
V2 = version(2, "Aktuelle Version in Kraft seit: 01.01.2022 (Beschlussdatum: 07.06.2021)")


def law(chosen: dict[str, object], text: str | None, old: tuple = (), future: tuple = (), languages: tuple[str, ...] = ("de",), **more: object) -> bytes:
    said = {"systematic_number": "999.1", "title": "Bootsgesetz", "text_of_law_dates_str": ACT, "abrogated": False, "current_version": {}, "old_versions": list(old), "future_versions": list(future), "change_documents": [{"number": "21-050", "pdf_link": "https://www.belex.sites.be.ch/api/de/change_documents/5/pdf_file"}]}
    held = {**chosen, "xhtml_tol": text, "available_languages": [{"language": {"iso639_1_code": x}} for x in languages]}
    return json.dumps({"text_of_law": {**said, "selected_version": held, **more}}).encode()


class Cantons(CountryCase):
    module, act, article, place = ch_cantons, "ch-be/999.1", "4", "ch-be"

    def setUp(self) -> None:
        super().setUp()
        self.site[LAW] = law(V2, NEW_PAGE, (V1,))
        self.site[f"{LAW}/versions/1"] = law(V1, OLD_PAGE, (V1,))

    def points(self, record: dict[str, object]) -> str:
        return " ".join(f"Not looked into: [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])

    def fails(self, code: int, words: str, *args: str) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as stop, mock.patch("sys.argv", ["law", self.code, *args, "--out", str(self.dir / "sources")]):
            law_command.main()
        self.assertEqual(stop.exception.code, code)
        self.assertIn(words, err.getvalue())

    # ---------------- two wordings ----------------

    def test_two_wordings_and_the_checks_on_a_quotation(self) -> None:
        days = ("2020-05-01", "2023-05-01")
        record, saved = self.compare(*days)
        self.assertEqual((record["decision"], record["article"], set(record["act_status"].values()), record["rules_found"]), ("choose", "Art. 4", {"in_force"}, 1))
        self.assertIn("### art_4 — Art. 4: Meldung [text of the act since 20160101]\n1 " + OLD, saved)
        self.assertIn("### art_4 — Art. 4: Meldung [text of the act since 20220101]\n1 " + NEW, saved)
        self.assertIn("a die Zahl der Boote, höchstens 10 m² gross,\n1. mit Motor.\nBoote | Franken\n1 | 30", saved)
        self.assertIn("note, not law] BSG 999.2", saved)
        self.assertIn("decided 2021-06-07, in force from 2022-01-01 (21-050): Art. 4 Abs. 1 geändert", saved)
        self.assertIn("change_documents/5/pdf_file", saved)
        self.assertIn(SAVING, saved)
        self.assertNotIn("Hafengesetz", saved)
        rest = f'"{SAVING}" [rule]({self.file(record)}#rule). {self.points(record)}'
        self.assertTrue(self.check(f'"{OLD}" [Art. 4]({self.file(record)}#day1). {rest}', *days).startswith("passed"), self.check(f'"{OLD}" [Art. 4]({self.file(record)}#day1). {rest}', *days))
        self.assertIn("not of 20230501", self.check(f'"{OLD}" [Art. 4]({self.file(record)}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'"{OLD.replace("Boot", "Schiff")}" [Art. 4]({self.file(record)}#day1). {rest}', *days))

    def test_a_rule_that_names_a_later_day_in_numbers_or_in_a_young_act(self) -> None:
        first = version(2, "Aktuelle Version in Kraft seit: 01.01.2022 (Beschlussdatum: 07.06.2021)", act="vom 07.06.2021, in Kraft seit: 01.01.2022")
        for young, day, decision in ((False, "01.07.2025", "choose"), (False, "01.07.2022", "same"), (True, "1. Juli 2025", "choose"), (True, "01.07.2025", "choose")):
            text = page(article("4", "Meldung", NEW), FINAL, article("20", "Übergangsbestimmung", f"Für ältere Verträge gilt Artikel 4 ab dem {day}."), rows=table(("07.06.2021", "01.01.2022", "Erlass", "Erstfassung", "21-050")) if young else table(FIRST, CHANGED))
            self.site[LAW] = law(first, text, original_dates_str=first["original_dates_str"]) if young else law(V2, text, (V1,))
            record, _ = self.compare("2023-05-01")
            self.assertEqual((record["decision"], record["rules_found"]), (decision, 1), (young, day))

    def test_the_text_of_a_day_can_be_quoted_for_that_day_only(self) -> None:
        record, saved = self.run_law("text", self.act, "--article", "Art. 4 Abs. 1", "--as-of", "20200501")
        self.assertEqual((record["act_status"], record["jurisdiction"], record["official"], record["version_or_as_of"]), ("in_force", "ch-be", True, "20200501"))
        self.assertIn(OLD, saved)
        self.assertNotIn(NEW, saved)
        compared, _ = self.compare("2020-05-01")
        rest = f'"{SAVING}" [rule]({self.file(compared)}#rule). {self.points(compared)}'
        self.assertEqual(self.check(f'"{OLD}" [Art. 4]({self.file(record)}#day1). {rest}', "2020-05-01"), "passed ")
        self.compare("2023-05-01")
        self.assertIn("20230501", self.check(f'"{OLD}" [Art. 4]({self.file(record)}#day1). {rest}', "2023-05-01"))

    def test_the_whole_act(self) -> None:
        record, saved = self.run_law("text", self.act)
        self.assertEqual(record["article"], None)
        for words in (NEW, "### art_4bis — Art. 4bis: Aufsicht", "### art_8–10 — Art. 8–10 [NOT IN FORCE on this date: repealed]", "Hafengesetz"):
            self.assertIn(words, saved)

    # ---------------- provisions that are not there ----------------

    def test_repealed_inserted_and_missing_provisions(self) -> None:
        record, saved = self.compare("2020-05-01", article="7")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["today"], record["decision"]), ("in_force", "not_in_force", "choose"))
        self.assertIn("### art_7 — Art. 7 [NOT IN FORCE on this date: repealed from 20220101]\n[no words on this date]", saved)
        record, saved = self.compare("2020-05-01", article="§ 4 bis")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["today"]), ("not_in_force", "in_force"))
        self.assertIn("the text of the act has no such provision", saved)
        self.assertEqual(self.compare("2023-05-01", article="9")[0]["act_status"]["day1"], "not_in_force")
        self.fails(EXIT_NOT_FOUND, "has no provision '99'", "text", self.act, "--article", "99")
        self.fails(EXIT_NOT_FOUND, "no law with the number 999.2", "text", "ch-be/999.2")

    def test_an_annex_is_a_pdf(self) -> None:
        self.site[LAW] = law(V2, page(article("4", "Meldung", NEW), "<h2 class='annex_title'>Anhänge</h2><ul class='annex_documents'><li><a href='https://x.example/1'>Anhang 1: Tarif</a></li></ul>"))
        self.fails(EXIT_UPSTREAM, "Anhang 1: Tarif (https://x.example/1)", "text", self.act, "--article", "Anhang 1")
        self.assertIn("the annexes are PDFs", self.run_law("text", self.act)[1])

    # ---------------- days ----------------

    def test_before_the_act(self) -> None:
        record, _ = self.compare("2014-01-01", "2015-08-01")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"], record["decision"]), ("not_published", "not_yet_in_force", "choose"))
        self.assertTrue(any("an older act can have governed then" in g for g in record["gaps"]))
        self.fails(EXIT_NOT_FOUND, "the act starts on 2016-01-01", "text", self.act, "--as-of", "20150801")

    def test_an_act_that_started_in_steps(self) -> None:
        """The order of the government stands behind the last article. The site dates the act from its first step."""
        for order in ("1. Folgende Bestimmungen treten am 1. Januar 2016 in Kraft: – Artikel 7. 2. Alle übrigen Bestimmungen treten am 1. Januar 2018 in Kraft.", "Les articles 2 à 5 entrent en vigueur le 1er janvier 2018."):
            self.site[f"{LAW}/versions/1"] = law(V1, OLD_PAGE.replace("</div><div class='footnotes'>", article("30", "Inkrafttreten", order) + "</div><div class='footnotes'>", 1), (V1,))
            self.fails(EXIT_UPSTREAM, "may not have started on 2017-06-01", "text", self.act, "--article", "4", "--as-of", "20170601")
            self.assertIn("text of the act since 20180101", self.run_law("text", self.act, "--article", "4", "--as-of", "20200501")[1])

    def test_a_reprint_is_not_the_start_of_an_old_act(self) -> None:
        """Basel-Landschaft gives 2009 as the start of an act of 1974."""
        old = version(1, "Version in Kraft von: 01.04.2011 bis: 31.12.2021 (Beschlussdatum: 27.01.2011)", act="vom 07.02.1974, in Kraft seit: 01.01.2009")
        self.site[LAW] = law({**V2, "original_dates_str": old["original_dates_str"]}, NEW_PAGE, (old,))
        record, _ = self.compare("1990-01-01")
        self.assertEqual((record["act_status"]["day1"], record["decision"]), ("unknown", "incomplete"))

    def test_a_version_that_is_only_a_pdf_is_not_known(self) -> None:
        self.site[LAW] = law(V2, NEW_PAGE, ({**V1, "structured_document_id": None},))
        record, saved = self.compare("2020-05-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("/api/de/versions/1/pdf_file", saved)
        self.fails(EXIT_UPSTREAM, "is only a PDF", "text", self.act, "--article", "4", "--as-of", "20200501")
        self.fails(EXIT_UPSTREAM, "is only a PDF", "text", self.act, "--as-of", "20200501")

    def test_a_repealed_act(self) -> None:
        last = version(1, "Version in Kraft von: 01.01.2016 bis: 31.12.2021 (Beschlussdatum: 04.05.2015)")
        self.site[LAW] = law(last, OLD_PAGE, abrogated=True, abrogated_dates_str="Ausser Kraft! (aufgehoben am 07.06.2021 per 01.01.2022 - 21-050)")
        record, saved = self.compare("2020-05-01")
        self.assertEqual((record["act_status"], record["decision"]), ({"day1": "in_force", "today": "not_in_force"}, "choose"))
        self.assertIn("NOT IN FORCE on this date: Ausser Kraft!", saved)
        self.fails(EXIT_NOT_FOUND, "was not in force", "text", self.act)

    def test_a_hole_or_two_versions_on_a_day(self) -> None:
        self.site[LAW] = law(V2, NEW_PAGE, (version(1, "Version in Kraft von: 01.01.2016 bis: 31.12.2018 (Beschlussdatum: 04.05.2015)"),))
        self.assertEqual(self.compare("2020-05-01")[0]["decision"], "incomplete")
        self.site[LAW] = law(V2, NEW_PAGE, (V1, version(3, "Version in Kraft von: 01.01.2019 bis: 31.12.2021 (Beschlussdatum: 04.05.2015)")))
        record, _ = self.compare("2020-05-02")
        self.assertTrue(any("two versions for this day" in g for g in record["gaps"]) and record["decision"] == "incomplete")

    def test_a_day_to_come(self) -> None:
        self.site[LAW] = law(V2, NEW_PAGE, (V1,), (version(4, "Zukünftige Version in Kraft ab: 01.01.2028 (Beschlussdatum: 01.10.2026)"),))
        self.fails(EXIT_USAGE, "announces a text from 2028-01-01", "text", self.act, "--as-of", "20280201")
        self.assertIn("announces a text of the act from 2028-01-01", self.compare("2023-01-01")[1])

    # ---------------- what the collection does to its texts ----------------

    def test_only_the_corrected_text_of_a_day_is_read(self) -> None:
        wrong = version(5, "Version in Kraft von: 01.01.2022 (wurde formlos berichtigt am: 20.03.2022) (Beschlussdatum: 07.06.2021)")
        self.site[LAW] = law(V2, NEW_PAGE, (wrong, V1))
        record, saved = self.compare("2022-02-01")
        self.assertEqual(record["decision"], "same")
        self.assertIn("last on 2022-03-20", saved)
        self.assertFalse(any(address.endswith("/versions/5") for address in self.asked))

    def test_the_first_text_of_an_old_act_can_hold_later_changes(self) -> None:
        """Bern dates one text of its tax act 2001 to 2015."""
        old = version(1, "Version in Kraft von: 04.03.1999 bis: 31.12.2021 (Beschlussdatum: 16.02.1999)", act="vom 16.02.1999, in Kraft seit: 04.03.1999")
        self.site[LAW] = law({**V2, "original_dates_str": old["original_dates_str"]}, NEW_PAGE, (old,))
        self.site[f"{LAW}/versions/1"] = law(old, OLD_PAGE, (old,))
        self.assertTrue(any("can hold changes from that time without a day" in g for g in self.compare("2010-05-01")[0]["gaps"]))

    def test_a_change_with_effect_from_before_its_decision(self) -> None:
        self.site[LAW] = law(V2, NEW_PAGE.replace("<td>07.06.2021</td>", "<td>07.06.2022</td>"), (V1,))
        record, _ = self.compare("2022-02-01")
        self.assertTrue(any("decided after 2022-02-01 with effect from before it" in g for g in record["gaps"]))

    def test_a_text_that_holds_a_later_change_is_not_the_text_of_the_day(self) -> None:
        self.site[f"{LAW}/versions/1"] = law(V1, page(article("4", "Meldung", NEW), rows=table(FIRST, ("01.02.2019", "01.07.2019", "Art. 4 Abs. 1", "geändert", "19-001"))), (V1,))
        record, saved = self.compare("2018-05-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("holds a change that started later", saved)
        self.assertEqual(saved.count("1 " + NEW), 1)

    def test_a_text_that_lacks_a_change_dated_before_the_day(self) -> None:
        self.site[LAW] = law(V2, NEW_PAGE.replace("<td>01.01.2022</td>", "<td>01.01.2021</td>"), (V1,))
        self.assertEqual(self.compare("2020-05-01")[0]["act_status"]["day1"], "in_force")
        record, saved = self.compare("2021-05-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("lacks a change", saved)

    def test_a_new_act_on_the_number_of_the_old_one(self) -> None:
        old = version(1, V1["version_dates_str"], title="Schiffsgesetz", act="vom 19.02.1986, in Kraft seit: 01.01.1988")
        self.site[LAW] = law({**V2, "original_dates_str": "vom 07.06.2021, in Kraft seit: 01.01.2022"}, NEW_PAGE, (old,))
        self.site[f"{LAW}/versions/1"] = law(old, OLD_PAGE, (old,))
        record, _ = self.compare("2020-05-01")
        self.assertTrue(any("different acts: Schiffsgesetz, decided 1986-02-19" in g for g in record["gaps"]))

    def test_rules_behind_the_last_article(self) -> None:
        """St. Gallen prints the transitional rules of later acts there, each under a line in bold type."""
        end = "<div class='egress_sign_off_remarks'><p>Angenommen</p><p><strong>Übergangsbestimmung des II. Nachtrags vom 7. Juni 2021</strong></p><p>Auf ältere Verträge wird Art. 4 nicht angewendet.</p><p><strong>Übergangsbestimmung des III. Nachtrags vom 3. Mai 2009</strong></p><p>Für Häfen gilt nichts.</p></div>"
        self.site[LAW] = law(V2, page(article("4", "Meldung", NEW), end, rows=table(FIRST, CHANGED)), (V1,))
        _, saved = self.compare("2020-05-01")
        self.assertIn("Auf ältere Verträge wird Art. 4 nicht angewendet.", saved)
        self.assertNotIn("Für Häfen", saved)

    def test_a_rule_that_names_the_provision_in_a_list_and_an_amount_that_does_not(self) -> None:
        rules = article("30", "Übergangsrecht", "Im Jahr 2016 gelten die Artikel 2, 3 Abs. 1 und 4 weiter.") + article("31", "Übergangsrecht der Häfen", "Der Hafen erhält Fr. 4 128, der Kanton 4 Franken.")
        self.site[LAW] = law(V2, page(article("4", "Meldung", NEW), rules, rows=table(FIRST, CHANGED)), (V1,))
        _, saved = self.compare("2020-05-01")
        self.assertIn("### art_30", saved)
        self.assertNotIn("### art_31", saved)

    # ---------------- the source ----------------

    def test_a_broken_answer_is_never_taken_for_a_missing_law(self) -> None:
        for body in (b"<html>Wartung</html>", b"{}", b'{"text_of_law": null}'):
            self.site[LAW] = body
            self.fails(EXIT_UPSTREAM, "", "text", self.act)
        self.site[LAW] = self.site[f"{LAW}/versions/2"] = law(V2, "", (V1,))
        self.fails(EXIT_UPSTREAM, "gave no text", "text", self.act)
        self.site[LAW] = law(V2, NEW_PAGE, (V1,))
        self.site[f"{LAW}/versions/1"] = law(V2, NEW_PAGE, (V1,))  # the current text in place of the old one
        self.fails(EXIT_UPSTREAM, "did not give the version asked for", "text", self.act, "--as-of", "20200501")
        self.site[LAW] = law({**V2, "version_dates_str": "Aktuelle Version"}, NEW_PAGE)
        self.fails(EXIT_UPSTREAM, "without its first day", "text", self.act)

    def test_languages(self) -> None:
        self.assertTrue(self.run_law("text", self.act)[0]["text_language"] == "de")
        self.fails(EXIT_NOT_FOUND, "no law with the number", "text", self.act, "--lang", "fr")
        self.site[LAW.replace("/de/", "/fr/")] = law(V2, NEW_PAGE)  # the site answers in German when there is no French text
        self.fails(EXIT_NOT_FOUND, "has no French text", "text", self.act, "--lang", "fr")
        french = {**V2, "version_dates_str": "Version actuelle en vigueur depuis le: 01.01.2022 (Date d'adoption: 07.06.2021)", "original_dates_str": "du 04.05.2015, en vigueur depuis: 01.01.2016"}
        self.site[LAW.replace("/de/", "/fr/")] = law(french, page(article("4", "Annonce", "Qui loue un bateau l'annonce au canton.")), languages=("de", "fr"))
        record, saved = self.run_law("text", "https://www.belex.sites.be.ch/app/fr/texts_of_law/999.1", "--article", "4")
        self.assertEqual(record["text_language"], "fr")
        self.assertIn("Qui loue un bateau", saved)
        self.site[LAW] = law(V2, NEW_PAGE, (V1,), languages=("de", "fr"))
        self.assertIn("The act also exists in French", self.compare("2023-01-01")[1])

    def test_numbers_of_all_kinds(self) -> None:
        for said, number in (
            ("ch-be/215.326.2", "ch-be/215.326.2"), ("ch-be/439.72-1", "ch-be/439.72-1"), ("ch-zg/925.11-A1", "ch-zg/925.11-A1"), ("ch-lu/300a", "ch-lu/300a"),
            ("ch-gl/vi-c.1.1", "ch-gl/VI-C.1.1"), ("https://gesetze.gl.ch/app/de/texts_of_law/VI-C.1.1", "ch-gl/VI-C.1.1"),
            ("ch-bs/RiE-440.100", "ch-bs/RiE-440.100"), ("ch-bs/731.150.207.2A", "ch-bs/731.150.207.2A"),
            ("https://bl.clex.ch/app/de/texts_of_law/331/versions/3502", "ch-bl/331"), ("https://gesetzessammlungen.ag.ch/data/150.600/de", "ch-ag/150.600"),
        ):
            self.assertEqual(recognise(said).id, number)
        self.fails(EXIT_USAGE, "is a law of Zug", "text", "ch-zg/632.1")
        self.fails(EXIT_USAGE, "is not a law of a Swiss canton", "text", "Bootsgesetz")

    def test_search(self) -> None:
        index = "https://www.belex.sites.be.ch/api/{}/texts_of_law/lightweight_index?show_abrogated=true".format
        rows = lambda *titles: json.dumps({"5": [{"systematic_number": f"999.{n}", "title": t, "abrogated": "alt" in t} for n, t in enumerate(titles, 1)]}).encode()  # noqa: E731
        self.site[index("de")] = rows("Verordnung zum Bootsgesetz", "Bootsgesetz (BoG)", "Hafengesetz", "Bootsgesetz, alt")
        self.site[index("fr")] = rows("Loi sur les bateaux")
        found = self.search("bootsgesetz")
        self.assertEqual([r["id"] for r in found], ["ch-be/999.2", "ch-be/999.1", "ch-be/999.4"])
        self.assertEqual(found[2]["vigencia_agotada"], "S")
        self.assertEqual(self.search("bateaux")[0]["id"], "ch-be/999.1")
        with self.assertRaises(SystemExit) as stop:
            self.search("Flugzeug")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)
        self.site[index("de")] = b"<html>"
        with self.assertRaises(SystemExit) as stop:
            self.search("bootsgesetz")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)


if __name__ == "__main__":
    unittest.main()
