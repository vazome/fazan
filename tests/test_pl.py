"""Offline tests for fazan/pl.py, on a small invented act in the form of Dziennik Ustaw."""
from __future__ import annotations

import json
import re
import unittest
from unittest import mock

from fazan import _law, pl
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.applicable import gap_id
from tests.country import CountryCase

Page = list[tuple[str, float, float]]


def page(*lines: str) -> Page:
    """The characters of a page. {1a} stands raised, and "~" begins a line in the small type of the footnotes."""
    out: Page = []
    height = 800.0
    for line in lines:
        height -= 14
        size = 9.0 if line.startswith("~") else 10.0
        for part in re.split(r"(\{[^}]*\})", line.removeprefix("~")):
            raised = part.startswith("{")
            out += [(c, 6.5 if raised else size, height + 3 * raised) for c in part.strip("{}")]
        out += [("\r", 1.0, height), ("\n", 1.0, height)]
    return out


def announced(number: str, day: str, named: str, rules: str, *body: str) -> list[Page]:
    return [
        page("DZIENNIK USTAW", "1. Na podstawie art. 16 ust. 1 ogłasza się jednolity tekst ustawy z dnia 5 maja 2015 r. o wypożyczaniu rowerów (Dz. U. poz. 900),",
             f"z uwzględnieniem stanu prawnego na dzień {day} r. oraz zmian wprowadzonych:", named, "2. Podany w załączniku do niniejszego obwieszczenia tekst jednolity ustawy nie obejmuje:", rules, "Marszałek Sejmu: X. Y"),
        page("Dziennik Ustaw – 3 – Poz. 1", "Załącznik do obwieszczenia Marszałka Sejmu", "USTAWA", "z dnia 5 maja 2015 r.", "o wypożyczaniu rowerów", *body),
    ]


A = "ustawą z dnia 1 marca 2018 r. o zmianie ustawy o wypożyczaniu rowerów (Dz. U. poz. 500)"
B = "ustawą z dnia 7 czerwca 2021 r. o zmianie ustawy o wypożyczaniu rowerów (Dz. U. poz. 1100)"
NOTE_B = "ustawy z dnia 7 czerwca 2021 r. o zmianie ustawy o wypożyczaniu rowerów (Dz. U. poz. 1100), która weszła w życie z dniem 1 lipca 2021 r."
ORIGINAL = [page("DZIENNIK USTAW", "USTAWA", "z dnia 5 maja 2015 r.", "Art. 1. Wypożyczający podaje cenę.", "Art. 2. 1. Wypożyczający oferuje kask.", "2. Kask jest bezpłat\x02", "ny.", "Art. 2{1}. Kaucja wynosi 50 zł.",
                 "Art. 3. Rower ma dzwonek.", "Rozdział 2", "Kary", "Art. 4. Kto łamie ustawę, płaci grzywnę.", "Art. 5. Grzywnę nakłada gmina.", "Rozdział 3", "Przepis końcowy", "Art. 6. Ustawa wchodzi w życie po upływie 14 dni od dnia ogłoszenia.")]
FIRST = announced("2019/700", "10 lutego 2019", f"1) {A};", "1) art. 2 ustawy z dnia 1 marca 2018 r. o zmianie ustawy o wypożyczaniu rowerów (Dz. U. poz. 500), który stanowi: „Art. 2. Do umów zawartych przed dniem 1 kwietnia 2018 r. stosuje się przepisy dotychczasowe.”.",
                  "Art. 1.{1)} Wypożyczający podaje pełną cenę.", "Art. 2. 1. Wypożyczający oferuje kask.", "2. Kask jest bezpłat\x02", "ny.", "Art. 2{1}. Kaucja wynosi 50 zł.",
                  "Art. 3.{2)} Rower ma dzwonek.", "Art. 3.{3)} Rower ma dzwonek i światła.", "Rozdział 2", "Kary", "Art. 4. Kto łamie ustawę, płaci grzywnę.", "Art. 5. Grzywnę nakłada gmina.", "Rozdział 3", "Przepis końcowy", "Art. 6. Ustawa wchodzi w życie po upływie 14 dni od dnia ogłoszenia.",
                  "~{1)} W brzmieniu ustalonym przez art. 1 pkt 1 ustawy z dnia 1 marca 2018 r. o zmianie ustawy o wypożyczaniu rowerów (Dz. U. poz. 500), która weszła", "~w życie z dniem 1 kwietnia 2018 r.",
                  "~{2)} W tym brzmieniu obowiązuje do wejścia w życie zmiany, o której mowa w odnośniku 3.", "~{3)} W brzmieniu ustalonym przez art. 1 pkt 2 ustawy, o której mowa w odnośniku 1; wejdzie w życie z dniem 1 marca 2019 r.")
