"""Law of Monaco from Legimonaco, on a small invented act in the form of its pages."""
from __future__ import annotations

import json
import unittest

from fazan import mc
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.applicable import gap_id
from tests.country import CountryCase

ACT = "mc/loi/2010/05-10-1.901"
PATH = f"{mc.SITE}/tnc/loi/2010/05-10-1.901"
CHANGE = f"{mc.SITE}/tnc/loi/2020/03-02-1.950"
OLD = "Le loueur remet un casque au client."
NEW = "Le loueur remet au client un casque et une lampe."


def by(number: str, day: str, name: str) -> str:
    return f'<u data-type="tnc" data-nature="loi" data-number="{number}" data-date="{day}"><span>{name}</span></u>'


def art(number: str, *lines: str, histo: str = "", title: str = "", more: str = "") -> str:
    note = f'<aside class="histo"><p>{histo}</p>{more}</aside>' if histo else ""
    words = f'<div class="text">{"".join(f"<p>{x}</p>" for x in lines)}</div>' if lines else ""
    return (
        f'<section class="section art" data-code="art{number}" data-title="Article {number}"><h3 class="section_ti"><span class="title_text"><span class="number">{number}</span>'
        f'<span class="title">{title}</span></span><span class="title_tools"><button>Copier</button></span></h3><div class="section_co">{note}{words}</div></section>'
    )


def part(name: str, inside: str) -> str:
    return f'<section class="legContainer section"><h2 class="section_ti"><span class="title_text">{name}</span></h2><div class="section_co">{inside}</div></section>'


def page(*parts: str, head: str = "", gone: bool = False, name: str = "Loi n° 1.901 du 10 mai 2010 relative à la location de vélos") -> bytes:
    meta = '<meta itemprop="legislationAbrogated" content="yes">' if gone else ""
    return f'<html><head>{meta}</head><body><div id="content"><header class="documentInfo"><h1>{name}</h1></header>{head}{"".join(parts)}</div><div id="extras">Autres</div></body></html>'.encode()


WROTE = f"Remplacé à compter du 1er avril 2020 par la {by('1.950', '2020-03-02', 'loi n° 1.950 du 2 mars 2020')}"
FIRST = page(part("Chapitre Ier Règles", art("1er", "La présente loi régit la location de vélos.") + art("2", OLD, title="Casque") + art("3", "Le client paie une caution.")))
SECOND = page(part("Chapitre Ier Règles", art("1er", "La présente loi régit la location de vélos.") + art("2", NEW, title="Casque", histo=WROTE) + art("3", histo=f"Abrogé par la {by('1.950', '2020-03-02', 'loi n° 1.950 du 2 mars 2020')}") + art("4 bis", "La lampe est blanche.")))
RULE = "La présente loi ne s'applique qu'aux contrats conclus après son entrée en vigueur."
ANSWER = "“{}” [Article 2]({}#day{})."


