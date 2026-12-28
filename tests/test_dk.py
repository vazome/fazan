"""Law of Denmark, on a small invented law in the form of Retsinformation: editions, the acts between them, and dates that nothing proves."""
from __future__ import annotations

import json
import re
import unittest

from fazan import dk, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from tests.country import CountryCase

OLD = "Skipperen betaler 40 kr. til havnen for hver nat."
NEW = "Skipperen betaler 60 kr. til havnen for hver nat."
SAME = "Et skib sejler kun ind i havnen ved dagslys."
CASES = "Loven finder anvendelse på nætter, der begynder efter lovens ikrafttræden."


def line(text: str) -> str:
    return f"<Exitus><Linea><Char>{text}</Char></Linea></Exitus>"


def section(label: str, *lines: str, title: str = "", tag: str = "Paragraf") -> str:
    """`lines`: the first paragraph, then "Stk. 2." and so on."""
    said = f"<Explicatus>§ {label}.</Explicatus>" + "".join(f"<Stk>{f'<Explicatus>Stk. {n}.</Explicatus>' if n > 1 else ''}{line(text)}</Stk>" for n, text in enumerate(lines, 1))
    said = f"<{tag}>{said}</{tag}>"
    return f"<ParagrafGruppe><Rubrica><Linea><Char>{title}</Char></Linea></Rubrica>{said}</ParagrafGruppe>" if title else said


def change(label: str, law: str, *steps: tuple[str, str]) -> str:
    """A section of an act that changes `law`: (instruction, new section)."""
    items = "".join(
        f"<AendringsNummer><Explicatus>{n}.</Explicatus><Aendring><AendringDefinition>{line(said)}</AendringDefinition><AendringAktion><AendringNyTekst>{fresh}</AendringNyTekst></AendringAktion></Aendring></AendringsNummer>" for n, (said, fresh) in enumerate(steps, 1)
    )
    lead = f"{law} om ændring af lov om havne" if law.startswith("lov nr.") else f"lov om havne, jf. {law}"
    return f"<AendringCentreretParagraf><Explicatus>§ {label}</Explicatus>{line(f'I {lead}, foretages følgende ændringer:')}{items}</AendringCentreretParagraf>"


def ends(label: str, *lines: str) -> str:
    return section(label, *lines, tag="IkraftCentreretParagraf")


def merged(act: str, touches: str, *lines: str) -> str:
    note = f"<Nota>1) Lovændringen vedrører {touches}.</Nota>" if touches else ""
    return f"<Ikraft><Exitus><Linea><Char>{act} (Ny pris)</Char></Linea>{note}</Exitus>{ends('2', *lines)}</Ikraft>"


def document(number: str, signed: str, content: str = "", *, kind: str = "LBK H", later: tuple[str, ...] = (), opening: str = "", mark: str = "") -> bytes:
    year, _, no = number.partition("/")
    acts = "".join(f"<Ref_Accn>A{a[:4]}{int(a[5:]):05}30</Ref_Accn>" for a in later)
    status = f"<Status>Historic</Status><DateOfHistoricMark>{mark}</DateOfHistoricMark>" if mark else "<Status>Valid</Status>"
    body = f"<DokumentIndhold><Indledning>{line(opening)}</Indledning>{content}</DokumentIndhold>" if content else ""
    return (f"<Dokument><Meta><UniqueDocumentId>{year}{no}</UniqueDocumentId><DocumentType>{kind}#X</DocumentType><DocumentTitle>Lov om havne</DocumentTitle><PopularTitle>Havneloven</PopularTitle>"
            f"<Year>{year}</Year><Number>{no}</Number><DiesSigni>{signed}</DiesSigni>{status}{acts}</Meta>{body}</Dokument>").encode()


FIRST = "lovbekendtgørelse nr. 100 af 2. februar 2012"
SECOND = "Herved bekendtgøres lov om havne, jf. lovbekendtgørelse nr. 100 af 2. februar 2012, med de ændringer, der følger af § 1 i lov nr. 200 af 10. december 2014."