SECOND = announced("2022/800", "15 marca 2022", f"1) {B}.", "1) art. 3 ustawy z dnia 7 czerwca 2021 r. o zmianie ustawy o wypożyczaniu rowerów (Dz. U. poz. 1100), który stanowi: „Art. 3. Ustawa wchodzi w życie z dniem 1 lipca 2021 r.”.",
                   "Art. 1. Wypożyczający podaje pełną cenę.", "Art. 2. 1. Wypożyczający oferuje kask.", "2.{1)} Kask jest płatny.", "2a.{2)} Kask ma atest.", "Art. 2{1}. Kaucja wynosi 50 zł.", "Art. 3. Rower ma dzwonek i światła.",
                   "Rozdział 2", "(uchylony){3)}", "Rozdział 3", "Przepis końcowy", "Art. 6. Ustawa wchodzi w życie po upływie 14 dni od dnia ogłoszenia.", "Art. 21. Rejestr prowadzi gmina.{4)}",
                   f"~{{1)}} W brzmieniu ustalonym przez art. 1 pkt 1 {NOTE_B}", "~{2)} Dodany przez art. 1 pkt 2 ustawy, o której mowa w odnośniku 1.", "~{3)} Przez art. 1 pkt 3 ustawy, o której mowa w odnośniku 1.", "~{4)} Dodany przez art. 1 pkt 4 ustawy, o której mowa w odnośniku 1; wszedł w życie z dniem 1 września 2021 r.")


