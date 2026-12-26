"""Estonian law from Riigi Teataja, on small invented acts: what a provision said on each date, and what stops a wrong answer."""
from __future__ import annotations

import json
import re
from typing import Any

from fazan import _law, ee, kit, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from tests.country import TODAY, CountryCase

TITLE, GROUP = "Sadamaseadus", "700001"
OLD = "Sadamakapten võib nõuda iga öö eest kuni nelikümmend eurot sildumistasu."
NEW = "Sadamakapten võib nõuda iga öö eest kuni kuuskümmend eurot sildumistasu."
RULE = "Enne 2020. aasta 1. juunit sõlmitud sildumislepingule kohaldatakse seni kehtinud § 4 redaktsiooni."
STARTS = "Käesolev seadus jõustub 2020. aasta 1. juunil."
FIRST, SECOND, CHANGER = "300100", "120052020007", "120052020001"


def note(act: str, day: str, said: str = "") -> str:
    """The editors' note beside a text."""
    before = f"<tavatekst>{said}</tavatekst>" if said else ""
    return f"<muutmismarge>{before}<avaldamismarge><RTosa>RT I</RTosa><avaldamineKuupaev>2020-05-20</avaldamineKuupaev><RTartikkel>1</RTartikkel><aktViide>{act}</aktViide></avaldamismarge><joustumine>{day}+03:00</joustumine></muutmismarge>"


def para(number: str, title: str, *parts: str, raised: str = "", shown: str = "", off: bool = False) -> str:
    sign = shown or f"§ {number}{f'<sup>{raised}</sup>' if raised else ''}."
    return (
        f'<paragrahv id="para{number}"><paragrahvNr{f""" ylaIndeks="{raised}" """ if raised else ""}{" kehtiv=" + chr(34) + "0" + chr(34) if off else ""}>{number}</paragrahvNr><kuvatavNr><![CDATA[{sign}]]></kuvatavNr>'
        f"{f'<paragrahvPealkiri>{title}</paragrahvPealkiri>' if title else ''}{''.join(parts)}</paragrahv>"
    )


def lg(words: str, number: str = "", after: str = "") -> str:
    told = f"<loigeNr>{number}</loigeNr><kuvatavNr><![CDATA[({number})]]></kuvatavNr>" if number else "<loigeNr/><kuvatavNr/>"
    return f"<loige>{told}{f'<sisuTekst><tavatekst>{words}</tavatekst></sisuTekst>' if words else ''}{after}</loige>"


def chapter(title: str, *inside: str) -> str:
    return f"<peatykk><peatykkNr>1</peatykkNr><peatykkPealkiri>{title}</peatykkPealkiri>{''.join(inside)}</peatykk>"