class Denmark(CountryCase):
    module, act, article = dk, "dk/2012/100", "4"

    def setUp(self) -> None:
        super().setUp()
        self.rows: list[dict[str, object]] = []
        self.edition("2012/100", "2012-02-02", section("4", OLD, title="Betaling") + section("5 a", SAME, "Stk. 1 gælder ikke for robåde.") + section("6", "Hunde føres i snor.") + section("7", "(Ophævet)"), later=("2014/200",))
        self.changer("2014/200", "2014-12-10", change("1", FIRST, ("I § 4 ændres »40 kr.« til: »60 kr.«", ""), ("§ 6 ophæves.", "")), ends("2", "Loven træder i kraft den 1. januar 2015.", CASES))
        self.edition("2018/300", "2018-03-05", section("4", NEW, title="Betaling") + section("5 a", SAME, "Stk. 1 gælder ikke for robåde.") + section("6", "(Ophævet)") + merged("Lov nr. 200 af 10. december 2014", "§§ 4 og 6", "Loven træder i kraft den 1. januar 2015.", CASES), opening=SECOND)

    def row(self, number: str, signed: str, kind: str, **more: object) -> None:
        row = {"href": f"/eli/lta/{number}", "signatureDate": "/".join(reversed(signed.split("-"))), "documentType": kind, "isMainLaw": kind == "LOV H", "isOutOfOrder": False, "errorsBeforeItem": [], "errorsAfterItem": [], **more}
        self.rows = [r for r in self.rows if r["href"] != row["href"]] + [row]
        self.rows.sort(key=lambda r: "".join(reversed(str(r["signatureDate"]).split("/"))))

    def edition(self, number: str, signed: str, content: str, *, kind: str = "LBK", **more: object) -> None:
        self.put(number, document(number, signed, content, kind="LOV H" if kind == "LOV H" else "LBK H", **more))
        self.row(number, signed, kind)

    def changer(self, number: str, signed: str, *parts: str, listed: bool = True, kind: str = "LOV Æ") -> None:
        self.put(number, document(number, signed, "".join(parts), kind=kind))
        if listed:
            self.row(number, signed, "LOV Æ")

    def put(self, number: str, body: bytes) -> None:
        self.site[f"{dk.SITE}/eli/lta/{number}/xml"] = body

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        self.assertGreaterEqual(how["min_interval_s"], 1.0)
        if url.endswith("/timeline"):
            self.site[url] = json.dumps(self.rows).encode()
        return super().get(url, **how)

    def stops(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, args)
        return str(stop.exception)

    def state(self, day: str, article: str = "4") -> tuple[str, str]:
        record, text = self.run_law("text", self.act, "--article", article, "--as-of", day)
        return ("not proven" if record["gaps"] else record["act_status"]), text

    # -- the words of a day

    def test_two_wordings_and_the_rule_between_them(self) -> None:
        days = ("2014-06-01", "2016-06-01")
        record, text = self.compare(*days)
        self.assertEqual((record["decision"], record["gaps"], record["article"], record["changing_acts"]), ("choose", [], "§ 4", [{"id": "dk/2014/200", "rules": 1}]))
        self.assertIn(f"### p4 — § 4: Betaling [text of the act since 20120202]\n{OLD}", text)
        self.assertIn(f"### p4 — § 4: Betaling [text of the act since 20150101]\n{NEW}", text, "the later edition proves the words from the day the change started")
        self.assertIn(f"Stk. 2. {CASES}", text.partition(passages.RULES)[2])
        file = self.file(record)
        rule = f'"{CASES}" [§ 2]({file}#rule).'
        self.assertEqual(self.check(f'"{OLD}" [§ 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'"{OLD}" [§ 4]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'"{OLD.replace("40", "50")}" [§ 4]({file}#day1). {rule}', *days))

    def test_the_day_on_which_a_change_starts(self) -> None:
        self.assertIn(OLD, self.state("2014-12-31")[1], "signed, and not started")
        self.assertIn(NEW, self.state("2015-01-01")[1])

    def test_a_section_that_no_act_changed(self) -> None:
        record, text = self.compare("2013-01-01", "2016-01-01", article="§ 5a, stk. 2")
        self.assertEqual((record["decision"], record["gaps"]), ("same", []))
        self.assertIn(f"### p5a — § 5 a [text of the act since 20120202]\n{SAME}\nStk. 2. Stk. 1 gælder ikke for robåde.", text)

    def test_a_letter_written_large(self) -> None:
        """Older laws write "§ 23 A", which is another section than § 23."""
        self.edition("2012/100", "2012-02-02", section("4", OLD) + section("4 A", SAME), later=("2014/200",))
        self.changer("2014/200", "2014-12-10", change("1", FIRST, ("§ 4 A ophæves.", "")), ends("2", "Loven træder i kraft den 1. januar 2015."))
        self.edition("2018/300", "2018-03-05", section("4", OLD) + section("4 A", "(ophæves)"), opening=SECOND)
        for asked in ("4 A", "§ 4a"):
            self.assertIn(SAME, self.state("2014-01-01", asked)[1])
            self.assertEqual(self.state("2016-01-01", asked)[0], "not_in_force")
        self.assertIn(OLD, self.state("2016-01-01")[1])

    def test_repealed_and_absent(self) -> None:
        self.assertEqual([self.state(day, "6")[0] for day in ("2014-01-01", "2016-01-01", "2020-01-01")], ["in_force", "not_in_force", "not_in_force"])
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "99", "--as-of", "2016-01-01")
        self.stops(EXIT_NOT_FOUND, "text", "dk/2012/9")

    # -- days that nothing proves

    def test_a_change_that_no_edition_holds_yet(self) -> None:
        self.changer("2020/400", "2020-05-01", change("3", "lovbekendtgørelse nr. 300 af 5. marts 2018", ("I § 4 ændres »60 kr.« til: »90 kr.«", "")), ends("9", "Loven træder i kraft den 1. juli 2020."))
        record, text = self.compare("2019-01-01", "2021-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("2021-01-01: § 3 of lov nr. 400/2020 changed it, from 2020-07-01", record["gaps"][0])
        self.assertIn("I § 4 ændres »60 kr.« til: »90 kr.«", text.partition(passages.RULES)[2], "also when an earlier date was asked first")
        self.assertIn("[CHECK: these may not be the words of this date;", text)
        self.assertEqual(self.state("2020-06-30")[0], "in_force")
        self.assertEqual(self.state("2021-01-01", "5 a")[0], "in_force")
        whole = self.run_law("text", self.act, "--as-of", "2021-01-01")[1]
        self.assertIn("### p4 — § 4: Betaling [CHECK:", whole)
        self.assertIn("### p5a — § 5 a [text of the act since", whole)

    def test_two_changes_between_two_editions(self) -> None:
        self.changer("2016/250", "2016-05-01", change("1", FIRST, ("§ 4 affattes således:", section("4", "Alt er gratis."))), ends("2", "Loven træder i kraft den 1. juli 2016."))
        self.edition("2018/300", "2018-03-05", section("4", "Alt er gratis."), opening=SECOND[:-1] + " og § 1 i lov nr. 250 af 1. maj 2016.")
        self.assertEqual([self.state(day)[0] for day in ("2014-12-31", "2015-06-01", "2016-06-30", "2016-07-01")], ["in_force", "not proven", "not proven", "in_force"])

    def test_a_change_that_the_next_edition_leaves_out(self) -> None:
        self.edition("2018/300", "2018-03-05", section("4", OLD), opening="Herved bekendtgøres lov om havne, jf. lovbekendtgørelse nr. 100 af 2. februar 2012. De ændringer, der følger af lov nr. 200 af 10. december 2014, er ikke indarbejdet.")
        for day in ("2016-01-01", "2019-01-01"):
            self.assertEqual(self.state(day)[0], "not proven", day)
        self.edition("2018/300", "2018-03-05", section("4", OLD), opening="Herved bekendtgøres lov om havne, jf. lovbekendtgørelse nr. 100 af 2. februar 2012. En ændring, der endnu ikke er trådt i kraft, er ikke indarbejdet.")
        self.assertEqual([self.state(day)[0] for day in ("2016-01-01", "2019-01-01")], ["not proven", "not proven"], "the change that it leaves out can be this one")

    def test_a_change_that_an_edition_holds_too_early(self) -> None:
        self.edition("2018/300", "2018-03-05", section("4", NEW) + section("5 a", SAME) + merged("Lov nr. 200 af 10. december 2014", "§ 4", "Loven træder i kraft den 1. januar 2019."), opening=SECOND)
        self.assertEqual([self.state(day)[0] for day in ("2018-06-01", "2019-01-01")], ["not proven", "in_force"])
        self.assertEqual(self.state("2018-06-01", "5 a")[0], "in_force")

    def test_a_start_that_is_not_a_day(self) -> None:
        for said, states in (
            ("Loven træder i kraft dagen efter bekendtgørelsen i Lovtidende.", ["not proven", "in_force"]),
            ("Ministeren fastsætter tidspunktet for lovens ikrafttræden.", ["not proven", "not proven"]),
            ("Loven gælder for alle havne.", ["not proven", "not proven"]),
            ("Loven træder i kraft den 1. januar 2015, jf. dog stk. 2.</Char></Linea><Linea><Char> § 1 træder i kraft den 1. januar 2016.", ["in_force", "in_force"]),
        ):
            self.changer("2014/200", "2014-12-10", change("1", FIRST, ("I § 4 ændres »40 kr.« til: »60 kr.«", "")), ends("2", said))
            self.assertEqual([self.state(day)[0] for day in ("2014-12-20", "2017-01-01")], states, said)

    def test_a_later_start_that_names_the_section_of_the_changed_law(self) -> None:
        later = "§ 4 i lov om havne, som ændret ved denne lovs § 1, nr. 1, træder i kraft den 1. januar 2017."
        for said, states in ((later, ["not proven", "in_force"]), ("§ 2 træder i kraft den 1. januar 2017.", ["in_force", "in_force"])):
            self.changer("2014/200", "2014-12-10", change("1", FIRST, ("I § 4 ændres »40 kr.« til: »60 kr.«", "")), ends("2", "Loven træder i kraft den 1. januar 2015.", said))
            self.assertEqual([self.state(day)[0] for day in ("2016-01-01", "2017-06-01")], states, said)

    def test_a_change_that_ends_again_by_itself(self) -> None:
        """The act on taking the citizenship of foreign fighters, no. 1057 of 2019, was to end on 1 July 2021."""
        for said, states in (
            ("Loven ophæves den 1. juli 2016.", ["not proven", "not proven", "not proven"]), ("Loven ophæves den 1. juli 2019.", ["in_force", "in_force", "not proven"]),
            ("§ 1, nr. 1, ophæves med udgangen af juni 2019.", ["in_force", "in_force", "not proven"]), ("§ 7 ophæves den 1. juli 2016.", ["in_force", "in_force", "in_force"]),
        ):
            rules = ("Loven træder i kraft den 1. januar 2015.", said)
            self.changer("2014/200", "2014-12-10", change("1", FIRST, ("I § 4 ændres »40 kr.« til: »60 kr.«", "")), ends("2", *rules))
            self.edition("2018/300", "2018-03-05", section("4", NEW) + merged("Lov nr. 200 af 10. december 2014", "§ 4", *rules), opening=SECOND)
            found = [self.state(day)[0] for day in ("2016-01-01", "2019-06-30", "2020-01-01")]
            self.assertEqual(found, states if "2016" not in said or "§ 7" in said else ["not proven", "in_force", "in_force"], said)

    def test_a_law_that_ends_by_itself(self) -> None:
        """The site calls the act on housing for workers of 2021 (no. 159) valid, years after the day on which it ended."""
        self.rows = []
        self.edition("2012/100", "2012-02-02", section("4", OLD) + section("5 a", "En tilladelse bortfalder den 1. marts 2013.") + section("9", "Loven træder i kraft den 1. juli 2012.", "Loven ophæves den 1. juli 2014."), kind="LOV H")
        self.assertEqual([self.state(day)[0] for day in ("2014-06-30", "2014-07-01")], ["in_force", "not proven"])

    def test_words_that_change_everywhere_after_another_act_brought_them(self) -> None:
        self.changer("2014/200", "2014-12-10", change("1", FIRST, ("§ 4 affattes således:", section("4", "Skipperen betaler til havnefogeden."))), ends("2", "Loven træder i kraft den 1. januar 2015."))
        self.changer("2016/250", "2016-05-01", change("1", FIRST, ("Overalt i loven ændres »havnefogeden« til: »byen«", "")), ends("2", "Loven træder i kraft den 1. juli 2016."))
        self.edition("2018/300", "2018-03-05", section("4", "Skipperen betaler til byen.") + section("5 a", SAME), opening=SECOND[:-1] + " og § 1 i lov nr. 250 af 1. maj 2016.")
        self.assertEqual([self.state(day)[0] for day in ("2014-12-31", "2015-06-01", "2016-07-01")], ["in_force", "not proven", "in_force"])
        self.assertEqual(self.state("2015-06-01", "5 a")[0], "in_force", "a section without these words")

    def test_an_act_that_repeals_the_law_in_words_of_its_own(self) -> None:
        """It changes other laws section by section, and says of this one only that it ends."""
        other = change("8", "lovbekendtgørelse nr. 77 af 1. marts 2010", ("I § 1 ændres »a« til: »b«", ""))
        self.changer("2022/500", "2022-06-01", section("1", "En ny lov om havne.") + section("7", "Loven træder i kraft den 1. januar 2023.", "Lov om havne ophæves.") + other, kind="LOV H")
        self.assertEqual([self.state(day)[0] for day in ("2022-12-31", "2023-01-01")], ["in_force", "not proven"])

    def test_an_act_that_changes_the_changing_act(self) -> None:
        """§ 98 b of the act on active social policy was printed for years, had never started, and was repealed by a change of the act that brought it."""
        for said, states in (("§ 5 a i lov om havne ophæves.", ["not proven", "in_force"]), ("§ 1, nr. 1, ophæves.", ["in_force", "not proven"]), ("I § 8 ændres »a« til: »b«", ["in_force", "in_force"])):
            self.changer("2019/350", "2019-05-01", change("1", "lovbekendtgørelse nr. 300 af 5. marts 2018", ("§ 9 ophæves.", "")), change("2", "lov nr. 200 af 10. december 2014", (said, "")), ends("3", "Loven træder i kraft den 1. juli 2019."))
            self.assertEqual([self.state("2020-01-01", s)[0] for s in ("5 a", "4")], states, said)
        self.setUp()
        self.changer("2014/210", "2014-12-20", change("1", "lov nr. 200 af 10. december 2014", ("I § 2 ændres »1. januar 2015« til: »1. januar 2016«", "")), ends("3", "Loven træder i kraft den 1. januar 2015."), listed=False)
        address = f"{dk.SITE}/eli/lta/2014/200/xml"
        plain = self.site[address]
        self.site[address] = plain.replace(b"</Meta>", b"<Ref_Accn>A20140021030</Ref_Accn></Meta>")
        self.assertEqual([self.state("2015-06-01", s)[0] for s in ("4", "5 a")], ["not proven", "in_force"])
        self.put("2014/210", document("2014/210", "2014-12-20", change("1", "lov nr. 200 af 10. december 2014", ("I § 8 ændres »a« til: »b«", ""))))
        self.assertEqual(self.state("2015-06-01")[0], "in_force", "another part of that act")

    def test_words_that_wait_in_an_edition_with_a_note(self) -> None:
        note = "<Exitus><Linea><Char>Dagslys</Char></Linea><Nota>1) Ministeren fastsætter tidspunktet for ikrafttrædelsen af § 5 a. Tidspunktet er endnu ikke fastsat.</Nota></Exitus>"
        waiting = section("5 a", SAME).replace("</Paragraf>", f"{note}</Paragraf>")
        for content in (waiting, f"<Kapitel localId='2'><Rubrica>{note}</Rubrica>{section('5 a', SAME)}</Kapitel>"):
            self.edition("2018/300", "2018-03-05", section("4", NEW) + content, opening=SECOND)
            self.assertEqual([self.state("2019-01-01", s)[0] for s in ("5 a", "4")], ["not proven", "in_force"])

    def test_the_day_on_which_the_site_calls_a_law_historic_is_not_its_end(self) -> None:
        self.edition("2018/300", "2018-03-05", section("4", NEW), opening=SECOND, mark="2021-05-23")
        self.assertEqual([self.state(day)[0] for day in ("2016-01-01", "2021-05-22", "2021-05-24", "2025-01-01")], ["in_force", "not proven", "not proven", "not_in_force"])
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--as-of", "2025-01-01")

    def test_an_edition_without_text(self) -> None:
        self.put("2012/100", document("2012/100", "2012-02-02", later=("2014/200",)))
        self.assertEqual(self.state("2013-01-01")[0], "not proven")
        record, _ = self.compare("2013-01-01", "2019-01-01")
        self.assertIn("has no text on Retsinformation that a program can read", record["gaps"][0])

    def test_a_list_that_is_not_whole(self) -> None:
        self.row("2018/300", "2018-03-05", "LBK", errorsAfterItem=["Der mangler en lov."])
        self.assertEqual([self.state(day, "5 a")[0] for day in ("2013-01-01", "2020-01-01")], ["not proven", "not proven"])
        self.row("2018/300", "2018-03-05", "LBK", errorsAfterItem=["Lov nr. 1/2019 optræder derfor flere gange på tidslinjen."])
        self.assertEqual(self.state("2020-01-01", "5 a")[0], "in_force")
        self.changer("2019/350", "2019-05-01", change("1", "lovbekendtgørelse nr. 300 af 5. marts 2018", ("§ 4 ophæves.", "")), ends("2", "Loven træder i kraft den 1. juli 2019."), listed=False)
        self.edition("2018/300", "2018-03-05", section("4", NEW), opening=SECOND, later=("2019/350",))
        self.assertEqual(self.state("2020-01-01")[0], "not proven", "the head of the edition names an act that the list leaves out")

    def test_the_law_as_it_was_made(self) -> None:
        self.rows = []
        start = section("9", "Loven træder i kraft den 1. juli 2012, jf. dog stk. 2.", "§ 5 a træder i kraft den 1. januar 2013.")
        self.edition("2012/100", "2012-02-02", section("4", OLD) + section("5 a", SAME) + start, kind="LOV H")
        states = {article: [self.state(day, article)[0] for day in ("2011-01-01", "2012-06-30", "2012-07-01", "2013-01-01")] for article in ("4", "5 a")}
        self.assertEqual(states, {"4": ["not_yet_in_force", "not_yet_in_force", "in_force", "in_force"], "5 a": ["not_yet_in_force", "not_yet_in_force", "not_yet_in_force", "in_force"]})

    def test_a_section_of_a_law_that_changes_another_law_is_not_missing(self) -> None:
        """Lov nr. 60 of 2018 (ferieloven) does so in §§ 49-53, and one of them started before the law itself."""
        self.rows = []
        start = section("9", "Loven træder i kraft den 1. juli 2012, jf. dog stk. 2.", "§ 10 træder i kraft den 1. marts 2012.")
        self.edition("2012/100", "2012-02-02", section("4", OLD) + start + change("10", "lovbekendtgørelse nr. 77 af 1. marts 2010", ("§ 3 ophæves.", "")), kind="LOV H")
        state, text = self.state("2012-04-01", "10")
        self.assertEqual((state, self.state("2012-04-01")[0]), ("in_force", "not_yet_in_force"))
        self.assertIn("[text of the act since 20120301]", text, "the day it started, not the day it was signed")
        self.assertIn("1. § 3 ophæves.", text)
        self.assertIn("### p10 — § 10", self.run_law("text", self.act, "--as-of", "2013-01-01")[1])

    def test_before_the_first_edition(self) -> None:
        self.assertEqual(self.state("2005-01-01")[0], "not proven")

    # -- which sections an act names

    def test_the_sections_that_an_instruction_touches(self) -> None:
        for said, touched, not_touched in (
            ("I § 35, stk. 4 og 9, og § 37 a ændres »§ 4« til: »§ 5«", ["35", "37 a"], ["4", "5", "37"]),
            ("§§ 23 a og 24 a ophæves.", ["23 a", "24 a"], ["23", "25"]),
            ("§§ 4-9 ophæves.", ["4", "5 a", "9"], ["3", "10"]),
            ("§§ 19 a-19 c affattes således:", ["19 b"], ["19", "20"]),
            ("§§ 19 a-c ophæves.", ["19 a", "19 b", "19 c"], ["19", "19 d", "20"]),
            ("I § 23 A, stk. 1, ændres »a« til: »b«", ["23 a"], ["23"]),
            ("§ 4 og 5 ophæves.", ["4", "5"], ["6"]),
            ("I § 4, stk. 1, 2. pkt., og 3. pkt., udgår »a«", ["4"], ["1", "2", "3"]),
            ("Overalt ændres teksten.", ["1", "99"], []),
            ("Efter § 4 indsættes:", ["4"], ["6"]),
            ("I § 7 i loven ændres »a« til: »b«", ["7"], ["8"]),
        ):
            step = dk.Step("1.", said, "", frozenset())
            for name, wanted in [*((n, True) for n in touched), *((n, False) for n in not_touched)]:
                self.assertEqual(step.touches(dk._section(*re.fullmatch(r"(\d+) ?(\w?)", name).groups())), wanted, (said, name))
        unit = dk.Unit("p1", "§ 1", lines=["Havnen er åben."], chapter="3a")
        for said, wanted in (
            ("Overalt i loven ændres »havnen« til: »kajen«", True), ("Overalt i loven ændres »skib« til: »havnen«", False), ("Kapitel 3 a ophæves.", True), ("Kapitel 3 ophæves.", False),
            ("Kapitel 2-4 ophæves.", True), ("Kapitlerne 3 og 4 ophæves.", True), ("Afsnit II ophæves.", True), ("Kapitel 3 a og 3 b ophæves.", True), ("Overskriften til kapitel 3 a affattes således:", False),
        ):
            self.assertEqual(dk.Step("1.", said, "", frozenset()).touches((1, ""), unit), wanted, said)
        self.assertTrue(dk.Step("1.", "Kapitel 12-14 ophæves.", "", frozenset()).touches((60, ""), dk.Unit("p60", "§ 60", lines=["x"], chapter="13")))
        self.assertTrue(dk.Step("1.", "Kapitel 3 affattes således:", "", frozenset()).touches((1, "")), "a section that the edition before does not have")
        self.assertTrue(dk.Step("1.", "Efter § 4 indsættes:", "", frozenset({(4, "a")})).touches((4, "a")), "a new section")

    # -- names, search and failures

    def test_every_edition_leads_to_the_law(self) -> None:
        for name in ("dk/2018/300", "LBK nr 300 af 05/03/2018", "https://www.retsinformation.dk/eli/lta/2018/300", "https://www.retsinformation.dk/eli/lta/2018/300/dan/html"):
            self.assertEqual(recognise(name).id, "dk/2018/300", name)
            self.assertEqual(self.run_law("text", name, "--article", "4", "--as-of", "2014-01-01")[0]["id"], "dk/2012/100", name)
        self.stops(EXIT_USAGE, "text", "dk/2014/200")
        self.stops(EXIT_USAGE, "text", self.act, "--article", "fire")

    def test_search(self) -> None:
        rows = [{"retsinfoLink": f"/eli/lta/{n}", "title": "Lov om havne", "popularTitle": "Havneloven", "shortName": f"LBK nr {n[5:]}", "isHistoryFlag": old} for n, old in (("2012/100", True), ("2018/300", False))]
        address = f"{dk.SITE}/api/documentsearch?dt=['10', '30']&t="
        self.site[address + "havneloven"] = json.dumps({"isError": False, "documents": rows}).encode()
        self.site[address + "x"] = json.dumps({"isError": False, "documents": []}).encode()
        self.assertEqual([(r["id"], "replaced by a later edition" in r["title"]) for r in self.search("havneloven")], [("dk/2018/300", False), ("dk/2012/100", True)])
        for words, code in (("x", EXIT_NOT_FOUND), ("y", EXIT_UPSTREAM)):
            with self.assertRaises(SystemExit) as stop:
                self.search(words)
            self.assertEqual(stop.exception.code, code)

    def test_a_failure_is_not_an_absence(self) -> None:
        address = f"{dk.SITE}/eli/lta/2014/200/xml"
        whole = self.site[address]
        for broken in (whole[:300], b"<html>Fejl</html>", whole.replace(b"<Number>200", b"<Number>201")):
            self.site[address] = broken
            self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4", "--as-of", "2013-01-01")
        self.site[address] = whole
        self.rows = [r for r in self.rows if "2012" not in str(r["href"])]
        self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4", "--as-of", "2013-01-01")


if __name__ == "__main__":
    unittest.main()