class Poland(CountryCase):
    module, act, article = pl, "pl/2015/900", "2"

    def setUp(self) -> None:
        super().setUp()
        for patch in (mock.patch.object(pl, "_characters", lambda body: (json.loads(body.removeprefix(b"%PDF")), "")), mock.patch.object(pl.pdfium, "damage", lambda body: "")):
            patch.start()
            self.addCleanup(patch.stop)
        self.data = {
            "ELI": "DU/2015/900", "address": "WDU20150000900", "title": "Ustawa z dnia 5 maja 2015 r. o wypożyczaniu rowerów.", "promulgation": "2015-05-20", "entryIntoForce": "2015-06-04", "inForce": "IN_FORCE",
            "references": {"Inf. o tekście jednolitym": [{"id": "DU/2022/800"}, {"id": "DU/2019/700"}], "Akty zmieniające": [{"id": "DU/2021/1100", "date": "2021-07-01"}, {"id": "DU/2018/500", "date": "2019-03-01"}]},
        }
        self.saved()
        for number, pages in (("2015/900", ORIGINAL), ("2019/700", FIRST), ("2022/800", SECOND)):
            self.pdf(number, pages)

    def saved(self) -> None:
        self.site[f"{pl.API}DU/2015/900"] = json.dumps(self.data).encode()

    def pdf(self, number: str, pages: list[Page]) -> None:
        self.site[f"{pl.API}DU/{number}/text.pdf"] = b"%PDF" + json.dumps(pages).encode()

    def ends(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code)
        return stop.exception.reason

    def words(self, article: str, day: str) -> str:
        return self.run_law("text", self.act, "--article", article, "--as-of", day)[1].partition("\n---\n")[2]

    def test_two_wordings_on_two_dates(self) -> None:
        record, saved = self.compare("2021-06-30", "2021-07-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"], record["act_status"]["day2"], record["jurisdiction"], record["official"]), ("choose", "in_force", "in_force", "pl", True))
        self.assertIn("### art2 — Art. 2 [text of the act on 20210630]\n1. Wypożyczający oferuje kask.\n2. Kask jest bezpłat[¬]ny.\n", saved)  # a line of the PDF ends there, and nothing tells whether with a hyphen
        self.assertIn("### art2 — Art. 2 [in force since 20210701]\n1. Wypożyczający oferuje kask.\n2. Kask jest płatny.\n2a. Kask ma atest.\n", saved)
        self.assertIn("note, not law] footnote 2: Dodany przez", saved)
        self.assertIn("## pl/2021/1100\n\n### rules-2021-1100", saved)
        told = " ".join(f"Not looked into: [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])
        right = f'"Kask jest bezpłatny." [art. 2]({self.file(record)}#day1)\n\n"Ustawa wchodzi w życie z dniem 1 lipca 2021 r." [art. 3]({self.file(record)}#rule)\n\n{told}\n'
        days = ("2021-06-30", "2021-07-01")
        self.assertTrue(self.check(right, *days).startswith("passed"), self.check(right, *days))
        self.assertTrue(self.check(right.replace("bezpłatny", "płatny"), *days).startswith("blocked"))
        self.assertTrue(self.check(right.replace("#day1", "#day2"), *days).startswith("blocked"))

    def test_the_words_of_a_day_can_be_quoted_for_it_and_not_for_the_day_before_the_change(self) -> None:
        record, _ = self.compare("2021-07-01")
        quoted = f'"Kask jest płatny." [art. 2]({self.file(record)}#day1)'
        told = "\n\n" + " ".join(f"Not looked into: [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"]) + "\n"
        self.assertTrue(self.check(quoted + told, "2021-07-01").startswith("passed"), self.check(quoted + told, "2021-07-01"))
        self.assertTrue(self.check(quoted + told, "2021-06-30").startswith("blocked"))

    def test_a_change_printed_before_its_start_is_dated_though_the_next_text_is_silent(self) -> None:
        self.assertIn("Rower ma dzwonek.\n", self.words("3", "20190228"))
        self.assertIn("[in force since 20190301]\nRower ma dzwonek i światła.\n", self.words("3", "20190301"))
        self.assertIn("[in force since 20190301]\nRower ma dzwonek i światła.\n", self.words("3", "20261225"))

    def test_a_start_that_was_announced_and_then_put_off(self) -> None:
        rows = self.data["references"]["Akty zmieniające"]
        record, _ = self.run_law("text", self.act, "--article", "3", "--as-of", "20190301")
        self.assertIn("no later text repeats that day", str(record["gaps"]))
        rows[1]["date"] = "2019-09-01"
        self.saved()
        self.assertIn("may have been put off", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "3", "--as-of", "20190301"))
        self.assertIn("Rower ma dzwonek.\n", self.words("3", "20190228"))
        self.assertIn("[text of the act since 20190901]\nRower ma dzwonek i światła.\n", self.words("3", "20190901"))

    def test_the_act_as_first_printed_gives_the_oldest_words(self) -> None:
        self.assertIn("Wypożyczający podaje cenę.\n", self.words("1", "20180331"))
        self.assertIn("[in force since 20180401]\nWypożyczający podaje pełną cenę.\n", self.words("1", "20180401"))
        record, saved = self.compare("2015-06-03", article="1")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("choose", "not_yet_in_force"))

    def test_the_rule_on_older_cases_is_printed(self) -> None:
        _, saved = self.compare("2018-05-01", article="1")
        self.assertIn("Do umów zawartych przed dniem 1 kwietnia 2018 r. stosuje się przepisy dotychczasowe.", saved)

    def test_a_raised_number_is_another_article(self) -> None:
        for said in ("2(1)", "2[1]", "2¹", "art. 2^1 ust. 1"):
            self.assertIn("### art2-1 — Art. 2(1) [", self.words(said, "20220101"), said)
        self.assertIn("Rejestr prowadzi gmina.", self.words("21", "20220101"))
        self.assertEqual(pl.asked_number("22¹ᵃ § 2"), "22[1a]")

    def test_a_change_with_a_day_of_its_own(self) -> None:
        self.assertEqual(self.run_law("text", self.act, "--article", "21", "--as-of", "20210831")[0]["act_status"], "not_in_force")
        self.assertIn("in force since 20210901", self.words("21", "20210901"))

    def test_a_chapter_repealed_as_a_whole(self) -> None:
        self.assertIn("Grzywnę nakłada gmina.", self.words("5", "20210630"))
        record, saved = self.run_law("text", self.act, "--article", "5", "--as-of", "20210701")
        self.assertEqual(record["act_status"], "not_in_force")

    def test_words_that_differ_without_a_note_are_not_known(self) -> None:
        self.pdf("2022/800", [SECOND[0], [(("9" if c[0] == "5" and SECOND[1][i + 1][0] == "0" else c[0]), *c[1:]) for i, c in enumerate(SECOND[1][:-1])] + SECOND[1][-1:]])
        self.assertIn("no note tells since when", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "2(1)", "--as-of", "20210101"))

    def test_a_change_after_the_last_text_blocks_from_its_day(self) -> None:
        self.coming(".")
        self.assertIn("Dz. U. 2026 poz. 50 from 2026-02-01", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "1"))
        record, _ = self.run_law("text", self.act, "--article", "1", "--as-of", "20260131")
        self.assertIn("start later", str(record["gaps"]))

    def coming(self, clause: str) -> None:
        """An act of 2026 that changes the one of the tests from 1 February 2026."""
        self.data["references"]["Akty zmieniające"].append({"id": "DU/2026/50", "date": "2026-02-01"})
        self.saved()
        self.site[f"{pl.API}DU/2026/50"] = json.dumps({"ELI": "DU/2026/50", "title": "Ustawa z dnia 2 stycznia 2026 r. o zmianie ustawy o wypożyczaniu rowerów", "promulgation": "2026-01-10", "entryIntoForce": "2026-02-01"}).encode()
        self.pdf("2026/50", [page("Art. 1. W ustawie z dnia 5 maja 2015 r. o wypożyczaniu rowerów (Dz. U. poz. 900) w art. 1 dodaje się zdanie: „Cena jest jawna przez cały czas trwania umowy i nie może wzrosnąć.”.", "Art. 2. W ustawie z dnia 1 marca 2016 r. o hulajnogach (Dz. U. poz. 1) uchyla się art. 5.", f"Art. 3. Ustawa wchodzi w życie z dniem 1 lutego 2026 r.{clause}")])

    def test_an_act_whose_parts_start_before_it_blocks_from_the_day_it_is_printed(self) -> None:
        self.coming(", z wyjątkiem art. 1, który wchodzi w życie z dniem następującym po dniu ogłoszenia.")
        self.assertIn("a part of it can have started before", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "1", "--as-of", "20260120"))
        self.assertIn("podaje pełną cenę", self.words("1", "20260109"))

    def test_an_early_part_about_another_act_is_let_through(self) -> None:
        self.coming(", z wyjątkiem art. 2, który wchodzi w życie z dniem następującym po dniu ogłoszenia.")
        self.assertIn("podaje pełną cenę", self.words("1", "20260120"))

    def test_an_article_that_starts_after_its_act(self) -> None:
        last = "Art. 6. Ustawa wchodzi w życie po upływie 14 dni od dnia ogłoszenia, z wyjątkiem: 1) art. 2 ust. 2, który wchodzi w życie z dniem 1 stycznia 2020 r.; 2) art. 4 i 5, które wchodzą w życie po upływie 12 miesięcy od dnia ogłoszenia."
        for number, pages in (("2015/900", ORIGINAL), ("2019/700", FIRST), ("2022/800", SECOND)):
            self.pdf(number, [*pages, page(last)])
        self.assertIn("starts on another day than the act", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "2", "--as-of", "20191231"))
        self.assertIn("[text of the act on 20200101]\n1. Wypożyczający", self.words("2", "20200101"))
        self.assertEqual(self.compare("2019-12-31")[0]["decision"], "incomplete")
        self.assertIn("starts on another day", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "5", "--as-of", "20150701"))
        self.assertIn("podaje cenę", self.words("1", "20150701"))

    def test_articles_in_a_quotation_are_not_those_of_the_act(self) -> None:
        self.pdf("2015/900", [ORIGINAL[0], page("Art. 7. W ustawie o hulajnogach po art. 8 dodaje się art. 8a i 8b w brzmieniu:", "„Art. 8a. Hulajnoga ma dzwonek.", "Art. 8b. Hulajnoga ma światła.”.", "Art. 9. Traci moc ustawa o rowerach.")])
        self.data["references"]["Inf. o tekście jednolitym"] = []
        self.data["references"]["Akty zmieniające"] = []
        self.saved()
        self.assertIn("in a quotation of another act", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "8b", "--as-of", "20160101"))
        self.assertIn("around a quotation", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "7", "--as-of", "20160101"))
        self.assertIn("Traci moc", self.words("9", "20160101"))

    def test_a_judgment_printed_after_the_last_text_blocks(self) -> None:
        self.data["references"]["Orzeczenie TK"] = [{"id": "DU/2023/70"}]
        self.saved()
        self.assertIn("which articles lost their force", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "1"))
        self.assertIn("podaje pełną cenę", self.words("1", "20220301"))

    def test_changed_twice_between_two_texts(self) -> None:
        late = "~{1)} W brzmieniu ustalonym przez art. 1 ustawy z dnia 2 maja 2020 r. o zmianie ustawy (Dz. U. poz. 800), która weszła w życie z dniem 1 czerwca 2020 r.; w brzmieniu ustalonym przez art. 1 pkt 1 " + NOTE_B
        again = [SECOND[0], page("Załącznik do obwieszczenia", "Art. 1. Wypożyczający podaje pełną cenę.", "Art. 2.{1)} Kask jest płatny.", late, "~{2)} " + "Dodany przez art. 1 " + NOTE_B)]
        self.pdf("2022/800", again)
        self.assertIn("Kask jest płatny.", self.words("2", "20210701"))
        self.assertEqual(self.compare("2020-07-01")[0]["decision"], "incomplete")
        self.assertIn("Kask jest bezpłat[¬]ny.", self.words("2", "20190301"))

    def test_words_that_start_later_inside_a_paragraph_are_not_told_apart(self) -> None:
        self.pdf("2022/800", [SECOND[0], page("Załącznik do obwieszczenia", "Art. 1. Cena jest pełna {1)} i jawna.", "~{1)} Dodany przez art. 1 ustawy z dnia 2 marca 2022 r. o zmianie ustawy (Dz. U. poz. 600), która wejdzie w życie z dniem 1 maja 2023 r.")])
        self.assertIn("cannot be told apart", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "1"))

    def test_judgments(self) -> None:
        limit = "~{1)} Uznany za niezgodny z Konstytucją z dniem 5 maja 2020 r. w zakresie, w jakim pomija dzieci, na podstawie wyroku Trybunału Konstytucyjnego."
        self.pdf("2022/800", [SECOND[0], page("Załącznik do obwieszczenia", "Art. 1.{1)} Wypożyczający podaje pełną cenę.", "Art. 2. (utracił moc){2)}", limit, "~{2)} Z dniem 9 maja 2021 r. na podstawie wyroku Trybunału Konstytucyjnego.")])
        self.assertIn("a judgment limits art. 1", str(self.run_law("text", self.act, "--article", "1")[0]["gaps"]))
        self.pdf("2022/800", [SECOND[0], page("Załącznik do obwieszczenia", "Art. 1.{1)} Wypożyczający podaje pełną cenę.", limit.replace(" w zakresie, w jakim pomija dzieci,", ""))])
        self.assertIn("tells of a judgment", self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "1"))

    def test_an_article_whose_number_is_not_understood_never_joins_the_one_before(self) -> None:
        self.pdf("2022/800", [SECOND[0], page("Załącznik do obwieszczenia", "Art. 1. Wypożyczający podaje pełną cenę.", "Art. 1/2 Inna treść.")])
        self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "1")

    def test_an_act_that_ended(self) -> None:
        self.data |= {"inForce": "NOT_IN_FORCE", "repealDate": "2023-01-01"}
        self.saved()
        self.assertEqual(self.compare("2022-12-31", article="1")[0]["act_status"], {"day1": "in_force", "today": "not_in_force"})

    def test_texts_that_no_program_can_read(self) -> None:
        self.data["references"]["Inf. o tekście jednolitym"] = [{"id": "DU/2009/100"}]
        self.data |= {"ELI": "DU/1999/900", "entryIntoForce": "1999-06-04"}
        self.site[f"{pl.API}DU/1999/900"] = json.dumps(self.data).encode()
        self.assertIn("no text since 2012", self.ends(EXIT_UPSTREAM, "text", "pl/1999/900", "--article", "1"))

    def test_a_whole_act(self) -> None:
        record, saved = self.run_law("text", self.act)
        self.assertIsNone(record["article"])
        self.assertIn("Rejestr prowadzi gmina.", saved)
        self.assertIn("### art2-1 — Art. 2(1)", saved)

    def test_numbers_and_dates(self) -> None:
        for said in ("pl/1974/141", "Dz.U. 1974 nr 24 poz. 141", "Dz. U. z 1974 r. Nr 24, poz. 141", "https://isap.sejm.gov.pl/isap.nsf/DocDetails.xsp?id=WDU19740240141", "https://eli.gov.pl/eli/DU/1974/141/ogl", "https://api.sejm.gov.pl/eli/acts/DU/1974/141/text.pdf"):
            self.assertEqual((recognise(said).id, recognise(said).source), ("pl/1974/141", "pl"), said)
        self.assertEqual(_law.dates_in("z dniem 1 września 2026 r. i do dnia 31 grudnia 2027 r."), ["20260901", "20271231"])

    def test_search(self) -> None:
        rows = [{"ELI": "DU/2018/500", "title": "Ustawa z dnia 1 marca 2018 r. o zmianie ustawy o wypożyczaniu rowerów", "status": "obowiązujący"}, {"ELI": "DU/2015/900", "title": self.data["title"], "status": "akt posiada tekst jednolity"}]
        self.site[f"{pl.API}search?title=rowerów&publisher=DU&type=Ustawa&limit=200"] = json.dumps({"items": rows}).encode()
        self.assertEqual([r["id"] for r in self.search("rowerów")], ["pl/2015/900", "pl/2018/500"])
        self.site[f"{pl.API}search?title=traktor&publisher=DU&type=Ustawa&limit=200"] = b'{"items": []}'
        with self.assertRaises(SystemExit) as stop:
            self.search("traktor")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)

    def test_nothing_there_and_a_broken_answer_are_told_apart(self) -> None:
        self.assertIn("has no Art. 99", self.ends(EXIT_NOT_FOUND, "text", self.act, "--article", "99"))
        self.ends(EXIT_NOT_FOUND, "text", "pl/2015/901", "--article", "1")
        self.ends(EXIT_USAGE, "text", self.act, "--article", "xyz")
        self.ends(EXIT_USAGE, "text", "BOE-A-1994-26003")
        self.site[f"{pl.API}DU/2019/700"] = json.dumps({"ELI": "DU/2019/700", "title": "Obwieszczenie w sprawie ogłoszenia jednolitego tekstu ustawy", "references": {"Tekst jednolity dla aktu": [{"id": "DU/2015/900"}]}}).encode()
        self.assertIn("pl/2015/900", self.ends(EXIT_USAGE, "text", "pl/2019/700", "--article", "1"))
        self.site[f"{pl.API}DU/2022/800/text.pdf"] = b"<html>error</html>"
        self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "1")
        self.site[f"{pl.API}DU/2015/900"] = b"<html>error</html>"
        self.ends(EXIT_UPSTREAM, "text", self.act, "--article", "1")


