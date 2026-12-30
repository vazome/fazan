"""Offline tests for fazan/no.py and what it shares in fazan/one_text.py, on a small invented act in the form of Lovdata's files."""
from __future__ import annotations

import bz2
import io
import json
import tarfile
import unittest

from fazan import no
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.applicable import gap_id
from tests.country import CountryCase

LIST, LAWS, RULES = f"{no.API}list", f"{no.API}get/gjeldende-lover.tar.bz2", f"{no.API}get/gjeldende-sentrale-forskrifter.tar.bz2"


def section(number: str, title: str, words: str, note: str = "") -> str:
    told = f'<article class="changesToParent">{note}</article>' if note else ""
    return f'<article class="legalArticle" data-name="§{number.replace(" ", "")}"><h3 class="legalArticleHeader"><span class="legalArticleValue">§ {number}</span>. <span class="legalArticleTitle">{title}</span></h3>{words}{told}</article>'


def act(number: str, title: str, body: str, short: str = "", start: str = "2006-01-01", head: str = "") -> str:
    return (
        f'<!DOCTYPE html><html lang="nb"><body><header class="documentHeader"><dl><dt class="refid">RefID</dt><dd class="refid">{number}</dd><dt class="dateInForce">I kraft fra</dt><dd class="dateInForce">{start}</dd>'
        f'<dt class="title">Tittel</dt><dd class="title">{title}</dd><dt class="titleShort">Korttittel</dt><dd class="titleShort">{short}</dd>{head}<dt class="table-of-contents">Innhold</dt></dl></header><main class="documentBody">{body}</main></body></html>'
    )


P = '<article class="legalP">{}</article>'.format
BIKES = act("lov/2005-06-17-901", "Lov om sykkelutleie", "".join([
    '<section class="section" data-name="kap1"><h2>Kapittel 1. Utleie</h2>',
    section("1-1", "Formål", P("Loven skal gi trygg utleie av sykler.")),
    section("1-2", "Pris", '<article class="numberedLegalP">(1) Utleier skal oppgi samlet pris<sup class="footnotereference">1</sup> før avtalen inngås:<ol class="defaultList"><li data-name="a."><article class="listArticle"><article class="legalP">per time</article></article></li><li data-name="b."><article class="listArticle"><article class="legalP">per døgn</article></article></li></ol></article><footer class="footnotes"><article class="footnote">1 Se egen forskrift.</article></footer>',
            'Endret ved lover <a href="lov/2010-06-04-902">4 juni 2010 nr. 902</a> (ikr. 1 jan 2011), <a href="lov/2020-05-15-903">15 mai 2020 nr. 903</a> (i kraft 1 juli 2021 iflg. <a href="forskrift/2020-05-15-904">res. 15 mai 2020 nr. 904</a>).'),
    section("1-3", "Hjelm", P("Utleier skal tilby hjelm."), "Endret ved lov 12 juni 2009 nr. 905."),
    section("1-4", "Lys", P("Sykkelen skal ha lys."), "Endres ved lov 18 des 2026 nr. 906 (i kraft fra den tid Kongen bestemmer)."),
    section("1-5", "Lås", P("Sykkelen skal ha lås."), "Endres ved lov 1 des 2026 nr. 907 (i kraft 10 des 2026)."),
    section("1-6", "(Opphevet)", "", "Opphevet ved lov 4 juni 2010 nr. 902 (ikr. 1 jan 2011)."),
    section("1-7 a", "Register", "", "Tilføyes ved lov 10 feb 2017 nr. 908 (i kraft fra den tid Kongen bestemmer)."),
    '</section><section class="section" data-name="kap2"><h2>Kapittel 2. Tilsyn</h2><article class="changesToParent">Kapitlet endret ved lov 7 mai 2021 nr. 909 (ikr. 1 juni 2022).</article>',
    section("2-1", "Tilsyn", P("Kommunen fører tilsyn.")),
    '</section><section class="section" data-name="kap3"><h2>Kapittel 3</h2><article class="changesToParent">Overskriften endret ved lov 7 mai 2021 nr. 909 (ikr. 1 juni 2022).</article>',
    section("3-1", "Overgangsregler", P("Avtaler inngått før loven trer i kraft, følger eldre regler.")),
    "</section>",
]), "Sykkelutleieloven")


def archive(*files: tuple[str, str]) -> bytes:
    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode="w") as out:
        for name, text in files:
            info = tarfile.TarInfo(name)
            info.size, info.mtime = len(text.encode()), 1796515200  # 6 December 2026
            out.addfile(info, io.BytesIO(text.encode()))
    return bz2.compress(held.getvalue())


