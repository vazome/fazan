"""Slovak law from Slov-Lex, on small invented acts: what a provision said on each date, and what stops a wrong answer."""
from __future__ import annotations

import json
from typing import Any

from fazan import _law, kit, passages, sk
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from tests.country import CountryCase

HARBOUR, CHANGER, REPEALER = "2001/901", "2020/902", "2023/903"
OLD = "Správca prístavu môže za každú noc vyberať poplatok najviac štyridsať eur."
NEW = "Správca prístavu môže za každú noc vyberať poplatok najviac šesťdesiat eur."
RULE = "Zmluvy o státí uzavreté pred 1. júnom 2020 sa spravujú § 4 v znení účinnom do 31. mája 2020."
STARTS = "Tento zákon nadobúda účinnosť 1. júna 2020."
FINE = "Prístav zverejní cenník."


def text(anchor: str, words: str) -> str:
    return f'<div class="text" id="{anchor}.text"> {words}\n   </div>'


def par(number: str, title: str, *words: str, kind: str = "paragraf", sign: str = "§", extra: str = "") -> str:
    anchor = f"{kind}-{number}"
    head = f'<div class="{kind}Nadpis NADPIS" id="{anchor}.nadpis">{title}</div>' if title else ""
    inside = "".join(
        f'<div class="odsek Skupina  modified " id="{anchor}.odsek-{n}"><div class="odsekOznacenie">{f"({n})" if len(words) > 1 else ""}</div>{text(f"{anchor}.odsek-{n}", w)}</div>' for n, w in enumerate(words, 1)
    )
    return f'<div class="{kind} Skupina " id="{anchor}"><div class="{kind}Oznacenie" id="{anchor}.oznacenie">{sign} {number}</div>{head}{inside}{extra}</div>'


def group(kind: str, label: str, *inside: str) -> str:
    return f'<div class="{kind} Skupina " id="predpis.{kind}-x"><div class="{kind}Oznacenie">{label}</div>{"".join(inside)}</div>'


def annex(label: str, inside: str) -> str:
    return f'<div class="priloha Skupina " id="prilohy.priloha-x"><div class="prilohaOznacenie">{label}</div>{inside}</div>'