class Ee(CountryCase):
    module, act, article = ee, f"ee/{SECOND}", "4"

    def setUp(self) -> None:
        super().setUp()
        self.docs: dict[str, dict[str, Any]] = {}
        self.broken: dict[str, tuple[int, bytes]] = {}
        self.other = para("5", "Teavitamine", lg("Sadam avaldab hinnakirja."))
        self.rules = chapter("RAKENDUSSÄTTED", para("20", "Sildumislepingu erisus", lg(RULE, after=note(CHANGER, "2020-06-01"))), para("21", "Seaduse jõustumine", lg("Käesolev seadus jõustub 2003. aasta 1. mail.")))
        self.add(FIRST, chapter("TASUD", para("4", "Sildumistasu", lg(OLD)), self.other), "2003-05-01", "2020-05-31")
        self.add(SECOND, chapter("TASUD", para("4", "Sildumistasu", lg(NEW, after=note(CHANGER, "2020-06-01"))), self.other) + self.rules, "2020-06-01")
        self.add(CHANGER, para("1", "Sadamaseaduse muutmine", f"<sisuTekst><HTMLKonteiner><![CDATA[<p>Sadamaseaduses tehakse järgmised muudatused:</p><p>paragrahvi 4 muudetakse: „{NEW}”.</p>]]></HTMLKonteiner></sisuTekst>") + para("2", "Seaduse jõustumine", lg(STARTS)), "2020-06-01", kind="algtekst", group="", title="Sadamaseaduse muutmise seadus")

    def add(self, number: str, inside: str, begins: str, ends: str = "", *, group: str = GROUP, title: str = TITLE, kind: str = "terviktekst", never: bool = False, repeal: bool = False, began: str = "2003-05-01", outside: str = "", short: str = "", law: str = "seadus") -> None:
        last = f"<kehtivuseLopp>{ends}+03:00</kehtivuseLopp>" if ends else ""
        body = (
            f'<?xml version="1.0" encoding="UTF-8"?><oigusakt xmlns="tyviseadus_1_10.02.2010"><metaandmed><dokumentLiik>{law}</dokumentLiik><tekstiliik>{kind}</tekstiliik>{f"<lyhend>{short}</lyhend>" if short else ""}'
            f"<vastuvoetud><aktikuupaev>2003-02-12</aktikuupaev><avaldamismarge><aktViide>299999</aktViide></avaldamismarge>{f'<joustumine>{began}</joustumine>' if began else ''}</vastuvoetud>"
            f"<kehtivus><kehtivuseAlgus>{begins}+03:00</kehtivuseAlgus>{last}{'<tavatekstLopp>mitte jõustunud</tavatekstLopp>' if never else ''}</kehtivus>"
            f"<globaalID>{number}</globaalID><terviktekstiGrupiID>{group}</terviktekstiGrupiID></metaandmed><aktinimi><nimi><pealkiri>{title}</pealkiri></nimi></aktinimi><sisu>{inside}</sisu>{outside}</oigusakt>"
        )
        row = {"globaalID": int(number), "terviktekstID": int(group or 0), "pealkiri": title, "lyhend": short or None, "kehtivus": {"algus": begins, "lopp": ends or None}, "staatus": "avaldatud", "tekst": kind, "liik": law, "mitteJoustunud": never, "kehtivKehtetus": repeal}
        self.docs[number] = {"xml": body.encode(), "row": row}

    def get(self, url: str, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
        """Riigi Teataja in small. It answers 500 for a number it does not have, and lists acts by any part of their title."""
        asked = how.get("params") or {}
        address = url + ("?" + "&".join(f"{k}={v}" for k, v in asked.items()) if asked else "")
        self.asked.append(address)
        self.assertGreaterEqual(how["min_interval_s"], 1.0)
        status, body = next((b for part, b in self.broken.items() if part in address), (0, b""))
        if not status and url == ee.SEARCH:
            day = asked.get("kehtiv", "")
            rows = [
                d["row"] for d in self.docs.values()
                if d["row"]["tekst"] != "algtekst" and asked.get("pealkiri", "").lower() in d["row"]["pealkiri"].lower() and asked.get("lyhend", d["row"]["lyhend"]) == d["row"]["lyhend"]
                and (asked.get("mitteJoustunud") != "false" or not d["row"]["mitteJoustunud"]) and (not day or d["row"]["kehtivus"]["algus"] <= day <= (d["row"]["kehtivus"]["lopp"] or "9"))
            ]
            at, size = int(asked["leht"]), int(asked["limiit"])
            status, body = 200, json.dumps({"staatus": "OK", "metaandmed": {"kokku": len(rows), "leht": at}, "aktid": rows[size * (at - 1) : size * at]}).encode()
        elif not status:
            held = self.docs.get(re.search(r"/akt/(\d+)/xml$", url)[1])
            status, body = (200, held["xml"]) if held else (500, b'{"code": 500, "error": "Internal Server Error"}')
        return status, body, {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, address

    def stops(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, args)
        return str(getattr(stop.exception, "reason", "")) or str(stop.exception)

    def text(self, article: str, day: str, act: str = "") -> tuple[dict[str, Any], str]:
        return self.run_law("text", act or self.act, "--article", article, "--as-of", day)

    # -- the wording on each date

    def test_two_wordings_and_the_rule_that_chooses_between_them(self) -> None:
        record, text = self.compare("2010-01-01", "2022-01-01")
        self.assertEqual((record["decision"], record["gaps"], record["article"], record["id"]), ("choose", [], "§ 4", f"ee/{FIRST}"))
        for words in (OLD, NEW, "[text of the act since 20030501]", "[text of the act since 20200601]"):
            self.assertIn(words, text)
        rules = text.partition(passages.RULES)[2]
        self.assertIn(RULE, rules)
        self.assertIn(STARTS, rules)
        self.assertNotIn("kuuskümmend", rules, "what the act changed is no rule")
        self.assertIn(f'"{RULE}"', kit.describe(self.dir, {**record, "path": self.file(record)}, set()), "a rule is shown in whole sentences: the year in \"2020. aasta\" ends none")
        file, days = self.file(record), ("2010-01-01", "2022-01-01")
        rule = f'"{RULE}" [§ 20]({file}#rule).'
        self.assertEqual(self.check(f'"{OLD}" [§ 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'"{OLD}" [§ 4]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'"{OLD.replace("nelikümmend", "viiskümmend")}" [§ 4]({file}#day1). {rule}', *days))

    def test_a_text_can_be_quoted_for_its_day_only(self) -> None:
        self.compare("2022-01-01")
        for args in (("--article", "§ 4"), ()):
            record, text = self.run_law("text", self.act, *args, "--as-of", "2022-01-01")
            self.assertIn("CC BY-SA 4.0", text)
            self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"], record["jurisdiction"]), ("in_force", [], True, "ee"))
            self.assertEqual(self.check(f'"{NEW}" [§ 4]({self.file(record)}#day1).', "2022-01-01"), "passed ")
            self.assertIn("blocked", self.check(f'"{NEW}" [§ 4]({self.file(record)}#day1).', "2019-01-01"))
            self.assertIn("blocked", self.check(f'"{NEW.replace("öö", "päeva")}" [§ 4]({self.file(record)}#day1).', "2022-01-01"))

    def test_every_number_of_a_version_leads_to_the_same_law(self) -> None:
        for number in (FIRST, SECOND):
            record, text = self.text("4", "2010-01-01", f"ee/{number}")
            self.assertEqual(record["id"], f"ee/{FIRST}")
            self.assertIn(OLD, text)
            self.assertEqual(record["citation_url"], f"https://www.riigiteataja.ee/akt/{FIRST}#para4")

    def test_a_version_that_never_came_into_force_is_never_the_law(self) -> None:
        """It has a first day and no last one, and a group of its own, so it looks like the newest text."""
        self.add("110102018009", chapter("TASUD", para("4", "Sildumistasu", lg("Sildumistasu ei võeta."))), "2019-01-01", group="700099", never=True)
        for day in ("2019-06-01", "2022-01-01"):
            self.assertNotIn("ei võeta", self.compare(day)[1])
        self.assertIn(f"Use ee/{SECOND}", self.stops(EXIT_NOT_FOUND, "text", "ee/110102018009", "--article", "4"))
        self.docs["110102018009"]["row"]["terviktekstID"] = int(GROUP)  # and also when it stands among the versions
        record, text = self.compare("2019-06-01", "2022-01-01")
        self.assertNotIn("ei võeta", text)
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "in_force", "today": "in_force"})
        self.assertEqual([r["id"] for r in self.search(TITLE)], [f"ee/{FIRST}"])

    def test_a_text_of_the_future_can_still_be_replaced(self) -> None:
        self.docs[SECOND]["row"]["kehtivus"]["lopp"] = "2027-01-31"
        self.docs[SECOND]["xml"] = self.docs[SECOND]["xml"].replace(b"</kehtivuseAlgus>", b"</kehtivuseAlgus><kehtivuseLopp>2027-01-31</kehtivuseLopp>")
        self.add("120112026003", chapter("TASUD", para("4", "Sildumistasu", lg("Tasu on sada eurot."))), "2027-02-01")
        self.assertTrue(any("starts in the future" in g for g in self.text("4", "2027-03-01")[0]["gaps"]))
        self.assertEqual(self.text("4", TODAY)[0]["gaps"], [])

    def test_not_yet_repealed_and_before_the_act(self) -> None:
        self.add(SECOND, chapter("TASUD", para("4", "Sildumistasu", lg(NEW)), para("5", "Teavitamine", note(CHANGER, "2020-06-01", "Kehtetu -")), para("5", "Hinnakiri", lg("Hinnakiri on avalik."), raised="1")), "2020-06-01")
        record, text = self.compare("2010-01-01", "2022-01-01", article="5")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("### para5 — § 5: Teavitamine [NOT IN FORCE on this date: repealed from 20200601]\n[no words on this date]", text.replace("2020-06-01]", "20200601]"))
        self.assertIn(STARTS, text, "the act that repealed it is read for its rules")
        record, text = self.compare("2010-01-01", "2022-01-01", article="5^1")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "in_force"})
        self.assertIn("### para5b1 — § 5¹ [NOT YET IN FORCE on this date", text)
        self.assertEqual(self.compare("2003-04-30")[0]["act_status"]["day1"], "not_yet_in_force")
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--as-of", "2003-04-30")

    def test_a_provision_that_vanished_from_the_text_is_not_one_that_never_was(self) -> None:
        self.add(SECOND, chapter("TASUD", para("4", "Sildumistasu", lg(NEW))), "2020-06-01")
        record, text = self.compare("2010-01-01", "2022-01-01", article="5")
        self.assertEqual(record["act_status"]["day2"], "not_in_force")
        self.assertEqual(self.text("5", "2022-01-01")[0]["act_status"], "not_in_force")
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "99")

    def test_an_act_that_was_repealed_has_a_last_entry_without_an_end(self) -> None:
        self.docs[SECOND]["row"]["kehtivus"]["lopp"] = "2024-12-31"
        self.docs[SECOND]["xml"] = self.docs[SECOND]["xml"].replace(b"</kehtivuseAlgus>", b"</kehtivuseAlgus><kehtivuseLopp>2024-12-31</kehtivuseLopp>")
        self.add("101012025001", '<sisuTekst><HTMLKonteiner><![CDATA[<p>Kehtetu – <a href="./120122024001">RT I, 20.12.2024, 1</a> – jõust. 1.01.2025</p>]]></HTMLKonteiner></sisuTekst>', "2025-01-01", repeal=True, began="")
        moved = "Enne 2025. aasta 1. jaanuari sõlmitud sildumislepingule kohaldatakse senikehtinud seadust."
        old = f"<p>1. peatükk</p><p>TASUD</p><p>§ 1. Tasu</p><p>Tasu on sada eurot.</p><p>2. peatükk</p><p>RAKENDUSSÄTTED</p><p>§ 2. Kohaldatav seadus</p><p>{moved}</p><p>§ 3. Lootsiseaduse muutmine</p><p>Lootsiseadust täiendatakse:</p><p>§ 7. Loots on vaba.</p><p>Riigikogu esimees</p>"
        self.add("120122024001", f"<sisuTekst><HTMLKonteiner><![CDATA[{old}]]></HTMLKonteiner></sisuTekst>", "2025-01-01", kind="algtekst", group="", title="Uus sadamaseadus")
        record, text = self.compare("2022-01-01", "2025-06-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: the act was repealed from 20250101", text)
        rules = text.partition(passages.RULES)[2]
        self.assertIn(f"§ 2: Kohaldatav seadus [as first published]\n{moved}", rules)
        self.assertNotIn("sada eurot", rules)
        self.assertNotIn("Loots", rules)
        self.assertEqual(self.search(TITLE)[0].get("vigencia_agotada"), "S")

    # -- when the source leaves something open

    def test_a_day_without_a_text_is_not_a_repeal(self) -> None:
        self.docs[FIRST]["row"]["kehtivus"]["lopp"] = "2020-05-29"
        self.docs[FIRST]["xml"] = self.docs[FIRST]["xml"].replace(b"2020-05-31", b"2020-05-29")
        record, text = self.compare("2020-05-30")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("CHECK: Riigi Teataja lists no text for this date", text)

    def test_two_texts_on_one_day_are_not_chosen_between(self) -> None:
        self.add("120052020009", chapter("TASUD", para("4", "Sildumistasu", lg("Tasu on null."))), "2021-01-01")
        record, _ = self.compare("2022-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))

    def test_words_older_than_the_electronic_gazette_are_unknown(self) -> None:
        for number in (FIRST, SECOND):
            self.docs[number]["xml"] = self.docs[number]["xml"].replace(b"<joustumine>2003-05-01</joustumine>", b"<joustumine>1995-01-01</joustumine>").replace(b"2003-02-12", b"1994-11-30")
        record, text = self.compare("1999-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("CHECK: Riigi Teataja has no text this old", text)
        self.assertEqual(self.compare("1994-12-15")[0]["act_status"]["day1"], "not_yet_in_force")

    def test_left_out_is_not_repealed(self) -> None:
        """"§ 30. –" and "§ 40. [left out]" stand for all from 30 to 40."""
        rows = para("30", "", "<sisuTekst><tavatekst> – </tavatekst></sisuTekst>", off=True) + para("40", "", "<sisuTekst><tavatekst>[Käesolevast tekstist välja jäetud.]</tavatekst></sisuTekst>", off=True)
        self.add(SECOND, chapter("TASUD", para("4", "Sildumistasu", lg(NEW)), rows), "2020-06-01")
        for number in ("30", "35", "40"):
            record, text = self.text(number, "2022-01-01")
            self.assertEqual(record["act_status"], "unknown")
            self.assertIn("§ 30–40 [CHECK: Riigi Teataja leaves this provision out of its text", text.replace("text of the act since 20200601; ", ""))
            self.assertIn("akt/299999", record["gaps"][0])
        self.assertEqual(self.compare("2022-01-01", article="35")[0]["decision"], "incomplete")

    def test_ranges_of_repealed_provisions(self) -> None:
        gone = note(CHANGER, "2020-06-01", "Kehtetud -")
        blank = lambda n: para(n, "", "<sisuTekst><tavatekst> </tavatekst></sisuTekst>", shown=" ", off=True)  # noqa: E731
        inside = para("30", "", "<sisuTekst><tavatekst> – </tavatekst></sisuTekst>", off=True) + para("33", "", gone, off=True) + para("40–41", "", gone, shown="§ 40–41.")
        part = f"<jagu><jaguNr>1</jaguNr><jaguPealkiri>Vana jagu</jaguPealkiri>{gone}{blank('50')}{blank('55')}</jagu>"
        self.add(SECOND, chapter("TASUD", inside, part), "2020-06-01")
        for number, label in (("31", "§ 30–33"), ("41", "§ 40–41"), ("52", "§ 50–55")):
            record, _ = self.text(number, "2022-01-01")
            self.assertEqual((record["act_status"], record["article"]), ("not_in_force", label))
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "42")

    def test_two_provisions_of_one_number_are_not_chosen_between(self) -> None:
        self.add(SECOND, para("4", "Tasu", lg(NEW)) + para("4", "Muu", lg("Muu tekst.")), "2020-06-01")
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("### para4-nr2 ", text)

    def test_a_list_and_a_text_that_give_other_dates_are_not_used(self) -> None:
        self.docs[SECOND]["row"]["kehtivus"]["algus"] = "2020-06-02"
        self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4")

    def test_words_that_differ_without_a_note_are_an_open_point(self) -> None:
        self.add(SECOND, chapter("TASUD", para("4", "Sildumistasu", lg(NEW))), "2020-06-01")
        record, _ = self.compare("2010-01-01", "2022-01-01")
        self.assertTrue(any("does not note beside § 4 which act changed them" in g for g in record["gaps"]))

    # -- rules

    def test_an_implementing_act_of_its_own(self) -> None:
        beside = "Sadamaseaduse § 4 kohaldatakse alates 2020. aasta 1. juunist sildunud laevale."
        inside = para("1", "Tasud", lg(beside)) + para("2", "Muu", lg("Sadamaseaduse § 14 ja lootsiseaduse § 4 ei kohaldata."))
        self.add("300200", inside, "2003-05-01", group="700002", title="Sadamaseaduse rakendamise seadus")
        self.add("300300", para("1", "Tasud", lg("Sadamaseaduse § 4 vorm.")), "2003-05-01", group="700003", title="Sadamaseaduse rakendamise kord", law="määrus")
        rules = self.compare("2010-01-01", "2022-01-01")[1].partition(passages.RULES)[2]
        self.assertIn(beside, rules)
        self.assertNotIn("lootsiseaduse", rules)
        self.assertNotIn("vorm", rules)

    def test_an_amending_act_without_a_rule_and_one_that_does_not_open(self) -> None:
        self.rules = ""
        self.add(SECOND, chapter("TASUD", para("4", "Sildumistasu", lg(NEW, after=note(CHANGER, "2020-06-01")))), "2020-06-01")
        self.add(CHANGER, para("1", "Sadamaseaduse muutmine", lg("Paragrahvi 4 muudetakse.")), "2020-06-01", kind="algtekst", group="", title="Muutmise seadus")
        self.assertTrue(any("no provision on its start" in g for g in self.compare("2010-01-01", "2022-01-01")[0]["gaps"]))
        del self.docs[CHANGER]
        self.stops(EXIT_UPSTREAM, "applicable", self.act, "--article", "4", "--event", "a=2010-01-01")

    def test_implementing_provisions_that_do_not_name_it_are_listed(self) -> None:
        self.assertTrue(any("§ 21 Seaduse jõustumine" in n for n in self.compare("2010-01-01", "2022-01-01")[0]["notes"]))

    def test_which_provisions_a_rule_names(self) -> None:
        for text, number, of, there in (
            ("Käesoleva seaduse §-des 43 ja 43¹ sätestatut", "43¹", "", True), ("§-de 117–129 alusel", "120", "", True), ("paragrahvi 4 lõiget 2", "4", "", True), ("§ 5 lõike 4 alusel", "4", "", False),
            ("lootsiseaduse § 4", "4", "", False), ("§ 14", "1", "", False), ("§ 1¹", "1", "", False), ("sadamaseaduse § 4", "4", "sadamaseaduse", True), ("lootsiseaduse § 4", "4", "sadamaseaduse", False),
        ):
            self.assertEqual(ee.names(text, number, of), there, text)

    def test_dates_in_estonian(self) -> None:
        for words, day in (("enne 2022. aasta 1. augustit", "20220801"), ("1. juulist 2002", "20020701"), ("2025. aasta 25. detsembril", "20251225"), ("1. märtsil 2004. a", "20040301")):
            self.assertEqual(_law.dates_in(words), [day], words)

    # -- the words, and what is not the law

    def test_the_words_of_a_provision(self) -> None:
        points = "<alampunkt><alampunktNr>1</alampunktNr><kuvatavNr><![CDATA[1)]]></kuvatavNr><sisuTekst><tavatekst>paat kuni 3 m<sup>2</sup>;</tavatekst></sisuTekst></alampunkt><alampunkt><alampunktNr ylaIndeks=\"1\">1</alampunktNr><kuvatavNr><![CDATA[1<sup>1</sup>)]]></kuvatavNr>" + note(CHANGER, "2020-06-01", "kehtetu -") + "</alampunkt>"
        link = "<loige><loigeNr>2</loigeNr><kuvatavNr><![CDATA[(2)]]></kuvatavNr><sisuTekst><tavatekst>Vormi kehtestab </tavatekst>\n\t<viide>\n\t<kuvatavTekst><![CDATA[minister]]></kuvatavTekst><viideURID><viideURI>./dyn=1&amp;id=2</viideURI></viideURID>\n\t</viide>\n\t<tavatekst>, kui\n\t\ton vaja.</tavatekst></sisuTekst></loige>"
        table = "<loige><kuvatavNr/><sisuTekst><HTMLKonteiner><![CDATA[<table><tr><td>Paat</td><td>4&nbsp;eurot</td></tr></table><p>Tasu on\nühekordne.</p><img src='a.png'/>]]></HTMLKonteiner></sisuTekst></loige>"
        self.add(SECOND, para("4", "Tasu", lg("Tasu ei maksa:", "1", points), link, table, "<veaparandus><veaparandusKuupaev>2021-01-01</veaparandusKuupaev><veaparandusTekst>Veaparandus - täpsustatud.</veaparandusTekst></veaparandus>"), "2020-06-01")
        text = self.text("4", "2022-01-01")[1]
        self.assertIn(f"\n(1) Tasu ei maksa:\n1) paat kuni 3 m²;\n(2) Vormi kehtestab minister, kui on vaja.\nPaat | 4 eurot\nTasu on ühekordne.\n{ee.IMAGE}\n\n", text)
        notes = [line for line in text.splitlines() if passages.is_note(line)]
        self.assertEqual([n.partition("law] ")[2] for n in notes], ["(1) 1¹) [kehtetu - RT I, 20.05.2020, 1 - jõust. 01.06.2020]", "Veaparandus - täpsustatud."])
        self.assertEqual(self.compare("2010-01-01", "2022-01-01")[0]["decision"], "incomplete", "a picture that changed cannot be compared")

    def test_an_annex_in_a_file_is_not_a_text(self) -> None:
        annex = lambda data: f'<lisaViide><lisaViit><sisuTekst><fail failNimi="a.pdf">{data}</fail><tavatekst>Lisa 1</tavatekst></sisuTekst></lisaViit><lisaPealkiri><lisaNimi>Hinnakiri</lisaNimi></lisaPealkiri></lisaViide>'  # noqa: E731
        self.add(FIRST, para("4", "Tasu", lg(OLD)), "2003-05-01", "2020-05-31", outside=annex("QUJD"))
        self.add(SECOND, para("4", "Tasu", lg(NEW)), "2020-06-01", outside=annex("REVG"))
        record, text = self.text("Lisa 1", "2022-01-01")
        self.assertIn("### lisa1 — Lisa 1: Hinnakiri [text of the act since 20200601; CHECK: the words are only in an attached file]", text)
        self.assertNotIn("REVG", text)
        self.assertEqual(self.compare("2010-01-01", "2022-01-01", article="lisa 1")[0]["decision"], "incomplete")

    def test_a_correction_at_the_end_of_an_act_is_told(self) -> None:
        self.add(SECOND, para("4", "Tasu", lg(NEW)) + "<sisuTekst><tavatekst>Õiend. Lugeda õigeks § 4 sõnastus.</tavatekst></sisuTekst>", "2020-06-01")
        self.assertTrue(any("perhaps a correction" in g for g in self.compare("2022-01-01")[0]["gaps"]))

    def test_an_act_as_first_published_is_not_the_law_in_force(self) -> None:
        record, text = self.text("2", "2022-01-01", f"ee/{CHANGER}")
        self.assertEqual((record["act_status"], record["unmerged_changes"]), ("unknown", None))
        self.assertIn(STARTS, text)
        self.assertIn("blocked", self.check(f'"{STARTS}" [§ 2]({self.file(record)}#day1).', "2022-01-01"))
        self.stops(EXIT_USAGE, "applicable", f"ee/{CHANGER}", "--article", "2", "--event", "a=2022-01-01")

    # -- nothing there, or no answer

    def test_not_there_is_not_the_same_as_no_answer(self) -> None:
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "99")
        self.stops(EXIT_USAGE, "text", self.act, "--article", "neljas")
        self.stops(EXIT_UPSTREAM, "text", "ee/999999999999", "--article", "4")
        short = json.dumps({"staatus": "OK", "metaandmed": {"kokku": 7}, "aktid": []}).encode()
        for part, answer in (("/xml", (503, b"")), ("/xml", (200, b"<html>Hooldus</html>")), ("/xml", (200, b"<oigusakt")), ("/xml", (200, self.docs[FIRST]["xml"])), ("otsi", (500, b"")), ("otsi", (200, b"<html/>")), ("otsi", (200, b'{"staatus": "VIGA"}')), ("otsi", (200, short))):
            self.broken = {part: answer}
            self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4")

    # -- names and search

    def test_ways_to_name_a_law_and_a_provision(self) -> None:
        for said, number in (("29", "29"), ("§ 29", "29"), ("§ 139⁸ lg 1 p 2", "139⁸"), ("139^8", "139⁸"), ("#para139b8lg1p2", "139⁸"), ("29 lõige 2", "29"), ("29(1)", "29"), ("Lisa 2", "Lisa 2")):
            self.assertEqual(ee.place(said), number, said)
        self.assertIsNone(ee.place("neljas"))
        for address, provision in (("https://www.riigiteataja.ee/akt/120052020007", ""), ("https://www.riigiteataja.ee/et/akt/120052020007?leiaKehtiv#para4lg1", "#para4lg1"), ("ee/120052020007", "")):
            self.assertEqual((recognise(address).id, recognise(address).provision), (f"ee/{SECOND}", provision))
        for other in ("120052020007", "https://www.riigiteataja.ee/en/akt/506022018003"):  # the second is a translation, which is not the law
            self.assertIsNone(recognise(other))
        self.assertIn(NEW, self.run_law("text", f"https://www.riigiteataja.ee/akt/{FIRST}#para4lg1", "--as-of", "2022-01-01")[1])

    def test_search_puts_the_law_in_force_first(self) -> None:
        self.docs[SECOND]["row"]["lyhend"] = "SadS"
        self.add("300400", "", "2003-05-01", group="700004", title="Rahvusvahelise sadamaseaduse lepingu ratifitseerimise seadus")
        self.add("300500", "", "2003-05-01", "2010-01-01", group="700005", title="Vana sadamaseadus")
        rows = self.search(TITLE.lower())
        self.assertEqual([r["id"] for r in rows], [f"ee/{FIRST}", "ee/300400", "ee/300500"])
        self.assertEqual(rows[2]["vigencia_agotada"], "S")
        self.assertEqual(self.search("SadS", "--limit", "1")[0]["title"], TITLE)
        with self.assertRaises(SystemExit) as stop:
            self.search("mäeseadus")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)


del CountryCase  # its own tests are none, and unittest would load it again here
