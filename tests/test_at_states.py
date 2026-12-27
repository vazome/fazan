"""Laws of the Austrian states from RIS, on small invented acts: what differs from federal law, and what stops a wrong answer."""
from __future__ import annotations

import json
import re
from typing import Any

from fazan import at, at_states, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from tests.country import CountryCase
from tests.test_at import absatz, lines

LAW, STEM = "20000901", "LGBl. Nr. 7/1996"
OLD = "Für jeden Bootssteg ist eine Abgabe von höchstens vierzig Euro zu entrichten."
NEW = "Für jeden Bootssteg ist eine Abgabe von höchstens sechzig Euro zu entrichten."
MOVED = "Verfahren über Bootsstege, die am 1. Juni 2020 anhängig sind, sind nach den bisherigen Vorschriften weiterzuführen."


def doc(number: str, label: str, words: str, begins: str, ends: str = "", *, by: str = "", relation: str = "zuletzt geändert durch", published: str = "", state: str = "Wien", stem: str = STEM, law: str = LAW, title: str = "Steggesetz", heading: str = "Abgabe", history: str = "", kind: str = "LG") -> dict[str, Any]:
    """One document of a state: its place in the lists, and its XML."""
    split = lambda name, told: dict(zip((f"{name}Publikationsorgan", f"{name}Bgblnummer"), told.rsplit(" ", 1))) if told else {}  # noqa: E731
    url = f"https://ogd.ris.bka.gv.at/Dokumente/Landesnormen/{number}/{number}.xml"
    own = {
        "Typ": kind, "ArtikelParagraphAnlage": label, "Gesetzesnummer": law, "Inkrafttretensdatum": begins, **({"Ausserkrafttretensdatum": ends} if ends else {}), "Aenderung": history,
        **split("Stammnorm", stem), **split("Novellen", by), **({"NovellenBeziehung": relation} if by else {}), "Eli": f"https://www.ris.bka.gv.at/eli/lgbl/WI/1996/7/{number}",
    }
    meta = {"Technisch": {"ID": number}, "Allgemein": {"Veroeffentlicht": published} if published else {}, "Landesrecht": {"Kurztitel": title, "Bundesland": state, "LrKons": own}}
    field = lambda name, told: f'<ueberschrift typ="titel">{name}</ueberschrift><absatz typ="erltext">{told}</absatz>'  # noqa: E731
    xml = (
        f'<risdok xmlns="http://www.bka.gv.at"><nutzdaten><abschnitt>{field("Kurztitel", title)}{field("§/Artikel/Anlage", label)}{field("Inkrafttretensdatum", ".".join(reversed(begins.split("-"))))}'
        f'<ueberschrift typ="titel">Text</ueberschrift><ueberschrift typ="para" ct="text">{label}</ueberschrift><ueberschrift typ="para" ct="text">{heading}</ueberschrift>{words}</abschnitt></nutzdaten></risdok>'
    )
    files = {"ContentReference": {"ContentType": "MainDocument", "Urls": {"ContentUrl": [{"DataType": "Xml", "Url": url}]}}}
    return {"meta": {"Metadaten": meta, "Dokumentliste": files}, "xml": xml.encode(), "url": url, "own": own, "label": label, "law": law, "title": title, "state": state, "begins": begins, "ends": ends}


def issue(number: str, day: str, words: str, kind: str = "Landesgesetz", state: str = "Wien") -> dict[str, Any]:
    """An issue of the gazette of a state."""
    url = f"https://ogd.ris.bka.gv.at/Dokumente/LgblAuth/{re.sub(r'\W+', '_', number)}.xml"
    meta = {"Technisch": {"ID": "x"}, "Landesrecht": {"Kurztitel": "Stegnovelle", "Bundesland": state, "Kundmachungsdatum": day, "LgblAuth": {"Lgblnummer": number, "Typ": kind, "EuropeanLegislationIdentifier": "https://www.ris.bka.gv.at/eli/x"}}}
    files = {"ContentReference": {"ContentType": "MainDocument", "Urls": {"ContentUrl": [{"DataType": "Xml", "Url": url}]}}}
    return {"meta": {"Metadaten": meta, "Dokumentliste": files}, "url": url, "state": state, "xml": f'<risdok xmlns="http://www.bka.gv.at">{words}</risdok>'.encode()}


