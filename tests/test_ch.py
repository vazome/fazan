"""Swiss federal law from Fedlex, on small invented acts: what a provision said on each date, and what stops a wrong answer."""
from __future__ import annotations

import re
import unittest
from unittest import mock

from fazan import ch, kit, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, RETRIEVED_AT
from fazan.act import recognise
from tests.country import CountryCase

DATA, WEB = ch.DATA, ch.WEB
ACT, OLD_ACT = "eli/cc/1990/100_100_100", "eli/cc/1950/7_7_7"
CHANGER = "eli/oc/2024/50"
OLD = "Der Hafenmeister darf für jede Nacht eine Gebühr von höchstens vierzig Franken verlangen."
NEW = "Der Hafenmeister darf für jede Nacht eine Gebühr von höchstens sechzig Franken verlangen."
RULE = "Für Boote, die vor dem 1. März 2024 angelegt haben, gilt das bisherige Recht."
NOTE = f'Fassung gemäss Ziff. I des BG vom 3. Febr. 2024, in Kraft seit 1. März 2024 (<ref href="{DATA}{CHANGER}">AS <b>2024</b> 50</ref>).'


def note(words: str) -> str:
    return f"<authorialNote><p> {words}</p></authorialNote>"


def article(number: str, words: str, *, notes: str = "", title: str = "Gebühr", eid: str = "") -> str:
    digits, letters = re.match(r"(\d+)(.*)", number).groups()
    eid = eid or f"art_{digits}" + (f"_{letters}" if letters else "")
    body = words if words.startswith("<") or not words else f'<paragraph eId="{eid}/para_1"><num>1</num><content><p> {words}</p></content></paragraph>'
    return f'<article eId="{eid}"><num><b>Art. {digits}</b><i>{letters}</i>{notes and note(notes)}</num>{f"<heading>{title}</heading>" if title else ""}{body}</article>'


def text(*parts: str, extra: str = "") -> bytes:
    return f'<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act name="publicLaw"><meta/><preface><p>Hafengesetz</p></preface><body>{"".join(parts)}</body>{extra}</act></akomaNtoso>'.encode()


def final(title: str, words: str, by: str = CHANGER, eid: str = "disp_u1") -> str:
    head = f'<heading>{title}{note(f"""<ref href="{DATA}{by}">AS 1</ref>""")}</heading>'
    return f'<transitional eId="{eid}">{head}<paragraph eId="{eid}/para"><content><p>{words}</p></content></paragraph></transitional>'


