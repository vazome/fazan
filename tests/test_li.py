"""Law of Liechtenstein from Lilex, on a small invented act in the form of its pages."""
from __future__ import annotations

from fazan import li, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from tests.country import CountryCase

NUMBER, FILE, REGISTER = "2012.950", "2012950000", "930.1"
OLD = "Der Bergführer darf höchstens sechs Gäste auf den Grat führen."
NEW = "Der Bergführer darf höchstens acht Gäste auf den Grat führen."
MOVED = "Auf Touren, die vor dem 1. März 2020 gebucht wurden, findet das bisherige Recht Anwendung."


def art(number: str, *words: str, title: str = "", foot: str = "", sort: str = "art") -> str:
    sign = "§" if sort == "par" else "Art."
    mark = f'<a href="#fn{foot}" name="fr{foot}"><sup>{foot}</sup></a>' if foot else ""
    return f'<div class="art"><a name="{sort}:{number}"></a>{sign} {number}{mark}' + (f'<div class="sacht">{title}</div>' if title else "") + "".join(f'<div class="abs">{w}</div>' for w in words) + "</div>"


def foot(number: str, words: str) -> str:
    return f'<hr><div class="fntext"><a href="#fr{number}" name="fn{number}">{number}</a>&nbsp; {words}</div>'


def masthead(year: str, issue: str, day: str) -> str:
    return f'<table><tr><td colspan="3">Liechtensteinisches Landesgesetzblatt</td></tr><tr><td>Jahrgang {year}</td><td>Nr. {issue}</td><td>ausgegeben am {day}</td></tr></table>'


def page(*parts: str, number: str = "2012", issue: str = "950", day: str = "3. Januar 2012", register: str = REGISTER) -> bytes:
    return f'<html><head><meta name="keywords" content="{register}"></head><body><div align="center">{masthead(number, issue, day)}</div><div class="htit1">Bergführergesetz</div>{"".join(parts)}<script>x</script></body></html>'.encode()


START = art("9", "Dieses Gesetz tritt am 1. Februar 2012 in Kraft.", title="Inkrafttreten")


