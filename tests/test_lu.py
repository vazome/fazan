"""Luxembourg law from Legilux, on small invented acts: what a provision said on each date, and what stops a wrong answer."""
from __future__ import annotations

import re
import unittest

from fazan import lu, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, RETRIEVED_AT
from fazan.act import recognise
from tests.country import CountryCase

ACT, CODE_ACT, CHANGER, BARE = "loi/2010/05/01/n1", "loi/2005/03/01/n2", "loi/2024/02/03/a50", "loi/2015/06/01/n4"
OLD = "Le capitaine du port peut demander une taxe de quarante euros au plus par nuit."
NEW = "Le capitaine du port peut demander une taxe de soixante euros au plus par nuit."
RULE = "Les bateaux amarrés avant l’entrée en vigueur de la présente loi restent soumis à l’ancienne taxe."
SAME = "La nuit commence à vingt-deux heures."


def article(number: str, words: str, *, since: str = "2010-06-01", more: str = "", heading: str = "", style: str = "") -> str:
    ident = "art_" + re.sub(r"[\s.]+", "_", number.lower()).replace("l__", "l_")
    dated = f'<scl:JOLUXWork><scl:JOLUXLegalResource><scl:jolux scl:name="title">Art. {number}.</scl:jolux><scl:jolux scl:name="dateApplicability">{since}</scl:jolux></scl:JOLUXLegalResource></scl:JOLUXWork>'
    keys = "<scl:indexterms><scl:indexterm><scl:label>Mot du registre</scl:label></scl:indexterm></scl:indexterms>"
    body = words if words.startswith("<") else f"<alinea><content><p>{words}</p></content></alinea>"
    return f'<article id="{ident}"{f""" style="{style}" """ if style else ""}>{dated}{keys}<num>Art. {number}.</num>{f"<heading>{heading}</heading>" if heading else ""}{body}{more}</article>'


def mention(act: str = CHANGER, said: str = "L. 3 février 2024") -> str:
    return f'( <ref href="/eli/etat/leg/{act}/jo">{said}</ref> )'


def file(*parts: str, title: str = "Loi du 1er mai 2010 sur les ports", notes: str = "", extra: str = "") -> bytes:
    # A consolidated file, too, calls itself the original version and gives the address of the act.
    return (
        '<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0/CSD13" xmlns:scl="http://www.scl.lu"><act contains="originalVersion" name=""><meta><identification>'
        f'<FRBRWork><FRBRthis value="{lu.LEG}{ACT}/jo"/></FRBRWork></identification>{notes}</meta><preface><longTitle><p>{title}</p></longTitle></preface><body>{"".join(parts)}</body>{extra}</act></akomaNtoso>'
    ).encode()


