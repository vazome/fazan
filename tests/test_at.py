"""Austrian federal law from RIS, on small invented acts: what a provision said on each date, and what stops a wrong answer."""
from __future__ import annotations

import json
import re
from typing import Any
from unittest import mock

from fazan import at, kit, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from tests.country import CountryCase

LAW, STEM = "19990001", "BGBl. I Nr. 7/2001"
OLD = "Der Hafenmeister darf für jede Nacht eine Liegegebühr von höchstens vierzig Euro verlangen."
NEW = "Der Hafenmeister darf für jede Nacht eine Liegegebühr von höchstens sechzig Euro verlangen."
RULE = "§ 4 in der Fassung des Bundesgesetzes BGBl. I Nr. 9/2020 ist auf Liegeplätze anzuwenden, die nach dem 31. Mai 2020 vergeben werden."
MOVED = "Auf Schiffe, die am 1. Juni 2020 schon im Hafen lagen, ist die bisherige Rechtslage zu § 4 anzuwenden."


def doc(nor: str, label: str, words: str, begins: str, ends: str = "", *, by: str = "", stem: str = STEM, law: str = LAW, title: str = "Hafengesetz", heading: str = "Liegegebühren", files: tuple[str, ...] = (), dated: bool = True, **own: str) -> dict[str, Any]:
    """One document of RIS: its place in the lists, and its XML."""
    gazette = lambda kind, told: dict(zip((f"{kind}Publikationsorgan", f"{kind}Bgblnummer"), told.rsplit(" ", 1))) if told else {}  # noqa: E731
    texts = {f"https://ogd.ris.bka.gv.at/Dokumente/Bundesnormen/{nor}/{nor}.xml": "MainDocument", **dict.fromkeys(files, "Attachment")}
    refs = [{"ContentType": kind, "Name": "x", "Urls": {"ContentUrl": [{"DataType": url.rsplit(".")[-1].capitalize(), "Url": url}]}} for url, kind in texts.items()]
    number = re.findall(r"\d+", label) or ["0"]
    meta = {
        "Technisch": {"ID": nor},
        "Bundesrecht": {
            "Kurztitel": title, "Eli": f"https://ris.bka.gv.at/eli/bgbl/i/2001/7/{nor}",
            "BrKons": {
                "Typ": "BG", "ArtikelParagraphAnlage": label, "Gesetzesnummer": law, "Inkrafttretensdatum": begins, **({"Ausserkrafttretensdatum": ends} if ends else {}),
                **gazette("Stammnorm", stem), **gazette("Novellen", by), **own,
            },
        },
    }
    day = lambda d: ".".join(reversed(d.split("-")))  # noqa: E731
    field = lambda name, told, ct: f'<ueberschrift typ="titel">{name}</ueberschrift><absatz typ="erltext"{f""" ct="{ct}" """ if dated else ""}>{told}</absatz>'  # noqa: E731
    xml = (
        f'<?xml version="1.0" encoding="utf-8"?><risdok xmlns="http://www.bka.gv.at"><nutzdaten><abschnitt><kzinhalt><absatz typ="kz">Bundesrecht konsolidiert</absatz></kzinhalt>'
        f'{field("Kurztitel", title, "kurztitel")}{field("§/Artikel/Anlage", label, "artikel_anlage")}{field("Inkrafttretensdatum", day(begins), "ikra")}<ueberschrift typ="titel">Text</ueberschrift>'
        f'<ueberschrift typ="para" ct="text">{heading}</ueberschrift>{words}{field("Dokumentnummer", nor, "doknr") if dated else ""}</abschnitt></nutzdaten></risdok>'
    )
    return {"meta": {"Metadaten": meta, "Dokumentliste": {"ContentReference": refs if len(refs) > 1 else refs[0]}}, "xml": xml.encode(), "url": next(iter(texts)), "numbers": number, "label": label, "law": law, "title": title, "begins": begins, "ends": ends}


def absatz(words: str) -> str:
    return f'<absatz typ="abs" ct="text">{words}</absatz>'


def lines(*parts: str) -> str:
    """The paragraphs of a gazette: the line that names the law, then its instructions, and new words in quotation marks."""
    kind = lambda n, p: "promkleinlsatz" if p.endswith("wird wie folgt geändert:") else "novao1" if re.match(r"\d+\. ", p) else "abs"  # noqa: E731
    return "</absatz>".join(f'<absatz typ="{kind(n, p)}">{p}' for n, p in enumerate(parts)).removeprefix("<absatz>") + "</absatz>"


