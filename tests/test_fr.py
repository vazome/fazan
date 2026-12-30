"""Law of France from Légifrance, on a small invented code and acts in the form of its answers."""
from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import httpx

from fazan import _http, dated_text, doctor, fr, sources
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from tests.country import CountryCase

CODE, LAW, ACT = "LEGITEXT000009000001", "JORFTEXT000009000002", "JORFTEXT000009000003"
PAIR = {"PISTE_CLIENT_ID": "id-Zq9/7+a france", "PISTE_CLIENT_SECRET": "s-Xw8/6+b france"}
TOKEN = "tok-Vb5.4_france~x"
OLD = "Le loueur remet un casque au client."
NEW = "Le loueur remet au client un casque et une lampe."
RULE = "Les contrats conclus avant l'entrée en vigueur de la présente loi demeurent soumis à la loi ancienne."
ANSWER = "“{}” [Article L12-3]({}#day{})."
OPEN = "2999-01-01"


def ms(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp() * 1000)


def ident(n: int) -> str:
    return f"LEGIARTI{n:012d}"


def by(act: str = ACT, kind: str = "MODIFIE", article: str = "1", way: str = "", name: str = "LOI n°2020-900 du 2 mars 2020 - art. 1 (V)", day: str = "2020-03-02") -> dict[str, object]:
    return {"textCid": act, "textTitle": name, "linkType": kind, "linkOrientation": way or ("cible" if kind.endswith("E") else "source"), "articleNum": article, "datePubliTexte": day}


def version(n: int, words: str, begins: str, ends: str = OPEN, state: str = "", *, number: str = "L12-3", cid: int = 1, note: str = "", links: tuple = (), text: str = CODE, title: str = "Section 1 : Du casque", also: tuple[str, ...] = (), kind: str = "AUTONOME") -> dict[str, object]:
    return {
        "id": ident(n), "cid": ident(cid), "num": number, "etat": state or ("VIGUEUR" if ends == OPEN else "MODIFIE"), "type": kind, "dateDebut": ms(begins), "dateFin": ms(ends), "texteHtml": words if words.startswith("<") else f"<p>{words}</p>",
        "notaHtml": note, "sectionParentTitre": title, "textTitles": [{"cid": text, "titreLong": "Code des bicyclettes"}], "lienModifications": list(links), "lienConcordes": [{"textTitle": f"{x} (V)", "articleNum": "1"} for x in also],
    }


FIRST = version(11, OLD, "2010-05-22", "2020-04-01", links=(by("JORFTEXT000009000009", "CREE", name="LOI n°2010-500 du 20 mai 2010 - art. 1", day="2010-05-20"),))
SECOND = version(12, NEW, "2020-04-01", links=(by(),))