class Luxembourg(CountryCase):
    module = lu
    act, article = f"lu/{ACT}", "4"

    def setUp(self) -> None:
        super().setUp()
        self.acts = {
            ACT: {"state": "x/in-force", "born": "2010-05-01", "starts": "2010-06-01"},
            CODE_ACT: {"state": "x/in-force", "born": "2005-03-01", "starts": "2005-04-01"},
            BARE: {"state": "x/in-force", "born": "2015-06-01", "starts": "2015-07-01"},
        }
        # What Legilux gives as the end of a text is the first day of the next one.
        self.held = {ACT: [(f"{ACT}/consolide/20120101", "2012-01-01", "2024-03-01", "xml"), (f"{ACT}/consolide/20240301", "2024-03-01", "", "xml")]}
        self.register = [(ACT, CHANGER, "2024-03-01")]
        self.published = {ACT: ("Loi du 1er mai 2010 sur les ports", "xml"), CHANGER: ("Loi du 3 février 2024 modifiant la loi sur les ports", "xml"), BARE: ("Loi du 1er juin 2015 sur les phares", "xml")}
        self.broken = ""
        self.put(f"{ACT}/consolide/20120101", article("4", OLD), article("5", SAME))
        self.put(f"{ACT}/consolide/20240301", article("4", NEW, heading=mention()), article("5", SAME))
        self.put(f"{CHANGER}/jo", article("1er", "À l’article 4 de la loi sur les ports, les mots changent."), article("2", RULE), article("3", "La présente loi entre en vigueur le 1er mars 2024."))
        self.put(f"{BARE}/jo", article("1er", OLD))

    def address(self, uri: str, form: str = "xml") -> str:
        return f"{lu.WEB}filestore/eli/etat/leg/{uri}/fr/{form}/x.{form}"

    def put(self, uri: str, *parts: str, **more: str) -> None:
        self.site[self.address(uri)] = file(*parts, **more)

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        if not url.endswith("sparqlendpoint"):
            return super().get(url, **how)
        kind, rows = self.answer(how["params"]["query"])  # type: ignore[index]
        self.asked.append(kind)
        headers = {RETRIEVED_AT: "2026-12-25T00:00:00Z"}
        if kind == self.broken:
            return 500, b"<html>Service unavailable</html>", headers, url
        bindings = "".join("<result>" + "".join(f'<binding name="{k}"><literal>{v}</literal></binding>' for k, v in r.items() if v) + "</result>" for r in rows)
        return 200, f'<sparql xmlns="http://www.w3.org/2005/sparql-results#"><head/><results>{bindings}</results></sparql>'.encode(), headers, url

    def answer(self, query: str) -> tuple[str, list[dict[str, str]]]:
        named = [a.removesuffix("/jo") for a in re.findall(rf"<{lu.LEG}([^>]+)>", query)]
        rows = lambda uri, form: {"format": f"x/{form}", "file": f"{lu.DATA}filestore/eli/etat/leg/{uri}/fr/{form}/x.{form}"} if form else {}  # noqa: E731
        if "CONTAINS(LCASE" in query:
            said = re.findall(r'\?title\)\), "([^"]*)"', query)
            hits = [a for a in self.published if all(w in self.published[a][0].lower() for w in said)]
            if "?version" in query:
                return "search", [{"act": lu.LEG + a, "version": lu.LEG + v[0], "title": self.published[a][0]} for a in hits for v in self.held.get(a, [])]
            return "search", [{"act": lu.LEG + a, "title": self.published[a][0], "state": self.acts.get(a, {}).get("state", ""), "ends": self.acts.get(a, {}).get("ends", "")} for a in hits]
        if "STRSTARTS" in query:
            start = re.search(rf'"{lu.LEG}([^"]+)"', query)[1]  # type: ignore[index]
            return "code", [{"act": lu.LEG + a} for a, held in self.held.items() if any(v[0].startswith(start) for v in held)]
        if "jolux:modifies" in query:
            return "register", [{"by": f"{lu.LEG}{by}/jo", "starts": day} for a, by, day in self.register if a in named]
        if "isMemberOf" in query:
            self.assertIn("?version a jolux:Consolidation", query, "the articles of a code are listed beside its versions")
            return "versions", [{"version": lu.LEG + v, "from": a, "to": b, **rows(v, f)} for act in named for v, a, b, f in self.held.get(act, [])]
        if "inForceStatus" in query:
            return "act", [self.acts[a] for a in named if a in self.acts]
        return "titles", [{"act": f"{lu.LEG}{a}/jo", "title": self.published[a][0], **rows(f"{a}/jo", self.published[a][1])} for a in named if a in self.published]

    def stopped(self, *args: str) -> int:
        """The exit code of `text ...`, or of a comparison of an article on some days."""
        with self.assertRaises(SystemExit) as stop:
            self.compare(*args[1:], article=args[0]) if args[0] != "text" else self.run_law(*args)
        return stop.exception.code  # type: ignore[return-value]

    # -- the wording on each date

    def test_two_wordings_and_the_rule_that_chooses(self) -> None:
        days = ("2022-01-01", "2025-01-01")
        record, saved = self.compare(*days)
        self.assertEqual((record["decision"], record["gaps"], record["article"]), ("choose", [], "Art. 4"))
        self.assertNotIn("les mots changent", saved, "the amendments themselves are no rules on the start")
        file = self.file(record)
        rule = f'"{RULE}" [règle]({file}#rule).'
        self.assertEqual(self.check(f'Il fallait payer : "{OLD}" [Art. 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'Il fallait payer : "{OLD}" [Art. 4]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'Il fallait payer : "{OLD.replace("quarante", "cinquante")}" [Art. 4]({file}#day1). {rule}', *days))

    def test_the_end_of_a_text_is_the_first_day_of_the_next(self) -> None:
        record, saved = self.compare("2024-02-29", "2024-03-01")
        self.assertEqual(record["gaps"], [])
        before, after = saved.partition(f"{passages.SECTION}20240301")[::2]
        self.assertTrue(OLD in before and NEW not in before and NEW in after.partition(passages.RULES)[0])
        self.held[ACT][0] = (f"{ACT}/consolide/20120101", "2012-01-01", "2024-02-01", "xml")
        for day in ("2024-02-01", "2024-02-15"):
            record, _ = self.compare(day)
            self.assertEqual(record["decision"], "incomplete", "a hole is not filled with the older text")
            self.assertIn("none follows it", record["gaps"][0])

    def test_words_struck_out_are_not_the_law(self) -> None:
        mod = '<mod class="mod-start" for="#pm1"/>'
        self.put(f"{ACT}/consolide/20240301", article("4", f"Le capitaine {mod}du port<del> et son adjoint</del> peut demander {mod}une taxe."), article("6", f"<alinea><content><p><del>{SAME}</del></p></content></alinea>", style="del"))
        saved = self.compare("2025-01-01")[1]
        self.assertIn("\nLe capitaine du port peut demander une taxe.\n", saved)
        record, saved = self.compare("2025-01-01", article="6")
        self.assertEqual(record["act_status"]["day1"], "not_in_force")
        self.assertIn("NOT IN FORCE on this date: repealed", saved)
        self.assertNotIn(SAME, saved)

    def test_lists_get_their_numbers_and_key_words_go(self) -> None:
        listed = (
            '<paragraph><num>(1)</num><alinea><content><p>Sont libres :</p><ol scl:start="2" scl:symbol="1°"><li>les <i>bateaux</i> de police<sup>1</sup> ;</li><li><p>les autres :</p><ol scl:symbol="a)"><li>à voile,</li>'
            '<li>à rames.</li></ol></li></ol><ul scl:symbol="dash"><li>fin</li></ul><ol scl:symbol="custom"><li scl:symbol="4bis°">un canot</li></ol><p>Texte qui suit :<embeddedStructure><alinea><content><p>« cité »</p></content></alinea></embeddedStructure></p>'
            "<table><tr><td>Longueur</td><td><p>5 euros</p></td></tr></table></content></alinea></paragraph>"
        )
        self.put(f"{ACT}/consolide/20240301", article("4", listed))
        saved = self.compare("2025-01-01")[1]
        for line in ("(1) Sont libres :", "2° les bateaux de police1 ;", "3° les autres :", "a) à voile,", "b) à rames.", "– fin", "4bis° un canot", "Texte qui suit :", "« cité »", "Longueur | 5 euros"):
            self.assertIn(f"\n{line}\n", saved)
        self.assertNotIn("Mot du registre", saved)

    def test_who_wrote_the_words_is_a_note_and_not_the_law(self) -> None:
        self.put(f"{ACT}/consolide/20240301", article("4", f"<i>{mention()}</i> {NEW}"))
        record, saved = self.compare("2025-01-01")
        self.assertIn(f"\n{NEW}\n", saved)
        self.assertIn("> [Legilux note, not law] L. 3 février 2024", saved)
        self.put(f"{ACT}/consolide/20240301", article("4", f'La loi (<ref href="/eli/etat/leg/{BARE}/jo">loi du 1er juin 2015</ref>) vaut ici.'))
        self.assertIn("La loi (loi du 1er juin 2015) vaut ici.", self.compare("2025-01-01")[1], "words of the law that name another act stay")

    def test_a_number_of_a_note_leads_to_the_changing_act(self) -> None:
        notes = f'<notes><note id="M1" title="A|2024-02-05|2024-02-03|L|50"><content><p><ref href="{lu.LEG}{CHANGER}/jo">Loi du 3 février 2024</ref></p></content></note></notes>'
        self.put(f"{ACT}/consolide/20240301", article("4", f'{NEW}<noteRef href="#M1" marker="1"/>'), notes=notes)
        record, saved = self.compare("2022-01-01")
        self.assertIn(RULE, saved)
        self.assertIn(f"\n{NEW}\n", saved)
        self.assertEqual(record["gaps"], [])

    def test_quotation_signs_around_changed_words_are_no_change(self) -> None:
        self.put(f"{ACT}/consolide/20120101", article("5", SAME.replace("vingt-deux", "«vingt-deux»")))
        self.assertEqual(self.compare("2022-01-01", article="5")[0]["decision"], "same")

    # -- not every day can be read

    def test_an_act_without_a_consolidated_text_is_never_unchanged(self) -> None:
        self.act = f"lu/{BARE}"
        record, saved = self.compare("2016-01-01", "2020-01-01", article="1er")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("no consolidated text", record["gaps"][0])
        self.assertIn("CHECK: as the act was first published", saved)
        self.register.append((BARE, CHANGER, "2018-01-01"))
        for day, missing in (("2016-01-01", None), ("2020-01-01", [f"{lu.WEB}eli/etat/leg/{CHANGER}, in force from 2018-01-01"])):
            record, _ = self.run_law("text", self.act, "--article", "1", "--as-of", day)
            self.assertEqual(record["unmerged_changes"], missing)
            self.assertIn("blocked", self.check(f'Il faut "{OLD}" [Art. 1]({self.file(record)}#day1).', day))
        self.assertIn("blocked", self.check(f'Il faut "{OLD}" [Art. 1]({self.file(record)}#day1).', "2020-01-01"))
        self.published[BARE] = (self.published[BARE][0], "pdf")
        self.assertIn("/fr/pdf/x.pdf", self.compare("2016-01-01", article="1")[0]["gaps"][0])
        self.assertEqual(self.stopped("text", self.act), EXIT_UPSTREAM)

    def test_days_before_the_first_consolidated_text_are_not_known(self) -> None:
        record, saved = self.compare("2011-01-01", "2011-02-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("its first one is of 2012-01-01", record["gaps"][0])
        self.assertIn(self.address(f"{ACT}/jo"), record["gaps"][0])
        self.assertEqual(self.stopped("text", self.act, "--article", "4", "--as-of", "2011-01-01"), EXIT_UPSTREAM)

    def test_a_text_in_pdf_only_is_not_known(self) -> None:
        self.held[ACT][0] = (*self.held[ACT][0][:3], "pdf")
        record, _ = self.compare("2015-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn(self.address(f"{ACT}/consolide/20120101", "pdf"), record["gaps"][0])

    def test_a_site_that_fails_is_never_an_act_that_does_not_exist(self) -> None:
        for question in ("act", "versions", "register", "titles"):
            self.broken = question
            self.assertEqual(self.stopped("4", "2022-01-01"), EXIT_UPSTREAM, question)
        self.broken = ""
        for body in (b"<html>busy</html>", b"<akomaNtoso><act>"):
            self.site[self.address(f"{ACT}/consolide/20240301")] = body
            self.assertEqual(self.stopped("4", "2022-01-01"), EXIT_UPSTREAM)

    # -- in force or not

    def test_before_the_act_and_after_its_end(self) -> None:
        self.assertEqual(self.compare("2009-01-01", "2010-05-15")[0]["act_status"], {"day1": "not_published", "day2": "not_yet_in_force", "today": "in_force"})
        self.assertEqual(self.stopped("text", self.act, "--as-of", "2009-01-01"), EXIT_NOT_FOUND)
        self.acts[ACT] |= {"state": "x/no-longer-in-force", "ends": "2025-06-01"}
        days = ("2025-05-31", "2025-06-01", "2025-06-02")
        record, saved = self.compare(*days)
        # Legilux means the last day by it in some acts and the first day after it in others.
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "unknown", "day3": "not_in_force", "today": "not_in_force"})
        self.assertIn("ACT NOT IN FORCE", saved)
        self.assertIn("blocked", self.check(f'Il faut "{NEW}" [Art. 4]({self.file(record)}#day3).', *days))

    def test_a_state_that_does_not_fit_is_a_doubt(self) -> None:
        for more in ({"state": "x/no-longer-in-force-implicit"}, {"state": "x/in-force", "ends": "2020-01-01"}, {"state": ""}):
            self.acts[ACT] = {"born": "2010-05-01", "starts": "2010-06-01", **more}
            record, _ = self.compare("2025-01-01")
            self.assertEqual(record["act_status"]["day1"], "unknown", more)
            self.assertIn("blocked", self.check(f'Il faut "{NEW}" [Art. 4]({self.file(record)}#day1).', "2025-01-01"))

    def test_repealed_articles(self) -> None:
        self.put(f"{ACT}/consolide/20120101", article("8", OLD))
        for number, words in (("8", f"Abrogé {mention()}"), ("8", "(...) (abrogé par la loi du 3 février 2024 )"), ("7 à 9", f"Abrogés{mention()}"), ("8. et Art. 9", "Abrogés implicitement (Const. art. 18)")):
            self.put(f"{ACT}/consolide/20240301", article(number, words))
            record, saved = self.compare("2022-01-01", article="8")
            self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"}, words)
        self.assertEqual(self.stopped("10", "2025-01-01"), EXIT_NOT_FOUND)
        self.put(f"{ACT}/consolide/20240301", article("8", "Supprimé du registre, le bateau quitte le port."))
        self.assertEqual(self.compare("2022-01-01", article="8")[0]["act_status"]["today"], "in_force")

    def test_an_article_inserted_later(self) -> None:
        self.put(f"{ACT}/consolide/20240301", article("4<i>bis</i>", NEW).replace('id="art_4<i>bis</i>"', 'id="art_4bis"'), article("4", OLD))
        record, saved = self.compare("2022-01-01", article="4 bis, paragraphe 1er")
        self.assertEqual((record["article"], record["act_status"]["day1"]), ("Art. 4bis", "not_in_force"))
        self.assertIn("no such provision in the version of this date", saved)

    # -- changes and rules

    def test_the_day_of_an_article_is_only_a_hint(self) -> None:
        """Without a note, the day leads to the acts of that day. Only the one that names the article counts."""
        other = "loi/2024/02/20/a60"
        self.register.append((ACT, other, "2024-03-01"))
        self.published[other] = ("Loi du 20 février 2024 sur les quais", "xml")
        self.put(f"{other}/jo", article("1er", "L’article 14 est abrogé."), article("2", "La présente loi produit ses effets au 1er mars 2024."))
        self.put(f"{ACT}/consolide/20240301", article("4", NEW, since="2024-03-01"))
        record, saved = self.compare("2022-01-01")
        self.assertEqual([c["id"] for c in record["changing_acts"]], [f"lu/{CHANGER}"])
        self.assertIn("text of the act since 20240301", saved)
        self.put(f"{ACT}/consolide/20240301", article("4", NEW))
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "choose")
        self.assertTrue(any("does not say which act changed them" in g and CHANGER in g for g in record["gaps"]))

    def test_a_rule_that_the_changing_act_put_into_the_act(self) -> None:
        rule = "L’article 4 n’est applicable qu’aux bateaux amarrés après l’entrée en vigueur de la loi du 3 février 2024."
        self.put(f"{ACT}/consolide/20240301", article("4", NEW, heading=mention()), article("9bis", rule, heading=mention()), article("5", "Le registre entre en vigueur chaque année."))
        rules = self.compare("2022-01-01")[1].partition(passages.RULES)[2]
        self.assertIn(rule, rules)
        self.assertNotIn("Le registre", rules)

    def test_words_put_into_another_act_are_no_rule(self) -> None:
        put_in = "<alinea><content><p>L’article 4 est remplacé :<embeddedStructure><alinea><content><p>« La taxe entre en vigueur la nuit. »</p></content></alinea></embeddedStructure></p></content></alinea>"
        self.put(f"{CHANGER}/jo", article("1er", put_in), article("2", RULE))
        saved = self.compare("2022-01-01")[1]
        self.assertIn(RULE, saved)
        self.assertNotIn("La taxe entre en vigueur la nuit", saved)

    def test_a_changing_act_that_cannot_be_read(self) -> None:
        self.published[CHANGER] = (self.published[CHANGER][0], "pdf")
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn(self.address(f"{CHANGER}/jo", "pdf"), record["gaps"][0])

    def test_a_change_that_the_text_does_not_hold(self) -> None:
        late = "loi/2024/08/20/a90"
        self.register.append((ACT, late, "2024-09-01"))
        self.published[late] = ("Loi du 20 août 2024", "xml")
        for words, decision in (("Les articles 3 à 6 sont abrogés.", "incomplete"), ("L’article 14 est abrogé.", "same")):
            self.put(f"{late}/jo", article("1er", words))
            record, _ = self.compare("2025-02-01")
            self.assertEqual(record["decision"], decision, words)
            self.assertTrue(any("does not hold the changes by" in g for g in record["gaps"]))
        record, _ = self.run_law("text", self.act, "--article", "4", "--as-of", "2025-02-01")
        self.assertEqual(record["unmerged_changes"], [f"{lu.WEB}eli/etat/leg/{late}, in force from 2024-09-01"])
        self.assertIn("blocked", self.check(f'Il faut "{NEW}" [Art. 4]({self.file(record)}#day1).', "2025-02-01"))

    def test_a_text_whose_title_says_what_it_lacks(self) -> None:
        self.put(f"{ACT}/consolide/20240301", article("4", NEW), title="Loi sur les ports CETTE VERSION NE CONTIENT PAS ENCORE LES MODIFICATIONS DE LA LOI DU 6 JUIN 2025")
        record, _ = self.run_law("text", self.act, "--article", "4")
        self.assertIn("NE CONTIENT PAS ENCORE", record["unmerged_changes"][0])
        self.assertEqual(self.compare("2025-01-01")[0]["decision"], "incomplete")

    # -- names

    def test_a_code_goes_by_its_name(self) -> None:
        self.held[CODE_ACT] = [("code/ports/20200101", "2020-01-01", "", "xml")]
        self.published[CODE_ACT] = ("Loi du 1er mars 2005 portant introduction d'un Code des ports", "xml")
        annex = '<attachments><attachment id="attachment_1"><doc name=""><meta/><preface><longTitle><p>Annexe 1 – Taxes</p></longTitle></preface><mainBody><alinea><content><p>Dix euros</p></content></alinea></mainBody></doc></attachment></attachments>'
        loose = f'<title id="t"><num>Titre II</num><alinea class="article" id="art_0"><content><p><i>{mention()}</i></p></content></alinea>{article("L. 121-6", SAME)}{article("L. 542-4. à L. 542-6", "Abrogés")}</title>'
        self.put("code/ports/20200101", loose, title="Code des ports", extra=annex)
        for number in ("lu/code/ports", f"lu/{CODE_ACT}", f"{lu.WEB}eli/etat/leg/code/ports/20200101#art_l_121-6"):
            record, saved = self.run_law("text", number, "--article", "L.121-6 (2)", "--as-of", "2021-01-01")
            self.assertEqual((record["id"], record["article"]), ("lu/code/ports", "Art. L. 121-6"))
            self.assertIn("# Code des ports, Art. L. 121-6", saved)
        self.compare("2021-01-01", act="lu/code/ports", article="L. 121-6")
        self.assertEqual(self.check(f'Il est dit "{SAME}" [Art.]({self.file(record)}#day1).', "2021-01-01"), "passed ")
        self.assertEqual(self.run_law("text", "lu/code/ports", "--article", "L. 542-5")[0]["act_status"], "not_in_force")
        self.assertIn("Dix euros", self.run_law("text", "lu/code/ports", "--article", "Annexe 1")[1])
        self.assertEqual(self.search("ports")[0]["id"], "lu/code/ports")
        self.assertEqual(self.stopped("text", "lu/code/phares"), EXIT_NOT_FOUND)

    def test_numbers_and_addresses(self) -> None:
        for said, number, provision in (
            ("lu/loi/2006/09/21/n1", "lu/loi/2006/09/21/n1", ""), ("lu/code/travail", "lu/code/travail", ""), ("https://legilux.public.lu/eli/etat/leg/loi/2024/07/23/a311/jo", "lu/loi/2024/07/23/a311", ""),
            ("https://legilux.public.lu/eli/etat/leg/loi/2006/09/21/n1/consolide/20240801#art_5", "lu/loi/2006/09/21/n1", "#art_5"), ("http://data.legilux.public.lu/eli/etat/leg/code/travail/20260101", "lu/code/travail", ""),
            ("http://data.legilux.public.lu/eli/etat/leg/loi/2006/09/21/n1/art_5/20240801", "lu/loi/2006/09/21/n1", "/art_5"),
        ):
            named = recognise(said)
            self.assertEqual((named.id, named.provision, named.source), (number, provision, "lu"), said)
        for other in ("loi/2006/09/21/n1", "lu/2006/55", 'lu/loi/2006/09/21/n1"', "https://legilux.public.lu.example.org/eli/etat/leg/code/travail"):
            self.assertTrue((named := recognise(other)) is None or named.source != "lu", other)

    def test_a_provision_or_an_act_that_does_not_exist(self) -> None:
        self.assertEqual(self.stopped("99", "2022-01-01"), EXIT_NOT_FOUND)
        self.act = "lu/loi/2011/01/01/n1"
        self.assertEqual(self.stopped("4", "2022-01-01"), EXIT_NOT_FOUND)

    # -- text and search

    def test_a_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        self.compare("2022-01-01", article="5")
        for more in (("--article", "5"), ()):
            record, saved = self.run_law("text", self.act, *more, "--as-of", "2022-01-01")
            self.assertEqual((record["jurisdiction"], record["official"], record["kind"], record["version_or_as_of"], record["unmerged_changes"]), ("lu", True, "law", "20220101", []))
            self.assertIn("CC BY 4.0", saved.partition("\n---\n")[0])
            said = lambda words: f'Il est dit "{words}" [Art. 5]({self.file(record)}#day1).'  # noqa: E731, B023
            self.assertEqual(self.check(said(SAME), "2022-01-01"), "passed ")
            self.assertIn("blocked", self.check(said(SAME.replace("vingt-deux", "vingt")), "2022-01-01"))

    def test_search(self) -> None:
        self.acts[BARE] |= {"state": "x/no-longer-in-force", "ends": "2020-01-01"}
        self.assertEqual([r["id"] for r in self.search("loi")], [f"lu/{ACT}", f"lu/{CHANGER}", f"lu/{BARE}"])
        self.assertEqual(self.search("l'phares")[0]["vigencia_agotada"], "S")
        for broken, code in (("", EXIT_NOT_FOUND), ("search", EXIT_UPSTREAM)):
            self.broken = broken
            with self.assertRaises(SystemExit) as stop:
                self.search("trains")
            self.assertEqual(stop.exception.code, code)

    def test_the_numbers_of_lists(self) -> None:
        self.assertEqual([lu._counted(s, n) for s, n in (("1°", 3), ("a)", 27), ("(1)", 2), ("i.", 4), ("I.", 9), ("dash", 5), ("none", 1))], ["3°", "aa)", "(2)", "iv.", "IX.", "–", ""])


if __name__ == "__main__":
    unittest.main()