def gazette(number: str, issued: str, words: str) -> dict[str, Any]:
    url = f"https://ogd.ris.bka.gv.at/Dokumente/BgblAuth/{re.sub(r'\W+', '_', number)}.xml"
    meta = {"Technisch": {"ID": "x"}, "Bundesrecht": {"Kurztitel": "Hafennovelle", "Eli": "https://www.ris.bka.gv.at/eli/x", "BgblAuth": {"Bgblnummer": number, "Ausgabedatum": issued}}}
    return {"meta": {"Metadaten": meta, "Dokumentliste": {"ContentReference": {"ContentType": "MainDocument", "Urls": {"ContentUrl": [{"DataType": "Xml", "Url": url}]}}}}, "url": url, "xml": f'<risdok xmlns="http://www.bka.gv.at">{words if words.startswith("<") else f"<absatz>{words}</absatz>"}</risdok>'.encode()}


class At(CountryCase):
    module, act, article = at, f"at/{LAW}", "4"

    def setUp(self) -> None:
        super().setUp()
        self.gazettes: list[dict[str, Any]] = []
        self.head = doc("NOR10000000", "§ 0", "", "2001-05-01", Aenderung="BGBl. I Nr. 9/2020 (NR: GP XXVII)", Abkuerzung="HafG", heading="")
        self.old = doc("NOR10000001", "§ 4", absatz(f"<gldsym>§ 4.</gldsym> {OLD}"), "2001-05-01", "2020-05-31")
        self.new = doc("NOR10000002", "§ 4", absatz(f"<gldsym>§ 4.</gldsym> {NEW}"), "2020-06-01", by="BGBl. I Nr. 9/2020", Beachte="zum Bezugszeitraum vgl. § 20")
        self.rule = doc("NOR10000003", "§ 20", absatz(f"<gldsym>§ 20.</gldsym> {RULE}"), "2020-06-01", by="BGBl. I Nr. 9/2020", heading="Inkrafttreten")
        self.docs = [self.head, self.old, self.new, self.rule]
        self.broken: dict[str, tuple[int, bytes]] = {}

    def get(self, url: str, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
        """RIS in small: it filters what it knows, and gives one hit as an object and no hit as nothing at all."""
        asked = how.get("params") or {}
        address = url + ("?" + "&".join(f"{k}={v}" for k, v in asked.items()) if asked else "")
        self.asked.append(address)
        self.assertGreaterEqual(how["min_interval_s"], 2.0)
        status, body = next((b for part, b in self.broken.items() if part in address), (0, b""))
        if not status:
            status, body = (200, self.hits(asked)) if url == at.API else (200, self.page(asked)) if url == at.WHOLE else next(((200, d["xml"]) for d in self.docs + self.gazettes if d["url"] == url), (404, b""))
        return status, body, {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, address

    def hits(self, asked: dict[str, str]) -> bytes:
        words = re.findall(r"[^\s()']+", asked.get("Suchworte", ""))
        if asked["Applikation"] == "BgblAuth":
            found = [g for g in self.gazettes if words[0] in g["xml"].decode()]
        else:
            kind, day = asked.get("Abschnitt.Typ"), asked.get("Fassung.FassungVom", "")
            sign = {"Paragraph": "§ ", "Artikel": "Art. ", "Anlage": "Anl. "}.get(kind or "", "")
            found = [
                d for d in self.docs
                if asked.get("Gesetzesnummer", d["law"]) == d["law"] and all(w.lower().rstrip("*") in (d["title"] + " HafG").lower() for w in asked.get("Titel", "").split())
                and (not kind or re.search(rf"{re.escape(sign)}{asked['Abschnitt.Von']}(?!\d)", d["label"])) and (not words or words[0] in d["xml"].decode())
                and (not day or d["begins"] <= day <= (d["ends"] or "9"))
            ]
        at_page = int(asked["Seitennummer"])
        part = [{"Data": d["meta"]} for d in found[100 * (at_page - 1) : 100 * at_page]]
        refs = {} if not part else {"OgdDocumentReference": part if len(part) > 1 else part[0]}
        return json.dumps({"OgdSearchResult": {"OgdDocumentResults": {"Hits": {"@pageNumber": str(at_page), "#text": str(len(found))}, **refs}}}).encode()

    def page(self, asked: dict[str, str]) -> bytes:
        out = []
        for d in self.docs:
            if d["begins"] <= asked["FassungVom"] <= (d["ends"] or "9"):
                inside = d["xml"].decode().partition(">Text</ueberschrift>")[2].partition("</abschnitt>")[0].partition('<ueberschrift typ="titel">')[0]
                inside = re.sub(r"<ueberschrift[^>]*>(.*?)</ueberschrift>", r'<h4 class="UeberschrPara AlignCenter">\1</h4>', inside)
                inside = re.sub(r"<gldsym>(.*?)</gldsym>", r'<h5 class="GldSymbol"><span aria-hidden="true">\1</span><span class="sr-only">Paragraph vier,</span></h5>', inside)
                inside = re.sub(r"<(/?)absatz[^>]*>", r"<\1p>", inside).replace("<i>", '<span class="Kursiv">').replace("</i>", "</span>")
                out.append(f'<div class="documentContent"><h2 class="onlyScreenreader"> {d["label"]} </h2><div id="Beachte_1"><h3>Beachte</h3>Hinweis</div><div id="x_TextContainer_1"><h3 class="onlyScreenreader">Text</h3>{inside}</div></div>')
        return f"<html><body>{''.join(out)}</body></html>".encode()

    def stops(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, args)
        return str(getattr(stop.exception, "reason", "")) or str(stop.exception)

    # -- the wording on each date

    def test_two_wordings_and_the_rule_that_chooses_between_them(self) -> None:
        record, text = self.compare("2010-01-01", "2022-01-01")
        self.assertEqual((record["decision"], record["gaps"], record["article"]), ("choose", [], "§ 4"))
        for words in (OLD, NEW, "[in force since 20010501]", "[in force since 20200601]"):
            self.assertIn(words, text)
        self.assertIn(RULE, text.partition(passages.RULES)[2])
        file, days = self.file(record), ("2010-01-01", "2022-01-01")
        rule = f'"{RULE}" [§ 20]({file}#rule).'
        self.assertEqual(self.check(f'"{OLD}" [§ 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'"{OLD}" [§ 4]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'"{OLD.replace("vierzig", "fünfzig")}" [§ 4]({file}#day1). {rule}', *days))

    def test_a_text_can_be_quoted_for_its_day_only(self) -> None:
        for args in (("--article", "§ 4"), ()):
            record, text = self.run_law("text", self.act, *args, "--as-of", "2022-01-01")
            self.assertIn("CC BY 4.0", text)
            self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"]), ("in_force", [], True))
            self.assertEqual(self.check(f'"{NEW}" [§ 4]({self.file(record)}#day1).', "2022-01-01").strip().split()[0], "blocked", "a dated case needs a comparison")
        record, _ = self.compare("2022-01-01")
        text, _ = self.run_law("text", self.act, "--article", "4", "--as-of", "2022-01-01")
        self.assertEqual(self.check(f'"{NEW}" [§ 4]({self.file(text)}#day1).', "2022-01-01"), "passed ")
        self.assertIn("blocked", self.check(f'"{NEW}" [§ 4]({self.file(text)}#day1).', "2019-01-01"))
        self.assertIn("blocked", self.check(f'"{NEW.replace("Nacht", "Woche")}" [§ 4]({self.file(text)}#day1).', "2022-01-01"))

    def test_the_whole_act_has_the_words_of_its_provisions(self) -> None:
        whole = self.run_law("text", self.act, "--as-of", "2022-01-01")[1]
        one = self.run_law("text", self.act, "--article", "4", "--as-of", "2022-01-01")[1]
        self.assertIn("### p4 — § 4: Liegegebühren [in force since 20200601]\n§ 4. " + NEW, one)
        self.assertIn("### p4 — § 4: Liegegebühren [in force since 20200601]\n§ 4. " + NEW, whole)
        self.assertNotIn("Paragraph vier", whole)
        self.assertLess(whole.index("### p4 "), whole.index("### p20 "))

    def test_the_label_of_the_page_is_not_a_word_of_the_law(self) -> None:
        """Above the text of a provision with a note, the page writes "Text" for everyone to see."""
        label = b'<h3 class="onlyScreenreader">Text</h3>'
        page = self.page({"FassungVom": "2022-01-01"})
        self.assertIn(label, page)
        self.broken["GeltendeFassung"] = (200, page.replace(label, b'<h3 id="Repeater_HeaderTextField_0">Text</h3>'))
        whole = self.run_law("text", self.act, "--as-of", "2022-01-01")[1]
        self.assertIn("### p4 \u2014 \u00a7 4: Liegegeb\u00fchren [in force since 20200601]\n\u00a7 4. " + NEW, whole)

    def test_a_page_with_other_provisions_than_the_list_is_no_text(self) -> None:
        self.broken["GeltendeFassung"] = (200, self.page({"FassungVom": "2022-01-01"}).replace(b" \xc2\xa7 20 ", b" \xc2\xa7 21 "))
        self.stops(EXIT_UPSTREAM, "text", self.act, "--as-of", "2022-01-01")

    def test_not_yet_repealed_and_before_the_act(self) -> None:
        self.docs.append(doc("NOR10000005", "§ 4a", absatz("Boote unter drei Metern zahlen nichts."), "2010-01-01", "2015-12-31"))
        record, text = self.compare("2005-01-01", "2012-01-01", "2018-01-01", article="4a")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "day3": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT YET IN FORCE on this date: starts 20100101", text)
        self.assertIn("NOT IN FORCE on this date: the last wording ended on 20151231", text)
        self.assertEqual(self.compare("1999-01-01")[0]["act_status"]["day1"], "not_yet_in_force")
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--as-of", "1999-01-01")

    def test_a_wording_that_was_stopped_before_its_first_day_was_never_in_force(self) -> None:
        self.docs.append(doc("NOR10000006", "§ 4", absatz("Die Gebühr entfällt."), "2021-01-01", "2020-12-20", by="BGBl. I Nr. 11/2020"))
        record, text = self.compare("2010-01-01", "2022-01-01")
        self.assertNotIn("entfällt", text)
        self.assertEqual(record["gaps"], [])

    def test_a_wording_older_than_the_file_of_ris_is_unknown_and_not_absent(self) -> None:
        self.head["meta"]["Metadaten"]["Bundesrecht"]["BrKons"] |= {"Inkrafttretensdatum": "1982-01-01", "Anmerkung": "1. Erfassungsstichtag: 1. 3.1991<br/>2. K: BGBl. Nr. 1/1984"}
        self.old["meta"]["Metadaten"]["Bundesrecht"]["BrKons"]["Inkrafttretensdatum"] = "1986-01-01"
        self.old["xml"] = self.old["xml"].replace(b"01.05.2001", b"01.01.1986")
        record, text = self.compare("1984-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("CHECK: RIS has no wording this old", text)
        self.assertEqual(self.compare("1981-01-01")[0]["act_status"]["day1"], "not_yet_in_force")

    def test_two_texts_on_one_day_are_not_chosen_between(self) -> None:
        self.docs.append(doc("NOR10000007", "§ 4", absatz("Die Gebühr beträgt siebzig Euro."), "2021-01-01", by="BGBl. I Nr. 9/2020"))
        record, text = self.compare("2010-01-01", "2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertEqual(text.count("CHECK: RIS has 2 texts for this date"), 2)
        text, _ = self.run_law("text", self.act, "--article", "4", "--as-of", "2022-01-01")
        self.assertIn("blocked", self.check(f'"{NEW}" [§ 4]({self.file(text)}#day1).', "2022-01-01"))

    # -- rules

    def test_articles_of_amending_acts_are_rules_and_can_share_a_number(self) -> None:
        told = f'<ueberschrift typ="g1" ct="text"><i>(Anm.: aus BGBl. I Nr. {{}}, zu § 4, {STEM})</i></ueberschrift>'
        self.docs += [
            doc("NOR10000008", "Art. 9", told.format("9/2020") + absatz(MOVED), "2020-06-01", stem="BGBl. I Nr. 9/2020", heading="Übergang", Uebergangsrecht="ÜR"),
            doc("NOR10000009", "Art. 9", told.format("3/2005") + absatz("Die Verordnung über Bojen bleibt in Kraft."), "2005-01-01", stem="BGBl. I Nr. 3/2005", heading="Alt", Uebergangsrecht="ÜR"),
        ]
        self.new["meta"]["Metadaten"]["Bundesrecht"]["BrKons"]["Anmerkung"] = "ÜR: Art. IX, BGBl. I Nr. 9/2020"
        record, text = self.compare("2010-01-01", "2022-01-01")
        rules = text.partition(passages.RULES)[2]
        self.assertIn(f"### art9-BGBl-I-Nr-9-2020 — Art. 9 (BGBl. I Nr. 9/2020): Übergang [in force since 20200601]\n{MOVED}", rules)
        self.assertNotIn("Bojen", rules)
        self.assertEqual(record["gaps"], [])
        self.stops(EXIT_USAGE, "text", self.act, "--article", "Art. 9")
        self.assertIn("Bojen", self.run_law("text", self.act, "--article", "Art. 9, BGBl. I Nr. 3/2005")[1])
        whole = self.run_law("text", self.act, "--as-of", "2022-01-01")[1]
        self.assertRegex(whole, r"art9-BGBl-I-Nr-3-2005 .*\n.*Bojen")
        self.assertRegex(whole, r"art9-BGBl-I-Nr-9-2020 .*\nAuf Schiffe")

    def test_a_rule_that_is_named_but_missing_and_an_act_without_a_rule_are_open_points(self) -> None:
        self.new["meta"]["Metadaten"]["Bundesrecht"]["BrKons"]["Beachte"] = "ÜR: Art. 5 § 2, BGBl. I Nr. 9/2020"
        self.docs.remove(self.rule)
        record, _ = self.compare("2010-01-01", "2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertTrue(any("Art. 5 § 2, BGBl. 9/2020" in g for g in record["gaps"]))
        self.assertTrue(any("no rule that names that act" in g and "eli/bgbl/I/2020/9" in g for g in record["gaps"]))

    def test_of_a_long_rule_only_the_paragraphs_that_name_the_provision(self) -> None:
        many = "".join(absatz(f"({n}) § {n + 100} tritt mit 1. Mai 2001 in Kraft.") for n in range(1, 15))
        self.rule["xml"] = doc("NOR10000003", "§ 20", many + absatz(f"(15) {RULE}"), "2020-06-01")["xml"]
        rules = self.compare("2010-01-01", "2022-01-01")[1].partition(passages.RULES)[2]
        self.assertIn(RULE, rules)
        self.assertNotIn("§ 105", rules)
        self.assertIn("14 other paragraphs of this provision do not name it", rules)

    def test_a_reference_to_another_law_or_to_the_eu_act_is_no_open_point(self) -> None:
        self.new["meta"]["Metadaten"]["Bundesrecht"]["BrKons"]["Beachte"] = "vgl. § 77 KSchG<br/>2. EG/EU: Art. 4, BGBl. I Nr. 9/2020<br/>3. vgl. § 20"
        self.assertEqual(self.compare("2010-01-01", "2022-01-01")[0]["gaps"], [])

    def test_a_rule_is_shown_in_whole_sentences(self) -> None:
        """"31. Mai" and "BGBl. I" end no sentence."""
        record, _ = self.compare("2010-01-01", "2022-01-01")
        self.assertIn(f'"§ 20. {RULE}"', kit.describe(self.dir, {**record, "path": self.file(record)}, set()))

    def test_a_reference_can_name_its_own_law(self) -> None:
        for own, there in (("HafG", True), ("KSchG", False)):
            self.new["meta"]["Metadaten"]["Bundesrecht"]["BrKons"] |= {"Abkuerzung": "HafG", "Beachte": f"vgl. § 77 {own}"}
            self.assertEqual(any("RIS names § 77" in g for g in self.compare("2010-01-01", "2022-01-01")[0]["gaps"]), there, own)

    def test_which_provisions_a_rule_names(self) -> None:
        for text, number, there in (
            ("§§ 5 und 12 bis 15 sowie § 16 Abs. 6", "14", True), ("§§ 1, 5 Abs. 2 und 16 treten", "16", True), ("§§ 1319 bis 1320", "1319b", True), ("§ 1 Abs. 16", "16", False),
            ("§ 49b Abs. 3, 4 und 16", "16", False), ("BGBl. Nr. 16/1990, § 3", "16", False), ("§ 16a", "16", False), ("§ 3 am 16. Mai", "16", False),
        ):
            self.assertEqual(at.names(text, at.Place(section=number)), there, text)

    # -- what the editors wrote, and what is not text

    def test_the_words_of_the_editors_are_not_the_law(self) -> None:
        words = absatz(f"{OLD} <super><i>(Anm. 1)</i></super>") + absatz("<i>(Anm.: Abs. 2 aufgehoben durch BGBl. I Nr. 9/2020)</i>") + absatz("<i>(_______</i>") + absatz("<i>Anm. 1:</i> <i>ab 1.2.2018: 45 Euro</i>") + absatz("<i>ab 1.4.2019: 50 Euro)</i>")
        self.old["xml"] = doc("NOR10000001", "§ 4", words, "2001-05-01")["xml"]
        record, text = self.compare("2019-05-01")
        lines = [line for line in text.splitlines() if line and not passages.is_note(line)]
        self.assertIn(OLD, lines)
        self.assertFalse([line for line in lines if not line.startswith("- **") and ("50 Euro" in line or "aufgehoben" in line)])
        self.assertTrue(any("ab 1.4.2019: 50 Euro" in note for note in record["notes"]), "the amount of that day is told")

    def test_fields_without_a_name_are_not_taken_for_the_text(self) -> None:
        """Old documents print the start day with no mark of its kind, and no number of their own."""
        self.old["xml"] = doc("NOR10000001", "§ 4", absatz(OLD), "2001-05-01", dated=False)["xml"]
        text = self.run_law("text", self.act, "--article", "4", "--as-of", "2010-01-01")[1]
        self.assertIn(f"[in force since 20010501]\n{OLD}\n", text)

    def test_tables_lists_pictures_and_signs(self) -> None:
        words = (
            "<table><tr><td><absatz>Boot</absatz></td><td><absatz>4<nbsp/>Euro</absatz></td></tr></table><liste><aufzaehlung><listelem ct=\"text\"><symbol>1.</symbol>Ruderboote,</listelem>"
            '</aufzaehlung></liste><absatz ct="text"><binary><src>/a.png</src></binary></absatz><absatz ct="text">von 3<krumm/>bis<gdash/>4</absatz>'
        )
        self.old["xml"] = doc("NOR10000001", "§ 4", words, "2001-05-01")["xml"]
        text = self.run_law("text", self.act, "--article", "4", "--as-of", "2010-01-01")[1]
        self.assertIn(f"\nBoot | 4 Euro\n1. Ruderboote,\n{at.IMAGE}\nvon 3{at.SIGN}bis-4", text)
        self.assertEqual(self.compare("2010-01-01")[0]["decision"], "incomplete", "a picture that changed cannot be compared")

    def test_an_annex_in_a_file_is_not_a_text(self) -> None:
        self.docs.append(doc("NOR10000010", "Anl. 1", absatz("<i>(Anm.: Anlage 1 als PDF dokumentiert)</i>"), "2001-05-01", files=("https://ogd.ris.bka.gv.at/Dokumente/a.pdf",)))
        record, text = self.compare("2010-01-01", article="Anlage 1")
        self.assertIn("CHECK: a part of this provision is only in an attached file", text)
        self.assertIn("a.pdf", record["gaps"][0])

    # -- changes that RIS has not worked in

    def test_a_new_gazette_that_changes_the_law_is_missing(self) -> None:
        change = f"Das Hafengesetz, {STEM}, zuletzt geändert durch BGBl. I Nr. 9/2020, wird wie folgt geändert: In § 4 wird das Wort ersetzt."
        self.gazettes = [
            gazette("BGBl. I Nr. 80/2026", "2026-12-20", change), gazette("BGBl. I Nr. 79/2026", "2026-12-01", f"Schiffe im Sinn des Hafengesetzes, {STEM}, sind Boote."),
            gazette("BGBl. I Nr. 9/2020", "2026-03-01", change), gazette("BGBl. II Nr. 5/2026", "2026-12-01", change),
        ]
        record, _ = self.run_law("text", self.act, "--article", "4")
        self.assertEqual([m[:19] for m in record["unmerged_changes"]], ["BGBl. I Nr. 80/2026"])
        self.assertEqual(self.run_law("text", self.act, "--article", "4", "--as-of", "2022-01-01")[0]["unmerged_changes"], [])
        self.assertTrue(any("BGBl. I Nr. 80/2026" in g for g in self.compare("2022-01-01")[0]["gaps"]))
        self.gazettes = [gazette(f"BGBl. I Nr. {n}/2026", "2026-12-01", f"{STEM} gilt.") for n in range(20, 40)]
        self.assertIsNone(self.run_law("text", self.act, "--article", "4")[0]["unmerged_changes"])

    def lacking(self, *parts: str, article: str = "4", days: tuple[str, ...] = ("2022-01-01",)) -> dict[str, Any]:
        """A comparison of words that stand unchanged since 2020, when a new gazette holds these lines."""
        self.gazettes = [gazette("BGBl. I Nr. 80/2026", "2026-12-20", lines(*parts))]
        return self.compare(*days, article=article)[0]

    OPENS = f"Das Hafengesetz (HafG), {STEM}, zuletzt geändert durch das Bundesgesetz BGBl. I Nr. 9/2020, wird wie folgt geändert:"

    def test_a_change_in_force_that_the_text_lacks_makes_the_comparison_incomplete(self) -> None:
        self.assertEqual(self.compare("2022-01-01")[0]["decision"], "same")
        for order in (
            ("1. In § 4 wird das Wort „sechzig“ durch das Wort „achtzig“ ersetzt.",), ("1. Die §§ 2 bis 6 entfallen.",), ("1. Im gesamten Gesetz wird das Wort „Euro“ ersetzt.",),
            ("1. Der 2. Abschnitt lautet:", "„2. Abschnitt", "§ 4. Der Hafenmeister verlangt nichts.“"), ("1. § 4 lautet:", "„§ 4. Neu.“", "2. Dem § 20 wird folgender Abs. 3 angefügt:", "„(3) § 4 tritt mit 1. September 2026 in Kraft.“"),
        ):
            record = self.lacking(self.OPENS, *order)
            self.assertEqual(record["decision"], "incomplete", order)
            self.assertIn("BGBl. I Nr. 80/2026", record["gaps"][0])
        self.assertIn("an incomplete comparison cannot pass", self.check(f'"{NEW}" [§ 4]({self.file(record)}#day1).', "2022-01-01"))
        self.assertEqual(self.lacking(f"Das Hafengesetz, {STEM}, wird aufgehoben.")["decision"], "incomplete")
        self.assertEqual(self.lacking(self.OPENS, "1. § 4 entfällt.", days=("2010-01-01",))["decision"], "incomplete")

    def test_a_new_gazette_about_another_provision_or_a_later_day_leaves_it_as_it_is(self) -> None:
        rule = "2. Dem § 20 wird folgender Abs. 3 angefügt:"
        for told, *order in (
            ("No instruction in it is about § 4", "1. In § 14 Abs. 4 wird das Wort „Boot“ ersetzt.", "2. Im Inhaltsverzeichnis entfällt ein Eintrag."),
            ("It changes § 4 from 2027-02-01", "1. § 4 lautet:", "„§ 4. Neu.“", rule, "„(3) § 4 tritt mit 1. Februar 2027 in Kraft.“"),
        ):
            record = self.lacking(self.OPENS, *order)
            self.assertEqual((record["decision"], record["gaps"]), ("same", []), order)
            self.assertIn(told, " ".join(record["notes"]))
        self.assertEqual(self.lacking(self.OPENS, *order, days=("2022-01-01", "2027-03-01"))["decision"], "incomplete", "the last date can be a future one of the case")
        for start in ("„(3) § 4 tritt mit 1. Februar 2027 in Kraft; Abs. 2 mit dem Tag der Kundmachung.“", "„(3) § 20 tritt mit 1. Februar 2027 in Kraft.“"):
            self.assertEqual(self.lacking(self.OPENS, *order[:-1], start)["decision"], "incomplete", start)

    def test_a_law_that_a_new_gazette_only_names_is_not_changed_by_it(self) -> None:
        other = "Das Bootsgesetz (BootG), BGBl. I Nr. 5/2001, wird wie folgt geändert:"
        named = f"„5. ob ein Verdacht nach § 4 des Hafengesetzes, {STEM}, besteht“"
        self.assertEqual(self.lacking(other, "1. Dem § 4 wird folgende Z 5 angefügt:", named, "2. In § 7 wird das Wort „Boot“ ersetzt.")["decision"], "same")
        # One act made both laws, so they bear one gazette.
        self.assertEqual(self.lacking(other.replace("BGBl. I Nr. 5/2001", STEM), "1. § 4 entfällt.")["decision"], "same")
        self.assertEqual(self.lacking(other, "1. § 9 entfällt.", self.OPENS, "1. § 4 entfällt.")["decision"], "incomplete")
        self.assertEqual(self.lacking(self.OPENS, "1. § 9 entfällt.", other, "1. § 4 entfällt.")["decision"], "same")

    # -- nothing there, or no answer

    def test_not_there_is_not_the_same_as_no_answer(self) -> None:
        for act, article in ((self.act, "99"), (self.act, "Anlage 3"), ("at/19999999", "1")):
            self.stops(EXIT_NOT_FOUND, "text", act, "--article", article)
        self.stops(EXIT_USAGE, "text", self.act, "--article", "viertens")
        error = b'{"OgdSearchResult": {"Error": {"Message": "Schema Validation Error"}}}'
        short = json.dumps({"OgdSearchResult": {"OgdDocumentResults": {"Hits": {"@pageNumber": "1", "#text": "5"}}}}).encode()
        for part, answer in (("ris/api", (500, b"")), ("ris/api", (200, b"<html>Wartung</html>")), ("ris/api", (200, error)), ("ris/api", (200, short)), ("NOR10000002.xml", (404, b"")), ("NOR10000002.xml", (200, b"<risdok")), ("NOR10000002.xml", (200, self.old["xml"])), ("NOR10000002.xml", (200, doc("NOR10000002", "§ 5", absatz(NEW), "2020-06-01", dated=False)["xml"]))):
            self.broken = {part: answer}
            self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4")

    def test_an_answer_with_another_law_is_not_used(self) -> None:
        with mock.patch.object(self, "hits", lambda asked: At.hits(self, {k: v for k, v in asked.items() if k != "Gesetzesnummer"})):  # RIS ignores what it does not know
            self.docs.append(doc("NOR10000011", "§ 4", absatz("Anderes."), "2001-01-01", law="19990002"))
            self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4")

    # -- names and search

    def test_ways_to_name_a_provision(self) -> None:
        for said, label, act in (("16", "§ 16", ""), ("§16a", "§ 16a", ""), ("16 Abs. 3", "§ 16", ""), ("§ 16 (1)", "§ 16", ""), ("Artikel 7 Abs. 1", "Art. 7", ""), ("Art. 3 § 2", "Art. 3 § 2", ""), ("Art. II, BGBl. Nr. 800/1993", "Art. 2", "800/1993"), ("Anlage 5A", "Anl. 5a", "")):
            found = at.place(said)
            self.assertEqual((found.label, found.gazette), (label, act), said)
        self.assertIsNone(at.place("viertens"))
        address = f"https://www.ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=Bundesnormen&Gesetzesnummer={LAW}&FassungVom=2015-01-01"
        self.assertEqual([recognise(x).id for x in (address, self.act)], [self.act] * 2)
        self.assertIsNone(recognise(LAW))

    def test_a_law_of_articles_and_one_whose_sections_stand_in_articles(self) -> None:
        self.docs += [doc("NOR10000012", "Art. 7", absatz("Alle Schiffe sind gleich."), "2001-05-01"), doc("NOR10000013", "Art. 3 § 8", absatz("Bojen sind rot."), "2001-05-01")]
        self.assertIn("### art7 — Art. 7", self.run_law("text", self.act, "--article", "7")[1])
        self.assertIn("### art3-p8 — Art. 3 § 8", self.run_law("text", self.act, "--article", "Art. 3 § 8")[1])
        self.stops(EXIT_USAGE, "text", self.act, "--article", "8")

    def test_search_puts_the_law_in_force_first(self) -> None:
        self.docs += [doc("NOR10000014", "§ 0", "", "1980-01-01", "2001-04-30", law="19990003", title="Hafengesetz 1980"), doc("NOR10000015", "§ 0", "", "2003-01-01", law="19990004", title="Verordnung zum Hafengesetz", Typ="V")]
        rows = self.search("Hafengesetz")
        self.assertEqual([r["id"] for r in rows], [self.act, "at/19990004", "at/19990003"])
        self.assertEqual(rows[2]["vigencia_agotada"], "S")
        self.assertEqual(self.search("HafG", "--limit", "1")[0]["title"], "Hafengesetz")
        with self.assertRaises(SystemExit) as stop:
            self.search("Bergrecht")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)

    def test_which_instructions_of_a_gazette_touch_a_provision(self) -> None:
        def touches(words: str) -> bool:
            return at._touches([at.Line("promkleinlsatz", "Das Mietengesetz wird wie folgt geändert:"), at.Line("novao1", words)], at.Place(section="12"))
        for words in ("Die §§ 10–14 entfallen.", "Die §§ 10 - 14 entfallen.", "Die §§ 10 bis 14 entfallen.", "§§ 11 ff. lauten:", "In § 3 und in allen übrigen Bestimmungen wird „A“ durch „B“ ersetzt.",
                      "In § 3 wird, wie im gesamten Gesetz, „A“ durch „B“ ersetzt.", "Im Gesetz wird „A“ durch „B“ ersetzt."):
            self.assertTrue(touches(words), words)
        for words in ("§ 13 lautet:", "In § 120 Abs. 1 entfällt ein Wort.", "Dem § 5 wird folgender Abs. 12 angefügt:", "Die §§ 13–20 entfallen.", "In § 5 wird „alle Mieter“ durch „Mieter“ ersetzt."):
            self.assertFalse(touches(words), words)


del CountryCase  # its own tests are none, and unittest would load it again here