class Monaco(CountryCase):
    module, act, article = mc, ACT, "2"

    def setUp(self) -> None:
        super().setUp()
        self.site[f"{mc.SITE}/info.txt"] = b'{"jo":{"joDate":"2026-12-25"}}'
        self.versions("", "2020.04.01", "2010.05.22")
        self.versions("/art2", "2020.04.01", "2010.05.22")
        self.versions("/art1er", "2010.05.22")
        self.site[f"{PATH}@2010.05.22"], self.site[f"{PATH}@2020.04.01"] = FIRST, SECOND
        self.site[CHANGE] = page(art("7", RULE), name="Loi n° 1.950 du 2 mars 2020")

    def get(self, url: str, **how: object):  # noqa: ANN201
        self.assertGreaterEqual(how["min_interval_s"], 1.0)
        self.sent = how.get("json_body")
        return super().get(url, **how)

    def versions(self, article: str, now: str | None, *before: str, after: tuple[str, ...] = (), path: str = PATH) -> None:
        self.site[f"{path}{article}?versions"] = json.dumps({"prefixPath": "", "suffixPath": f"{path.removeprefix(mc.SITE)}{article}", "currentVersion": now, "previousVersions": list(before), "nextVersions": list(after)}).encode()

    def stops(self, code: int, *args: str) -> None:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, args)

    def test_two_wordings_and_the_rule_of_the_changing_act(self) -> None:
        record, text = self.compare("2015-01-01", "2021-01-01")
        self.assertEqual(record["decision"], "choose")
        self.assertIn(OLD, text)
        self.assertIn("in force since 20100522", text)
        self.assertIn("in force since 20200401", text)
        self.assertIn(RULE, text)
        file = self.file(record)
        rule = f" “{RULE}” [rule]({file}#rule)."
        days = ("2015-01-01", "2021-01-01")
        self.assertTrue(self.check(ANSWER.format(OLD, file, 1) + rule, *days).startswith("passed"), self.check(ANSWER.format(OLD, file, 1) + rule, *days))
        self.assertIn("blocked", self.check(ANSWER.format(OLD, file, 2) + rule, *days))
        self.assertIn("not found word for word", self.check(ANSWER.format(OLD.replace("casque", "gilet"), file, 1) + rule, *days))

    def test_an_act_that_began_before_the_first_date_can_still_name_a_later_day(self) -> None:
        self.assertEqual(self.compare("2021-01-01")[0]["decision"], "same")
        for day in ("1er janvier 2023", "01/01/2023"):
            self.site[CHANGE] = page(art("7", f"Les contrats en cours suivent l'ancien article 2 jusqu'au {day}."), name="Loi n° 1.950 du 2 mars 2020")
            record, _ = self.compare("2021-01-01")
            self.assertEqual((record["decision"], record["rules_found"]), ("choose", 1), day)
            self.assertIn("#rule", self.check(ANSWER.format(NEW, self.file(record), 1), "2021-01-01"))

    def test_the_first_and_the_last_day_of_a_wording(self) -> None:
        for day, words in (("20200331", OLD), ("20200401", NEW)):
            self.assertIn(words, self.run_law("text", ACT, "--article", "art. 2", "--as-of", day)[1])

    def test_an_article_with_a_version_that_the_act_lacks(self) -> None:
        self.versions("/art1er", "2022.07.16", "2010.05.22")
        record, _ = self.compare("2021-01-01", "2023-01-01", article="1er")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("other words of Article 1er from 2022-07-16", " ".join(record["gaps"]))

    def test_before_the_act_and_after_its_repeal(self) -> None:
        record, text = self.compare("2009-01-01", "2012-01-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "in_force"})
        self.assertIn("NOT YET IN FORCE on this date: the act started on 20100522", text)
        self.versions("", "2024.01.05", "2010.05.22", "2020.04.01")
        self.site[f"{PATH}@2024.01.05"] = page(head=f'<aside class="histo"><p>Abrogée par la {by("1.990", "2023-12-28", "loi n° 1.990 du 28 décembre 2023")}.</p></aside>', gone=True)
        record, text = self.compare("2021-01-01", "2024-01-05")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: the act is repealed from 20240105", text)
        self.assertTrue(any("loi n° 1.990" in g for g in record["gaps"]))

    def test_a_repealed_article_and_one_that_came_later(self) -> None:
        self.versions("/art3", "2020.04.01", "2010.05.22")
        self.versions("/art4 bis", "2020.04.01")
        self.assertEqual(self.compare("2015-01-01", "2021-01-01", article="3")[0]["act_status"]["day2"], "not_in_force")
        self.assertEqual(self.compare("2015-01-01", "2021-01-01", article="4 bis")[0]["act_status"], {"day1": "not_in_force", "day2": "in_force", "today": "in_force"})

    def test_an_older_act_has_no_known_words_before_its_first_version(self) -> None:
        path = f"{mc.SITE}/tnc/loi/1970/05-10-901"
        self.versions("", "2020.04.01", "2004.06.12", path=path)
        self.versions("/art2", "2020.04.01", "2004.06.12", path=path)
        self.site[f"{path}@2004.06.12"], self.site[f"{path}@2020.04.01"] = FIRST, SECOND
        record, text = self.compare("1999-01-01", "2010-01-01", act="mc/loi/1970/05-10-901")
        self.assertEqual(record["act_status"]["day1"], "unknown")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("text of the act on ", text)
        self.assertNotIn("in force since 20040612", text)
        self.stops(EXIT_UPSTREAM, "text", "mc/loi/1970/05-10-901", "--article", "2", "--as-of", "19990101")
        self.assertEqual(self.compare("1969-01-01", "2010-01-01", act="mc/loi/1970/05-10-901")[0]["act_status"]["day1"], "not_yet_in_force")

    def test_an_act_that_starts_in_stages_blocks_until_the_last_stage(self) -> None:
        late = "Par dérogation, les dispositions de l'article 2 entreront en vigueur dans un délai de trois mois à compter de la publication de la présente loi."
        self.site[f"{PATH}@2010.05.22"] = page(art("1er", "Règle."), art("2", OLD), art("9", late))
        record, text = self.compare("2010-06-15", "2015-01-01")
        self.assertEqual(record["act_status"]["day1"], "unknown")
        self.assertEqual(record["decision"], "incomplete")
        self.assertNotIn("in force since 20100522", text)
        self.assertNotEqual(self.compare("2011-01-01", "2015-01-01")[0]["decision"], "incomplete")

    def test_the_site_is_told_as_old_when_it_is(self) -> None:
        self.site[f"{mc.SITE}/info.txt"] = b'{"jo":{"joDate":"2026-12-11"}}'
        record, _ = self.compare("2021-01-01", "2022-01-01")
        told = next(g for g in record["gaps"] if "2026-12-11" in g)
        self.assertNotEqual(record["decision"], "incomplete")
        self.assertIn("gap", self.check(ANSWER.format(NEW, self.file(record), 1), "2021-01-01", "2022-01-01"))
        self.assertTrue(self.check(f"{ANSWER.format(NEW, self.file(record), 1)} Not looked into: [open point]({self.file(record)}#{gap_id(told)}).", "2021-01-01", "2022-01-01").startswith("passed"))
        self.site[f"{mc.SITE}/info.txt"] = b'{"jo":{"joDate":"2026-09-11"}}'
        self.assertEqual(self.compare("2021-01-01", "2022-01-01")[0]["decision"], "incomplete")
        self.site[f"{mc.SITE}/info.txt"] = b"<html>"
        self.assertEqual(self.compare("2021-01-01", "2022-01-01")[0]["decision"], "incomplete")

    def test_words_that_are_not_finished_or_still_to_come(self) -> None:
        self.versions("/art2", "2020.04.01", "2010.05.22", after=("2027.06.26",))
        self.assertTrue(any("2027-06-26" in g for g in self.compare("2021-01-01", "2022-01-01")[0]["gaps"]))
        self.site[f"{PATH}@2020.04.01"] = SECOND.replace(b"<div id=\"extras\">", b"<p>le pr\xc3\xa9sent texte est en cours de consolidation</p><div id=\"extras\">")
        self.assertEqual(self.compare("2021-01-01", "2022-01-01")[0]["decision"], "incomplete")

    def test_a_note_belongs_to_the_act_beside_it(self) -> None:
        root = mc._root(page(art("2", NEW, histo=f"Modifié par la {by('1.940', '2018-01-02', 'loi n° 1.940')} ; remplacé à compter du 1er avril 2020 par la {by('1.950', '2020-03-02', 'loi n° 1.950')}")))
        self.assertEqual([(b.id, b.day) for b in mc.units_of(root)[0].changed_by], [("mc/loi/2018/01-02-1.940", "20180102"), ("mc/loi/2020/03-02-1.950", "20200401")])

    def test_what_is_not_there_and_what_failed(self) -> None:
        self.stops(EXIT_NOT_FOUND, "text", ACT, "--article", "77")
        self.versions("", None, path=f"{mc.SITE}/tnc/loi/2011/01-01-1.999")
        self.stops(EXIT_NOT_FOUND, "text", "mc/loi/2011/01-01-1.999")
        self.stops(EXIT_USAGE, "text", ACT, "--as-of", "20270101")
        self.stops(EXIT_USAGE, "text", "Code civil")
        self.site[f"{PATH}@2020.04.01"] = b"<html><body>Request Rejected</body></html>"
        self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2")
        self.site[f"{PATH}?versions"] = b"<html>"
        self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2")

    def test_a_whole_act_with_a_table_a_picture_and_loose_words(self) -> None:
        self.site[f"{PATH}@2020.04.01"] = page(art("2", "Tarif :</p><table><tr><td>Jour</td><td>10</td></tr></table><p><img src='x'>"), '<section class="section block"><p>Annexe des tarifs</p></section>')
        text = self.run_law("text", ACT)[1]
        for words in ("Jour | 10", "[IMAGE: see the page]", "Annexe des tarifs"):
            self.assertIn(words, text)
        self.assertNotIn("Copier", text)

    def test_search_gives_each_act_once_and_repealed_ones_last(self) -> None:
        hit = lambda path, title, **more: {"_source": {"path": path, "title": title, "type": "legislation", **more}}  # noqa: E731
        self.site[f"{mc.SITE}/~~search/depot/_search"] = json.dumps({"hits": {"hits": [hit("/tnc/loi/1990/01-02-800@2015.01.01", "Loi vélos", legislationAbrogated="yes"), hit("/tnc/loi/2010/05-10-1.901@2020.04.01", "Loi n° 1.901 vélos"), {"_source": {"path": "/code/code-velos@2020.01.01", "title": "Code des vélos", "type": "tc"}}]}}).encode()
        rows = self.search("vélos")
        self.assertEqual([r["id"] for r in rows], ["mc/code/code-velos", ACT, "mc/loi/1990/01-02-800"])
        self.assertEqual(rows[2]["vigencia_agotada"], "S")
        self.site[f"{mc.SITE}/~~search/depot/_search"] = b'{"hits":{"hits":[]}}'
        with self.assertRaises(SystemExit) as stop:
            self.search("rien")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)

    def test_names_of_an_act(self) -> None:
        for said in (ACT, PATH, f"{PATH}@2020.04.01", f"{PATH}?versions"):
            self.assertEqual(recognise(said).id, ACT, said)
        self.assertEqual(recognise("https://legimonaco.mc/code/code-civil@2025.09.30#x").id, "mc/code/code-civil")


if __name__ == "__main__":
    unittest.main()