class Swiss(CountryCase):
    module = ch
    act, article = "ch/747.9", "4"

    def setUp(self) -> None:
        super().setUp()
        self.acts = [{"act": DATA + ACT, "state": "x/0", "born": "1989-05-01", "starts": "1990-01-01", "number": "747.9"}]
        self.held = {ACT: [("20210101", "20240229", "xml"), ("20240301", "", "xml")]}
        self.register = [(ACT, "art_4", CHANGER + "/lvl_I", "2024-03-01", "1")]
        self.gazette = {CHANGER: ("Bundesgesetz über die Häfen, Änderung", "xml")}
        self.titles = {ACT: "Bundesgesetz vom 1. Mai 1989 über die Häfen (Hafengesetz, HafG)"}
        self.broken = ""  # the question that the site fails to answer
        self.put("20210101", article("4", OLD), article("5", "Die Nacht beginnt um zehn Uhr."))
        self.put("20240301", article("4", NEW, notes=NOTE), article("5", "Die Nacht beginnt um zehn Uhr."), final("Übergangsbestimmung der Änderung vom 3. Februar 2024", RULE))
        self.site[self.file(CHANGER, "xml")] = text(
            '<level eId="lvl_I"><num>I</num><p>Das Hafengesetz wird wie folgt geändert:</p><p>Art. 4: Diese Änderung tritt in Kraft.</p></level>',
            '<level eId="lvl_II"><num>II</num><p>Der Bundesrat bestimmt das Inkrafttreten.</p><p>Inkrafttreten: 1. März 2024</p></level>',
        )

    def file(self, record: object, form: str = "") -> str:  # type: ignore[override]
        return f"{WEB}filestore/{record}/{form}-7.{form}" if form else super().file(record)  # type: ignore[arg-type]

    def put(self, version: str, *parts: str, act: str = ACT, extra: str = "") -> None:
        self.site[self.file(f"{act}/{version}", "xml")] = text(*parts, extra=extra)

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        if not url.endswith("sparqlendpoint"):
            return super().get(url, **how)
        query = how["params"]["query"]  # type: ignore[index]
        kind, rows = self.answer(query)
        self.asked.append(kind)
        headers = {RETRIEVED_AT: "2026-12-25T00:00:00Z"}
        if kind == self.broken:
            return 200, b"<html>Service unavailable</html>", headers, url
        bindings = "".join("<result>" + "".join(f'<binding name="{k}"><literal>{v}</literal></binding>' for k, v in r.items() if v) + "</result>" for r in rows)
        return 200, f'<sparql xmlns="http://www.w3.org/2005/sparql-results#"><head/><results>{bindings}</results></sparql>'.encode(), headers, url

    def answer(self, query: str) -> tuple[str, list[dict[str, str]]]:
        named = re.findall(rf"<{DATA}(eli/[^>]+)>", query)
        if "impactToLegalResource" in query:
            return "register", [{"to": f"{DATA}{a}/{p}", "by": DATA + by, "date": d, "kind": f"x/{k}"} for a, p, by, d, k in self.register if f'"{DATA}{a}/"' in query]
        if "isMemberOf" in query:
            return "versions", [{"version": f"{DATA}{a}/{v}", "from": ch._law._iso_date(v[:8]), "to": ch._law._iso_date(to) if to else "", **({"format": f"x/{f}", "file": f"{DATA}filestore/{a}/{v}/{f}-7.{f}"} if f else {})} for a in named for v, to, f in self.held.get(a, [])]
        if "titleShort" in query:
            said = re.findall(r'CONTAINS\(LCASE\(STR\(\?title\)\), "([^"]*)"', query)
            short = [form.replace("\\\\", "\\") for form in re.findall(r'REGEX\(STR\(\?title\), "([^"]*)"', query)]
            return "search", [{**r, "title": self.titles[r["act"].removeprefix(DATA)], "lang": "x/DEU"} for r in self.acts if all(w in self.titles[r["act"].removeprefix(DATA)].lower() for w in said) and all(re.search(form, self.titles[r["act"].removeprefix(DATA)], re.I) for form in short)]
        if "ConsolidationAbstract" in query:
            number = re.search(r'STR\(\?n\) = "([^"]*)"', query)
            return "act", [r for r in self.acts if (r["number"] == number[1] if number else r["act"].removeprefix(DATA) in named)]
        return "titles", [{"act": DATA + a, "title": self.titles[a]} for a in named if a in self.titles] + [{"act": DATA + a, "title": self.gazette[a][0], "format": f"x/{self.gazette[a][1]}", "file": f"{DATA}filestore/{a}/{self.gazette[a][1]}-7.{self.gazette[a][1]}"} for a in named if a in self.gazette]

    def stopped(self, *args: str) -> int:
        """The exit code of `text ...`, or of a comparison of an article on some days."""
        with self.assertRaises(SystemExit) as stop:
            self.compare(*args[1:], article=args[0]) if args[0] != "text" else self.run_law(*args)
        return stop.exception.code

    # -- the wording on each date

    def test_two_wordings_and_the_rule_that_chooses(self) -> None:
        days = ("2022-01-01", "2025-01-01")
        record, saved = self.compare(*days)
        self.assertEqual((record["decision"], record["gaps"], record["article"]), ("choose", [], "Art. 4"))
        self.assertIn("Inkrafttreten: 1. März 2024", saved.partition(passages.RULES)[2])
        self.assertNotIn("Diese Änderung tritt in Kraft", saved, "the amendments themselves are no rules on the start")
        file = self.file(record)
        rule = f'"{RULE}" [Regel]({file}#rule).'
        self.assertEqual(self.check(f'Es galt "{OLD}" [Art. 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'Es galt "{OLD}" [Art. 4]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'Es galt "{OLD.replace("vierzig", "fünfzig")}" [Art. 4]({file}#day1). {rule}', *days))
        self.assertIn("quote the deciding sentence", self.check(f'Es galt "{OLD}" [Art. 4]({file}#day1).', *days))

    def test_of_two_versions_on_one_day_the_later_counts(self) -> None:
        self.held[ACT] = [("20210101", "20270101", "xml"), ("20240301", "20270101", "xml")]
        record, saved = self.compare("2025-01-01")
        self.assertIn(NEW, saved)
        self.assertNotIn(OLD, saved)
        self.held[ACT].append(("20240301/2", "", "xml"))
        self.assertEqual(self.compare("2025-01-02")[0]["decision"], "incomplete", "two that begin on the same day")

    def test_a_version_of_the_future_is_told_and_not_shown(self) -> None:
        self.held[ACT] = [("20210101", "20270630", "xml"), ("20270701", "", "xml")]
        self.put("20270701", article("4", NEW))
        self.register = [(ACT, "art_4", CHANGER + "/lvl_I", "2027-07-01", "1")]
        record, saved = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "same")
        self.assertNotIn(NEW, saved)
        self.assertIn("changes again from 2027-07-01", record["notes"][0])

    def test_white_space_of_the_two_converters_is_no_change(self) -> None:
        self.register = []
        self.put("20240301", article("4", '<paragraph eId="p"><num>1 </num><content>\n\t<p>' + OLD.replace(" eine ", "\u00a0<br/>eine\n ") + "</p></content></paragraph>"))
        self.assertEqual(self.compare("2022-01-01")[0]["decision"], "same")

    def test_notes_are_never_the_law(self) -> None:
        record, saved = self.compare("2025-01-01")
        told = "Fassung gemäss Ziff. I des BG vom 3. Febr. 2024, in Kraft seit 1. März 2024 (AS 2024 50)."
        self.assertIn(f"> [Fedlex note, not law] {told}", saved)
        self.assertIn("blocked", self.check(f'Es gilt "{told}" [Art. 4]({self.file(record)}#day1).', "2025-01-01"))

    def test_lists_tables_and_images_keep_their_words(self) -> None:
        self.put("20240301", article("4", (
            '<paragraph eId="p"><num>2</num><content><blockList><listIntroduction> Frei sind:</listIntroduction><item><num>a. </num><blockList><listIntroduction>Boote:</listIntroduction>'
            '<item><num>1. </num><p>der Polizei;</p></item></blockList></item></blockList><table><tr><td><p>CO<sub>2</sub></p></td><td><p>5 Franken</p></td></tr></table><p><img src="x.png"/></p></content></paragraph>'
        )))
        saved = self.compare("2025-01-01")[1]
        for line in ("\n2 Frei sind:\n", "\na. Boote:\n", "\n1. der Polizei;\n", "\nCO2 | 5 Franken\n", "[IMAGE: see the official page]"):
            self.assertIn(line, saved)

    # -- not every day can be read

    def test_a_day_with_only_a_pdf_is_not_known(self) -> None:
        self.held[ACT] = [("20100101", "20201231", "pdf-a"), *self.held[ACT]]
        record, saved = self.compare("2015-01-01", "2016-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn(self.file(f"{ACT}/20100101", "pdf-a"), record["gaps"][0])
        self.assertNotIn("NOT IN FORCE", saved)
        shown = kit.describe(self.dir, {**record, "path": self.file(record)}, {})
        self.assertNotIn("The same words as on", shown)
        self.assertEqual(self.stopped("text", self.act, "--article", "4", "--as-of", "2015-01-01"), EXIT_UPSTREAM)

    def test_an_older_text_never_stands_in_for_one_that_cannot_be_read(self) -> None:
        self.held[ACT] = [("20110101", "20111231", "xml"), ("20120101", "20240229", "pdf-a"), ("20240301", "", "xml")]
        self.put("20110101", article("4", OLD))
        self.assertEqual(self.compare("2011-06-01", "2015-01-01")[0]["act_status"], {"day1": "in_force", "day2": "unknown", "today": "in_force"})

    def test_a_hole_between_two_versions_is_not_filled(self) -> None:
        self.held[ACT][0] = ("20210101", "20221231", "xml")
        record, _ = self.compare("2023-06-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("ends on 2022-12-31, and none follows it", record["gaps"][0])

    def test_a_site_that_fails_is_never_an_act_that_does_not_exist(self) -> None:
        for question in ("act", "versions", "register", "titles"):
            self.broken = question
            self.assertEqual(self.stopped("4", "2022-01-01"), EXIT_UPSTREAM, question)
        self.broken = ""
        for body in (b"<html>busy</html>", b"<akomaNtoso><act>"):
            self.site[self.file(f"{ACT}/20240301", "xml")] = body
            self.assertEqual(self.stopped("4", "2022-01-01"), EXIT_UPSTREAM)
        with mock.patch("fazan.jolux.MAX_ROWS", 1):
            self.assertEqual(self.stopped("4", "2022-01-01"), EXIT_UPSTREAM, "a cut answer")

    # -- in force or not

    def test_before_the_act_and_after_its_repeal(self) -> None:
        self.assertEqual(self.compare("1980-01-01", "1989-08-01")[0]["act_status"], {"day1": "not_published", "day2": "not_yet_in_force", "today": "in_force"})
        self.acts[0] |= {"state": "x/3", "ends": "2025-06-01"}
        self.held[ACT][1] = ("20240301", "20250531", "xml")
        record, saved = self.compare("2025-05-31", "2025-06-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("ACT NOT IN FORCE since 20250601", saved)
        self.assertIn("blocked", self.check(f'Es gilt "{NEW}" [Art. 4]({self.file(record)}#day2).', "2025-05-31", "2025-06-01"))

    def test_other_states_of_an_act_are_a_doubt(self) -> None:
        for state, words in (("1", "no longer published"), ("5", "suspended"), ("3", "gives no day"), ("", "has no state")):
            self.acts[0]["state"] = f"x/{state}" if state else ""
            record, saved = self.compare("2025-01-01")
            self.assertEqual(record["act_status"]["today"], "unknown", state)
            self.assertIn(words, saved)
            self.assertIn("blocked", self.check(f'Es gilt "{NEW}" [Art. 4]({self.file(record)}#day1).', "2025-01-01"))

    def test_the_number_of_a_repealed_act_goes_to_the_next_one(self) -> None:
        self.acts.append({"act": DATA + OLD_ACT, "state": "x/3", "born": "1949-01-01", "starts": "1950-01-01", "ends": "1990-01-01", "number": "747.9"})
        self.titles[OLD_ACT] = "Bundesgesetz vom 1. Januar 1949 über die Häfen"
        self.held[OLD_ACT] = [("19500101", "19891231", "xml")]
        self.put("19500101", article("4", "Die Nacht ist frei."), act=OLD_ACT)
        record, _ = self.compare("1970-01-01")
        self.assertTrue(any("ch/cc/1950/7_7_7 (from 1950-01-01 to 1990-01-01)" in g for g in record["gaps"]))
        self.assertEqual(self.compare("1995-01-01")[0]["gaps"][1:], [], "the older act was over by then")
        old, saved = self.run_law("text", "ch/cc/1950/7_7_7", "--article", "4", "--as-of", "1970-01-01")
        self.assertEqual((old["id"], old["act_status"]), ("ch/cc/1950/7_7_7", "in_force"))
        self.assertIn("Die Nacht ist frei.", saved)
        self.assertEqual([r["id"] for r in self.search("Häfen")], ["ch/747.9", "ch/cc/1950/7_7_7"])
        self.assertEqual(self.run_law("text", f"ch/{ACT.removeprefix('eli/')}")[0]["id"], "ch/747.9", "one act has one number")

    def test_a_repealed_article_and_one_inside_a_repealed_range(self) -> None:
        gone = 'Aufgehoben durch Ziff. I des BG vom 3. Febr. 2024, mit Wirkung seit 1. März 2024 (AS 2024 50).'
        self.put("20210101", article("6b", OLD))
        self.put("20240301", f'<article eId="art_6_a_6_d"><num><b>Art. 6</b><i>a–</i><b>6</b><i>d</i>{note(gone)}</num></article>')
        record, saved = self.compare("2022-01-01", article="6b")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: repealed from 20240301", saved)
        self.assertEqual(self.stopped("6e", "2022-01-01"), EXIT_NOT_FOUND)

    def test_an_article_inserted_later(self) -> None:
        self.put("20240301", article("4a", NEW, eid="art_4_a_bis").replace("</i>", "</i><sup>bis </sup>"))
        for said in ("4abis", "Art. 4a bis Abs. 1", "art. 4a bis al. 2"):
            record, saved = self.compare("2022-01-01", article=said)
            self.assertEqual((record["article"], record["act_status"]["day1"]), ("Art. 4abis", "not_in_force"))
            self.assertIn("no such provision in the version of this date", saved)

    def test_a_note_can_limit_the_words_in_time(self) -> None:
        for told, words in (("Eingefügt durch Ziff. I, in Kraft vom 1. März 2024 bis zum 31. Dez. 2024", "to 20241231"), ("Fassung gemäss Ziff. I, in Kraft seit 1. Jan. 2027", "20270101 as the start")):
            self.put("20240301", article("4", NEW, notes=told))
            record, _ = self.compare("2025-02-01")
            self.assertTrue(any(words in g for g in record["gaps"]), told)
            self.assertIn("blocked", self.check(f'Es gilt "{NEW}" [Art. 4]({self.file(record)}#day1).', "2025-02-01"))

    # -- changes and rules

    def test_words_changed_without_a_note_are_told(self) -> None:
        self.register = []
        self.put("20240301", article("4", NEW))
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "choose")
        self.assertTrue(any("names no act that changed them" in g for g in record["gaps"]))

    def test_a_note_at_the_title_above_names_the_change(self) -> None:
        self.register = []
        self.put("20240301", f'<title eId="tit_1"><heading>Gebühren{note(NOTE)}</heading>{article("4", NEW)}</title>')
        record, saved = self.compare("2022-01-01")
        self.assertIn("Inkrafttreten: 1. März 2024", saved)
        self.assertEqual(record["gaps"], [])

    def test_a_change_in_another_language_only(self) -> None:
        self.put("20240301", article("4", OLD))
        record, _ = self.compare("2022-01-01")
        self.assertTrue(any("another language" in g for g in record["gaps"]))

    def test_a_changing_act_that_cannot_be_read(self) -> None:
        self.gazette[CHANGER] = (self.gazette[CHANGER][0], "pdf-a")
        self.put("20240301", article("4", NEW, notes=NOTE))
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn(self.file(CHANGER, "pdf-a"), record["gaps"][0])
        self.assertEqual(self.compare("2025-01-01")[0]["decision"], "same", "the change was over before the first date")

    def test_a_change_after_the_version_blocks_the_text(self) -> None:
        record, _ = self.run_law("text", self.act, "--article", "4", "--as-of", "2025-01-01")
        self.assertEqual(record["unmerged_changes"], [])
        self.register.append((ACT, "art_4", "eli/oc/2024/90/lvl_I", "2024-09-01", "1"))
        record, _ = self.run_law("text", self.act, "--article", "4", "--as-of", "2025-02-01")
        self.assertEqual(record["unmerged_changes"], ["eli/oc/2024/90: art_4 changed from 2024-09-01"])
        self.assertIn("blocked", self.check(f'Es gilt "{NEW}" [Art. 4]({self.file(record)}#day1).', "2025-02-01"))
        self.assertTrue(any("does not hold this change yet" in g for g in self.compare("2025-02-01")[0]["gaps"]))

    def test_a_change_in_force_that_the_text_lacks_makes_the_comparison_incomplete(self) -> None:
        self.assertEqual(self.compare("2025-02-01")[0]["decision"], "same")
        for where, date, decision in (("art_4", "2024-09-01", "incomplete"), ("art_4", "", "incomplete"), ("art_4", "2027-09-01", "same"), ("art_5", "2024-09-01", "same")):
            self.register.append((ACT, where, "eli/oc/2024/90/lvl_I", date, "1"))
            self.assertEqual(self.compare("2025-02-01")[0]["decision"], decision, (where, date))
            self.register.pop()

    def test_a_young_act_says_itself_when_it_starts(self) -> None:
        self.acts[0] |= {"born": "2020-05-01", "starts": "2021-01-01"}
        own = "Auf hängige Verfahren ist das bisherige Recht anwendbar."
        self.put("20210101", article("4", OLD), article("9", own, title="Übergangsbestimmungen"), article("8", "Die Verordnung wird aufgehoben.", title="Aufhebung anderer Erlasse und Inkrafttreten"))
        saved = self.compare("2020-06-01", "2022-01-01")[1].partition(passages.RULES)[2]
        self.assertIn(own, saved)
        self.assertNotIn("Die Verordnung wird aufgehoben", saved)

    # -- names

    def test_final_parts_and_annexes_by_their_names(self) -> None:
        annex = '<components><component><doc name="annex"><meta/><mainBody><container name="headerOfAnnex"><block name="num">Anhang 1</block></container><level eId="lvl_u1"><content><p>Liste der Häfen</p></content></level></mainBody></doc></component></components>'
        moved = final("Übergangsbestimmung der Änderung vom 3. Februar 2024", RULE, eid="disp_u9")
        self.put("20210101", article("4", OLD), final("Schlusstitel: Anwendungsbestimmungen", article("4", "Alte Boote bleiben.", eid="disp_u1/art_4")), moved, extra=annex)
        self.put("20240301", article("4", NEW), final("Schlusstitel: Anwendungsbestimmungen", article("4", "Alte Boote bleiben.", eid="disp_u1/art_4")), final("Übergangsbestimmung der Änderung vom 3. Februar 2024", RULE, eid="disp_u2"), extra=annex)
        for said, words in (("SchlT 4", "Alte Boote bleiben."), ("Übergangsbestimmungen 3. Februar 2024", RULE), ("Anhang 1", "Liste der Häfen")):
            record, saved = self.compare("2022-01-01", article=said)
            self.assertIn(words, saved.partition(passages.RULES)[0])
            self.assertNotIn(NEW, saved)
            self.assertEqual(record["decision"], "same", said)
        self.assertEqual(self.stopped("Anhang 11", "2022-01-01"), EXIT_NOT_FOUND)

    def test_numbers_and_addresses(self) -> None:
        for said, number, provision in (
            ("ch/220", "ch/220", ""), ("ch/0.142.112.681", "ch/0.142.112.681", ""), ("https://www.fedlex.admin.ch/eli/cc/27/317_321_377/de#art_329_g", "ch/cc/27/317_321_377", "#art_329_g"),
            ("https://www.fedlex.admin.ch/eli/cc/2022/491/20230901/fr", "ch/cc/2022/491", ""), ("ch/cc/27/317_321_377#art_5", "ch/cc/27/317_321_377", "#art_5"),
        ):
            named = recognise(said)
            self.assertEqual((named.id, named.provision, named.source), (number, provision, "ch"), said)
        for other in ("220", "ch/", 'ch/2"', "https://www.fedlex.admin.ch.example.org/eli/cc/2022/491"):
            self.assertIsNone(recognise(other), other)
        record, _ = self.run_law("text", f"{WEB}{ACT}/de#art_4")
        self.assertEqual((record["id"], record["article"]), ("ch/747.9", "Art. 4"))
        record, saved = self.run_law("text", f"{WEB}{ACT}/20210101/fr#art_4")
        self.assertEqual((record["version_or_as_of"], record["text_language"]), ("20210101", "fr"))
        self.assertIn(OLD, saved)

    def test_a_provision_or_an_act_that_does_not_exist(self) -> None:
        self.assertEqual(self.stopped("99", "2022-01-01"), EXIT_NOT_FOUND)
        self.act = "ch/748.1"
        self.assertEqual(self.stopped("4", "2022-01-01"), EXIT_NOT_FOUND)

    # -- text and search

    def test_a_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        same = "Die Nacht beginnt um zehn Uhr."
        self.compare("2022-01-01", article="5")
        self.compare("2020-12-31", article="5")
        for more in (("--article", "5"), ()):
            record, saved = self.run_law("text", self.act, *more, "--as-of", "2022-01-01")
            self.assertEqual((record["jurisdiction"], record["official"], record["kind"], record["version_or_as_of"]), ("ch", True, "law", "20220101"))
            self.assertIn("Federal Chancellery", saved.partition("\n---\n")[0])
            said = lambda words: f'Es galt "{words}" [Art. 5]({self.file(record)}#day1).'  # noqa: E731, B023
            self.assertEqual(self.check(said(same), "2022-01-01"), "passed ")
            self.assertIn("blocked", self.check(said(same.replace("zehn", "elf")), "2022-01-01"))
            # Fedlex dates the version, so nothing is known of the day before it.
            self.assertIn("this wording is shown for 20210101 to 20220101, not for 20201231", self.check(said(same), "2020-12-31"))

    def test_a_text_before_the_act_is_not_found(self) -> None:
        self.assertEqual(self.stopped("text", self.act, "--as-of", "1985-01-01"), EXIT_NOT_FOUND)

    def test_languages_have_files_of_their_own(self) -> None:
        names = {self.run_law("applicable", self.act, "--article", "4", "--event", "day1=2025-01-01", "--lang", lang)[0]["path"] for lang in ("de", "fr")}
        self.assertEqual(len(names), 2)

    def test_search(self) -> None:
        self.titles[ACT] += " CO&lt;sub&gt;2&lt;/sub&gt;"
        found = self.search("Häfen Bundesgesetz")[0]
        self.assertEqual((found["id"], found["title"][-4:]), ("ch/747.9", " CO2"))
        self.assertEqual(self.search("die")[0]["id"], "ch/747.9")
        for query in ("Eisenbahn", "eng", "ges"):  # the short ones are only parts of words
            with self.assertRaises(SystemExit) as stop:
                self.search(query)
            self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)
        self.broken = "search"
        with self.assertRaises(SystemExit) as stop:
            self.search("Häfen")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)

    def test_a_quote_mark_cannot_leave_the_query(self) -> None:
        self.assertEqual(ch.quoted('a"} b\\'), '"a\\"} b\\\\"')


class Shown(unittest.TestCase):
    def test_a_german_date_does_not_end_a_sentence(self) -> None:
        record = {"path": "x.md", "decision": "choose", "id": "ch/1", "events": {"day1": "20240101"}, "article": "Art. 1", "jurisdiction": "ch"}
        lines = [passages.RULES, "## ch/1: Gesetz", "### a — Schluss", "Es gilt ab dem 1. März 2024. Der Bundesrat regelt den Rest."]
        shown = "\n".join(kit._rules(record, lines, passages.read("\n".join(lines)), {}, False))
        self.assertIn('"Es gilt ab dem 1. März 2024."', shown)


if __name__ == "__main__":
    unittest.main()