class Slovak(CountryCase):
    module, act, article = sk, "sk/2001/901", "4"

    def setUp(self) -> None:
        super().setUp()
        self.titles: dict[str, tuple[str, str]] = {}  # act -> (title, day it was published)
        self.rows: dict[str, list[tuple[str, str, str]]] = {}  # act -> (first day, last day, changing act with its version)
        self.found: list[dict[str, Any]] = []
        self.search_status = 200
        self.status: dict[str, int] = {}
        self.repealed: dict[str, str] = {}
        self.fine = par("5", "Oznámenie", FINE)
        self.rule = par("20a", "Prechodné ustanovenie k úpravám účinným od 1. júna 2020", RULE)
        self.last = par("21", "Účinnosť", "Tento zákon nadobúda účinnosť 1. januára 2002.")
        self.name(HARBOUR, "Zákon o prístavoch", "20.11.2001")
        self.name(CHANGER, "Zákon, ktorým sa mení zákon č. 901/2001 Z. z. o prístavoch", "10.05.2020")
        self.put(HARBOUR, "", "", par("4", "Poplatok", OLD), self.fine, self.last)
        self.put(HARBOUR, "20020101", "20200531", par("4", "Poplatok", OLD), self.fine, self.last)
        self.put(HARBOUR, "20200601", "", par("4", "Poplatok", NEW), self.fine, self.rule, self.last, by=f"{CHANGER}/20200601")
        quoted = f'<div class="text2"><div class="blokTextu"><div class="citat">{par("4", "Poplatok", NEW)}</div></div></div>'
        self.put(CHANGER, "20200601", "", par("1", "", "Zákon č. 901/2001 Z. z. o prístavoch sa mení takto: § 4 znie:", kind="clanok", sign="Čl.", extra=quoted), par("2", "", STARTS, kind="clanok", sign="Čl."))

    def name(self, path: str, title: str, published: str) -> None:
        self.titles[path] = (title, published)

    def put(self, path: str, begins: str, ends: str, *parts: str, by: str = "", annexes: str = "", notes: str = "") -> None:
        name = begins or sk.FIRST
        self.rows[path] = [r for r in self.rows.get(path, []) if r[0] != begins] + [(begins, ends, by)]
        self.site[f"{sk.SITE}{path}/{name}.html"] = self.page(path, name, "".join(parts), annexes, notes)

    def page(self, path: str, name: str, body: str, annexes: str = "", notes: str = "") -> bytes:
        title, published = self.titles[path]
        year, number = path.split("/")
        over = f'<button class="accordion_relations">Predpis je zrušený</button><div class="panel_relations"><a href="/ezbierky-fe/pravne-predpisy/SK/ZZ/{self.repealed[path]}/">x</a></div>' if path in self.repealed else ""
        return f"""<!DOCTYPE html><html><head><title>Zbierka</title></head><body>
            <div class="paragraf Skupina"><div class="paragrafOznacenie index_element"><a href="#paragraf-4">§ 4</a></div></div>
            <table id="InfoTable"><tr><td>Číslo predpisu:</td><td>{number}/{year}&nbsp;Z.&nbsp;z.</td></tr><tr><td>Názov:</td><td>{title}</td></tr><tr><td>Dátum vyhlásenia:</td><td>{published}</td></tr></table>{over}
            <div class="predpis Skupina " id="predpis"><div class="predpisOznacenie">{number}</div><div class="predpisTyp">ZÁKON</div>{body}<div class="text2">Ján Novák v. r.</div></div>
            <div class="prilohy" id="prilohy">{annexes}</div><div class="poznamky" id="poznamky">{notes}</div><div id="iri" data-iri="/SK/ZZ/{path}/{name}"></div></body>
            </html>""".encode()

    def table(self, path: str) -> bytes:
        iso = lambda day: f"{day[:4]}-{day[4:6]}-{day[6:]}" if day else ""  # noqa: E731
        rows = "".join(
            f'<tr class="effectivenessHistoryItem" data-iri="/SK/ZZ/{path}/{a or sk.FIRST}" data-ucinnostod="{iso(a)}" data-ucinnostdo="{iso(b)}"><td>1.</td><td><a href="{a}.html">x</a></td>'
            f'<td>{"".join(f"""<a href="../../../ZZ/{one}.html">y</a>""" for one in by.split())}</td></tr>' for a, b, by in self.rows[path]
        )
        return f"<html><body><table>{rows}</table></body></html>\n".encode()

    def get(self, url: str, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
        self.asked.append(url)
        headers = {RETRIEVED_AT: "2026-12-25T00:00:00Z"}
        if url == sk.SEARCH:
            self.params = how["params"]
            return self.search_status, json.dumps({"numFound": len(self.found), "start": 0, "docs": self.found}).encode(), headers, url
        path = url.removeprefix(sk.SITE).strip("/")
        body = self.table(path) if path in self.rows else self.site.get(url)
        return self.status.get(url, 200 if body is not None else 404), body or b"<html>404</html>", headers, url

    def listed(self, path: str, title: str, kind: str = "Zákon", published: str = "2020-05-10", begins: str = "2020-06-01", **more: str) -> None:
        year, number = path.split("/")
        self.found.append({"iri": f"/SK/ZZ/{path}/{begins.replace('-', '')}", "nazov": title, "typPredp_value": kind, "cislo": f"{number}/{year} Z.\xa0z.", "vyhlaseny": f"{published}T00:00:00Z", "ucinnyOd": f"{begins}T00:00:00Z", "zodpovedajucaUcinnost": "2026-12-25T00:00:00Z", **more})

    def stopped(self, *args: str) -> int:
        with self.assertRaises(SystemExit) as stop:
            self.compare(*args[1:], article=args[0]) if args[0] != "text" else self.run_law(*args)
        return stop.exception.code

    def text(self, day: str, article: str = "4", act: str = "") -> tuple[dict[str, Any], str]:
        return self.run_law("text", act or self.act, "--article", article, "--as-of", day)

    # -- the wording on each date

    def test_two_wordings_and_the_rule_that_chooses(self) -> None:
        days = ("2015-01-01", "2021-01-01")
        record, saved = self.compare(*days)
        self.assertEqual((record["decision"], record["gaps"], record["article"], record["official"]), ("choose", [], "§ 4", True))
        rules = saved.partition(passages.RULES)[2]
        self.assertIn(RULE, rules)
        self.assertIn(STARTS, rules)
        self.assertNotIn("§ 4 znie", rules, "the amendment itself is no rule on the start")
        self.assertIn("the words changed on 2020-06-01, when these acts changed the act: sk/2020/902", saved)
        file = self.file(record)
        rule = f'"{RULE}" [pravidlo]({file}#rule).'
        self.assertEqual(self.check(f'Platilo "{OLD}" [§ 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'Platilo "{OLD}" [§ 4]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'Platilo "{OLD.replace("štyridsať", "päťdesiat")}" [§ 4]({file}#day1). {rule}', *days))
        self.assertIn("blocked", self.check(f'Platilo "{OLD}" [§ 4]({file}#day1).', *days), "the rule has to be quoted")

    def test_the_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        record, saved = self.text("2015-01-01")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["jurisdiction"], record["version_or_as_of"]), ("in_force", [], "sk", "20150101"))
        self.assertIn("### paragraf-4 — § 4: Poplatok [text of the act since 20020101]", saved)
        self.assertIn(_law.CREDITS["sk"], saved)
        rule = f'"{RULE}" [pravidlo]({self.file(self.compare("2015-01-01")[0])}#rule)'
        self.assertEqual(self.check(f'"{OLD}" [§ 4]({self.file(record)}#day1). {rule}', "2015-01-01"), "passed ")
        self.assertIn("not for 20210101", self.check(f'"{OLD}" [§ 4]({self.file(record)}#day1)', "2021-01-01"))
        whole = self.run_law("text", self.act, "--as-of", "2015-01-01")[1]
        self.assertIn("### paragraf-5", whole)
        self.assertNotIn("Novák", whole)

    def test_the_same_words_on_two_dates(self) -> None:
        record, _ = self.compare("2021-01-01", article="5")
        self.assertEqual((record["decision"], record["gaps"]), ("same", []))

    def test_before_the_act_and_before_its_start(self) -> None:
        record, saved = self.text("2001-12-01")
        self.assertEqual(record["act_status"], "not_yet_in_force")
        self.assertIn("NOT YET IN FORCE on this date: the act starts 20020101", saved)
        self.assertIn("NOT YET IN FORCE", self.check(f'"{OLD}" [§ 4]({self.file(record)}#day1)', "2001-12-01"))
        self.assertEqual(self.stopped("text", self.act, "--article", "4", "--as-of", "2000-01-01"), EXIT_NOT_FOUND)
        self.assertEqual(self.compare("2000-01-01", "2015-01-01")[0]["act_status"]["day1"], "not_published")

    def test_a_repealed_act_and_the_rules_of_the_act_that_repealed_it(self) -> None:
        self.repealed[HARBOUR] = REPEALER
        self.put(HARBOUR, "20200601", "20221231", par("4", "Poplatok", NEW), self.last, by=f"{CHANGER}/20200601")
        self.name(REPEALER, "Prístavný zákon", "01.12.2022")
        kept = "Poplatky vzniknuté pred nadobudnutím účinnosti tohto zákona sa spravujú doterajšími predpismi."
        self.put(REPEALER, "", "", par("1", "Predmet", "Tento zákon upravuje prístavy."), group("cast", "SPOLOČNÉ, PRECHODNÉ A ZÁVEREČNÉ USTANOVENIA", par("50", "", kept), par("50a", "Osobitný poplatok", "Osobitný poplatok je tri eurá."), par("51", "Zrušovacie ustanovenie", "Zrušuje sa zákon č. 901/2001 Z. z.")), par("52", "", "Tento zákon nadobúda účinnosť 1. januára 2023."))
        record, saved = self.compare("2022-06-01", "2023-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"], record["act_status"]["day2"]), ("choose", "in_force", "not_in_force"))
        self.assertIn("ACT NOT IN FORCE since 20230101", saved)
        rules = saved.partition(passages.RULES)[2]
        self.assertIn(kept, rules)
        for other in ("upravuje prístavy", "Zrušuje sa", "Osobitný poplatok"):
            self.assertNotIn(other, rules)
        self.assertEqual(self.text("2022-12-31")[0]["act_status"], "in_force")
        self.repealed.clear()
        self.put(HARBOUR, "20200601", "20221231", par("4", "Poplatok", NEW), self.last, by=f"{CHANGER}/20200601")
        self.assertIn("does not name the act that repealed", " ".join(self.compare("2022-06-01", "2023-06-02")[0]["gaps"]))

    def test_a_provision_that_came_later_or_never(self) -> None:
        self.put(HARBOUR, "20200601", "", par("4", "Poplatok", NEW), par("4a", "Zľava", "Rybári platia polovicu."), self.last, by=f"{CHANGER}/20200601")
        record, saved = self.compare("2015-01-01", "2021-01-01", article="§ 4a ods. 1")
        self.assertEqual((record["decision"], record["article"], record["act_status"]["day1"]), ("choose", "§ 4a", "not_in_force"))
        self.assertIn("NOT IN FORCE on this date: the act has no such provision in the version of this date", saved)
        self.assertEqual(self.text("2015-01-01", "4a")[0]["act_status"], "not_in_force")
        self.assertEqual(self.stopped("99", "2015-01-01"), EXIT_NOT_FOUND)
        self.assertEqual(self.stopped("text", self.act, "--article", "99"), EXIT_NOT_FOUND)
        self.assertEqual(self.stopped("text", "sk/2001/999"), EXIT_NOT_FOUND)
        self.assertEqual(self.stopped("text", self.act, "--article", "niečo"), EXIT_USAGE)
        self.assertEqual(self.stopped("text", "cz/2001/901"), EXIT_USAGE)

    # -- the site fails

    def test_a_failure_is_never_not_found(self) -> None:
        table, page = f"{sk.SITE}{HARBOUR}/", f"{sk.SITE}{HARBOUR}/20200601.html"
        whole = self.site[page]
        for broken in (500, 403):
            self.status = {table: broken}
            self.assertEqual(self.stopped("text", self.act), EXIT_UPSTREAM)
            self.status = {page: broken}
            self.assertEqual(self.stopped("text", self.act), EXIT_UPSTREAM)
        self.status = {}
        for body in (whole[:-400], b"<html>Udrzba</html>", whole.replace(b"/20200601\"></div>", b"/20020101\"></div>")):  # cut short, another page, another version
            self.site[page] = body
            self.assertEqual(self.stopped("text", self.act), EXIT_UPSTREAM)
        del self.site[page]  # listed, and not there
        self.assertEqual(self.stopped("text", self.act), EXIT_UPSTREAM)
        self.site[page] = whole
        self.rows[HARBOUR] = []
        self.assertEqual(self.stopped("text", self.act), EXIT_UPSTREAM)

    def test_versions_that_leave_a_day_open(self) -> None:
        self.put(HARBOUR, "20020101", "20190101", par("4", "Poplatok", OLD), self.last)
        self.assertEqual(self.stopped("text", self.act, "--as-of", "2019-06-01"), EXIT_UPSTREAM)
        record, _ = self.compare("2019-06-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.put(HARBOUR, "20020101", "20200701", par("4", "Poplatok", OLD), self.last)
        self.assertIn("lists two versions", " ".join(self.compare("2020-06-15")[0]["gaps"]))
        self.put(HARBOUR, "20020101", "", par("4", "Poplatok", OLD), self.last)  # the table can leave the end out until the next version has begun
        self.assertEqual(self.text("2021-01-01")[0]["act_status"], "in_force")

    def test_an_act_without_days(self) -> None:
        self.name("2010/904", "Oznámenie o dohode", "01.02.2010")
        self.put("2010/904", "", "", text("predpis", "Ministerstvo oznamuje, že dohoda platí."))
        record, saved = self.run_law("text", "sk/2010/904")
        self.assertEqual((record["act_status"], record["unmerged_changes"]), ("unknown", None))
        self.assertIn("CHECK: Slov-Lex gives no day for the start", saved)
        self.assertIn("Ministerstvo oznamuje", saved)

    # -- what the table of versions does not tell

    def test_a_ruling_that_the_table_does_not_list(self) -> None:
        self.listed("2021/905", "Uznesenie Ústavného súdu o pozastavení účinnosti ustanovenia § 4 ods. 1 zákona č. 901/2001 Z. z. o prístavoch", "Uznesenie", "2021-12-20", "2021-12-20")
        record, saved = self.compare("2022-01-01")
        self.assertIn("the Constitutional Court decided", " ".join(record["gaps"]))
        self.assertIsNone(self.text("2022-01-01")[0]["unmerged_changes"], "the text alone cannot be quoted as law in force")
        self.assertEqual(self.text("2021-12-19")[0]["unmerged_changes"], [], "the ruling was not published yet")
        self.assertEqual(self.compare("2022-01-01", article="5")[0]["gaps"], [], "it names another section")
        self.found[0]["nazov"] = "Nález vo veci nesúladu čl. II bodu 1 zákona č. 902/2020 Z. z., ktorým sa mení zákon č. 901/2001 Z. z. o prístavoch"
        self.assertIn("the Constitutional Court decided", " ".join(self.compare("2022-01-01", article="5")[0]["gaps"]), "it does not say which section")
        self.found[0]["nazov"] = "Uznesenie o pozastavení účinnosti § 4 zákona č. 1901/2001 Z. z."
        self.assertEqual(self.compare("2022-01-01")[0]["gaps"], [], "the number of another act")

    def test_a_new_change_that_the_table_does_not_list(self) -> None:
        self.listed("2026/906", "Zákon, ktorým sa mení a dopĺňa zákon č. 901/2001 Z. z. o prístavoch", published="2026-12-10", begins="2026-12-15")
        self.assertIn("906/2026", " ".join(self.text("2026-12-20")[0]["unmerged_changes"]))
        self.assertEqual(self.text("2026-12-14")[0]["unmerged_changes"], [])
        record, _ = self.compare("2026-12-20")
        self.assertIn("does not hold this change yet", " ".join(record["gaps"]))
        self.assertEqual(record["decision"], "incomplete")
        self.found[0]["vyhlaseny"] = "2023-08-01T00:00:00Z"  # repealed before it began: the table is right to leave it out
        self.assertEqual(self.text("2026-12-20")[0]["unmerged_changes"], [])
        self.found[0] |= {"vyhlaseny": "2026-12-10T00:00:00Z", "nazov": "Zákon, ktorým sa mení zákon č. 5/2004 Z. z. o službách v znení zákona č. 901/2001 Z. z."}
        self.assertEqual(self.text("2026-12-20")[0]["unmerged_changes"], [], "it changes another act")

    def test_without_the_search_nobody_can_tell(self) -> None:
        self.search_status = 403
        self.assertIsNone(self.text("2021-01-01")[0]["unmerged_changes"])
        record, _ = self.compare("2021-01-01", article="5")
        self.assertEqual(record["decision"], "incomplete")
        self.assertEqual(self.stopped("text", "sk/2001/999"), EXIT_NOT_FOUND)

    def test_a_correction_with_a_number_of_its_own(self) -> None:
        self.listed("2013/907", "Redakčné oznámenie o oprave chyby v zákone č. 901/2001 Z. z.", "Redakčné oznámenie")
        self.found[0]["iri"] = "/SK/ZZ/2013/c66-r1/20130913"
        self.assertEqual(self.compare("2021-01-01", article="5")[0]["gaps"], [])

    # -- the day of a change

    def test_the_day_is_found_among_many_versions(self) -> None:
        for year in range(2003, 2020):
            self.put(HARBOUR, f"{year}0101", f"{year}1231" if year < 2019 else "20200531", par("4", "Poplatok", OLD if year < 2010 else NEW), self.last, by=f"{CHANGER}/20200601")
        self.put(HARBOUR, "20020101", "20021231", par("4", "Poplatok", OLD), self.last)
        self.asked.clear()
        record, saved = self.compare("2004-06-01", "2018-06-01")
        self.assertIn("the words changed on 2010-01-01", saved)
        self.assertLess(len([a for a in self.asked if HARBOUR in a]), 12, "it does not read every version")
        self.assertEqual(record["gaps"], [])

    def test_too_many_versions_are_told(self) -> None:
        for year in range(2003, 2020):  # new words each year
            self.put(HARBOUR, f"{year}0101", f"{year}1231" if year < 2019 else "20200531", par("4", "Poplatok", f"Poplatok je {year} eur."), self.last, by=f"{CHANGER}/20200601")
        self.put(HARBOUR, "20020101", "20021231", par("4", "Poplatok", OLD), self.last)
        self.assertIn("the day was not looked for", " ".join(self.compare("2004-06-01", "2018-06-01")[0]["gaps"]))
        saved = self.compare("2016-06-01", "2018-06-01")[1]
        for year in (2017, 2018):
            self.assertIn(f"the words changed on {year}-01-01", saved, "the years of the case come before those that lie ahead of it")

    def test_a_transitional_provision_of_long_ago_is_named(self) -> None:
        old, new = "Zmluvy podľa § 4 uzavreté pred 1. marcom 2005 zostávajú platné.", "Podľa § 4 sa postupuje aj v starých veciach."
        self.put(HARBOUR, "20200601", "", par("4", "Poplatok", NEW), par("18", "Prechodné ustanovenia účinné od 1. marca 2005", old), par("19", "Prechodné ustanovenia", new), self.last, by=f"{CHANGER}/20200601")
        saved = self.compare("2015-01-01", "2021-01-01")[1]
        self.assertNotIn(old, saved)
        self.assertIn("not printed here: § 18", saved)
        self.assertIn(new, saved.partition(passages.RULES)[2], "without a day in its title it can hold for any case")
        self.assertIn(old, self.compare("2006-01-01", "2021-01-01")[1])

    def test_an_act_that_came_in_on_two_days_is_read_once(self) -> None:
        self.put(HARBOUR, "20210101", "", par("4", "Poplatok", NEW + " Deti neplatia."), self.rule, self.last, by=f"{CHANGER}/20210101")
        self.put(HARBOUR, "20200601", "20201231", par("4", "Poplatok", NEW), self.rule, self.last, by=f"{CHANGER}/20200601")
        self.site[f"{sk.SITE}{CHANGER}/20210101.html"] = self.site[f"{sk.SITE}{CHANGER}/20200601.html"]
        record, saved = self.compare("2019-01-01", "2022-01-01")
        self.assertEqual((record["gaps"], saved.count("## sk/2020/902")), ([], 1))
        del self.site[f"{sk.SITE}{CHANGER}/20210101.html"]
        record, _ = self.compare("2019-01-01", "2022-01-02")
        self.assertEqual(record["decision"], "incomplete")

    # -- the page

    def test_footnotes_tables_points_and_annexes(self) -> None:
        mark = '<a class="citacnyOdkazJednoduchy" href="#poznamky.poznamka-1"><sup>1</sup>)</a>'
        points = f'<div class="pismeno Skupina " id="p"><div class="pismenoOznacenie">a)</div>{text("p", f"podľa predpisu{mark} a plochy (v m<sup>2</sup>),")}</div>'
        table = '<div class="text2"><table><tbody><tr><td>Loď</td><td>Eur</td></tr><tr><td>malá</td><td>1,0</td></tr></tbody></table></div>'
        first = annex("Príloha č. 1 k zákonu č. 901/2001 Z. z.", text("a", "Zoznam"))
        file = annex("Príloha č. 1a k zákonu č. 901/2001 Z. z.", '<div class="text2"><a class="predpis-pdf-priloha" href="x.pdf">Prevziať prílohu - ZNAČKY</a></div>')
        notes = '<div class="poznamka Skupina "><div class="poznamkaOznacenie">1)</div><div class="text">Zákon č. 5/2000 Z. z.</div></div><div class="poznamka Skupina "><div class="poznamkaOznacenie">2)</div><div class="text">Iný.</div></div>'
        self.put(HARBOUR, "20200601", "", par("4", "Poplatok", "Platí sa", extra=points + table), self.last, by=f"{CHANGER}/20200601", annexes=first + file, notes=notes)
        saved = self.text("2021-01-01")[1]
        self.assertIn("Platí sa\na) podľa predpisu a plochy (v m2),\nLoď | Eur\nmalá | 1,0", saved)
        self.assertNotIn("5/2000", saved)
        self.assertIn("### priloha-1 — Príloha č. 1: Príloha č. 1 k zákonu", self.text("2021-01-01", "príloha č. 1")[1])
        record, _ = self.compare("2021-01-01", article="príloha 1a")
        self.assertEqual(record["decision"], "incomplete", "a file that nobody read is never the same")
        self.assertIn("a file of its own", " ".join(record["gaps"]))

    def test_articles_and_headings(self) -> None:
        self.name("1992/908", "Ústava prístavu", "01.10.1992")
        self.put("1992/908", "19921001", "", group("hlava", "PRVÁ HLAVA", par("12", "", "Ľudia sú slobodní.", "Práva patria všetkým.", kind="ustavnyclanok", sign="Čl.")))
        for said in ("12", "čl. 12", "Čl. XII ods. 1"):
            self.assertIn("### clanok-12 — Čl. 12 [", self.text("2000-01-01", said, "sk/1992/908")[1])
        self.assertIn("(1) Ľudia sú slobodní.\n(2) Práva patria všetkým.", self.text("2000-01-01", "12", "sk/1992/908")[1])
        dated = group("skupinaParagrafov", "Prechodné ustanovenia účinné od 1. marca 2015", par("30", "", "Prvé."), par("31", "", "Druhé."))
        self.put(HARBOUR, "20200601", "", group("skupinaParagrafov", "Ceny", par("4", "", NEW)), dated, self.last, by=f"{CHANGER}/20200601")
        self.assertIn("### paragraf-4 — § 4: Ceny [", self.text("2021-01-01")[1])
        self.assertIn("### paragraf-31 — § 31 [", self.text("2021-01-01", "31")[1], "a dated heading does not speak of every section below it")

    def test_which_provisions_a_rule_names(self) -> None:
        said = "Ustanovenia § 5 ods. 2 až 9 a § 241 až 250, § 252b a čl. 7 sa nepoužijú, § 12 písm. a) áno."
        for key, named in (("paragraf-5", True), ("paragraf-7", False), ("paragraf-245", True), ("paragraf-250", True), ("paragraf-250b", False), ("paragraf-252b", True), ("paragraf-252", False), ("clanok-7", True), ("paragraf-12", True), ("clanok-12", False)):
            self.assertEqual(sk.names(said, key), named, key)

    def test_a_start_of_something_else_is_no_rule(self) -> None:
        self.put(HARBOUR, "20020101", "", par("4", "Poplatok", OLD), par("6", "Poriadok", "Prístavný poriadok nadobúda účinnosť dňom, ktorý je v ňom určený."), self.last)
        self.rows[HARBOUR] = [r for r in self.rows[HARBOUR] if r[0] != "20200601"]
        saved = self.compare("2002-06-01")[1].partition(passages.RULES)[2]
        self.assertIn("1. januára 2002", saved)
        self.assertNotIn("poriadok nadobúda", saved)

    # -- numbers, dates, search

    def test_numbers(self) -> None:
        for said in ("sk/2001/901", "901/2001 Z. z.", "č. 901/2001\xa0Z.\xa0z.", "901/2001 Zb.", "https://static.slov-lex.sk/static/SK/ZZ/2001/901/", "https://static.slov-lex.sk/static/SK/ZZ/2001/901/20200601.html#paragraf-4.odsek-1", "https://www.slov-lex.sk/ezbierky/pravne-predpisy/SK/ZZ/2001/901/20200601"):
            found = recognise(said)
            self.assertEqual((found.jurisdiction, found.id), ("sk", "sk/2001/901"), said)
        self.assertEqual(recognise("40/1964 Sb.").id, "cz/1964/40")
        record, saved = self.run_law("text", "https://static.slov-lex.sk/static/SK/ZZ/2001/901/20020101.html#paragraf-4.odsek-1")
        self.assertEqual((record["article"], record["version_or_as_of"]), ("§ 4", "20020101"))
        self.assertIn(OLD, saved)

    def test_slovak_dates_and_sentences(self) -> None:
        self.assertEqual(_law.dates_in("od 1. januára 2020, pred 1. novembrom 2022, do 31. marca 2021, k 5. máju 2019"), ["20190505", "20200101", "20210331", "20221101"])
        rule = "Podľa § 4 ods. 2 zákona č. 40/1964 Zb. Občiansky zákonník a zákona č. 901/2001 Z. z. O zmluvách uzavretých pred 1. júnom 2020 rozhodne prístav."
        self.put(HARBOUR, "20200601", "", par("4", "Poplatok", NEW), par("20a", "Prechodné ustanovenie účinné od 1. júna 2020", rule), self.last, by=f"{CHANGER}/20200601")
        record, _ = self.compare("2015-01-01", "2021-01-01")
        lines = (self.dir / self.file(record)).read_text(encoding="utf-8").partition("\n---\n")[2].splitlines()
        shown = "\n".join(kit._rules({**record, "path": self.file(record)}, lines, passages.read("\n".join(lines)), {}, False))
        self.assertIn(f'"{rule}"', shown, "a sentence does not end at an abbreviation or at the day of a date")

    def test_search(self) -> None:
        self.listed(CHANGER, "Zákon, ktorým sa mení zákon č. 901/2001 Z. z. o prístavoch")
        self.listed("1970/909", "Zákon o prístavoch", ucinnyDo="2001-12-31T00:00:00Z")
        self.listed("2026/910", "Zákon o prístavoch a lodiach", zodpovedajucaUcinnost="2027-07-01T00:00:00Z")
        self.listed("2005/911", "Vyhláška o poplatkoch v prístavoch")
        self.listed(HARBOUR, "Zákon o prístavoch")
        self.listed("2004/912", "Zákon o cestách")
        rows = self.search("zakon pristavoch")
        self.assertEqual([r["id"] for r in rows], ["sk/2001/901", "sk/1970/909", "sk/2026/910", "sk/2020/902"])
        self.assertEqual((rows[0]["title"], rows[1]["ended"], rows[2]["starts"]), ("Zákon o prístavoch (901/2001 Z. z.)", "20020101", "20270701"))
        self.assertEqual(self.search("prístavy", "--limit", "1")[0]["id"], "sk/2001/901", "another ending of the word")
        self.assertEqual(self.search("901/2001")[0]["id"], "sk/2001/901")
        for query in ("letisko", "§"):
            with self.assertRaises(SystemExit) as stop:
                self.search(query)
            self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)
        self.search_status = 500
        with self.assertRaises(SystemExit) as stop:
            self.search("prístavy")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)