class France(CountryCase):
    module, act, article = fr, "fr/LEGITEXT000009000001", "L12-3"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.dict(os.environ, PAIR)
        patch.start()
        self.addCleanup(patch.stop)
        self.versions: list[dict] = [FIRST, SECOND, version(21, "La vitesse est limitée.", "2010-05-22", number="L12-4", cid=2, links=(by("JORFTEXT000009000009", "CREE"),))]
        self.codes = [(CODE, "Code des bicyclettes", "2010-05-22", OPEN)]
        self.acts: dict[str, dict] = {}  # by identifier: how an act that is no code stands
        self.journal = {ACT: [("1", "L'article L. 12-3 du code des bicyclettes est ainsi modifié : « Le présent article s'applique à compter du 1er janvier 1999. »"), ("2", RULE)], "JORFTEXT000009000009": [("1", "Il est créé un code.")]}
        self.extra: dict[str, tuple[int, bytes]] = {}  # an answer to a path in place of the right one
        self.more = 0  # versions that the search counts and does not list

    def get(self, url: str, **how: object):  # noqa: ANN201
        self.assertIs(how["token"], fr._token)
        self.assertGreaterEqual(how["min_interval_s"], 1.0)
        asked = how["json_body"]
        self.assertNotIn("2999", json.dumps(asked))
        path = url.removeprefix(fr.API)
        status, body = self.extra.get(path) or self.answer(path, asked)
        address = f"{url}#{json.dumps(asked, sort_keys=True)}"
        self.site[address] = body
        return status, *super().get(address)[1:]

    def answer(self, path: str, asked: dict) -> tuple[int, bytes]:
        none = 400, '{"message": "Une expression à valider est fausse"}'.encode()
        said: dict[str, object] | None = None
        if path == "/list/code":
            rows = [{"cid": c, "titre": t, "dateDebut": b, "dateFin": e} for c, t, b, e in self.codes if (e == OPEN) == (asked["states"] == ["VIGUEUR"])]
            said = {"results": rows, "totalResultNumber": len(rows)}
        elif path == "/consult/getArticle":
            if found := next((v for v in self.versions if v["id"] == asked["id"]), None):
                all_ = [{k: v[k] for k in ("id", "etat", "dateDebut", "dateFin")} for v in self.versions if v["cid"] == found["cid"]]
                said = {"article": {**found, "articleVersions": all_}}
        elif path == "/consult/legiPart":
            act, day = self.acts.get(asked["textId"]), ms(asked["date"])
            if act and day >= ms(act.get("first", act["published"])):
                held = [v for v in act["versions"] if v["dateDebut"] <= day < v["dateFin"] or v["type"] == "ENTIEREMENT_MODIF"]
                said = {
                    "id": asked["textId"], "cid": asked["textId"], "title": act["title"], "jurisState": act.get("state", "en vigueur"), "dateParution": ms(act["published"]), "dateDebutVersion": act.get("over", ""), "dateFinVersion": OPEN, "nota": "",
                    "articles": [{**v, "content": v["texteHtml"], "nota": v["notaHtml"], "lstLienModification": v["lienModifications"], "intOrdre": n} for n, v in enumerate(held)], "sections": [],
                }
        elif path == "/consult/jorf" and asked["textCid"] in self.journal:
            said = {"title": "LOI", "articles": [{"id": f"JORFARTI{n:012d}", "num": no, "etat": "VIGUEUR", "dateDebut": ms("2020-03-02"), "dateFin": ms(OPEN), "content": f"<p>{words}</p>", "intOrdre": n} for n, (no, words) in enumerate(self.journal[asked["textCid"]])]}
        elif path == "/search":
            field, value = (asked["recherche"]["champs"][0][k] for k in ("typeChamp", "criteres"))
            value = value[0]["valeur"]
            if asked["fond"] == "CODE_ETAT":
                rows = [{"id": v["id"], "num": v["num"], "legalStatus": v["etat"], "dateDebut": v["dateDebut"], "dateFin": v["dateFin"]} for v in self.versions if v["num"] == value]
                said = {"results": [{"titles": [{"cid": CODE}], "sections": [{"extracts": rows}]}] if rows else [], "totalArticleResultNumber": len(rows) + self.more}
            else:
                rows = [{"titles": [{"cid": c, "title": a["title"].replace("Loi", "<mark>Loi</mark>")}], "nature": a.get("nature", "LOI"), "etat": "VIGUEUR", "num": a["no"]} for c, a in self.acts.items() if (a["no"] == value if field == "NUM" else value.lower() in a["title"].lower())]
                said = {"results": rows, "totalResultNumber": len(rows)}
        return (200, json.dumps(said).encode()) if said else none

    def law(self, *versions: dict, **more: object) -> None:
        self.acts[LAW] = {"title": "Loi n° 89-999 du 6 juillet 1989 relative aux vélos", "no": "89-999", "published": "1989-07-08", "versions": versions, **more}

    def stops(self, code: int, *args: str) -> str:
        err = io.StringIO()
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()), mock.patch("sys.argv", ["law", "fr", *args]):
            from fazan import law as commands
            commands.main()
        self.assertEqual(stop.exception.code, code, (args, err.getvalue()))
        return err.getvalue()

    def decided(self, *days: str, **how: str) -> str:
        self.record, self.saved = self.compare(*days, **how)
        self.gaps = " ".join(self.record["gaps"])
        return str(self.record["decision"])

    # ---------------- two dates ----------------

    def test_two_wordings_and_the_rule_of_the_changing_act(self) -> None:
        self.assertEqual(self.decided("2020-03-31", "2020-04-01"), "choose")
        for words in (OLD, NEW, "in force since 20100522", "in force since 20200401", RULE, "The text was read on 2026-12-25"):
            self.assertIn(words, self.saved)
        self.assertNotIn("1er janvier 1999", self.saved)  # it is the new wording, not a rule of the act
        file, days = self.file(self.record), ("2020-03-31", "2020-04-01")
        rest = f" “{RULE}” [rule]({file}#rule). {self.told(self.record)}"
        self.assertTrue(self.check(ANSWER.format(OLD, file, 1) + rest, *days).startswith("passed"), self.check(ANSWER.format(OLD, file, 1) + rest, *days))
        self.assertIn("blocked", self.check(ANSWER.format(OLD, file, 2) + rest, *days))
        self.assertIn("not found word for word", self.check(ANSWER.format(NEW.replace("lampe", "sonnette"), file, 2) + rest, *days))

    def test_an_article_that_did_not_change_is_the_same(self) -> None:
        self.assertEqual(self.decided("2015-01-01", "2020-04-01", article="L. 12-4"), "same")
        self.assertIn("does not say how soon", self.gaps)
        self.assertEqual(self.record["citation_url"], f"{fr.SITE}/codes/article_lc/{ident(21)}/2010-05-22")
        self.assertEqual(self.run_law("text", self.act, "--article", "L12-4")[0]["act_status"], "in_force")

    def test_days_are_midnight_utc_and_the_last_day_no_longer_counts(self) -> None:
        self.assertEqual(fr.day_of(1467331200000), "20160701")  # summer: midnight in Paris would be 22:00 of the day before
        with self.assertRaises(ValueError):
            fr.day_of(1467331200000 - 7_200_000)
        for invented in (ms(OPEN), OPEN, "2222-02-22", ms("2222-02-22")):
            self.assertEqual(fr.day_of(invented), dated_text.NEVER)
        self.assertEqual((fr.day_of(ms("1804-03-21")), fr.day_of(None), fr.day_of("")), ("18040321", "", ""))
        self.assertIn(OLD, self.run_law("text", self.act, "--article", "L12-3", "--as-of", "2020-03-31")[1])
        self.assertNotIn(OLD, self.run_law("text", self.act, "--article", "L12-3", "--as-of", "2020-04-01")[1])

    # ---------------- what must not become "same" ----------------

    def test_a_note_about_time_or_a_court_is_never_the_same(self) -> None:
        for note, told in (("Ces dispositions s'appliquent aux contrats conclus à compter du 1er janvier 2024.", "speaks of when they"), ("Par une décision n° 2025-9999 QPC, le Conseil constitutionnel a déclaré ces mots contraires à la Constitution.", "names a decision of a court")):
            with self.subTest(told):
                self.versions[1] = {**SECOND, "notaHtml": f"<p>{note}</p>"}
                self.assertEqual(self.decided("2025-01-01"), "choose")
                self.assertIn(told, self.gaps)
                self.assertIn(f"> [legifrance.gouv.fr note, not law] {note}", self.saved)
        file = self.file(self.record)
        self.assertIn("blocked", self.check(f"“{note}” [Article L12-3]({file}#day1). {self.told(self.record)}", "2025-01-01"))
        self.versions[1] = {**SECOND, "notaHtml": "<p>Voir le tableau du ministère.</p>"}
        self.assertEqual(self.decided("2025-01-01"), "same")
        self.assertIn("has a note on Article L12-3", self.gaps)

    def test_two_versions_in_force_on_one_day(self) -> None:
        self.versions[0] = {**FIRST, "dateFin": ms(OPEN)}
        self.assertEqual(self.decided("2025-01-01"), "incomplete")
        self.assertIn("2 versions of Article L12-3 in force on 2025-01-01", self.gaps)
        self.assertIn("gives no last day", self.gaps)
        self.assertEqual(self.decided("2015-01-01"), "incomplete")

    def test_a_version_that_never_started_is_no_law(self) -> None:
        self.versions.append(version(13, "Mots morts.", "2020-02-01", "2020-01-01", "MODIFIE_MORT_NE"))
        self.assertEqual(self.decided("2020-01-15", "2020-02-15"), "choose")
        self.assertNotIn("Mots morts", self.saved)
        self.assertNotIn("Mots morts", self.run_law("text", self.act, "--article", "L12-3", "--as-of", "2020-02-01")[1])

    def test_words_that_a_court_annulled_stay_open(self) -> None:
        self.versions[1] = {**SECOND, "etat": "ANNULE", "dateFin": ms("2023-06-01")}
        self.assertEqual(self.decided("2022-01-01"), "incomplete")
        self.assertIn("a court annulled Article L12-3 on 2023-06-01", self.gaps)
        self.assertEqual(self.record["act_status"]["today"], "not_in_force")

    def test_a_state_marks_and_words_that_are_not_known(self) -> None:
        for change, told in (({"etat": "INCONNU"}, "a state that this program does not know"), ({"texteHtml": "<p>Le <blink>loueur</blink>.</p>"}, "marks that this program does not know (blink)"), ({"texteHtml": "<p> </p>"}, "gives no words")):
            with self.subTest(told):
                self.versions[1] = {**SECOND, **change}
                self.assertEqual(self.decided("2025-01-01"), "incomplete")
                self.assertIn(told, self.gaps)

    def test_a_gap_between_two_versions(self) -> None:
        self.versions[0] = {**FIRST, "dateFin": ms("2018-01-01")}
        self.assertEqual(self.decided("2019-01-01"), "incomplete")
        self.assertIn("has none that holds on 2019-01-01", self.gaps)
        self.assertIn("has none that holds", self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "L12-3", "--as-of", "2019-01-01"))

    def test_the_search_that_lists_fewer_versions_than_it_counts(self) -> None:
        self.more = 1
        self.assertEqual(self.decided("2025-01-01"), "incomplete")
        self.assertIn("listed fewer", self.gaps)

    def test_a_new_version_with_the_same_words_is_a_doubt(self) -> None:
        self.versions[0] = {**FIRST, "texteHtml": SECOND["texteHtml"]}
        self.assertEqual(self.decided("2015-01-01", "2021-01-01"), "incomplete")
        self.assertIn("with the same words as before", self.gaps)
        self.versions[1] = {**SECOND, "lienModifications": [by(kind="DEPLACE")]}  # it only moved in the code
        self.assertEqual(self.decided("2015-01-01", "2021-01-01"), "same")

    def test_other_words_between_two_equal_ones_are_told(self) -> None:
        self.versions = [FIRST, {**SECOND, "dateFin": ms("2022-01-01"), "etat": "MODIFIE"}, version(13, OLD, "2022-01-01", links=(by(),))]
        self.decided("2015-01-01", "2023-01-01")
        self.assertIn(f"other words: from 2020-04-01 to 2022-01-01 ({ident(12)})", self.gaps)

    def test_a_changing_act_that_could_not_be_read_or_says_nothing(self) -> None:
        self.journal[ACT] = [("1", "L'article L. 12-3 est modifié."), ("9", "Le code de la mer s'applique à compter du 1er mai 2021.")]
        self.decided("2020-03-31", "2020-04-01")
        self.assertIn("LOI n°2020-900 du 2 mars 2020, which changed the provision, shows no rule", self.gaps)
        self.assertIn("its articles 9 speak of time", self.gaps)
        del self.journal[ACT]
        self.assertEqual(self.decided("2021-01-01"), "incomplete")
        self.assertIn("could not be read here", self.gaps)
        self.assertEqual(self.decided("2020-03-31", "2020-04-01"), "choose")

    def test_which_articles_of_the_changing_act_are_about_the_change(self) -> None:
        about = {
            "2": "Les dispositions de la présente loi entrent en vigueur le 1er juin 2020.", "3": "L'article 1er s'applique aux contrats en cours.", "4": "Les articles 1er à 3 sont applicables à compter du 2 mai 2020.",
            "5": "L'article L. 12-3 du code des bicyclettes s'applique à compter du 3 mai 2020.", "6": "Les contrats de location en cours à la date de publication de la présente loi demeurent soumis aux dispositions qui leur étaient applicables.",
        }
        other = {"7": "Le présent article s'applique aux navires construits à compter du 4 mai 2020.", "8": "Le Gouvernement remet un rapport au plus tard le 5 mai 2020, à compter de la publication.", "10": "L'article 1er du code de la mer s'applique aux contrats en cours."}
        self.journal[ACT] = [("1", "L'article L. 12-3 est modifié."), *about.items(), *other.items()]
        self.decided("2020-03-31", "2020-04-01")
        for words in about.values():
            self.assertIn(words, self.saved)
        for words in other.values():
            self.assertNotIn(words, self.saved)
        self.assertIn("has other articles that speak of time and do not seem to be about this change: 7, 8, 10.", self.saved)

    def test_a_part_of_a_long_article_that_speaks_of_time(self) -> None:
        self.journal[ACT] = [("1", "I. - L'article L. 12-3 est modifié.</p><p>II. - Un rapport est remis.</p><p>III. - Le I s'applique aux contrats conclus à compter du 7 mai 2020.")]
        self.decided("2020-03-31", "2020-04-01")
        self.assertIn("\nIII. - Le I s'applique aux contrats conclus à compter du 7 mai 2020.", self.saved)
        self.assertNotIn("Un rapport est remis", self.saved)

    def test_an_act_that_an_article_changed_itself_is_not_one_that_changed_it(self) -> None:
        links = (by(), by("JORFTEXT000009000077", "MODIFIE", way="source"), by("JORFTEXT000009000078", "ABROGATION", way="cible"), by("LEGITEXT000009000079"))
        self.assertEqual([x.act for x in fr._links(links)], [ACT])

    # ---------------- the state of an article ----------------

    def test_repealed_lapsed_and_moved(self) -> None:
        for state, told in (("ABROGE", "repealed from 20230601"), ("PERIME", "lapsed"), ("TRANSFERE", "moved to another number from 20230601")):
            self.versions[1] = {**SECOND, "etat": state, "dateFin": ms("2023-06-01")}
            self.assertEqual(self.decided("2023-05-31", "2023-06-01"), "choose")
            self.assertEqual((self.record["act_status"]["day1"], self.record["act_status"]["day2"]), ("in_force", "not_in_force"))
            self.assertIn(told, self.saved)

    def test_a_rule_that_had_another_number(self) -> None:
        self.versions = [version(11, OLD, "2010-05-22", "2020-04-01", number="L9", also=("Code des bicyclettes - art. L12-3",)), {**SECOND, "lienConcordes": [{"textTitle": "Code des bicyclettes - art. L9 (V)", "articleNum": "L9"}]}]
        self.assertEqual(self.decided("2015-01-01", "2021-01-01"), "choose")
        self.assertIn("the provision had the number L9", self.saved)
        self.assertIn("Légifrance connects L12-3 with other numbers", self.gaps)

    def test_one_number_for_two_rules_one_after_the_other(self) -> None:
        self.versions[1] = {**SECOND, "cid": ident(3), "texteHtml": "<p>La selle est réglable.</p>", "lienConcordes": [{"textTitle": "Code des bicyclettes - art. L40 (V)", "articleNum": "L40"}]}
        self.assertEqual(self.decided("2015-01-01", "2021-01-01"), "choose")
        self.assertIn("L40", self.gaps)

    def test_two_provisions_with_one_number(self) -> None:
        self.versions = [version(31, "Première annexe.", "2010-05-22", number="Annexe", cid=31, title="Livre I"), version(32, "Seconde annexe.", "2010-05-22", number="Annexe", cid=32, title="Livre II")]
        self.assertEqual(self.decided("2021-01-01", article="Annexe"), "incomplete")
        self.assertIn("several provisions with the number Annexe", self.gaps)
        self.assertEqual(self.decided("2021-01-01", article=ident(32)), "same")
        self.assertIn("Seconde annexe", self.saved)
        self.assertNotIn("Première annexe", self.saved)

    def test_a_change_that_waits_for_an_event_has_no_day(self) -> None:
        self.versions[1] = {**SECOND, "etat": "ABROGE_DIFF", "dateFin": ms("2222-02-22")}
        self.versions.append(version(13, "Plus tard.", "2222-02-22", OPEN, "VIGUEUR_DIFF"))
        self.decided("2021-01-01")
        record, text = self.run_law("text", self.act, "--article", "L12-3")
        for told in (self.gaps, " ".join(record["gaps"])):
            self.assertIn("already have an end: on a day that is not fixed yet", told)
            self.assertIn("wait for an event", told)
        self.assertNotRegex(json.dumps([self.record, record]) + self.saved + text + self.said, "2222|2999|9999")

    def test_a_change_with_a_day_to_come_is_told(self) -> None:
        self.versions[1] = {**SECOND, "etat": "ABROGE_DIFF", "dateFin": ms("2027-07-01")}
        self.versions.append(version(13, "Plus tard.", "2027-07-01", OPEN, "VIGUEUR_DIFF"))
        gaps = " ".join(self.run_law("text", self.act, "--article", "L12-3")[0]["gaps"])
        self.assertIn("already have an end: 2027-07-01", gaps)
        self.assertIn(f"start on 2027-07-01 ({ident(13)})", gaps)

    def test_before_the_first_version(self) -> None:
        self.assertEqual(self.decided("2009-01-01", "2021-01-01"), "choose")
        self.assertEqual(self.record["act_status"]["day1"], "not_yet_in_force")
        self.codes = [(CODE, "Code des bicyclettes", "1950-01-01", OPEN)]
        self.versions[0] = {**FIRST, "lienModifications": []}  # no act made it, and the code is older
        self.assertEqual(self.decided("2009-01-01", "2021-01-01"), "incomplete")
        self.assertIn("so an older one can be missing", self.gaps)

    # ---------------- an act that is no code ----------------

    def test_an_act_by_its_number(self) -> None:
        self.versions = [version(41, OLD, "1989-07-08", "2020-04-01", number="3", cid=41, text=LAW, links=(by(LAW, "CREE", name="Loi n° 89-999", day="1989-07-08"),)), version(42, NEW, "2020-04-01", number="3", cid=41, text=LAW, links=(by(),))]
        late = version(43, "La présente loi s'applique aux contrats en cours.", "1989-07-08", number="8", cid=43, text=LAW)
        self.law(*self.versions, late)
        for said in ("loi n° 89-999", "fr/loi/89-999", f"fr/{LAW}", f"{fr.SITE}/loda/id/{LAW}/"):
            self.assertEqual(self.decided("2020-03-31", "2020-04-01", article="3", act=said), "choose", said)
            self.assertEqual(self.record["id"], f"fr/{LAW}")
        for words in (OLD, NEW, RULE):
            self.assertIn(words, self.saved)
        self.assertEqual(self.decided("1980-01-01", "2021-01-01", article="3", act="loi 89-999"), "choose")
        self.assertEqual(self.record["act_status"]["day1"], "not_yet_in_force")
        whole = self.run_law("text", f"fr/{LAW}", "--as-of", "2021-01-01")[1]
        self.assertIn(NEW, whole)
        self.assertNotIn(OLD, whole)
        self.assertIn("no article 77", self.stops(EXIT_NOT_FOUND, "text", f"fr/{LAW}", "--article", "77"))
        self.assertIn("belongs to", self.stops(EXIT_NOT_FOUND, "text", "décret 89-999"))
        self.assertIn("no consolidated text", self.stops(EXIT_NOT_FOUND, "text", "loi 91-111"))

    def test_the_days_between_publication_and_the_first_text(self) -> None:
        self.versions = [version(41, NEW, "2020-04-01", number="3", cid=41, text=LAW)]
        self.law(*self.versions, published="2020-03-02", first="2020-04-01")
        self.assertEqual(self.decided("2020-03-15", article="3", act=f"fr/{LAW}"), "incomplete")
        self.assertIn("it had not started, or its first text is not kept", self.gaps)
        self.assertEqual(self.decided("2020-03-02", article="3", act=f"fr/{LAW}"), "choose")

    def test_an_article_that_only_changes_other_texts(self) -> None:
        self.versions = [version(44, "A modifié les dispositions suivantes", OPEN, OPEN, "VIGUEUR", number="5", cid=44, text=LAW, kind="ENTIEREMENT_MODIF")]
        self.law(*self.versions)
        self.assertEqual(self.decided("2021-01-01", article="5", act=f"fr/{LAW}"), "incomplete")
        self.assertIn("only changes other texts", self.gaps)

    def test_a_law_that_ended_as_a_whole(self) -> None:
        self.versions = [version(41, NEW, "1989-07-08", number="3", cid=41, text=LAW)]
        self.law(*self.versions, state="périmé", over="2015-01-01")
        self.assertEqual(self.decided("2020-01-01", article="3", act=f"fr/{LAW}"), "incomplete")
        self.assertIn("ended on 2015-01-01, and still has words", self.gaps)

    # ---------------- words, numbers and names ----------------

    def test_the_words_of_an_article(self) -> None:
        lines, odd = fr.words_of(
            '<p>Un espace de 9 m<sup>2</sup> et 10<sup>3</sup> l de CO<sub>2</sub>,<br/>le 1<sup>er</sup> mai.</p><table><tr><th>Âge</th><th>Taux</th></tr><tr><td>3 ans</td><td>5 %</td></tr></table><p>Formule : <img src="x.png"/></p>Fin &amp; suite'
        )
        self.assertEqual((lines, odd), (("Un espace de 9 m² et 10³ l de CO₂,", "le 1er mai.", "Âge | Taux", "3 ans | 5 %", f"Formule : {dated_text.IMAGE}", "Fin & suite"), ""))

    def test_pictures_are_told_and_two_of_them_are_never_the_same(self) -> None:
        self.versions[0] = {**FIRST, "texteHtml": '<p>Formule : <img src="a.png"/></p>'}
        self.versions[1] = {**SECOND, "texteHtml": '<p>Formule : <img src="b.png"/></p>'}
        self.assertEqual(self.decided("2015-01-01", "2021-01-01"), "incomplete")
        self.assertIn("holds pictures or formulas that were not read", self.gaps)

    def test_how_people_write_the_number_of_an_article(self) -> None:
        for said, form in (
            ("L. 3121-27", "L3121-27"), ("art. L 3121-27", "L3121-27"), ("article L3121-27 du code du travail", "L3121-27"), ("R.* 123-1", "R*123-1"), ("R*123-1", "R*123-1"), ("L.O. 141", "LO141"), ("1240", "1240"), ("1er", "1"), ("premier", "1"),
            ("6 nonies", "6 nonies"), ("L. 12-3, alinéa 2", "L12-3"), ("L3121‑27", "L3121-27"), ("Annexe", "Annexe"), ("1240 de la loi", "1240"),
        ):
            self.assertEqual(fr.official_form(said), form, said)
        self.assertEqual(fr._key("R*421-1"), fr._key("R. 421-1"))
        self.assertNotEqual(fr._key("L421-1"), fr._key("R421-1"))
        self.assertNotEqual(fr._key("1"), fr._key("1 bis"))

    def test_the_star_that_people_leave_out(self) -> None:
        self.versions = [version(51, "Un permis.", "2010-05-22", number="R*42-1", cid=51, links=(by("JORFTEXT000009000009", "CREE"),))]
        self.assertEqual(self.decided("2021-01-01", article="R. 42-1"), "same")
        self.assertIn("Article R*42-1", self.saved)

    def test_codes_by_their_names(self) -> None:
        self.codes = [(CODE, "Code des bicyclettes", "2010-05-22", OPEN), ("LEGITEXT000009000005", "Code des bicyclettes (ancien)", "1950-01-01", "2010-05-22")]
        for said in ("Code des bicyclettes", "le code des bicyclettes", "fr/code-des-bicyclettes", f"{fr.SITE}/codes/texte_lc/{CODE}/2020-01-01"):
            record, _ = self.run_law("text", said, "--article", "L12-3")
            self.assertEqual(record["id"], self.act, said)
        self.decided("2009-01-01", "2021-01-01")
        self.assertIn("other codes with this name: Code des bicyclettes (ancien)", self.gaps)
        self.assertIn(f"{self.act} Code des bicyclettes", self.stops(EXIT_NOT_FOUND, "text", "bicyclettes", "--article", "1"))
        self.assertIn("is a law of 'mc', not of France", self.stops(EXIT_USAGE, "text", "mc/constitution"))
        self.stops(EXIT_USAGE, "text", "vélo", "--article", "1")

    def test_the_address_of_one_article(self) -> None:
        for said in (f"{fr.SITE}/codes/article_lc/{ident(11)}", ident(11), f"{self.act}#{ident(11)}"):
            self.assertIn(OLD, self.run_law("text", said, "--as-of", "2015-01-01")[1], said)
        self.assertIn("no article", self.stops(EXIT_NOT_FOUND, "text", ident(99)))

    def test_search(self) -> None:
        self.law()
        self.assertEqual(self.search("bicyclettes")[0], {"id": self.act, "title": "Code des bicyclettes", "status": "in force", "citation_url": f"{fr.SITE}/codes/texte_lc/{CODE}/"})
        for said in ("loi 89-999", "loi n° 89-999 du 6 juillet 1989", "89-999", "relative aux vélos"):
            self.assertEqual([r["id"] for r in self.search(said)], [f"fr/{LAW}"], said)
        self.assertNotIn("<mark>", str(self.search("89-999")))
        self.stops(EXIT_NOT_FOUND, "search", "fusée")
        self.stops(EXIT_USAGE, "search", "?!")

    # ---------------- answers that are none ----------------

    def test_what_failed_is_not_called_missing(self) -> None:
        for status, body, code, told in (
            (500, b"{}", EXIT_UPSTREAM, "says nothing about the law"), (403, b"{}", EXIT_CREDS, "refused the question"), (400, b'{"message": "autre"}', EXIT_UPSTREAM, "HTTP 400"), (200, b'{"results": null}', EXIT_UPSTREAM, "no list of results"), (200, b'{"results": [{}]}', EXIT_UPSTREAM, "was not understood"),
        ):
            with self.subTest(told):
                self.extra["/search"] = status, body
                self.assertIn(told, self.stops(code, "text", self.act, "--article", "L12-3"))
        self.extra = {"/list/code": (200, b'{"results": [], "totalResultNumber": 80}')}
        self.assertIn("list of codes is not whole", self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "L12-3"))
        self.extra = {}
        self.assertIn("no article L99", self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "L99"))
        for args in (("text", self.act, "--as-of", "20270101"), ("applicable", self.act, "--event", "a=2015-01-01")):
            self.stops(EXIT_USAGE, *args)

    def test_without_the_two_keys_nothing_is_asked(self) -> None:
        for name in PAIR:
            for value in ("", "  ", "clé", "a\nb"):
                with mock.patch.dict(os.environ, {name: value}):
                    for args in (("text", self.act), ("search", "bicyclettes"), ("applicable", self.act, "--article", "L12-3", "--event", "a=2015-01-01")):
                        said = self.stops(EXIT_CREDS, *args)
                        self.assertIn(name, said)
                        self.assertTrue(value.strip() or "PRODUCTION" in said)
                    rows = [f for f in doctor._keys() if "PISTE_CLIENT" in f[2]]
                    self.assertTrue(value.strip() or rows[0][1] == "OPTIONAL" and "piste.gouv.fr" in rows[0][3])
        self.assertEqual(self.asked, [])

    def test_names_of_a_law(self) -> None:
        for said, number in (
            (CODE.lower(), f"fr/{CODE}"), (f"{fr.SITE}/affichCode.do?idSectionTA=LEGISCTA000009000001&cidTexte={CODE}&dateTexte=20200101", f"fr/{CODE}"), (f"{fr.SITE}/jorf/id/{ACT}", f"fr/{ACT}"), ("Loi n°89-999 du 6 juillet 1989", "fr/loi/89-999"),
            ("ordonnance n° 2016-999", "fr/ordonnance/2016-999"), ("décret 86-1999", "fr/decret/86-1999"), ("loi organique n° 2001-999", "fr/loi-organique/2001-999"),
        ):
            self.assertEqual(recognise(said).id, number, said)
        for said in ("Code civil", "loi du 6 juillet 1989", "code-civil", "2016-131"):  # Monaco, Belgium and Luxembourg have them too
            named = recognise(said)
            self.assertNotEqual(named and named.source, "fr", said)

    def test_a_lead_of_the_open_dataset_names_the_command(self) -> None:
        found = [{"address": f"{fr.SITE}/codes/texte_lc/{CODE}", "title": "Code des bicyclettes", "number": CODE}]
        with mock.patch.object(sources.legalize, "search", lambda *_: (found, 1)):
            rows = sources.find_law("France", "bicyclettes")
        self.assertEqual((rows[0]["answer"], rows[0]["use"]), ("LEAD", f"fazan law fr text fr/{CODE}"))
        self.assertIn("not evidence", rows[0]["note"])