class States(CountryCase):
    module, act, article, place = at, f"at-wien/{LAW}", "4", "at-wien"

    def setUp(self) -> None:
        super().setUp()
        self.gazettes: list[dict[str, Any]] = []
        self.head = doc("LWI1", "§ 0", "", "1996-05-01", by="LGBl. Nr. 9/2020", history="LGBl. Nr. 9/2020", published="2010-01-01", heading="")
        self.old = doc("LWI2", "§ 4", absatz(OLD), "1996-05-01", "2020-05-31", published="2010-01-01")
        self.new = doc("LWI3", "§ 4", absatz(NEW), "2020-06-01", by="LGBl. Nr. 9/2020", published="2020-06-02")
        self.docs = [self.head, self.old, self.new]
        self.whole: str | None = None
        self.ignores_the_state = False

    def get(self, url: str, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
        asked = how.get("params") or {}
        address = url + ("?" + "&".join(f"{k}={v}" for k, v in asked.items()) if asked else "")
        self.asked.append(address)
        self.assertGreaterEqual(how["min_interval_s"], 2.0)
        body = self.hits(asked) if url == at_states.API else self.page(asked) if url == at.WHOLE else next((d["xml"] for d in self.docs + self.gazettes if d["url"] == url), b"")
        return 200 if body else 404, body, {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, address

    def hits(self, asked: dict[str, str]) -> bytes:
        words = re.findall(r"[^\s()']+", asked.get("Suchworte", ""))
        mine = self.ignores_the_state or asked.get("Bundesland_SucheInWien") == "true"
        if asked["Applikation"] == "LgblAuth":
            found = [g for g in self.gazettes if (mine or g["state"] != "Wien") and words[-1] in g["xml"].decode()]
        else:
            found = [
                d for d in self.docs if (self.ignores_the_state or mine and d["state"] == "Wien") and asked.get("Gesetzesnummer", d["law"]) == d["law"]
                and all(w.lower().rstrip("*") in d["title"].lower() for w in asked.get("Titel", "").split()) and (asked.get("Abschnitt.Typ") is None or d["label"] == "§ 0") and (not words or words[0] in d["xml"].decode())
            ]
        refs = {"OgdDocumentReference": [{"Data": d["meta"]} for d in found]} if found else {}
        return json.dumps({"OgdSearchResult": {"OgdDocumentResults": {"Hits": {"@pageNumber": "1", "#text": str(len(found))}, **refs}}}).encode()

    def page(self, asked: dict[str, str]) -> bytes:
        self.assertEqual(asked["Abfrage"], "LrW")
        out = []
        for n, d in enumerate(d for d in self.docs if d["label"] != "§ 0" and d["begins"] <= asked["FassungVom"] <= (d["ends"] or "9")):
            inside = re.sub(r"<(/?)absatz[^>]*>", r"<\1p>", d["xml"].decode().partition(">Text</ueberschrift>")[2].partition("</abschnitt>")[0])
            inside = re.sub(r"<ueberschrift[^>]*>(.*?)</ueberschrift>", r'<h4 class="UeberschrPara">\1</h4>', inside)
            out.append(f'<div class="documentContent"><h2 class="onlyScreenreader"> {d["label"]} </h2><div id="x_TextContainer_{n}"><h3 id="x_HeaderTextField_{n}">Text</h3>{inside}</div></div>')
        return f"<html><body>{''.join(out)}</body></html>".encode()

    def stops(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, args)
        return str(getattr(stop.exception, "reason", ""))

    # -- the wording on each date

    def test_two_wordings_with_the_article_of_the_act_that_changed_them(self) -> None:
        """RIS files the articles of several acts under one number, and nothing at the wording points to them."""
        self.docs += [
            doc("LWI4", "Art. 2", absatz(MOVED), "2020-06-01", by="LGBl. Nr. 9/2020", title="Steggesetz ÜR 2020", heading="Artikel II", published="2020-06-02"),
            doc("LWI5", "Art. 2", absatz("Bojen bleiben, wo sie sind."), "2004-01-01", by="LGBl. Nr. 3/2004", title="Steggesetz ÜR", heading="Artikel II", published="2010-01-01"),
        ]
        days = ("2015-01-01", "2022-01-01")
        record, text = self.compare(*days)
        self.assertEqual((record["decision"], record["jurisdiction"], record["gaps"]), ("choose", "at-wien", []))
        self.assertIn("### p4 — § 4: Abgabe [in force since 20200601]", text)
        self.assertIn(f"### art2-LGBl-Nr-9-2020 — Art. 2 (LGBl. Nr. 9/2020): Artikel II [in force since 20200601]\n{MOVED}", text.partition(passages.RULES)[2])
        self.assertNotIn("Bojen", text)
        file, rule = self.file(record), f'"{MOVED}" [Art. 2]({self.file(record)}#rule).'
        self.assertEqual(self.check(f'"{OLD}" [§ 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'"{OLD}" [§ 4]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'"{OLD.replace("vierzig", "fünfzig")}" [§ 4]({file}#day1). {rule}', *days))
        self.stops(EXIT_USAGE, "text", self.act, "--article", "Art. 2")
        self.assertIn("Bojen", self.run_law("text", self.act, "--article", "Art. 2, LGBl. Nr. 3/2004")[1])

    def test_words_taken_up_late_do_not_prove_the_years_before(self) -> None:
        """The head lists changes that left no wording. The lists of the states differ in blanks, dots and capitals."""
        for history in ("LGBl. Nr. 31/2001", "LGBl Nr  31/2001 (DFB)", "LGBl.Nr.   31/2001", "LGBL Nr 31/2001", "GBl. der Stadt Wien Nr. 31/2001", "VBl. Tirol Nr. 31/2001"):
            self.head["own"]["Aenderung"] = f"{history}\r\nLGBl. Nr. 9/2020"
            record, text = self.compare("1999-01-01")
            self.assertEqual(record["decision"], "incomplete", history)
            self.assertIn("LGBl. 31/2001", record["gaps"][0])
            self.assertIn("[in force since 19960501; CHECK: RIS may show later words for this date]", text)
        saved, _ = self.run_law("text", self.act, "--article", "4", "--as-of", "1999-01-01")
        self.assertIn("blocked", self.check(f'"{OLD}" [§ 4]({self.file(saved)}#day1).', "1999-01-01"))
        whole, text = self.run_law("text", self.act, "--as-of", "1999-01-01")
        self.assertIn("RIS may show later words of § 4", whole["gaps"][0])
        self.assertIn("CHECK: RIS may show later words", text)
        self.assertNotIn("CHECK", self.run_law("text", self.act, "--article", "4", "--as-of", "2015-01-01")[1])
        self.head["own"]["Aenderung"] = "LGBl. Nr. 31/2012\r\nLGBl. Nr. 9/2020"  # after RIS had the words: it would have kept the older ones
        self.assertNotIn("CHECK", self.run_law("text", self.act, "--article", "4", "--as-of", "2011-01-01")[1])

    def test_a_law_whose_changes_are_not_listed_proves_nothing_before_it_was_taken_up(self) -> None:
        self.head["own"] |= {"Aenderung": ""}
        for key in ("NovellenPublikationsorgan", "NovellenBgblnummer", "NovellenBeziehung"):
            del self.head["own"][key]
        self.assertIn("does not list the changes of the law", self.compare("1999-01-01")[0]["gaps"][0])
        self.assertNotIn("CHECK", self.run_law("text", self.act, "--article", "4", "--as-of", "2015-01-01")[1])

    def test_a_hole_between_two_wordings_is_no_repeal(self) -> None:
        self.old["own"]["Ausserkrafttretensdatum"] = self.old["ends"] = "2020-05-29"
        record, text = self.compare("2020-05-30")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("CHECK: RIS has no wording for this date, only until 20200529 and from 20200601", text)
        self.docs.append(doc("LWI6", "§ 5", absatz("Stege sind aus Holz."), "1996-05-01", published="2010-01-01"))
        self.assertIn("RIS has no wording for this date of § 4", self.run_law("text", self.act, "--as-of", "2020-05-30")[0]["gaps"][0])
        self.old["own"] |= {"NovellenPublikationsorgan": "LGBl. Nr.", "NovellenBgblnummer": "8/2020", "NovellenBeziehung": "aufgehoben durch"}
        self.assertEqual(self.compare("2020-05-30")[0]["act_status"]["day1"], "not_in_force")

    def test_an_end_without_a_repeal_is_told(self) -> None:
        self.docs.remove(self.new)
        self.old["ends"] = "2020-05-31"
        record, text = self.run_law("text", self.act, "--article", "4", "--as-of", "2022-01-01")
        self.assertEqual(record["act_status"], "not_in_force")
        self.assertIn("does not say that it was repealed", record["gaps"][0])

    def test_before_the_first_wording(self) -> None:
        """Not yet in force only when the law is younger, or when RIS already had it."""
        self.docs.append(doc("LWI7", "§ 4a", absatz("Flöße sind frei."), "2015-01-01", by="LGBl. Nr. 2/2014", published="2015-01-02"))
        self.docs.append(doc("LWI8", "§ 6", absatz("Taue sind blau."), "2006-01-01", by="LGBl. Nr. 1/2006", published="2010-01-01"))
        for article, day, state in (("4", "1990-01-01", "not_yet_in_force"), ("4", "1996-02-01", "not_yet_in_force"), ("4a", "2012-01-01", "not_yet_in_force"), ("4a", "2005-01-01", "unknown"), ("6", "2003-01-01", "unknown")):
            self.assertEqual(self.run_law("text", self.act, "--article", article, "--as-of", day)[0]["act_status"], state, (article, day))
        self.head["begins"] = self.head["own"]["Inkrafttretensdatum"] = self.old["begins"] = self.old["own"]["Inkrafttretensdatum"] = "2010-01-01"
        self.assertEqual(self.run_law("text", self.act, "--article", "4", "--as-of", "2005-01-01")[0]["act_status"], "unknown", "the law is of 1996")

    def test_an_act_named_at_a_wording_can_be_the_one_that_ended_it(self) -> None:
        self.old["own"] |= {"NovellenPublikationsorgan": "LGBl. Nr.", "NovellenBgblnummer": "9/2020", "NovellenBeziehung": "zuletzt geändert durch"}
        self.new["own"]["NovellenBgblnummer"] = "80/2024"
        gaps = " ".join(self.compare("2015-01-01", "2022-01-01")[0]["gaps"])
        self.assertIn("LGBl. Nr. 9/2020 ended the wording of 2020-05-31", gaps)
        self.assertIn("eli/lgbl/WI/2020/9", gaps)

    def test_the_whole_act_has_no_words_of_the_page_itself(self) -> None:
        record, text = self.run_law("text", self.act, "--as-of", "2022-01-01")
        self.assertIn(f"### p4 — § 4: Abgabe [in force since 20200601]\n{NEW}", text)
        self.assertNotIn("\nText\n", text)
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"]), ("in_force", [], True))

    # -- the gazette of the state

    OPENS = f"Das Steggesetz, LGBl. für Wien Nr. {STEM.split()[-1]}, zuletzt geändert durch LGBl. für Wien Nr. 9/2020, wird wie folgt geändert:"

    def lacking(self, *parts: str, number: str = "LGBl. Nr. 80/2026", kind: str = "Landesgesetz") -> dict[str, Any]:
        self.gazettes = [issue(number, "2026-12-20", lines(*parts), kind)]
        return self.compare("2022-01-01")[0]

    def test_a_change_that_the_text_lacks_makes_the_comparison_incomplete(self) -> None:
        self.assertEqual(self.compare("2022-01-01")[0]["decision"], "same")
        self.assertEqual(self.lacking(self.OPENS, "1. § 4 entfällt.")["decision"], "incomplete")
        self.assertEqual(self.lacking(self.OPENS.replace("wird wie folgt geändert:", "wird geändert wie folgt:"), "1. § 4 entfällt.")["decision"], "incomplete", "Salzburg")
        self.assertEqual(self.run_law("text", self.act, "--article", "4")[0]["unmerged_changes"][0][:17], "LGBl. Nr. 80/2026")
        self.assertEqual(self.lacking(self.OPENS, "1. § 9 entfällt.")["decision"], "same")
        self.assertEqual(self.lacking(self.OPENS, "1. § 4 entfällt.", number="LGBl. Nr. 9/2020")["decision"], "same", "RIS lists this change")
        self.assertEqual(self.lacking(self.OPENS, "1. § 4 entfällt.", kind="Verordnung")["decision"], "same", "a regulation cannot change an act")

    def test_a_judgment_or_a_correction_in_the_gazette_counts(self) -> None:
        told = f"Der Verfassungsgerichtshof hat § 4 des Steggesetzes, LGBl. Nr. {STEM.split()[-1]}, in der Fassung LGBl. Nr. 9/2020, als verfassungswidrig aufgehoben."
        self.assertEqual(self.lacking(told, kind="Kundmachung")["decision"], "incomplete")
        fee = f"Bewilligungen nach dem Steggesetz, LGBl. Nr. {STEM.split()[-1]}, zuletzt geändert durch LGBl. Nr. 9/2020: 40 Euro"
        self.assertEqual(self.lacking(fee, kind="Kundmachung")["decision"], "same", "a list of fees changes nothing")

    def test_lower_austria_numbered_its_laws_by_subject(self) -> None:
        law = at_states.Law("1", (at._norm(doc("LNO1", "§ 0", "", "2015-01-01", stem="LGBl. 5500-11", state="Niederösterreich")["meta"], at_states.book("at-noe")),), at_states.book("at-noe"))
        (word, named), = law.stems(()).items()
        self.assertEqual(word, "LGBl. 5500")
        self.assertTrue(named.search("Das Gesetz, LGBl. 5500, wird wie folgt geändert:"))
        self.assertFalse(named.search("LGBl. 5500/1, LGBl. 55001"))

    # -- nothing there, or no answer

    def test_a_number_of_another_state_is_another_law(self) -> None:
        self.docs.append(doc("LKT1", "§ 4", absatz("Anderes."), "1996-05-01", state="Kärnten"))
        self.assertNotIn("Anderes", self.compare("2015-01-01")[1])
        self.ignores_the_state = True  # RIS says nothing of a field it does not know
        self.assertIn("not of Wien", self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4"))

    def test_not_there(self) -> None:
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "99")
        self.stops(EXIT_NOT_FOUND, "text", "at-wien/29999999", "--article", "1")
        self.stops(EXIT_USAGE, "text", f"at-ktn/{LAW}", "--article", "4")
        self.stops(EXIT_USAGE, "text", f"at/{LAW}", "--article", "4")

    def test_names_of_a_law(self) -> None:
        page = "https://www.ris.bka.gv.at/GeltendeFassung.wxe?{}&FassungVom=2015-01-01"
        for named, act in (
            (self.act, self.act), (page.format(f"Abfrage=LrW&Gesetzesnummer={LAW}"), self.act), (page.format(f"Gesetzesnummer={LAW}&Abfrage=LrW"), self.act),
            (page.format(f"Abfrage=LrStmk&Gesetzesnummer={LAW}"), f"at-stmk/{LAW}"), (page.format(f"Abfrage=Bundesnormen&Gesetzesnummer={LAW}"), f"at/{LAW}"),
        ):
            self.assertEqual(recognise(named).id, act, named)
        self.assertIsNone(recognise(page.format(f"Abfrage=LrXy&Gesetzesnummer={LAW}")), "a state that is not known is not the Bund")

    def test_search(self) -> None:
        self.docs += [doc("LWI9", "§ 0", "", "1980-01-01", "1996-04-30", law="20000902", title="Steggesetz 1980"), doc("LWI10", "§ 0", "", "2003-01-01", law="20000903", title="Verordnung zum Steggesetz", kind="V")]
        rows = self.search("Steggesetz")
        self.assertEqual([r["id"] for r in rows], [self.act, "at-wien/20000903", "at-wien/20000902"])
        self.assertEqual(rows[2]["vigencia_agotada"], "S")
        with self.assertRaises(SystemExit) as stop:
            self.search("Bergrecht")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)


del CountryCase