class RealCharacters(unittest.TestCase):
    def test_the_space_behind_a_raised_number_can_come_as_a_line_end(self) -> None:
        for behind, wanted in (("i 5", "art. 18[1] i 5"), (". Tekst", "art. 18[1]. Tekst")):
            row = [(c, 10.0, 700.0) for c in "art. 18"] + [("1", 6.5, 703.0), ("\r", 1.0, 703.0), ("\n", 1.0, 703.0)] + [(c, 10.0, 700.0) for c in behind]
            self.assertEqual([line.text for line in pl._lines(row, 10.0)], [wanted])

    def test_the_size_and_height_of_raised_numbers_come_from_the_pdf(self) -> None:
        stream = b"BT /F1 10 Tf 50 700 Td (Art. 22) Tj /F1 6.5 Tf 3 Ts (1a) Tj 0 Ts /F1 10 Tf (. Text of the article.) Tj 0 -14 Td (Second line.) Tj ET"
        parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                 b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        body, places = b"%PDF-1.4\n", []
        for n, part in enumerate(parts, 1):
            places.append(len(body))
            body += b"%d 0 obj%s endobj\n" % (n, part)
        start = len(body)
        body += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in places) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % start
        pages, problem = pl._characters(body)
        self.assertEqual(problem, "")
        self.assertEqual([line.text for line in pl._lines(pages[0], 10.0)], ["Art. 22[1a]. Text of the article.", "Second line."])


if __name__ == "__main__":
    unittest.main()
