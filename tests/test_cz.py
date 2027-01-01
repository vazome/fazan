"""Czech law from the open data of e-Sbírka, on small invented acts: what a provision said on each date, and what stops a wrong answer."""
from __future__ import annotations

import gzip
import json
import re
from typing import Any

from fazan import _law, cz, kit, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from tests.country import CountryCase

HARBOUR, CHANGER, REPEALER = "sb/2001/901", "sb/2020/902", "sb/2030/903"
OLD = "Správce přístavu může za každou noc vybírat poplatek nejvýše čtyřicet korun."
NEW = "Správce přístavu může za každou noc vybírat poplatek nejvýše šedesát korun."
RULE = "Smlouvy o stání uzavřené přede dnem 1. června 2020 se řídí § 4 ve znění účinném do tohoto dne."
STARTS = "Tento zákon nabývá účinnosti dnem 1. června 2020."
NOTICE = "Zákon č. 222/2016 Sb. poskytuje Ministerstvu vnitra na nahrání strukturovaných dat aktu do e-Sbírky 30 kalendářních dní."

Node = tuple[str, str, str, list[Any]]  # (end of the address, kind, words, what stands under it)


def par(number: str, title: str, *words: str, kind: str = "Paragraf") -> Node:
    inside: list[Node] = [("frag_1", "Nadpis_pod", title, [])] if title else []
    inside += [(f"odst_{n}", "Odstavec_Dc", f"<var>({n})</var> {w}" if len(words) > 1 else w, []) for n, w in enumerate(words, 1)]
    return (f"par_{number}", kind, f"<var>§ {number}</var>", inside)


def part(at: str, kind: str, words: str, *inside: Node) -> Node:
    return (at, kind, words, list(inside))


def start(words: str, number: str = "20") -> Node:
    return part(f"par_{number}", "Paragraf", f"<var>§ {number}</var>", part("frag_8", "Nadpis_pod", "Účinnost"), part("frag_9", "Block_Ucinnostni_Ustanoveni", "", part("odst_1", "Odstavec_Dc", words)))


def tree(*norm: Node, annexes: list[Node] | None = None, body: str = "norma") -> list[dict[str, str]]:
    """The rows of an act, in the wrong order, as the server sends them."""
    rows: list[dict[str, str]] = []

    def add(node: Node, above: str, order: str) -> None:
        end, kind, words, inside = node
        at = f"{above}/{end}" if end else above
        cited = re.fullmatch(r"par_(\w+)", end)
        rows.append({"at": at, "order": order, "kind": kind, "image": "0", **({"text": words} if words else {}), **({"cit": f"§ {cited[1]}"} if cited else {})})
        for n, child in enumerate(inside, 1):
            add(child, at, f"{order}{n}/")

    whole = [part("prefix", "Virtual_Prefix", "", part("frag_0", "Prefix", "Parlament se usnesl:")), part(body, "Virtual_Norma" if body == "norma" else "Virtual_Novela", "", *norm)]
    add(part("", "Virtual_Document", "", *whole, *([part("prilohy", "Virtual_Prilohy", "", *annexes)] if annexes else [])), "/dokument", "/")
    return rows[::-1]