class Norway(CountryCase):
    module, act, article = no, "no/lov/2005-06-17-901", "1-2"

    def setUp(self) -> None:
        super().setUp()
        self.held("2026-12-24T02:31:00Z", ("nl/nl-20050617-901.xml", BIKES), ("nl/nl-20200515-903.xml", act("lov/2020-05-15-903", "Lov om endringer i sykkelutleieloven", P("§ 1-2 skal lyde"), start="2021-07-01")))
        self.site[RULES] = archive(("sf/sf-20200515-0904.xml", act("forskrift/2020-05-15-904", "Forskrift om sykkelpris", section("1", "Pris", P("Prisen oppgis i kroner.")))))

    def held(self, day: str, *files: tuple[str, str]) -> None:
        self.site[LAWS] = archive(*files)
        self.site[LIST] = json.dumps([{"filename": url.rpartition("/")[2], "lastModified": day} for url in (LAWS, RULES)]).encode()

    def ends(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code)
        return stop.exception.reason

    def test_todays_words_with_what_the_source_says_of_their_dates(self) -> None:
        record, saved = self.run_law("text", self.act, "--article", "§ 1-2 (1)")
        self.assertEqual((record["act_status"], record["jurisdiction"], record["official"], record["may_lack"], record["article"]), ("in_force", "no", True, ["the file of the source is of 2026-12-24: a change that started after that day is not in it"], "§ 1-2"))
        self.assertIn("### §1-2 — § 1-2: Pris [in force since 20210701]\n(1) Utleier skal oppgi samlet pris før avtalen inngås:\na. per time\nb. per døgn\n", saved)
        self.assertIn("> [lovdata.no note, not law] Endret ved lover 4 juni 2010 nr. 902", saved)
        self.assertIn("> [lovdata.no note, not law] footnote 1 Se egen forskrift.", saved)
        self.assertIn("temporary change", str(record["gaps"]))

    def test_the_words_are_proven_back_to_the_last_change_and_no_further(self) -> None:
        record, saved = self.compare("2021-07-01")
        self.assertEqual(record["decision"], "same")
        told = " ".join(f"Not looked into: [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])
        quoted = f'"Utleier skal oppgi samlet pris før avtalen inngås" [§ 1-2]({self.file(record)}#day1)\n\n{told}\n'
        self.assertTrue(self.check(quoted, "2021-07-01").startswith("passed"), self.check(quoted, "2021-07-01"))
        record, saved = self.compare("2021-06-30")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertEqual(saved.count("samlet pris"), 1)
        self.assertIn("they were changed after that day: act of 2020-05-15 no. 903 (endret), in force from 2021-07-01", saved)
        self.assertTrue(self.check(f'"Utleier skal oppgi samlet pris før avtalen inngås" [§ 1-2]({self.file(record)}#day1)', "2021-06-30").startswith("blocked"))

    def test_todays_text_is_not_accepted_for_a_day_before_the_change(self) -> None:
        record, _ = self.run_law("text", self.act, "--article", "1-2")
        told = self.check(f'"Utleier skal oppgi samlet pris før avtalen inngås" [§ 1-2]({self.file(record)}#day1)', "2021-06-30")
        self.assertTrue(told.startswith("blocked"))
        self.assertIn("shown for 20210701", told)

    def test_a_provision_without_a_note_holds_from_the_start_of_the_act(self) -> None:
        record, _ = self.compare("2006-01-01", article="1-1")
        self.assertEqual(record["decision"], "same")
        record, saved = self.compare("2005-12-31", article="1-1")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("choose", "not_yet_in_force"))
        self.assertIn("NOT YET IN FORCE on this date: the act started on 20060101", saved)

    def test_a_change_without_a_day_blocks_for_ten_years(self) -> None:
        self.assertEqual(self.compare("2019-06-11", article="1-3")[0]["decision"], "incomplete")
        record, saved = self.compare("2019-06-13", article="1-3")
        self.assertEqual(record["decision"], "same")
        self.assertIn("it is taken as started: say so in the answer", saved)

    def test_a_change_of_the_chapter_counts_and_one_of_its_heading_does_not(self) -> None:
        self.assertEqual(self.compare("2022-05-31", article="2-1")[0]["decision"], "incomplete")
        self.assertEqual(self.compare("2010-01-01", article="3-1")[0]["decision"], "same")

    def test_changes_still_to_come(self) -> None:
        record, saved = self.compare("2026-12-20", article="1-4")
        self.assertEqual(record["decision"], "same")
        self.assertIn("a change was passed, and the source gives no day for its start", saved)
        self.assertIn("a change had started, and the text of the source does not hold it", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "1-5"))
        record, saved = self.run_law("text", self.act, "--article", "1-7a")
        self.assertEqual(record["act_status"], "not_yet_in_force")
        self.assertIn("still to be added", saved)

    def test_a_repealed_provision(self) -> None:
        record, saved = self.compare("2010-01-01", article="1-6")
        self.assertEqual((record["decision"], record["act_status"]), ("incomplete", {"day1": "unknown", "today": "not_in_force"}))
        self.assertIn("repealed from 20110101", saved)

    def test_the_transitional_rules_of_the_act_are_printed(self) -> None:
        _, saved = self.compare("2021-07-01")
        self.assertIn("## no/lov/2005-06-17-901\n\n### §3-1 — § 3-1: Overgangsregler\nAvtaler inngått før loven", saved)

    def test_an_old_file_is_not_todays_law(self) -> None:
        self.held("2026-12-10T02:31:00Z", ("nl/nl-20050617-901.xml", BIKES))
        self.assertEqual(self.compare("2021-07-01")[0]["decision"], "incomplete")
        self.assertIsNone(self.run_law("text", self.act, "--article", "1-2")[0]["unmerged_changes"])

    def test_a_last_change_that_no_note_names_blocks(self) -> None:
        head = '<dt class="lastChangeInForce">x</dt><dd class="lastChangeInForce">2024-01-01</dd><dt class="lastChangedBy">x</dt><dd class="lastChangedBy"><a href="lov/2023-12-15-910">lov/2023-12-15-910</a></dd>'
        self.held("2026-12-24T02:31:00Z", ("nl/nl-20050617-901.xml", BIKES.replace('<dt class="table', head + '<dt class="table')))
        record, saved = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("no note under a provision does", saved)

    def test_a_whole_act(self) -> None:
        record, saved = self.run_law("text", self.act, "--as-of", "20200101")
        self.assertIsNone(record["article"])
        self.assertIn("Loven skal gi trygg utleie", saved)
        self.assertNotIn("samlet pris", saved)
        self.assertIn("have no words here", str(record["gaps"]))

    def test_notes(self) -> None:
        def days(note: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
            done, coming = no.changes(note)
            return [(c.made, c.starts) for c in done], [(c.made, c.starts) for c in coming]

        self.assertEqual(days("Endret ved lov 17 juni 2005 nr. 90 (ikr. 1 jan 2008 iflg. res. 26 jan 2007 nr. 88) som endret ved lov 26 jan 2007 nr. 3."), ([("20050617", "20080101")], []))
        self.assertEqual(days("Endra med lov 19 juni 2009 nr. 109 (ikr. 1 jan 2010). Vert oppheva ved lov 19 juni 2026 nr. 41 (i kraft 1 jan 2027)."), ([("20090619", "20100101")], [("20260619", "20270101")]))
        self.assertEqual(days("Endret ved protokoll nr. 14 til EMK (lov 10 juni 2005 nr. 49, ikr. 1 juni 2010)."), ([("20100601", "20100601")], []))
        self.assertEqual(days("Endret ved frd. 889/2002."), ([("20261225", "")], []))  # not understood: nothing earlier is proven
        self.assertEqual(days("Dette er en uoffisiell oversettelse."), ([], []))

    def test_search(self) -> None:
        self.assertEqual([r["id"] for r in self.search("sykkel")], ["no/lov/2005-06-17-901", "no/lov/2020-05-15-903", "no/forskrift/2020-05-15-904"])
        with self.assertRaises(SystemExit) as stop:
            self.search("traktor")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)

    def test_numbers(self) -> None:
        for said in ("no/lov/2005-06-17-901", "LOV-2005-06-17-901", "https://lovdata.no/dokument/NL/lov/2005-06-17-901/§1-2", "https://lovdata.no/lov/2005-06-17-901", "https://lovdata.no/eli/lov/2005/06/17/901/nor/html"):
            self.assertEqual((recognise(said).id, recognise(said).source), (self.act, "no"), said)
        self.assertEqual(recognise("FOR-2020-05-15-904").id, "no/forskrift/2020-05-15-904")
        self.assertEqual(self.run_law("text", "https://lovdata.no/dokument/NL/lov/2005-06-17-901/§1-2")[0]["article"], "§ 1-2")

    def test_nothing_there_and_a_broken_answer_are_told_apart(self) -> None:
        self.assertIn("can have been repealed", self.ends(EXIT_NOT_FOUND, "text", "no/lov/1999-01-01-1"))
        self.assertIn("has no 9-9 today", self.ends(EXIT_NOT_FOUND, "text", self.act, "--article", "9-9"))
        self.ends(EXIT_USAGE, "text", "BOE-A-1994-26003")
        self.ends(EXIT_USAGE, "text", self.act, "--as-of", "20270101")
        good = dict(self.site)
        for body in (b"", b"<html>Service unavailable</html>", good[LAWS][:200]):
            self.site[LAWS] = body
            self.ends(EXIT_UPSTREAM, "text", self.act)
        self.site[LAWS] = archive(("nl/nl-20050617-901.xml", BIKES.replace("lov/2005-06-17-901</dd>", "lov/2005-06-17-999</dd>")))
        self.assertIn("is not lov/2005-06-17-901", self.ends(EXIT_UPSTREAM, "text", self.act))
        self.site[LAWS] = archive(("nl/nl-20050617-901.xml", ""))
        self.ends(EXIT_UPSTREAM, "text", self.act)
        self.site[LIST] = b"<html></html>"
        self.assertIn("list of free files", self.ends(EXIT_UPSTREAM, "text", self.act))


if __name__ == "__main__":
    unittest.main()