class TheKeys(unittest.TestCase):
    """With the real `cached_get`: the pair goes to the login only, the token to the API only, and neither stands anywhere else."""

    def setUp(self) -> None:
        fr._held.clear()
        self.addCleanup(fr._held.clear)
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder = Path(held.name)
        self.lasts = 3600

    def run_all(self, answer: object, *args: str, login: object = None) -> tuple[str, list[httpx.Request]]:
        from fazan import law as commands

        sent, said = [], io.StringIO()

        def serve(request: httpx.Request) -> httpx.Response:
            request.read()
            sent.append(request)
            if request.url.host == "oauth.piste.gouv.fr":
                return login(request) if login else httpx.Response(200, json={"access_token": TOKEN, "expires_in": self.lasts, "token_type": "Bearer"})  # type: ignore[operator]
            return answer(request)  # type: ignore[operator]

        def client(**how: object) -> httpx.Client:
            return httpx.Client(transport=httpx.MockTransport(serve), headers={"User-Agent": _http.USER_AGENT}, follow_redirects=bool(how.get("follow_redirects", True)))

        with (
            mock.patch.dict(os.environ, {**PAIR, "XDG_CACHE_HOME": str(self.folder / "cache")}), mock.patch.object(_http, "make_client", client), mock.patch.object(_http.time, "sleep"),
            mock.patch("sys.argv", ["law", "fr", *args]), contextlib.redirect_stdout(said), contextlib.redirect_stderr(said), contextlib.suppress(SystemExit),
        ):
            commands.main()
        return said.getvalue(), sent

    def clean(self, said: str) -> int:
        files = [p for p in self.folder.rglob("*") if p.is_file()]
        for secret in (TOKEN, *PAIR.values()):
            for form in {secret, _http.quote(secret), _http.quote_plus(secret), _http.quote(secret, safe="")}:
                self.assertNotIn(form, said)
                for p in files:
                    self.assertNotIn(form.encode(), p.read_bytes(), p)
                    self.assertNotIn(form, str(p))
        return len(files)

    @staticmethod
    def right(request: httpx.Request) -> httpx.Response:
        asked = json.loads(request.content)
        if request.url.path.endswith("/getArticle"):
            return httpx.Response(200, json={"article": {**SECOND, "articleVersions": []}}, headers={"x-echo": TOKEN})
        if request.url.path.endswith("/search"):
            row = {k: SECOND[k] for k in ("id", "num", "etat", "dateDebut", "dateFin")}
            return httpx.Response(200, json={"results": [{"titles": [{"cid": CODE}], "sections": [{"extracts": [row]}]}], "totalArticleResultNumber": 1})
        rows = [{"cid": CODE, "titre": "Code des bicyclettes", "dateDebut": "2010-05-22", "dateFin": OPEN}] if asked["states"] == ["VIGUEUR"] else []
        return httpx.Response(200, json={"results": rows, "totalResultNumber": len(rows)})

    def test_they_are_in_no_file_no_name_and_no_message(self) -> None:
        args = "text", ident(12), "--out", str(self.folder / "sources")
        with self.assertNoLogs(level="WARNING"):
            said, sent = self.run_all(self.right, *args)
        logins = [r for r in sent if r.url.host == "oauth.piste.gouv.fr"]
        self.assertEqual(len(logins), 1)
        self.assertNotIn("authorization", logins[0].headers)
        for r in sent:
            if r not in logins:
                self.assertEqual((r.url.host, r.headers["authorization"], r.method), ("api.piste.gouv.fr", f"Bearer {TOKEN}", "POST"))
                self.assertFalse(any(k.encode() in r.content or k in str(r.url) for k in PAIR.values()))
        self.assertTrue(list((self.folder / "cache").rglob("*.entry")) and list((self.folder / "sources").glob("*.md")), said)
        self.assertGreaterEqual(self.clean(said), 5)
        fr._held.clear()
        self.assertEqual(self.run_all(self.right, "text", ident(12), "--as-of", "2021-01-01", "--out", str(self.folder / "sources"))[1], [])  # all from the cache: no login either

    def test_nor_when_something_fails_or_repeats_them(self) -> None:
        def broken(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"no way to {request.url} with {request.headers}")

        for answer in (
            broken, lambda r: httpx.Response(500, text=str(r.headers)), lambda r: httpx.Response(401, text=TOKEN), lambda r: httpx.Response(302, headers={"location": f"https://elsewhere.example/?{TOKEN}"}), lambda r: httpx.Response(200, text=f"<html>{TOKEN}"),
            lambda r: httpx.Response(200, json={"article": {**SECOND, "texteHtml": TOKEN, "articleVersions": []}}),
        ):
            fr._held.clear()
            said, sent = self.run_all(answer, "text", ident(12), "--out", str(self.folder / "sources"))
            self.assertTrue(sent and said)
            self.assertEqual({r.url.host for r in sent}, {"oauth.piste.gouv.fr", "api.piste.gouv.fr"})
            self.clean(said)

    def test_a_login_that_fails(self) -> None:
        def broken(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"no way to {request.url} with {request.headers}")

        for login, told in (
            (lambda r: httpx.Response(401, text=r.content.decode()), "did not accept PISTE_CLIENT_ID and PISTE_CLIENT_SECRET"), (lambda r: httpx.Response(500, text=r.content.decode()), ""), (lambda r: httpx.Response(200, text=f"no {TOKEN}"), "gave no token"),
            (lambda r: httpx.Response(200, json={"access_token": "a\nb"}), "gave no token"), (lambda r: httpx.Response(302, headers={"location": "https://elsewhere.example/"}), "gave no token"), (broken, ""),
        ):
            said, sent = self.run_all(self.right, "text", ident(12), "--out", str(self.folder / "sources"), login=login)
            self.assertEqual({r.url.host for r in sent}, {"oauth.piste.gouv.fr"})
            self.assertIn(told, said)
            self.assertTrue(said)
            self.clean(said)

    def test_a_token_is_asked_for_again_when_it_ends(self) -> None:
        self.lasts = 60
        _, sent = self.run_all(self.right, "text", ident(12), "--out", str(self.folder / "sources"))
        self.assertEqual([r.url.host.partition(".")[0] for r in sent[:4]], ["oauth", "api", "oauth", "api"])