class Liechtenstein(CountryCase):
    module, act, article = li, f"li/{NUMBER}", "4"

    def setUp(self) -> None:
        super().setUp()
        self.status: dict[str, int] = {}
        self.versions("3 01.03.2020", "1 01.02.2012 - 29.02.2020")
        self.text("1", art("4", OLD, title="Gäste"), art("5bis", "Seile sind Pflicht."), art("6", "Der Gast zahlt vor dem Aufstieg."), START)
        self.text("3", art("4", NEW, title="Gäste", foot="1"), art("5bis", "Aufgehoben", foot="2"), art("6", "Der Gast zahlt vor dem Aufstieg."), START, foot("1", "Art. 4 abgeändert durch <a>LGBl. 2020 Nr. 33</a>."), foot("2", "Art. 5bis aufgehoben durch LGBl. 2020 Nr. 33."))
        self.changes(("01.03.2020", "2020.033"), ("01.02.2012", NUMBER))
        self.gazette("2020.033", "Das Bergführergesetz, LGBl. 2012 Nr. 950, wird wie folgt abgeändert:", "II.", MOVED, "III.", "Dieses Gesetz tritt am 1. März 2020 in Kraft.")
        self.issues(("2020.033", REGISTER, "Gesetz über die Abänderung des Bergführergesetzes"))

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        self.assertGreaterEqual(how["min_interval_s"], 1.0)
        params = dict(how.get("params") or {})
        if url.endswith(("konso/suche", "chrono/suche")):  # by the words, the number and whether repealed acts count
            address = f"{url}?{params['search_text'] or params['lgblid_von'] if 'konso' in url else params['lrnr']}{'+' if params.get('compl_list') else ''}{'@' if params['search_loc'] == 'abk_list' else ''}"
        else:
            address = url + ("?" + "&".join(f"{k}={v}" for k, v in params.items()) if params else "")
        self.asked.append(address)
        body = self.site.get(address, b'<div class="alert keintreffer">keine Treffer</div>' if "suche?" in address else b"")
        return self.status.get(address, 200 if body else 500), body, {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, address

    def versions(self, *options: str) -> None:
        listed = "".join(f'<option value="{o.partition(" ")[0]}">{o.partition(" ")[2]}</option>' for o in options)
        self.site[f"{li.SITE}konso/{NUMBER}"] = f'<h2 class="law-title grau">Bergführergesetz vom 9. Dezember 2011</h2><a href="/konso/gebietssystematik?lrstart={REGISTER}">{REGISTER}</a><select name="version">{listed}</select>'.encode()

    def text(self, version: str, *parts: str, **more: str) -> None:
        self.site[f"{li.SITE}konso/html/{FILE}?version={version}"] = page(*parts, **more)

    def changes(self, *rows: tuple[str, str], version: str = "3") -> None:
        body = "".join(f"<tr><td>{day}</td><td>{number}</td><td>Gesetz</td></tr>" for day, number in rows)
        self.site[f"{li.SITE}konso/{FILE}/meta?version={version}"] = f'<table class="list chronologie"><tbody>{body}</tbody></table>'.encode()

    def gazette(self, number: str, *parts: str) -> None:
        shown = "".join(f'<div class="tit1">{p}</div>' if p.endswith(".") and len(p) < 6 else f'<div class="abs">{p}</div>' for p in ("I.", *parts))
        self.site[f"{li.SITE}chrono/html/{number.replace('.', '')}000"] = page(shown, number=number[:4], issue=str(int(number[5:])))

    def results(self, where: str, *rows: tuple[str, str, str]) -> None:
        body = "".join(f"<tr><td>{n}</td><td>{r}</td><td><a>{t}</a></td></tr>" for n, r, t in rows)
        self.site[f"{li.SITE}{where}"] = f'<div class="alert treffer">Es wurden <span>{len(rows)}</span> Treffer gefunden</div><table class="results"><tbody>{body}</tbody></table>'.encode()

    def issues(self, *rows: tuple[str, str, str]) -> None:
        self.results(f"chrono/suche?{REGISTER}", *rows)

    def stops(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, args)
        return str(getattr(stop.exception, "reason", ""))

    # -- the wording on each date

    def test_two_wordings_and_the_rules_of_the_act_between_them(self) -> None:
        days = ("2018-01-01", "2022-01-01")
        record, text = self.compare(*days)
        self.assertEqual((record["decision"], record["gaps"], record["article"], record["rules_found"]), ("choose", [], "Art. 4", 2))
        self.assertIn("### art4 — Art. 4: Gäste [text of the act since 20200301]\n" + NEW, text)
        self.assertIn("> [Lilex note, not law] Art. 4 abgeändert durch LGBl. 2020 Nr. 33.", text)
        rules = text.partition(passages.RULES)[2]
        self.assertIn(MOVED, rules)
        self.assertNotIn("wie folgt abgeändert", rules)
        file, rule = self.file(record), f'"{MOVED}" [LGBl. 2020 Nr. 33]({self.file(record)}#rule).'
        self.assertEqual(self.check(f'"{OLD}" [Art. 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'"{OLD}" [Art. 4]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'"{OLD.replace("sechs", "zehn")}" [Art. 4]({file}#day1). {rule}', *days))

    def test_an_article_that_starts_later_than_the_act(self) -> None:
        self.text("1", art("4", OLD, title="Gäste"), art("6", "Der Gast zahlt vor dem Aufstieg."), art("9", "1) Dieses Gesetz tritt am 1. Februar 2012 in Kraft.", "2) Art. 4 tritt am 1. Januar 2014 in Kraft.", title="Inkrafttreten"))
        record, text = self.run_law("text", self.act, "--article", "4", "--as-of", "2013-06-01")
        self.assertEqual((record["act_status"], OLD in text), ("unknown", False))
        self.assertIn("may not have started on 2013-06-01", " ".join(record["gaps"]))
        self.assertIn("text of the act since 20140101", self.run_law("text", self.act, "--article", "4", "--as-of", "2015-01-01")[1])
        self.assertIn("text of the act since 20120201", self.run_law("text", self.act, "--article", "6", "--as-of", "2013-06-01")[1])

    def test_a_text_can_be_quoted_for_its_day(self) -> None:
        record, _ = self.run_law("text", self.act, "--article", "Art. 4 Abs. 1", "--as-of", "2022-01-01")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"], record["jurisdiction"]), ("in_force", [], True, "li"))
        self.compare("2022-01-01")
        self.assertEqual(self.check(f'"{NEW}" [Art. 4]({self.file(record)}#day1).', "2022-01-01"), "passed ")
        self.assertIn("blocked", self.check(f'"{NEW}" [Art. 4]({self.file(record)}#day1).', "2015-01-01"))
        whole = self.run_law("text", self.act, "--as-of", "2015-01-01")[1]
        self.assertIn(OLD, whole)
        self.assertIn("### art5bis — Art. 5bis [text of the act since 20120201]", whole)

    def test_the_same_words(self) -> None:
        record, _ = self.compare("2015-01-01", "2022-01-01", article="6")
        self.assertEqual((record["decision"], record["gaps"]), ("same", []))

    def test_repealed_not_yet_there_and_over(self) -> None:
        record, text = self.compare("2010-01-01", "2015-01-01", "2022-01-01", article="5bis")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "day3": "not_in_force", "today": "not_in_force"})
        self.assertIn("### art5bis — Art. 5bis [NOT IN FORCE on this date: repealed]", text)
        self.text("3", art("4", NEW), art("7", "Hunde sind verboten."), START)
        self.assertEqual(self.run_law("text", self.act, "--article", "7", "--as-of", "2015-01-01")[0]["act_status"], "not_in_force", "it came later")
        self.versions("3 01.03.2020 - 31.12.2021", "1 01.02.2012 - 29.02.2020")
        self.assertEqual(self.run_law("text", self.act, "--article", "4", "--as-of", "2022-01-01")[0]["act_status"], "not_in_force")
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--as-of", "2022-01-01")

    def test_an_act_older_than_its_first_version_is_unknown_before_it(self) -> None:
        """Many acts have no version from before 2008."""
        self.text("1", art("4", OLD), art("9", "Dieses Gesetz tritt am 1. April 1962 in Kraft."), day="2. März 1962")
        record, text = self.compare("2005-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("CHECK: Lilex has no version of the act this old", text)
        self.assertEqual(self.compare("1950-01-01")[0]["act_status"]["day1"], "not_yet_in_force")
        self.stops(EXIT_UPSTREAM, "text", self.act, "--as-of", "2005-01-01")

    def test_a_day_between_two_versions_or_in_two_is_unknown(self) -> None:
        for listed in ("1 01.02.2012 - 31.12.2018", "1 01.02.2012 - 31.12.2021"):
            self.versions("3 01.03.2020", listed)
            day = "2019-06-01" if "2018" in listed else "2021-01-01"
            self.assertEqual(self.compare(day)[0]["decision"], "incomplete", listed)

    def test_a_placeholder_is_no_text(self) -> None:
        self.text("1", f'<div class="tit1">Platzhalter {FILE}</div><div class="tit2">Inkraft: 01.02.2012</div>')
        record, _ = self.compare("2015-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.stops(EXIT_UPSTREAM, "text", self.act, "--as-of", "2015-01-01")

    def test_a_change_that_a_later_footnote_hides(self) -> None:
        """The version between the dates names the act that the newest footnote no longer names."""
        self.versions("4 01.01.2024", "3 01.03.2020 - 31.12.2023", "1 01.02.2012 - 29.02.2020")
        self.text("4", art("4", NEW.replace("acht", "neun"), foot="1"), START, foot("1", "Art. 4 abgeändert durch LGBl. 2023 Nr. 70."))
        self.changes(("01.01.2024", "2023.070"), ("01.03.2020", "2020.033"), version="4")
        self.gazette("2023.070", "Das Bergführergesetz, LGBl. 2012 Nr. 950, wird wie folgt abgeändert:", "II.", "Dieses Gesetz tritt am 1. Januar 2024 in Kraft.")
        record, text = self.compare("2018-01-01", "2025-01-01")
        self.assertEqual([c["id"] for c in record["changing_acts"]], ["li/2023.070", "li/2020.033"])
        self.assertIn(MOVED, text)

    def test_a_gazette_without_a_rule_is_an_open_point(self) -> None:
        del self.site[f"{li.SITE}chrono/html/2020033000"]
        record, _ = self.compare("2015-01-01", "2022-01-01")
        self.assertTrue(any("LGBl. 2020 Nr. 33" in g and "chrono/2020.033" in g for g in record["gaps"]))

    def test_a_young_act_brings_its_own_rules(self) -> None:
        record, text = self.compare("2012-06-01")
        self.assertIn("Dieses Gesetz tritt am 1. Februar 2012 in Kraft.", text.partition(passages.RULES)[2])
        self.assertIn(self.act, [c["id"] for c in record["changing_acts"]])

    # -- the parts of a page

    def test_numbers_inside_a_provision_ranges_and_the_rules_of_later_acts(self) -> None:
        later = f'<div class="tits">Übergangsbestimmungen</div>{masthead("2020", "33", "2. Januar 2020")}<div class="htit1">Gesetz</div><div class="ab">...</div><div class="tit1">II.</div><div class="tit1ue">Übergangsbestimmungen</div>'
        self.text("3", '<div class="einl"><div class="ab">Wir geben kund:</div></div>', art("1090", "Für Touren gilt:", sort="par"), art("1", "Die Tour ist ein Vertrag.", title="Begriff"), art("29 bis 32", "Aufgehoben", sort="par"),
                  art("1", "Der Führer haftet<sup>bis</sup>.", sort="par"), later, f'<div class="abs">{MOVED}</div>', art("1", "Alte Seile bleiben erlaubt."))
        for article, words in (("§ 1090 Art. 1", "Die Tour ist ein Vertrag."), ("§ 1", "Der Führer haftetbis."), ("LGBl. 2020 Nr. 33, Art. 1", "Alte Seile"), ("LGBl. 2020 Nr. 33", MOVED), ("Einleitung", "Wir geben kund:")):
            self.assertIn(words, self.run_law("text", self.act, "--article", article)[1], article)
        self.assertEqual(self.run_law("text", self.act, "--article", "30")[0]["act_status"], "not_in_force")
        self.assertIn("§ 1090 Art. 1", self.stops(EXIT_USAGE, "text", self.act, "--article", "Art. 1"))
        whole = self.run_law("text", self.act)[1]
        for line in ("### p1090-art1 — § 1090 Art. 1: Begriff", "### LGBl-2020.033-II.-Übergangsbestimmungen — LGBl. 2020 Nr. 33, II. Übergangsbestimmungen", "### LGBl-2020.033-art1 — LGBl. 2020 Nr. 33 Art. 1"):
            self.assertIn(line, whole)
        self.assertNotIn("\n...\n", whole)

    def test_two_provisions_of_one_number_are_not_chosen_between(self) -> None:
        self.text("3", art("4", NEW), art("4", "Hunde sind verboten."), START)
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("### art4-2 — Art. 4 [CHECK: the act has 2 provisions of this number", text)

    # -- changes the text lacks

    def test_a_new_gazette_that_wrote_no_version(self) -> None:
        self.issues(("2026.400", REGISTER, "Gesetz über die Abänderung des Bergführergesetzes"), ("2026.401", f"{REGISTER}1", "Verordnung"), ("2020.033", REGISTER, "Gesetz"))
        opens = "Das Bergführergesetz, LGBl. 2012 Nr. 950, wird wie folgt abgeändert:"
        for start, lacking in (("Dieses Gesetz tritt am 1. Dezember 2026 in Kraft.", True), ("Dieses Gesetz tritt am Tag nach der Kundmachung in Kraft.", True), ("Dieses Gesetz tritt am 1. Januar 2027 in Kraft.", False)):
            self.gazette("2026.400", opens, "II.", start)
            self.assertEqual(self.compare("2022-01-01", article="6")[0]["decision"], "incomplete" if lacking else "same", start)
            self.assertEqual(bool(self.run_law("text", self.act, "--article", "6")[0]["unmerged_changes"]), lacking, start)
        self.gazette("2026.400", opens.replace("950", "951"), "II.", "Dieses Gesetz tritt am 1. Dezember 2026 in Kraft.")
        self.assertEqual(self.compare("2022-01-01", article="6")[0]["decision"], "same", "another act of the same register number")

    # -- nothing there, or no answer

    def test_not_there_is_not_the_same_as_no_answer(self) -> None:
        self.assertIn("no act with the number 1999.999", self.stops(EXIT_NOT_FOUND, "text", "li/1999.999"))
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "99")
        self.stops(EXIT_USAGE, "text", self.act, "--article", "viertens")
        home = self.site.pop(f"{li.SITE}konso/{NUMBER}")
        self.results(f"konso/suche?{NUMBER}+", (NUMBER, REGISTER, "Bergführergesetz"))  # the search has the act, so the site is down
        self.stops(EXIT_UPSTREAM, "text", self.act)
        self.site[f"{li.SITE}konso/{NUMBER}"] = home
        for address, body in ((f"konso/html/{FILE}?version=3", b"<html>Wartungsarbeiten</html>"), (f"konso/html/{FILE}?version=3", page(START, register="1")), (f"chrono/suche?{REGISTER}", b"<html>Hilfe</html>")):
            held, self.site[li.SITE + address] = self.site[li.SITE + address], body
            self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4")
            self.site[li.SITE + address] = held

    def test_search(self) -> None:
        rows = ((NUMBER, REGISTER, "Bergführergesetz vom 9. Dezember 2011"), ("2013.100", f"{REGISTER}11", "Verordnung zum Bergführergesetz"))
        self.results("konso/suche?Bergführergesetz", *rows)
        self.results("konso/suche?Bergführergesetz+", ("1950.007", REGISTER, "Bergführergesetz vom 1. Mai 1950"), *rows)
        found = self.search("Bergführergesetz")
        self.assertEqual([r["id"] for r in found], [self.act, "li/2013.100", "li/1950.007"])
        self.assertEqual([r.get("vigencia_agotada") for r in found], [None, None, "S"])
        with self.assertRaises(SystemExit) as stop:
            self.search("Seilbahn")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)

    def test_names_of_an_act(self) -> None:
        for named in ("li/2012.950", "LGBl. 2012 Nr. 950", f"https://www.gesetze.li/konso/{FILE}?version=3", "www.gesetze.li/konso/2012.950", f"https://www.gesetze.li/konso/html/{FILE}?version=3"):
            self.assertEqual(recognise(named).id, self.act, named)
        self.assertEqual(recognise("li/1921.15").id, "li/1921.015")
        self.assertIsNone(recognise("LGBl. Nr. 15/1921"), "an Austrian state writes so")


del CountryCase
