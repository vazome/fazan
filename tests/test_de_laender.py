"""Offline tests for fazan/de_laender.py, on small invented laws in the form of recht.nrw.de and REVOSax."""
from __future__ import annotations

import contextlib
import io
import json
import unittest
from unittest import mock

from fazan import de_laender, law as law_command
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.applicable import gap_id
from tests.country import CountryCase

OLD, NEW = "Wer ein Boot vermietet, meldet dies der Gemeinde.", "Wer ein Boot vermietet, meldet dies dem Land."
SAVING = "Für Verträge aus der Zeit vor dem 1. Januar 2022 gilt § 4 in der alten Fassung."


class State(CountryCase):
    module = de_laender

    def points(self, record: dict[str, object]) -> str:
        return " ".join(f"Not looked into: [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])

    def fails(self, code: int, words: str, *args: str) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as stop, mock.patch("sys.argv", ["law", self.code, *args, *(["--out", str(self.dir / "sources")] if args[0] != "search" else [])]):
            law_command.main()
        self.assertEqual(stop.exception.code, code, err.getvalue())
        self.assertIn(words, err.getvalue())

    def the_checks_on_a_quotation(self, label: str) -> None:
        days = ("2020-05-01", "2023-05-01")
        record, saved = self.compare(*days)
        self.assertEqual((record["decision"], record["article"], set(record["act_status"].values())), ("choose", label, {"in_force"}))
        self.assertIn(SAVING, saved)
        rest = f'"{SAVING}" [rule]({self.file(record)}#rule). {self.points(record)}'
        self.assertTrue((said := self.check(f'"{OLD}" [§ 4]({self.file(record)}#day1). {rest}', *days)).startswith("passed"), said)
        self.assertIn("not of 20230501", self.check(f'"{OLD}" [§ 4]({self.file(record)}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'"{OLD.replace("Boot", "Schiff")}" [§ 4]({self.file(record)}#day1). {rest}', *days))
        record, saved = self.run_law("text", self.act, "--article", "§ 4 Abs. 1", "--as-of", "20200501")
        self.assertEqual((record["act_status"], record["jurisdiction"], record["official"], record["unmerged_changes"]), ("in_force", self.code, True, []))
        self.assertIn(OLD, saved)
        self.assertNotIn(NEW, saved)


# ---------------- Nordrhein-Westfalen ----------------

NW = "https://recht.nrw.de"
TERM, SEARCH = f"{NW}/taxonomy/term/99901", f"{NW}/search-middleware/opensearch_internet/_search"
HISTORY = "In Kraft getreten am 1. März 2016 (GV. NRW. S. 1); geändert durch Gesetz vom 7. Dezember 2021 (GV. NRW. S. 90), in Kraft getreten am 1. Januar 2022."
FOOT = 'Absatz 1 geändert durch Gesetz vom 7. Dezember 2021 (<a href="/gvnrw/2021-s90">GV. NRW. S. 90</a>), in Kraft getreten am 1. Januar 2022.'


def section(number: str, title: str, *lines: str, foot: str = "") -> str:
    note = f'<div class="footnote collapse"><div class="footnote-item"><div class="field field--name-field-footnote-description"><p>{foot}</p></div></div></div>' if foot else ""
    head = f'<h2><span class="field field--field_num">{number}</span> <span class="field field--field_headline">{title}</span></h2>' if number else ""
    return f'<section class="legaldoc-article"><div class="headline">Link kopiert</div>{head}{note}<div class="field field--name-field-text"><div class="tex2jax_process">{"".join(f"<p>{x}</p>" for x in lines)}</div></div></section>'


def nrw(begins: str, body: str, ends: str = "", others: tuple[tuple[str, str], ...] = (), history: str = HISTORY, title: str = "Bootsgesetz", term: str = "99901", file: str = "/x.pdf") -> bytes:
    rows = f"<li>vom {begins} (aktuelle Seite)</li>" + "".join(f'<li><a href="{href}">vom {day}</a></li>' if href else f"<li>vom {day} (nicht darstellbar)</li>" for day, href in others)
    box = "".join(f'<div class="info-box-item"><div class="field__label">{n}</div> <div class="field__item"> {v} </div></div>' for n, v in (("Ausfertigungsdatum", "10.02.2016"), ("Gültig ab", begins), ("Gültig bis", ends)) if v)
    return f"""<html><head><title>{title}</title></head><body><script type="application/json">{{"path":{{"currentPath":"node\\/77"}}}}</script><ul id="versions">{rows}</ul>
    <li class="download-icon"><a href="{file}">Dokument herunterladen</a></li><a class="copy-url" href="/taxonomy/term/{term}">Link zur aktuellsten Fassung</a>
    <div id="block-rnrw-legal-document-info-box">{box}</div><div id="changeHistory"><div class="field field--name-field-footnote-description"><p>{history}</p></div></div><h1>{title}</h1>{body}</body></html>""".encode()


CHAPTER = section("", "", "<strong>Erster Teil</strong><br><strong>Vermietung</strong>")
NEW_BODY = CHAPTER + section("§ 4", "Meldung", f"(1) {NEW}", "a) höchstens 10 m<sup>2</sup> gro\u00adß", foot=FOOT) + section("§ 4a", "Aufsicht", "Das Land führt die Aufsicht.") + section("§ 5", "(aufgehoben)", foot=FOOT) + section("§ 20", "Übergangsvorschriften", SAVING) + section("§ 21", "Ordnungswidrigkeiten", "§ 4 ist zu beachten.")
WORD = f"""<html><body><p class=MsoNormal>§ 4 Meldung</p><p class=MsoNormal align=center style='text-align:center'><b>Erster Teil<br>Vermietung</b></p>
<p class=lrdetail>§ 4 <span>(Fn <a href="#FN2">2</a>)</span><br>
Meldung</p><p class=MsoNormal>(1) {OLD.replace("Boot ver", "Boot" + chr(10) + "ver")}</p><p class=MsoNormal>&nbsp;</p><p class=lrdetail>§ 5<br>Gebühr</p><p>Die Gebühr beträgt 20 Euro.</p>
<table><tr><td>Boote</td><td>Euro</td></tr></table><p>&nbsp;</p>
<table><tr><td><p><a name=FN2>Fn 2</a></p></td><td><p>§ 4 Absatz 1 geändert durch Gesetz vom 1. Juni 2017 (GV. NRW. S. 5), in Kraft getreten am 1. Juli 2017.</p></td></tr></table></body></html>"""
V1, V2 = "/lrgv/gesetz/01032016-bootsgesetz", "/lrgv/gesetz/01012022-bootsgesetz"


def sent(path: str) -> bytes:
    return f'<html><head><meta http-equiv="refresh" content="0; url={NW}{path}"></head></html>'.encode()


class NordrheinWestfalen(State):
    act, article, place = "de-nw/99901", "4", "de-nw"

    def setUp(self) -> None:
        super().setUp()
        self.site[TERM] = sent(V2)
        self.site[NW + V2] = nrw("01.01.2022", NEW_BODY, others=(("01.03.2016", V1),))
        self.site[NW + V1] = nrw("01.03.2016", "", "31.12.2021", file="/system/files/BH/1.htm")
        self.site[f"{NW}/system/files/BH/1.htm"] = WORD.encode()
        self.site[SEARCH] = json.dumps({"hits": {"hits": [{"_source": {"field_historically": [False]}}]}}).encode()

    def test_two_wordings_and_the_checks_on_a_quotation(self) -> None:
        self.the_checks_on_a_quotation("§ 4")
        _, saved = self.compare("2020-05-01", "2023-05-01")
        self.assertIn("### p_4 — § 4: Meldung [text of the act since 20160301]\n(1) " + OLD, saved)
        self.assertIn("### p_4 — § 4: Meldung [text of the act since 20220101]\n(1) " + NEW + "\na) höchstens 10 m² groß", saved)
        self.assertIn("in force from 2022-01-01 (https://recht.nrw.de/gvnrw/2021-s90)", saved)
        self.assertNotIn("Ordnungswidrigkeiten", saved)
        self.assertNotIn("Erster Teil", saved)

    def test_the_same_words_in_a_word_file_and_on_a_page_are_the_same(self) -> None:
        self.site[NW + V2] = nrw("01.01.2022", section("§ 4", "Meldung", f"(1) {OLD}"), others=(("01.03.2016", V1),))
        self.assertEqual(self.compare("2020-05-01")[0]["decision"], "same")

    def test_a_rule_that_names_a_later_day_in_numbers_or_in_a_young_act(self) -> None:
        for since, said, decision in (
            ("01.03.2016", "Für ältere Verträge gilt § 4 erst ab dem 01.07.2025.", "choose"),  # the act was changed on 1 January 2022
            ("01.03.2016", "Für ältere Verträge gilt § 4 seit dem 01.07.2022.", "same"),
            ("01.01.2022", "Für ältere Verträge gilt § 4 erst ab dem 1. Juli 2025.", "choose"),  # no act has changed it
            ("01.01.2022", "Für ältere Verträge gilt § 4 erst ab dem 1. 7. 2025.", "choose"),
        ):
            young = since == "01.01.2022"
            self.site[NW + V2] = nrw(
                "01.01.2022", section("§ 4", "Meldung", f"(1) {NEW}", foot="" if young else FOOT) + section("§ 20", "Übergangsvorschriften", said), others=() if young else (("01.03.2016", V1),),
                history="In Kraft getreten am 1. Januar 2022 (GV. NRW. S. 1)." if young else HISTORY)
            record, _ = self.compare("2023-05-01")
            self.assertEqual((record["decision"], record["rules_found"]), (decision, 1), (since, said))

    def test_repealed_inserted_and_missing_provisions(self) -> None:
        record, saved = self.compare("2020-05-01", article="§ 5")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["today"], record["decision"]), ("in_force", "not_in_force", "choose"))
        self.assertIn("Die Gebühr beträgt 20 Euro.\nBoote | Euro", saved)
        self.assertEqual(self.compare("2020-05-01", article="4 a")[0]["act_status"], {"day1": "not_in_force", "today": "in_force"})
        self.fails(EXIT_NOT_FOUND, "has no provision '99'", "text", self.act, "--article", "99")
        self.fails(EXIT_NOT_FOUND, "has no act with the number 99902", "text", "de-nw/99902")

    def test_before_the_act(self) -> None:
        record, _ = self.compare("2016-01-01", "2016-02-20")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"], record["decision"]), ("not_published", "not_yet_in_force", "choose"))
        self.assertTrue(any("an older act can have governed then" in g for g in record["gaps"]))

    def test_an_act_published_anew_has_older_words_under_another_number(self) -> None:
        """The police act has one number up to 2003 and another from then on."""
        self.site[NW + V2] = nrw("01.01.2022", NEW_BODY, others=(("01.03.2016", V1),), title="Bootsgesetz; Bekanntmachung der Neufassung")
        record, _ = self.compare("2015-01-01")
        self.assertEqual((record["act_status"]["day1"], record["decision"]), ("unknown", "incomplete"))

    def test_an_act_that_started_in_parts(self) -> None:
        """Most of the building act of 2018 started in January 2019, though its first text is of August 2018."""
        self.site[NW + V2] = nrw("01.01.2022", NEW_BODY, others=(("01.03.2016", V1),), history=HISTORY.replace("1. März 2016", "1. März 2016 und am 1. Januar 2017"))
        record, _ = self.compare("2016-06-01")
        self.assertEqual((record["act_status"]["day1"], record["decision"]), ("unknown", "incomplete"))
        self.assertTrue(any("started in parts, on 2016-03-01 and 2017-01-01" in g for g in record["gaps"]))
        self.fails(EXIT_UPSTREAM, "started in parts", "text", self.act, "--as-of", "20160601")
        self.assertEqual(self.compare("2020-05-01")[0]["act_status"]["day1"], "in_force")

    def test_a_text_that_cannot_be_read_is_not_known(self) -> None:
        self.site[NW + V2] = nrw("01.01.2022", NEW_BODY, others=(("01.03.2016", ""),))
        record, _ = self.compare("2020-05-01")
        self.assertEqual((record["act_status"]["day1"], record["decision"]), ("unknown", "incomplete"))
        self.assertTrue(any("nicht darstellbar" in g for g in record["gaps"]))
        self.site[NW + V2] = nrw("01.01.2022", NEW_BODY, others=(("01.03.2016", V1),))
        self.site[NW + V1] = nrw("01.03.2016", "", "31.12.2021", file="/system/files/BH/1.pdf")
        self.fails(EXIT_UPSTREAM, "/system/files/BH/1.pdf. Open it", "text", self.act, "--as-of", "20200501")

    def test_a_text_that_holds_a_later_change_or_lacks_one(self) -> None:
        self.assertEqual(self.compare("2017-05-01")[0]["act_status"]["day1"], "unknown")
        self.assertIn("holds a change that started later", self.said)
        self.site[NW + V2] = nrw("01.01.2022", NEW_BODY.replace("am 1. Januar 2022", "am 1. Januar 2021"), others=(("01.03.2016", V1),))
        self.assertEqual(self.compare("2021-05-01")[0]["act_status"]["day1"], "unknown")
        self.assertIn("lacks a change", self.said)

    def test_an_act_that_is_over(self) -> None:
        self.site[NW + V2] = nrw("01.01.2022", NEW_BODY, "30.06.2024", others=(("01.03.2016", V1),), history=HISTORY + " Obsolet geworden durch das Hafengesetz.")
        record, saved = self.compare("2023-05-01")
        self.assertEqual((record["act_status"], record["decision"]), ({"day1": "in_force", "today": "not_in_force"}, "choose"))
        self.assertIn("its last day was 2024-06-30. Obsolet geworden durch das Hafengesetz.", saved)
        self.fails(EXIT_NOT_FOUND, "was not in force", "text", self.act)

    def test_an_act_marked_historic_without_a_last_day_is_not_called_in_force(self) -> None:
        self.site[SEARCH] = json.dumps({"hits": {"hits": [{"_source": {"field_historically": [True]}}]}}).encode()
        self.fails(EXIT_UPSTREAM, "no longer in force and does not say since when", "text", self.act)
        self.site[SEARCH] = b'{"hits": {"hits": []}}'
        self.fails(EXIT_UPSTREAM, "nothing shows whether the act is still in force", "text", self.act)

    def test_a_day_to_come(self) -> None:
        self.site[NW + V2] = nrw("01.01.2022", NEW_BODY, others=(("01.03.2016", V1), ("01.08.2028", "/lrgv/gesetz/01082028-bootsgesetz")))
        self.site[f"{NW}/lrgv/gesetz/01082028-bootsgesetz"] = nrw("01.08.2028", NEW_BODY)
        self.fails(EXIT_USAGE, "announces a text from 2028-08-01", "text", self.act, "--as-of", "20290101")
        self.assertIn("announces a text of the act from 2028-08-01", self.compare("2023-01-01")[1])

    def test_a_broken_answer_is_never_taken_for_a_missing_law(self) -> None:
        for body in (b"", b"<html>Wartung</html>", sent("/lrgv/gesetz/nichts")):
            self.site[TERM] = body
            self.fails(EXIT_UPSTREAM, "", "text", self.act)
        self.site[TERM] = sent(V2)
        self.site[NW + V1] = nrw("01.05.2017", NEW_BODY)  # another text in place of the one asked for
        self.fails(EXIT_UPSTREAM, "is not the text of", "text", self.act, "--as-of", "20200501")
        self.site[NW + V2] = nrw("01.01.2022", NEW_BODY, term="5")
        self.fails(EXIT_UPSTREAM, "is not a text of", "text", self.act)

    def test_search_opens_few_pages(self) -> None:
        def hit(title: str, path: str, over: bool = False) -> dict[str, object]:
            return {"_source": {"field_long_title": [title], "url": [path], "field_historically": [over], "field_document_type_name": ["Gesetz"]}}
        self.site[SEARCH] = json.dumps({"hits": {"hits": [hit("Bootsgesetz, alt", V1, True), hit("Bootsgesetz", V2)]}}).encode()
        self.site[NW + V1] = nrw("01.03.2016", "", term="99900")
        found = self.search("Bootsgesetz")
        self.assertEqual([r["id"] for r in found], ["de-nw/99901", "de-nw/99900"])
        self.assertEqual(found[1]["vigencia_agotada"], "S")
        self.site[SEARCH] = b'{"hits": {"hits": []}}'
        self.fails(EXIT_NOT_FOUND, "No law of Nordrhein-Westfalen", "search", "Flugzeug")
        self.site[SEARCH] = b"<html>"
        self.fails(EXIT_UPSTREAM, "gave no answer", "search", "Bootsgesetz")


# ---------------- Sachsen ----------------

SN = "https://www.revosax.sachsen.de"
CITED = "Bootsgesetz vom 10. Februar 2016 (SächsGVBl. S. 1)"
CHANGED = f"{CITED}, das zuletzt durch Gesetz vom 7. Dezember 2021 (SächsGVBl. S. 90) geändert worden ist"


def part(anchor: str, title: str, *lines: str, level: int = 2) -> str:
    number, _, name = title.partition("|")
    return f'<section data-level="{level}" title="{number} &#160;{name}" id="{anchor}"><h4 class="centre"> {number}<br> {name}</h4>{"".join(x if x.startswith("<") else f"<p>{x}</p>" for x in lines)}</section>'


def sachsen(begins: str, body: str, ends: str = "", versions: tuple[tuple[str, str], ...] = (("1", "01.03.2016 – 31.12.2021"), ("2", "01.01.2022")), quote: str = CHANGED, feet: str = "", number: str = "999") -> bytes:
    listed = "".join(f'<li><a class="law_version_link" href="/vorschrift/{number}.{n}">{said}</a></li>' for n, said in versions)
    return f"""<html><head><title>REVOSax Landesrecht Sachsen - BootsG</title></head><body><ul id="historic-versions">{listed}</ul><main><div>Vollzitat: {quote}</div>
    <article><header id="ef"><h3>Bootsgesetz</h3></header><div id="sections">{body}</div><footer class="fussnoten"><dl>{feet}</dl></footer></article></main>
    <div class="box"><div>Gültigkeitszeitraum</div><p>Fassung gültig ab: {begins}</p>{f"<p>{ends}</p>" if ends else ""}</div></body></html>""".encode()


FEET = '<dt>1</dt><dd id="FNID_1">§ 4 geändert durch <a href="/vorschrift/888#a1">Artikel 1 des Gesetzes vom 7. Dezember 2021</a> (SächsGVBl. S. 90)</dd>'
MARK = '<a class="fussnote_link" href="#FNID_1"><sup>1</sup></a>'
LIST = '<dl class="cf"><dt>1.</dt><dd>Boote, wenn sie</dd><dt> </dt><dd class="td_2">a)</dd><dd>höchstens 10 m² haben,</dd></dl>'
NEW_SN = part("t1", "Teil 1|Vermietung", level=1) + part("p4", "§ 4|Meldung", f'(1) <sup class="satzzahl">1</sup>{NEW}{MARK}', LIST) + part("p5", "§ 5|", "(aufgehoben)") + part("p5a", "§ 5a|Aufsicht", "Das Land führt die Aufsicht.") + part("t2", "Teil 2|Bußgeld, Übergangsvorschriften", level=1) + part("p6", "§ 6|Ordnungswidrigkeiten", "§ 4 ist zu beachten.")
OLD_SN = part("p4", "§ 4|Meldung", f"(1) {OLD}") + part("p5", "§ 5|Gebühr", "Die Gebühr beträgt 20 Euro.")
ACT_888 = sachsen("1. Januar 2022", part("a1", "Artikel 1|Änderung des Bootsgesetzes", "§ 4 wird geändert.") + part("a2", "Artikel 2|", f"{SAVING} Dieses Gesetz tritt am 1. Januar 2022 in Kraft."), versions=(("1", "01.01.2022"),), number="888")


class Sachsen(State):
    act, article, place = "de-sn/999", "4", "de-sn"

    def setUp(self) -> None:
        super().setUp()
        self.site[f"{SN}/vorschrift/999"] = self.site[f"{SN}/vorschrift/999.2"] = sachsen("1. Januar 2022", NEW_SN, feet=FEET)
        self.site[f"{SN}/vorschrift/999.1"] = sachsen("1. März 2016", OLD_SN, "Fassung gültig bis: 31. Dezember 2021", quote=CITED)
        self.site[f"{SN}/vorschrift/888"] = ACT_888

    def test_two_wordings_and_the_checks_on_a_quotation(self) -> None:
        self.the_checks_on_a_quotation("§ 4")
        record, saved = self.compare("2020-05-01", "2023-05-01")
        self.assertIn("### p_4 — § 4: Meldung [text of the act since 20220101]\n(1) " + NEW + "\n1. Boote, wenn sie\na) höchstens 10 m² haben,", saved)
        self.assertEqual(record["changing_acts"], [{"id": "de-sn/888", "rules": 1}])
        self.assertNotIn("Ordnungswidrigkeiten", saved)

    def test_a_changing_act_that_cannot_be_read_is_told(self) -> None:
        self.site[f"{SN}/vorschrift/888"] = sachsen("1. Januar 2025", OLD_SN, number="777")  # its successor came back
        record, _ = self.compare("2020-05-01")
        self.assertTrue(any("was not read here: act of 2021-12-07 (https://www.revosax.sachsen.de/vorschrift/888#a1)" in g for g in record["gaps"]))

    def test_a_part_that_starts_later_than_the_act(self) -> None:
        """The hospital act dates its first text from January 2023, and three sentences of it started two years later."""
        self.site[f"{SN}/vorschrift/999.1"] = sachsen("1. März 2016", OLD_SN + part("p30", "§ 30|Inkrafttreten", "(1) Dieses Gesetz tritt vorbehaltlich des Absatzes 2 am 1. März 2016 in Kraft. (2) § 4 Absatz 1 Satz 2 bis 5 tritt am 1. Januar 2018 in Kraft."), "Fassung gültig bis: 31. Dezember 2021", quote=CITED)
        self.fails(EXIT_UPSTREAM, "may not have started on 2017-06-01", "text", self.act, "--article", "4", "--as-of", "20170601")
        self.assertEqual(self.compare("2017-06-01", "2020-05-01")[0]["decision"], "incomplete")
        self.assertIn("text of the act since 20180101", self.run_law("text", self.act, "--article", "4", "--as-of", "20200501")[1])
        self.assertIn("text of the act since 20160301", self.run_law("text", self.act, "--article", "5", "--as-of", "20170601")[1])

    def test_repealed_inserted_and_missing_provisions(self) -> None:
        self.assertEqual(self.compare("2020-05-01", article="§ 5")[0]["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertEqual(self.compare("2020-05-01", article="5a")[0]["act_status"], {"day1": "not_in_force", "today": "in_force"})
        self.fails(EXIT_NOT_FOUND, "has no provision '99'", "text", self.act, "--article", "99")
        gone = "<html><main>Dieser Link ist aktuell nicht hinterlegt.</main></html>".encode()
        self.site[f"{SN}/vorschrift/998"] = self.site[f"{SN}/vorschrift/998.1"] = gone
        self.fails(EXIT_NOT_FOUND, "no act with the number 998", "text", "de-sn/998")

    def test_before_the_act(self) -> None:
        record, _ = self.compare("2016-01-01", "2016-02-20")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("not_published", "not_yet_in_force"))
        self.site[f"{SN}/vorschrift/999.1"] = sachsen("1. März 2016", OLD_SN, quote=CHANGED)  # the first text of an older act
        self.assertEqual(self.compare("2016-02-20")[0]["act_status"]["day1"], "unknown")

    def test_a_replaced_act_keeps_its_own_texts(self) -> None:
        """/vorschrift/999 leads to the successor once the act is replaced."""
        self.site[f"{SN}/vorschrift/999"] = sachsen("1. August 2023", NEW_SN, versions=(("1", "01.08.2023"),), number="1001")
        only = (("1", "01.03.2016 – 31.07.2023"),)
        self.site[f"{SN}/vorschrift/999.1"] = sachsen("1. März 2016", OLD_SN, "Vorschrift außer Kraft mit Ablauf des: 31. Juli 2023", versions=only, quote=CITED)
        record, saved = self.compare("2020-05-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("repealed at the end of 2023-07-31", saved)
        self.site[f"{SN}/vorschrift/999.1"] = sachsen("1. März 2016", OLD_SN, "Fassung gültig bis: 31. Juli 2023", versions=only, quote=CITED)
        self.assertEqual(self.compare("2020-05-01")[0]["act_status"]["today"], "unknown")

    def test_a_change_made_after_the_day_is_told(self) -> None:
        self.site[f"{SN}/vorschrift/999.2"] = self.site[f"{SN}/vorschrift/999"] = sachsen("1. Januar 2022", NEW_SN, feet=FEET.replace("2021", "2022"))
        self.assertTrue(any("made only after that day: act of 2022-12-07" in g for g in self.compare("2022-05-01")[0]["gaps"]))

    def test_a_hole_or_two_texts_on_a_day(self) -> None:
        for said in ("01.03.2016 – 31.12.2018", "01.03.2016 – 30.06.2022"):
            self.site[f"{SN}/vorschrift/999"] = sachsen("1. Januar 2022", NEW_SN, versions=(("1", said), ("2", "01.01.2022")), feet=FEET)
            self.assertEqual(self.compare("2020-05-01" if "2018" in said else "2022-02-01")[0]["decision"], "incomplete")

    def test_a_broken_answer_is_never_taken_for_a_missing_law(self) -> None:
        self.site[f"{SN}/vorschrift/999.1"] = sachsen("1. Januar 2022", NEW_SN)
        self.fails(EXIT_UPSTREAM, "is not the text of", "text", self.act, "--as-of", "20200501")
        for body in (b"", b"<html>Wartung</html>"):
            self.site[f"{SN}/vorschrift/999"] = self.site[f"{SN}/vorschrift/999.1"] = body
            self.fails(EXIT_UPSTREAM, "try again later", "text", self.act)

    def test_search(self) -> None:
        ask = "?search_request[mode]=fullsearch"
        hit = '<div class="result_hit"><p><a href="/vorschrift/{}">BootsG</a></p><p>{}<br>SächsGVBl. 2016 Nr. 1 S. 1<br>Vorschriftentyp: Gesetz</p></div>'
        pages = [f"<html><main><h2>1 Treffer</h2>{hit.format('999-BootsG', '<em>Boots</em>gesetz des Freistaates')}</main></html>", f"<html><main><h2>2 Treffer</h2>{hit.format('999.1', 'x')}{hit.format('55.3', 'Bootsgesetz, alt')}</main></html>"]
        with mock.patch.object(de_laender, "cached_get", lambda url, **how: (200, pages[not any(k.endswith("[valid_day_de]") for k, _ in how["params"])].encode(), {}, url + ask)):
            found = self.search("Bootsgesetz")
        self.assertEqual([(r["id"], r["title"], r.get("vigencia_agotada")) for r in found], [("de-sn/999", "Bootsgesetz des Freistaates (BootsG)", None), ("de-sn/55", "Bootsgesetz, alt (BootsG)", "S")])
        with mock.patch.object(de_laender, "cached_get", lambda url, **how: (200, b"<html>Wartung</html>", {}, url)):
            self.fails(EXIT_UPSTREAM, "gave no list of laws", "search", "Bootsgesetz")


class Numbers(unittest.TestCase):
    def test_numbers_and_addresses(self) -> None:
        for said, number in (
            (TERM, "de-nw/99901"), (f"{SN}/vorschrift/999-BootsG", "de-sn/999"), (f"{SN}/vorschrift/999.2#p4", "de-sn/999"),
            ("https://www.gesetze-bayern.de/Content/Document/BayBootG-4", "de-by/BayBootG"), ("https://www.gesetze-bayern.de/Content/Document/BayBootG/true", "de-by/BayBootG"),
        ):
            self.assertEqual(recognise(said).id, number)

    def test_the_act_and_the_start_of_each_change_in_a_footnote(self) -> None:
        said = "§ 2 geändert durch Gesetz v. 7. 3. 1995 (GV. NW. S. 193); neu gefasst durch Artikel 1 d. Gesetzes v. 16.3.2004 (GV. NRW. S. 1); in Kraft getreten am 1. Mai 2004."
        self.assertEqual([(c.made, c.starts) for c in de_laender.changes_in([(said, "")])], [("19950307", ""), ("20040316", "20040501")])


if __name__ == "__main__":
    unittest.main()