class TheToken(unittest.TestCase):
    """`token=` of `cached_get`."""

    def ask(self, *replies: httpx.Response, url: str = "https://api.example.org/x", **how: object) -> tuple[list[httpx.Request], list[int], object]:
        sent, given, left = [], [], list(replies)
        client = lambda **_: httpx.Client(transport=httpx.MockTransport(lambda r: (sent.append(r), left.pop(0))[1]))  # noqa: E731
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": folder}), mock.patch.object(_http, "make_client", client), mock.patch.object(_http.time, "sleep"), contextlib.redirect_stderr(io.StringIO()):
            got = [_http.cached_get(url, token=lambda: (given.append(1), TOKEN)[1], ttl_s=1000, **how) for _ in range(2)]
        return sent, given, got

    def test_it_is_asked_for_only_when_a_request_leaves(self) -> None:
        sent, given, got = self.ask(httpx.Response(200, json={}), json_body={"a": 1})
        self.assertEqual((len(sent), len(given), got[0][1]), (1, 1, got[1][1]))
        self.assertEqual(sent[0].headers["authorization"], f"Bearer {TOKEN}")

    def test_only_encrypted(self) -> None:
        with self.assertRaises(ValueError):
            self.ask(url="http://api.example.org/x")

    def test_an_answer_to_a_question_in_json_can_be_too_large_too(self) -> None:
        with self.assertRaises(SystemExit) as stop:
            self.ask(httpx.Response(200, content=b"x" * 101), json_body={"a": 1}, largest=100)
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)


if __name__ == "__main__":
    unittest.main()