class Czech(CountryCase):
    module, act, article = cz, "cz/2001/901", "4"

    def setUp(self) -> None:
        super().setUp()
        self.listed: list[dict[str, Any]] = []
        self.versions: dict[str, list[tuple[str, str, str]]] = {}  # act -> (first day, last day, kind)
        self.texts: dict[str, list[dict[str, str]]] = {}
        self.links: list[dict[str, str]] = []
        self.unloaded: list[str] = []
        self.broken: dict[str, tuple[int, bytes]] = {}
        self.fine = par("5", "Oznámení", "Přístav zveřejní ceník.")
        self.old_start = start("Tento zákon nabývá účinnosti dnem 1. ledna 2002.")
        self.list_act(HARBOUR, "Zákon o přístavech", "2002-01-01", short="SPR ")
        self.list_act(CHANGER, "Zákon, kterým se mění zákon č. 901/2001 Sb., o přístavech", "2020-06-01")
        self.put(HARBOUR, "2001-11-20", "2001-12-31", par("4", "Poplatek", OLD), self.fine, self.old_start)
        self.put(HARBOUR, "2002-01-01", "2020-05-31", par("4", "Poplatek", OLD), self.fine, self.old_start)
        self.put(HARBOUR, "2020-06-01", "", par("4", "Poplatek", NEW), self.fine, self.old_start)
        self.put(CHANGER, "2020-06-01", "", part("cl_1", "Clanek", "<var>Čl. I</var>", part("bod_1", "Bod_Dd", f"V § 4 zní: „{NEW}“")),
                 part("cl_2", "Clanek", "<var>Čl. II</var>", part("frag_1", "Nadpis_pod", "Přechodné ustanovení"), part("frag_2", "Block_Prechodne_Ustanoveni_Nov", "", part("odst_1", "Odstavec_Dc", RULE))),
                 part("cl_3", "Clanek", "<var>Čl. III</var>", part("frag_3", "Block_Ucinnostni_Ustanoveni", "", part("odst_2", "Odstavec_Dc", STARTS))), body="novela")
        self.link("UPRAVUJE", "2020-06-01", "par_4/odst_1")

    def list_act(self, path: str, title: str, starts: str, ends: str = "", *, repealed: str = "", kind: str = "ZAKON", law: bool = True, short: str = "", event: dict[str, str] | None = None) -> None:
        collection, year, number = path.split("/")
        self.listed.append({
            "akt-iri": f"esel-esb:eli/cz/{path}", "akt-citace": f"{number}/{year} {cz._COLLECTIONS[collection]}", "metadata-název": title, "metadata-datum-účinnosti-od": starts, "metadata-datum-účinnosti-do": ends or None,
            "metadata-datum-zrušení": repealed or None, "cis-esb-podtyp-právní-akt-položka": kind, "cis-esb-typ-právní-akt-položka": "PRAVPRED" if law else "DALSIAKT", "metadata-datum-schválení": f"{year}-01-05",
            "metadata-další-název": [{"další-název": short}] if short else [], "metadata-účinnost-textem": event,
        })

    def put(self, act: str, begins: str, ends: str, *norm: Node, kind: str = "KONSOL", annexes: list[Node] | None = None, body: str = "norma") -> None:
        self.versions[act] = [v for v in self.versions.get(act, []) if v[0] != begins] + [(begins, ends, kind)]
        self.texts[f"{act}/{begins}"] = tree(*norm, annexes=annexes, body=body)

    def link(self, kind: str, day: str, place: str, *, by: str = "", act: str = HARBOUR, before: str = "2002-01-01") -> None:
        at = lambda version: f"{cz.ELI}{act}/{version}/dokument/norma/{place}"  # noqa: E731
        self.links.append({"l": str(len(self.links)), "kind": kind, "date": day, "by": f"{cz.ELI}{by or CHANGER + '/2020-06-01/dokument/novela/cl_1/bod_1'}", "before": at(before), "after": at(day)})

    def get(self, url: str, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
        headers = {RETRIEVED_AT: "2026-12-25T00:00:00Z"}
        kind, rows = ("acts", []) if url == cz.ACTS else self.answer(how["params"]["query"])
        self.asked.append(kind)
        if kind in self.broken:
            return *self.broken[kind], headers, url
        if kind == "acts":
            return 200, gzip.compress(json.dumps({"položky": self.listed}).encode()), headers, url
        return 200, json.dumps({"results": {"bindings": [{k: {"value": v} for k, v in r.items()} for r in rows]}}).encode(), headers, url

    def answer(self, query: str) -> tuple[str, list[dict[str, str]]]:
        self.assertNotIn("ORDER BY", query, "the server then sends wrong addresses")
        if "má-poslední-znění" in query:
            act = re.search(rf"<{cz.ELI}([^>]+)>", query)[1]
            held = self.versions.get(act, [])
            last = f"{cz.ELI}{act}/{max(v[0] for v in held)}" if held else ""
            return "versions", [{"v": f"{cz.ELI}{act}/{a}", "from": a if a > "0001" else "2001-11-20", "kind": f"x/{k}", "last": last, **({"to": b} if b else {})} for a, b, k in reversed(held)]
        if "COUNT(DISTINCT ?g)" in query:
            rows = self.texts.get(re.search(rf"<{cz.ELI}([^>]+)>", query)[1], [])
            return "text", [{"n": str(len(rows)), **r} for r in rows]
        if cz._UNLOADED in query:
            return "unloaded", [{"act": cz.ELI + a} for a in self.unloaded]
        if "SELECT ?act ?from" in query:
            return "days", [{"act": cz.ELI + a, "from": v[0], "kind": f"x/{v[2]}"} for a in re.findall(rf"<{cz.ELI}([^>]+)>", query) for v in self.versions.get(a, [])]
        if "SELECT DISTINCT ?act" in query:
            return "came in", [{"act": cz.ELI + a} for a in re.findall(rf"<{cz.ELI}([^>]+)>", query) if any(f"{cz.ELI}{a}/" in r["by"] for r in self.links)]
        if "ZRUSPRED" in query:
            return "repeal", [r for r in self.links if r["kind"] == "ZRUSPRED"]
        place = re.compile(re.search(r'REGEX\(STR\(\?f\), "([^"]*)"\)', query)[1].replace("\\\\", "\\"))
        return "changes", [r for r in self.links if any(place.search(r.get(k, "")) or r.get(k, "").endswith(tuple(re.findall(r'STRENDS\(STR\(\?f\), "([^"]*)"\)', query)) or "\0") for k in ("before", "after"))]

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
        self.assertIn(STARTS, saved.partition(passages.RULES)[2])
        self.assertNotIn("V § 4 zní", saved, "the amendment itself is no rule on the start")
        file = self.file(record)
        rule = f'"{RULE}" [pravidlo]({file}#rule).'
        self.assertEqual(self.check(f'Platilo "{OLD}" [§ 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'Platilo "{OLD}" [§ 4]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'Platilo "{OLD.replace("čtyřicet", "padesát")}" [§ 4]({file}#day1). {rule}', *days))
        self.assertIn("blocked", self.check(f'Platilo "{OLD}" [§ 4]({file}#day1).', *days), "the rule has to be quoted")

    def test_the_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        record, saved = self.text("2015-01-01")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["jurisdiction"]), ("in_force", [], "cz"))
        self.assertIn("### par_4 — § 4: Poplatek [text of the act since 20020101]", saved)
        self.assertIn(_law.CREDITS["cz"], saved)
        rule = f'"{RULE}" [pravidlo]({self.file(self.compare("2015-01-01")[0])}#rule)'
        self.assertEqual(self.check(f'"{OLD}" [§ 4]({self.file(record)}#day1). {rule}', "2015-01-01"), "passed ")
        self.assertIn("not for 20210101", self.check(f'"{OLD}" [§ 4]({self.file(record)}#day1)', "2021-01-01"))
        self.assertIn("### par_5", self.run_law("text", self.act, "--as-of", "2015-01-01")[1])

    def test_the_same_words_on_two_dates(self) -> None:
        record, _ = self.compare("2021-01-01", article="5")
        self.assertEqual((record["decision"], record["gaps"]), ("same", []))

    def test_a_version_begins_with_the_publication_and_the_act_later(self) -> None:
        record, saved = self.text("2001-12-01")
        self.assertEqual(record["act_status"], "not_yet_in_force")
        self.assertIn("NOT YET IN FORCE on this date: the act starts 20020101", saved)
        self.assertIn("NOT YET IN FORCE", self.check(f'"{OLD}" [§ 4]({self.file(record)}#day1)', "2001-12-01"))
        self.assertEqual(self.stopped("text", self.act, "--article", "4", "--as-of", "2000-01-01"), EXIT_NOT_FOUND)
        self.assertEqual(self.compare("2000-01-01", "2015-01-01")[0]["act_status"]["day1"], "not_published")

    def test_a_repealed_act_and_the_rules_of_the_act_that_repealed_it(self) -> None:
        self.listed[0]["metadata-datum-účinnosti-do"], self.listed[0]["metadata-datum-zrušení"] = "2022-12-31", "2023-01-01"
        self.put(HARBOUR, "2020-06-01", "2022-12-31", par("4", "Poplatek", NEW), self.old_start)
        self.list_act(REPEALER, "Zákon přístavní", "2023-01-01")
        kept = "Poplatky vzniklé přede dnem nabytí účinnosti tohoto zákona se řídí dosavadními právními předpisy."
        self.put(REPEALER, "2023-01-01", "", par("1", "Předmět", "Tento zákon upravuje přístavy."), part("frag_7", "Block_Prechodne_Ustanoveni_Nov", "", par("50", "", kept)), par("51", "", "Zrušuje se zákon č. 901/2001 Sb."), start("Tento zákon nabývá účinnosti dnem 1. ledna 2023.", "52"))
        self.links.append({"l": "9", "kind": "ZRUSPRED", "date": "2023-01-01", "by": f"{cz.ELI}{REPEALER}/2023-01-01/dokument/norma/par_51", "before": f"{cz.ELI}{HARBOUR}/2020-06-01/dokument"})
        record, saved = self.compare("2022-06-01", "2023-06-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"], record["act_status"]["day2"]), ("choose", "in_force", "not_in_force"))
        self.assertIn("ACT NOT IN FORCE since 20230101", saved)
        self.assertIn(kept, saved.partition(passages.RULES)[2])
        self.assertNotIn("upravuje přístavy", saved)
        self.links.pop()
        self.assertIn("does not name the act that repealed", " ".join(self.compare("2022-06-01", "2023-06-02")[0]["gaps"]))

    def test_the_first_day_it_is_over(self) -> None:
        self.listed[0]["metadata-datum-účinnosti-do"] = "2022-12-31"  # an act can end without a day of repeal
        self.assertEqual(self.text("2022-12-31")[0]["act_status"], "in_force")
        self.assertEqual(self.text("2023-01-01")[0]["act_status"], "not_in_force")

    def test_repealed_before_it_started_and_listed_twice(self) -> None:
        self.listed[0]["metadata-datum-účinnosti-do"] = "2001-12-31"
        self.assertIn("repealed before it started", self.text("2015-01-01")[1])
        self.listed[0]["metadata-datum-účinnosti-do"] = None
        self.list_act(HARBOUR, "Zákon o přístavech", "2002-01-01", "2010-12-31")
        record, saved = self.text("2015-01-02")
        self.assertEqual(record["act_status"], "unknown")
        self.assertIn("CHECK: e-Sbírka lists this act twice", saved)
        self.assertEqual(self.text("2009-01-01")[0]["act_status"], "in_force", "where the two agree there is no doubt")

    def test_a_start_on_an_event_has_a_stand_in_for_a_day(self) -> None:
        self.listed[0] |= {"metadata-datum-účinnosti-od": "3000-01-09"}
        self.assertEqual(self.text("2015-01-01")[0]["act_status"], "unknown")
        self.listed[0] |= {"metadata-účinnost-textem": {"účinnost-textem-skutečné-datum": "2004-05-01"}}
        self.assertEqual(self.text("2003-01-01")[0]["act_status"], "not_yet_in_force")

    def test_inserted_and_repealed_provisions(self) -> None:
        self.put(HARBOUR, "2020-06-01", "", par("4a", "Sleva", "Kdo stojí týden, platí polovinu."), par("5", "", "zrušen"))
        self.link("VKLADA", "2020-06-01", "par_4a")
        record, saved = self.compare("2015-01-01", "2021-01-01", article="§ 4a odst. 1")
        self.assertEqual((record["article"], record["act_status"]["day1"], record["act_status"]["day2"]), ("§ 4a", "not_in_force", "in_force"))
        self.assertIn("NOT IN FORCE on this date: the act has no such provision", saved)
        self.assertEqual(self.text("2021-01-01", "5")[0]["act_status"], "not_in_force")
        self.assertEqual(self.stopped("text", self.act, "--article", "4", "--as-of", "2021-01-01"), EXIT_NOT_FOUND, "gone from this text and from today's")

    # -- an act that started in parts

    def test_an_act_that_started_in_parts(self) -> None:
        parts = start("Tento zákon nabývá účinnosti dnem 1. ledna 2002, s výjimkou § 4 odst. 5 a § 7 až 9, které nabývají účinnosti dnem 1. ledna 2004, a § 3, který nabývá účinnosti dnem vyhlášení.")
        self.put(HARBOUR, "2001-11-20", "2001-12-31", par("3", "", "Kapitán."), par("4", "", OLD), par("5", "", "Ceník."), parts)
        self.put(HARBOUR, "2002-01-01", "2020-05-31", par("3", "", "Kapitán."), par("4", "", OLD), par("5", "", "Ceník."), par("8", "", "Maják."), parts)
        for day, article, state in (("2003-01-01", "4", "unknown"), ("2003-01-01", "8", "unknown"), ("2003-01-01", "5", "in_force"), ("2005-01-01", "8", "in_force"), ("2001-12-01", "3", "unknown"), ("2001-12-01", "5", "not_yet_in_force")):
            record, saved = self.text(day, article)
            self.assertEqual(record["act_status"], state, (day, article))
            self.assertEqual("CHECK: the act started in parts" in saved, state == "unknown")

    def test_a_start_without_a_day_stays_open_for_years(self) -> None:
        self.put(HARBOUR, "2002-01-01", "2020-05-31", par("4", "", OLD), par("5", "", "Ceník."), start("Tento zákon nabývá účinnosti dnem 1. ledna 2002, s výjimkou § 4, který nabývá účinnosti dnem vstupu smlouvy v platnost."))
        self.assertEqual([self.text(day)[0]["act_status"] for day in ("2003-01-01", "2005-06-01", "2009-01-01")], ["unknown", "unknown", "in_force"])

    # -- changes that are not in the text yet

    def test_a_new_act_that_is_not_loaded_yet(self) -> None:
        self.list_act("sb/2026/910", "Zákon, kterým se mění zákon č. 901/2001 Sb., o přístavech, ve znění zákona č. 902/2020 Sb.", "2026-12-01")
        self.unloaded = ["sb/2026/910"]
        record, _ = self.text("2026-12-10")
        self.assertEqual(len(record["unmerged_changes"]), 1)
        self.assertIn("910/2026 Sb.", record["unmerged_changes"][0])
        self.assertIn("does not hold the changes", self.check(f'"{NEW}" [§ 4]({self.file(record)}#day1)', "2026-12-10"))
        self.assertEqual(self.text("2026-11-30")[0]["unmerged_changes"], [])
        self.assertIn("does not hold this change yet", " ".join(self.compare("2021-01-01", article="5")[0]["gaps"]))
        self.assertEqual(self.text("2026-12-10", act="cz/2020/902", article="čl. II")[0]["unmerged_changes"], [], "named only as an earlier change")

    def test_a_new_act_that_does_not_say_what_it_changes(self) -> None:
        self.list_act("sb/2026/911", "Zákon, kterým se mění některé zákony na úseku plavby", "2026-12-01")
        self.unloaded = ["sb/2026/911"]
        record, _ = self.text("2026-12-10")
        self.assertIsNone(record["unmerged_changes"])
        self.assertIn("nothing shows whether", self.check(f'"{NEW}" [§ 4]({self.file(record)}#day1)', "2026-12-10"))
        record, _ = self.compare("2021-01-01", article="5")
        self.assertEqual(record["decision"], "same")
        self.assertIn("911/2026 Sb.", record["gaps"][0], "the answer has to tell it")

    def test_a_change_that_names_the_act_and_is_not_in_the_text_makes_the_comparison_incomplete(self) -> None:
        self.assertEqual(self.compare("2021-01-01", article="5")[0]["decision"], "same")
        title = "Zákon, kterým se mění zákon č. 901/2001 Sb., o přístavech"
        self.list_act("sb/2026/910", title, "2026-12-01")
        self.unloaded = ["sb/2026/910"]
        record, _ = self.compare("2021-01-01", article="5")
        self.assertEqual((record["decision"], len(record["gaps"])), ("incomplete", 1))
        self.assertEqual(self.compare("2010-01-01", article="4")[0]["decision"], "incomplete", "also when the words differ")
        self.listed.pop()
        self.list_act("sb/2026/910", title, "2027-02-01")
        record, _ = self.compare("2021-01-01", article="5")
        self.assertEqual((record["decision"], record["gaps"]), ("same", []), "it begins later")
        self.assertIn("910/2026 Sb.", " ".join(record["notes"]))
        self.assertEqual(self.compare("2021-01-01", "2027-03-01", article="5")[0]["decision"], "incomplete")
        self.listed.pop()
        self.unloaded = []
        self.list_act("sb/2010/912", title, "2010-03-01")
        self.assertEqual(self.compare("2021-01-01", article="5")[0]["decision"], "incomplete", "no version and no entry of the register shows that it came in")

    def test_an_old_change_that_never_came_in(self) -> None:
        self.list_act("sb/2010/912", "Zákon, kterým se mění zákon č. 901/2001 Sb., o přístavech", "2010-03-01")
        record, saved = self.text("2015-01-01")
        self.assertIsNone(record["unmerged_changes"], "nobody can tell: it blocks")
        self.assertIn("the register does not show the change: https://e-sbirka.gov.cz/sb/2010/912", saved)
        self.assertEqual(self.text("2010-02-01")[0]["unmerged_changes"], [])
        self.link("UPRAVUJE", "2010-04-01", "par_9", by="sb/2010/912/2010-03-01/dokument/novela/cl_1")
        self.assertEqual(self.text("2015-01-02")[0]["unmerged_changes"], [], "the register shows that it came in on another day")

    def test_a_change_listed_with_a_start_before_its_publication(self) -> None:
        self.list_act("sb/2020/917", "Zákon, kterým se mění zákon č. 901/2001 Sb., o přístavech", "2020-01-01")
        self.put("sb/2020/917", "2020-05-20", "", par("1", "", "Mění se přístavy."), kind="VYHLZNE")
        self.assertEqual(self.text("2021-01-01")[0]["unmerged_changes"], [], "a version of the law begins some days after the publication")
        self.list_act("sb/2020/919", "Zákon, kterým se mění zákon č. 901/2001 Sb., o přístavech", "2019-06-01")
        self.put("sb/2020/919", "2020-02-01", "", par("1", "", "Mění se přístavy."), kind="VYHLZNE")
        self.assertEqual(self.text("2021-01-03")[0]["unmerged_changes"], [], "a slip in the year")
        self.list_act("sb/2020/918", "Zákon, kterým se mění zákon č. 901/2001 Sb., o přístavech", "2020-09-01")
        self.put("sb/2020/918", "2020-06-01", "2020-08-31", par("1", "", "Mění se přístavy."))
        self.put("sb/2020/918", "2020-09-01", "", par("1", "", "Mění se přístavy."))
        self.assertIsNone(self.text("2021-01-02")[0]["unmerged_changes"], "published that day, but in force later")

    def test_a_number_inside_the_title_of_another_act(self) -> None:
        self.list_act("sb/2003/913", "Zákon o majácích a o změně zákona č. 901/2001 Sb., o přístavech", "2004-01-01")
        self.link("UPRAVUJE", "2004-01-01", "par_9", by="sb/2003/913/2004-01-01/dokument/norma/par_7")
        self.list_act("sb/2010/914", "Zákon, kterým se mění zákon č. 913/2003 Sb., o majácích a o změně zákona č. 901/2001 Sb., o přístavech", "2010-03-01")
        self.assertEqual(self.text("2015-01-01")[0]["unmerged_changes"], [])
        for title, changed in (
            ("Zákon, kterým se mění zákon č. 1/2000 Sb., o lodích a o doplnění zákona č. 901/2001 Sb., o přístavech", {"sb/2000/1"}),
            ("Zákon, kterým se mění zákon České národní rady č. 1/1992 Sb., o lodích, a zákon č. 901/2001 Sb., o přístavech", {"sb/1992/1", "sb/2001/901"}),
            ("Vyhláška, kterou se mění vyhláška č. 2/2002 Sb., kterou se provádí zákon č. 901/2001 Sb., o přístavech", {"sb/2002/2"}),
            ("Vyhláška, kterou se mění vyhláška Ministerstva školství, mládeže a tělovýchovy č. 3/1998 Sb., o studiu", {"sb/1998/3"}),
            ("Vyhláška, kterou se mění některé vyhlášky, kterými se provádí zákon č. 901/2001 Sb., o přístavech", set()),
            ("Vyhláška, kterou se provádí § 4 zákona č. 901/2001 Sb., o přístavech a o změně některých zákonů", set()),
            ("Zákon o lodích a o změně zákona č. 901/2001 Sb., o přístavech, ve znění zákona č. 902/2020 Sb.", {"sb/2001/901"}),
        ):
            self.listed.clear()
            self.list_act("sb/2010/1", title, "2010-01-01")
            self.assertEqual(cz._act(self.listed[0]).names, changed, title)

    def test_an_act_that_is_not_loaded_is_not_read_as_its_notice(self) -> None:
        self.list_act("sb/2026/915", "Zákon o majácích", "2026-12-01")
        self.put("sb/2026/915", "0000-00-00", "", kind="VYHLZNE")
        for row in self.texts["sb/2026/915/0000-00-00"]:
            if row["kind"] == "Prefix":
                row["text"] = NOTICE
        self.assertEqual(self.stopped("text", "cz/2026/915", "--as-of", "2026-12-10"), EXIT_UPSTREAM)

    def test_a_text_as_published_blocks(self) -> None:
        self.list_act("sm/2005/77", "Sdělení o sjednání Smlouvy o majácích", "2005-01-01", kind="MSSMLOUVA", law=False)
        self.put("sm/2005/77", "0000-00-00", "", part("frag_1", "Odstavec_Dc", "Smlouva byla podepsána v Praze."), kind="VYHLZNE")
        record, saved = self.run_law("text", "77/2005 Sb. m. s.", "--as-of", "2015-01-01")
        self.assertEqual((record["id"], record["unmerged_changes"]), ("cz/sm/2005/77", None))
        self.assertIn("as first published", saved)

    # -- what the server sends

    def test_a_missing_row_never_looks_like_a_shorter_law(self) -> None:
        for spoil in (lambda rows: rows.pop(next(n for n, r in enumerate(rows) if r["at"].endswith("par_4/odst_1"))),
                      lambda rows: next(r for r in rows if r["at"].endswith("/par_4")).update(at="/dokument/norma/par_5"),
                      lambda rows: next(r for r in rows if r["at"].endswith("/par_4")).update(at="/dokument/norma/par_65"),
                      lambda rows: rows[0].update(at=""), lambda rows: rows[0].update(order="/2/9/1/")):
            self.setUp()
            whole = len(self.texts[f"{HARBOUR}/2002-01-01"])
            rows = self.texts[f"{HARBOUR}/2002-01-01"]
            spoil(rows)
            answer = self.answer
            self.answer = lambda query, answer=answer: ((found := answer(query))[0], [{**r, "n": str(whole)} if "n" in r else r for r in found[1]])  # type: ignore[method-assign]
            self.assertEqual(self.stopped("text", self.act, "--article", "4", "--as-of", "2015-01-01"), EXIT_UPSTREAM)
            del self.answer

    def test_an_error_or_a_broken_page_is_never_not_found(self) -> None:
        for kind in ("acts", "versions", "text"):
            for answer in ((500, b""), (200, b"<html>Gateway Timeout</html>"), (200, b"{}")):
                self.broken = {kind: answer}
                self.assertEqual(self.stopped("text", self.act, "--article", "4", "--as-of", "2015-01-01"), EXIT_UPSTREAM, (kind, answer))
        self.broken = {"changes": (500, b"")}
        self.assertEqual(self.stopped("4", "2015-01-01"), EXIT_UPSTREAM)

    def test_two_versions_for_one_day_and_none(self) -> None:
        self.versions[HARBOUR] = [("2002-01-01", "2020-12-31", "KONSOL"), ("2020-06-01", "2021-12-31", "KONSOL")]
        record, _ = self.compare("2020-07-01", "2015-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("two versions", " ".join(record["gaps"]))
        self.assertEqual(self.stopped("text", self.act, "--article", "4", "--as-of", "2023-01-01"), EXIT_UPSTREAM, "the last version ends and none follows")

    def test_not_there(self) -> None:
        self.assertEqual(self.stopped("99", "2015-01-01"), EXIT_NOT_FOUND)
        self.assertEqual(self.stopped("text", self.act, "--article", "99"), EXIT_NOT_FOUND)
        self.assertEqual(self.stopped("text", "cz/1999/1"), EXIT_NOT_FOUND)
        self.assertEqual(self.stopped("text", "neznámý"), EXIT_USAGE)

    # -- the text of a provision

    def test_a_section_inside_a_heading_is_found(self) -> None:
        self.put(HARBOUR, "2002-01-01", "2020-05-31", part("cast_1", "Cast", "ČÁST PRVNÍ", part("frag_5", "Nadpis_nad", "Obecné poplatky", par("4", "", OLD), par("4a", "Sleva", "Polovina."))))
        saved = self.text("2015-01-01")[1]
        self.assertIn("### par_4 — § 4: Obecné poplatky [", saved)
        self.assertIn("### par_4a — § 4a: Sleva [", self.text("2015-01-01", "4a")[1])

    def test_the_words_without_marks_of_footnotes(self) -> None:
        self.put(HARBOUR, "2002-01-01", "2020-05-31", part("par_4", "Paragraf", "<var>§ 4</var>", part("odst_1", "Odstavec_Dc", '<var>(1)</var> Podle <a href="#">jiného zákona</a><a href="#"><sup>16a</sup>)</a> má loď 8 m<sup>2</sup><br>plochy.'),
                 part("frag_2", "Tabulka", "<table><tbody><tr><th>Délka</th><th>Kč</th></tr><tr><td>do 5 m</td><td>40</td></tr><tr><td></td><td><img src='x'/></td></tr></tbody></table>")))
        record, saved = self.text("2015-01-01")
        self.assertIn("(1) Podle jiného zákona má loď 8 m2\nplochy.\nDélka | Kč\ndo 5 m | 40\n | [IMAGE: see the official page]".replace("\n | ", "\n| "), saved.replace("\n | ", "\n| "))
        self.assertIn("image", record["gaps"][0])

    def test_the_words_of_an_annex_stand_beside_its_first_line(self) -> None:
        annexes = [part(f"frag_{n}", "Block_Priloha", "", part(f"priloha_{n}", "Hlavicka_priloha", f"Příloha č. {n} k zákonu č. 901/2001 Sb."), part("frag_6", "Nadpis", f"Sazebník {n}"), part("frag_7", "Odstavec_Dc", f"Stání {n} korun.")) for n in (1, 2)]
        self.put(HARBOUR, "2002-01-01", "2020-05-31", par("4", "", OLD), annexes=annexes)
        record, saved = self.text("2015-01-01", "příloha č. 2")
        self.assertEqual((record["article"], record["act_status"]), ("Příloha č. 2", "in_force"))
        self.assertIn("Stání 2 korun.", saved)
        self.assertNotIn("Stání 1 korun.", saved)
        self.assertIn("### priloha_2 — Příloha č. 2: Příloha č. 2 k zákonu č. 901/2001 Sb. [", saved)
        self.assertIn("Stání 1 korun.", self.text("2015-01-01", "příloha")[1])

    def test_articles_and_the_names_people_use(self) -> None:
        self.assertEqual(cz.keys_of("§ 10a odst. 2 písm. b)"), ["par_10a"])
        self.assertEqual(cz.keys_of("10a"), ["par_10a", "cl_10a"])
        self.assertEqual((cz.keys_of("čl. XIV"), cz.keys_of("článek 10a")), (["cl_14"], ["cl_10a"]))
        self.assertEqual((cz.keys_of("Příloha č. 3"), cz.keys_of("příloha")), (["priloha_3"], ["priloha_0"]))
        for said in ("cz/2001/901", "901/2001 Sb.", "č. 901/2001 Sb.", "https://e-sbirka.gov.cz/sb/2001/901/2015-01-01#par_4-odst_1", cz.ELI + "sb/2001/901/2015-01-01/dokument/norma/par_4/odst_1"):
            self.assertEqual((recognise(said).id, recognise(said).source), ("cz/2001/901", "cz"))
        self.assertIsNone(recognise("901/2001"))
        record, _ = self.run_law("text", "https://e-sbirka.gov.cz/sb/2001/901/2015-01-01#par_4-odst_1")
        self.assertEqual((record["article"], record["version_or_as_of"]), ("§ 4", "20150101"))

    # -- the register

    def test_what_the_register_leaves_open(self) -> None:
        self.links = []
        self.assertIn("names no act that changed them", " ".join(self.compare("2015-01-01", "2021-01-01")[0]["gaps"]))
        self.link("PRECISLUJE", "2020-06-01", "par_4")
        self.assertIn("another number", " ".join(self.compare("2015-01-01", "2021-01-02")[0]["gaps"]))

    def test_a_future_change_and_a_judgment_are_told(self) -> None:
        self.link("UPRAVUJE", "2027-07-01", "par_4/odst_1")
        self.list_act("sb/2018/916", "Nález Ústavního soudu sp. zn. Pl. ÚS 5/17 ve věci návrhu na zrušení § 4 zákona č. 901/2001 Sb., o přístavech", "2018-01-10", kind="NALEZ", law=False)
        told = " ".join(self.compare("2021-01-01")[0]["notes"])
        self.assertIn("changes again from 2027-07-01", told)
        self.assertIn("916/2018 Sb.", told)
        self.assertNotIn("916/2018", " ".join(self.compare("2021-01-01", article="5")[0]["notes"]))

    # -- search, and the words of the law

    def test_search(self) -> None:
        rows = self.search("pristavech")
        self.assertEqual([r["id"] for r in rows], ["cz/2001/901", "cz/2020/902"], "the main law first, accents left out")
        self.assertEqual(rows[0]["citation_url"], "https://e-sbirka.gov.cz/sb/2001/901")
        self.assertEqual([r["id"] for r in self.search("SPR")], ["cz/2001/901"])
        with self.assertRaises(SystemExit) as stop:
            self.search("letadla")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)

    def test_czech_dates_and_sentences(self) -> None:
        self.assertEqual(_law.dates_in("ode dne 1. ledna 2007 do 31. prosince 2008, 5. října 2010"), ["20070101", "20081231", "20101005"])
        record, _ = self.compare("2015-01-01", "2021-01-01")
        (self.dir / "sources").mkdir(exist_ok=True)
        lines = (self.dir / self.file(record)).read_text(encoding="utf-8").partition("\n---\n")[2].splitlines()
        shown = "\n".join(kit._rules({**record, "path": self.file(record)}, lines, passages.read("\n".join(lines)), {}, False))
        self.assertIn(f'"{RULE}"', shown, "a sentence does not end at the day of a date")
