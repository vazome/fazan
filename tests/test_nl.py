"""Dutch law from the Basiswettenbestand, on a small invented act: what it said on each day, and what stops a wrong answer."""
from __future__ import annotations

from fazan import act, kit, nl
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.country import CountryCase

ACT = "BWBR0091234"
OLD = "Voor het afmeren is ten hoogste veertig euro per nacht verschuldigd."
NEW = "Voor het afmeren is ten hoogste zestig euro per nacht verschuldigd."
WRONG = "Voor het afmeren is ten hoogste zestien euro per nacht verschuldigd."
RULE = "Artikel 4 van de Havenwet, zoals dat luidde voor 1 juni 2020, blijft van toepassing op een ligplaats die voor die dag is ingenomen."
STARTS = "Deze wet treedt in werking met ingang van 1 juni 2020."


def article(number: str, words: str = "", start: str = "2001-05-01", *, status: str = "goed", element: str = "", title: str = "Liggeld", meta: str = "", above: str = "/Hoofdstuk2") -> str:
    begins = f' inwerking="{start}"' if start else ""
    return (
        f'<artikel bwb-ng-variabel-deel="{above}/Artikel{number}" label-id="{element or number}" label="Artikel {number}"{begins} bron="Stb.2001-7" status="{status}">'
        f'<kop><label>Artikel</label> <nr status="officieel">{number}</nr><titel>{title}</titel></kop>{words if words.startswith("<") else f"<al>{words}</al>"}'
        f"<meta-data>{meta}<jcis><jci verwijzing=\"jci1.3:c:{ACT}\"/></jcis></meta-data></artikel>"
    )


def text(*articles: str) -> bytes:
    return f'<toestand bwb-id="{ACT}"><wetgeving><intitule>Wet</intitule><wet-besluit><wettekst><hoofdstuk><kop><titel>Havens</titel></kop>{"".join(articles)}</hoofdstuk></wettekst></wet-besluit></wetgeving></toestand>'.encode()


def source(paper: str) -> str:
    return f'<bron><bekendmaking soort="Stb" urlidentifier="{paper}"/></bron>' if paper else "<bron><dossiernummer>36999</dossiernummer></bron>"


def change(day: str, kind: str = "wijziging", paper: str = "stb-2020-90", started: str = "", *, back: str = "", remark: str = "", label: str = "Artikel 4") -> str:
    return (
        f'<datum {f"waarde=\"{day}\" " * bool(day)}label="{label}"><details>{f"<terugwerkende-kracht><terugwerkende-kracht-datum waarde=\"{back}\"/></terugwerkende-kracht>" * bool(back)}<betreft>{kind}</betreft>'
        f"<ontstaansbron>{source(paper)}</ontstaansbron>{f'<inwerkingtreding>{source(started)}</inwerkingtreding>' * bool(started)}<opmerkingen><opmerking><al>{remark}</al></opmerking></opmerkingen></details></datum>"
    )


BORN = change("2001-05-01", "nieuwe-regeling", "stb-2001-7")


def staatsblad(*articles: tuple[str, str], amends: str = "") -> bytes:
    own = "".join(f"<artikel><kop><label>ARTIKEL</label><nr>{n}</nr></kop><al>{words}</al></artikel>" for n, words in articles)
    return f"<officiele-publicatie><staatsblad><intitule>Wet van 1 februari 2020 tot wijziging van de Havenwet</intitule><wet-besluit><wettekst>{amends}{own}</wettekst></wet-besluit></staatsblad></officiele-publicatie>".encode()


class Netherlands(CountryCase):
    module, act, article = nl, ACT, "4"

    def setUp(self) -> None:
        super().setUp()
        self.versions: list[tuple[str, str, str, str]] = []  # (label, last day, shown from, shown until)
        self.put("2001-05-01_0", text(article("4", OLD), article("5", "De havenmeester houdt toezicht.")), "2020-05-31")
        self.put("2020-06-01_0", text(article("4", NEW, "2020-06-01"), article("5", "De havenmeester houdt toezicht.")))
        self.history({"4": BORN + change("2020-06-01"), "5": change("2001-05-01", "nieuwe-regeling", "stb-2001-7", label="Artikel 5")})
        self.paper("stb-2020-90", staatsblad(("II", RULE), ("III", STARTS)))

    def put(self, label: str, body: bytes, last: str = "9999-12-31", seen: str = "", until: str = "9999-12-31") -> None:
        self.site[f"{nl.REPOSITORY}bwb/{ACT}/{label}/xml/{ACT}_{label}.xml"] = body
        self.versions = [v for v in self.versions if v[0] != label] + [(label, last, seen or label[:10], until)]
        listed = "".join(
            f'<expression label="{v}"><metadata><datum_inwerkingtreding>{v[:10]}</datum_inwerkingtreding><einddatum>{end}</einddatum><zichtdatum_start>{shown}</zichtdatum_start><zichtdatum_eind>{hidden}</zichtdatum_eind></metadata>'
            f'<manifestation><item label="x" _deleted="false"/></manifestation></expression>' for v, end, shown, hidden in self.versions
        )
        self.site[f"{nl.REPOSITORY}bwb/{ACT}/manifest.xml"] = f"<work><metadata><datum_inwerkingtreding>2001-05-01</datum_inwerkingtreding></metadata>{listed}</work>".encode()

    def history(self, elements: dict[str, str], title: str = "Havenwet") -> None:
        held = "".join(f'<regelingelement label-id="{e}">{changes}</regelingelement>' for e, changes in elements.items())
        self.site[f"{nl.REPOSITORY}bwb/{ACT}/{ACT}.WTI"] = (
            f"<wetstechnische-informatie><algemene-informatie><citeertitel>{title}</citeertitel></algemene-informatie><wijzigingen><regeling><datum waarde=\"2001-05-01\"><details><betreft>nieuwe-regeling</betreft>"
            f"<ontstaansbron><bron><bekendmaking><publicatiedatum>2001-03-01</publicatiedatum></bekendmaking></bron></ontstaansbron></details></datum></regeling><regelingelementen>{held}</regelingelementen></wijzigingen></wetstechnische-informatie>"
        ).encode()

    def paper(self, number: str, body: bytes) -> None:
        self.site[f"{nl.REPOSITORY}officielepublicaties/stb/{number[4:8]}/{number}/1/xml/{number}.xml"] = body

    def text(self, day: str, article: str = "4") -> tuple[dict[str, object], str]:
        return self.run_law("text", ACT, "--article", article, "--as-of", day)

    def fails(self, code: int, *args: str) -> None:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code)

    # -- the wording on each date

    def test_two_wordings_and_the_rule_that_chooses(self) -> None:
        record, saved = self.compare("2010-01-01", "2022-01-01")
        self.assertEqual((record["decision"], record["gaps"], record["article"]), ("choose", [], "Artikel 4"))
        for words in (OLD, NEW, RULE, STARTS, "Artikel 4: Liggeld [in force since 20010501]", "Artikel 4: Liggeld [in force since 20200601]", "CC0"):
            self.assertIn(words, saved)
        days, file = ("2010-01-01", "2022-01-01"), self.file(record)
        rule = f'"{RULE}" [regel]({file}#rule).'
        self.assertEqual(self.check(f'Toen gold "{OLD}" [art. 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'Toen gold "{OLD}" [art. 4]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'Toen gold "{WRONG}" [art. 4]({file}#day1). {rule}', *days))
        self.assertIn("quote the deciding sentence", self.check(f'Toen gold "{OLD}" [art. 4]({file}#day1).', *days))

    def test_the_last_day_of_a_text_belongs_to_it(self) -> None:
        self.assertIn(OLD, self.text("2020-05-31")[1])
        self.assertIn(NEW, self.text("2020-06-01")[1])

    def test_a_text_can_be_quoted_for_its_day(self) -> None:
        record, _ = self.text("2010-01-01")
        self.assertEqual((record["jurisdiction"], record["official"], record["act_status"], record["unmerged_changes"], record["kind"], record["version_or_as_of"]), ("nl", True, "in_force", [], "law", "20100101"))
        words = "De havenmeester houdt toezicht."
        self.compare("2010-01-01", article="5")
        record, _ = self.text("2010-01-01", "5")
        self.assertEqual(self.check(f'Er stond "{words}" [art. 5]({self.file(record)}#day1).', "2010-01-01"), "passed ")
        self.assertIn("this wording is shown for 20010501 to 20100101, not for 20220101", self.check(f'Er stond "{words}" [art. 5]({self.file(record)}#day1).', "2022-01-01"))

    def test_the_link_leads_to_a_page_that_exists(self) -> None:
        # wetten.overheid.nl has a page for the first day of a text and answers 404 for the days after it
        self.assertEqual(self.text("2010-01-01")[0]["citation_url"], f"https://wetten.overheid.nl/{ACT}/2001-05-01#Hoofdstuk2_Artikel4")

    def test_the_same_words_on_every_date(self) -> None:
        record, _ = self.compare("2010-01-01", article="5")
        self.assertEqual((record["decision"], record["gaps"]), ("same", []))

    def test_a_whole_act(self) -> None:
        saved = self.run_law("text", ACT, "--as-of", "2022-01-01")[1]
        self.assertIn(NEW, saved)
        self.assertIn("### Artikel5 — Artikel 5", saved)

    # -- not in force

    def test_before_the_act_and_before_its_start(self) -> None:
        record, saved = self.compare("1999-01-01", "2001-04-01")
        self.assertEqual(record["act_status"], {"day1": "not_published", "day2": "not_yet_in_force", "today": "in_force"})
        self.assertIn("NOT YET IN FORCE on this date: the act starts on 2001-05-01", saved)

    def test_an_article_inserted_later(self) -> None:
        self.put("2020-06-01_0", text(article("4", NEW, "2020-06-01"), article("4a", "Kano's zijn vrij.", "2020-06-01")))
        self.history({"4a": change("2020-06-01", "nieuw", label="Artikel 4a")})
        record, saved = self.compare("2010-01-01", "2022-01-01", article="4a")
        self.assertEqual(record["act_status"]["day1"], "not_yet_in_force")
        self.assertIn("it starts on 2020-06-01", saved)

    def test_a_repealed_article_stays_in_the_text(self) -> None:
        self.put("2020-06-01_0", text(article("4", '<al><redactie type="vervanging">Vervallen</redactie></al>', "2020-06-01", status="vervallen")))
        self.history({"4": BORN + change("2020-06-01", "vervallen")})
        record, saved = self.compare("2010-01-01", "2022-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day2"]), ("choose", "not_in_force"))
        self.assertIn("NOT IN FORCE on this date: repealed from 20200601", saved)

    def test_an_article_that_left_the_text(self) -> None:
        self.put("2020-06-01_0", text(article("5", "De havenmeester houdt toezicht.")))
        record, saved = self.compare("2022-01-01")
        self.assertEqual(record["act_status"]["day1"], "not_in_force")
        self.assertIn("it is not in the text of this day", saved)

    def test_an_act_that_ended(self) -> None:
        self.put("2020-06-01_0", text(article("4", NEW, "2020-06-01")), "2023-12-31")
        record, saved = self.compare("2023-12-31", "2024-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("the act ended, and 2023-12-31 was its last day", saved)
        self.assertEqual(self.run_law("text", ACT, "--as-of", "2025-01-01")[0]["act_status"], "not_in_force")

    def test_printed_and_never_started(self) -> None:
        self.put("2020-06-01_0", text(article("4", NEW, "", status="nogniet")))
        record, saved = self.text("2022-01-01")
        self.assertEqual((record["act_status"], record["unmerged_changes"]), ("not_yet_in_force", []))
        self.assertIn("NOT YET IN FORCE", saved)
        self.assertIn("the wording is marked", self.check(f'Er staat "{NEW}" [art. 4]({self.file(record)}#day1).', "2022-01-01"))

    # -- days before the first file

    def before_the_first_file(self, changes: str) -> tuple[dict[str, object], str]:
        self.versions = []
        self.put("2010-01-01_0", text(article("4", OLD, "2005-01-01")))
        self.history({"4": changes})
        return self.compare("2007-01-01")

    def test_the_first_file_tells_the_words_since_their_last_change(self) -> None:
        record, saved = self.before_the_first_file(BORN + change("2005-01-01"))
        self.assertEqual((record["act_status"]["day1"], record["gaps"]), ("in_force", []))
        self.assertIn(f"in force since 20050101]\n{OLD}", saved)

    def test_words_changed_before_the_first_file_are_not_known(self) -> None:
        record, saved = self.before_the_first_file(BORN + change("2005-01-01") + change("2008-01-01"))
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("BWB holds texts of this act from 2010-01-01 only", saved)
        self.assertIn("blocked", self.check(f'Er stond "{OLD}" [art. 4]({self.file(record)}#day1).', "2007-01-01"))

    def test_a_hole_between_two_texts(self) -> None:
        self.put("2001-05-01_0", text(article("4", OLD)), "2015-12-31")
        record, _ = self.compare("2018-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))

    # -- one day with two texts

    def test_a_text_that_was_replaced_later(self) -> None:
        self.put("2020-06-01_0", text(article("4", WRONG, "2020-06-01"), article("5", "Toezicht.")), "2020-12-31", until="2021-03-01")
        self.put("2020-06-01_1", text(article("4", NEW, "2020-06-01"), article("5", "Toezicht.")), seen="2021-03-02")
        record, saved = self.compare("2020-07-01")
        self.assertIn(f"in force since 20200601]\n{NEW}", saved)
        self.assertIn("people read other words for 2020-07-01", record["gaps"][0])
        self.assertIn(f"> [BWB note, not law] shown until 2021-03-01: {WRONG}", saved)
        self.assertIn("in a note by the editors, not in the law", self.check(f'Er stond "{WRONG}" [art. 4]({self.file(record)}#day1).', "2020-07-01"))
        self.assertIn("CHECK: people read other words", self.text("2020-07-01")[1])
        self.assertIn("CHECK: people read other words", self.run_law("text", ACT, "--as-of", "2020-07-01")[1])
        self.assertEqual(self.compare("2020-07-01", article="5")[0]["gaps"], [], "the correction did not touch article 5")

    def test_two_texts_that_are_both_valid(self) -> None:
        self.put("2020-06-01_1", text(article("4", WRONG, "2020-06-01")), seen="2020-06-01")
        record, saved = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("CHECK: BWB holds 2 texts valid for this day", saved)
        self.assertIn("the wording is marked", self.check(f'Er staat "{WRONG}" [art. 4]({self.file(record)}#day1).', "2022-01-01"))

    # -- changes that work back, or are not there yet

    def test_a_later_law_that_works_back(self) -> None:
        back = f"<terugwerkende-kracht-data><terugwerkende-kracht><terugwerkende-kracht-opmerkingen><gegenereerde-tekst>Stb. 2021, 5 werkt terug.</gegenereerde-tekst><al>{WRONG}</al></terugwerkende-kracht-opmerkingen></terugwerkende-kracht></terugwerkende-kracht-data>"
        self.put("2020-06-01_0", text(article("4", NEW, "2020-06-01", meta=back)), "2020-12-31")
        self.put("2021-01-01_0", text(article("4", WRONG, "2021-01-01")))
        self.history({"4": BORN + change("2020-06-01") + change("2021-01-01", paper="stb-2021-5", back="2020-06-01")})
        self.paper("stb-2021-5", staatsblad(("II", "Deze wet treedt in werking met ingang van 1 januari 2021 en werkt terug tot en met 1 juni 2020.")))
        record, saved = self.compare("2020-07-01")
        self.assertEqual(len(record["gaps"]), 1)
        self.assertIn("Stb. 2021, 5, wijziging, in force 2021-01-01 and working back to 2020-06-01", record["gaps"][0])
        self.assertIn(f"> [BWB note, not law] working back: {WRONG}", saved)
        record, _ = self.text("2020-07-01")
        self.assertEqual(len(record["unmerged_changes"]), 1)
        (self.dir / "sources").rename(self.dir / "with the comparison")
        record, _ = self.text("2020-07-01")
        self.assertIn("does not hold the changes", self.check(f'Er stond "{NEW}" [art. 4]({self.file(record)}#day1).', "2020-07-01"))

    def test_words_that_BWB_already_carried_back(self) -> None:
        back = '<brondata><inwerkingtreding><inwerkingtreding.datum isodatum="2021-01-01"/><terugwerkend.datum isodatum="2020-06-01"/></inwerkingtreding></brondata>'
        self.put("2020-06-01_0", text(article("4", NEW, "2021-01-01", meta=back)))
        self.assertIn("in force since 20200601]", self.text("2020-07-01")[1])
        self.put("2020-06-01_0", text(article("4", NEW, "2021-01-01")))
        self.assertIn("CHECK: BWB prints words that started later", self.text("2020-07-01")[1])

    def test_a_change_that_the_text_does_not_hold(self) -> None:
        self.history({"4": BORN + change("2020-06-01") + change("2021-06-01", paper="stb-2021-50")})
        self.paper("stb-2021-50", staatsblad())
        self.assertEqual(self.text("2021-01-01")[0]["unmerged_changes"], [])
        self.assertIn("Stb. 2021, 50", self.text("2022-01-01")[0]["unmerged_changes"][0])
        self.assertIn("does not hold this change: Stb. 2021, 50", self.compare("2022-01-01")[0]["gaps"][0])

    def test_nothing_known_of_the_changes_blocks(self) -> None:
        self.history({})
        record, _ = self.text("2022-01-01")
        self.assertIsNone(record["unmerged_changes"])
        self.assertIn("nothing shows whether", self.check(f'Er staat "{NEW}" [art. 4]({self.file(record)}#day1).', "2022-01-01"))
        self.assertEqual(self.compare("2022-01-01")[0]["decision"], "incomplete")

    def test_a_change_without_a_date_and_a_bill_are_told(self) -> None:
        self.history({"4": BORN + change("2020-06-01") + change("", paper="stb-2025-9") + change("", "Aanhangig", "") + change("2028-01-01", paper="stb-2026-3")})
        record, _ = self.compare("2022-01-01")
        notes = " ".join(record["notes"])
        for told in ("Stb. 2025, 9, wijziging, in force on a day not set yet", "Stb. 2026, 3, wijziging, in force 2028-01-01", "Kamerstukken 36999"):
            self.assertIn(told, notes)
        self.assertEqual((record["gaps"], self.text("2022-01-01")[0]["unmerged_changes"]), ([], []))

    # -- the rules on older cases

    def test_the_rule_stands_in_an_act_that_the_text_does_not_name(self) -> None:
        # two acts changed the article on one day, and @bron names only the last
        remark = "Artikelen XX, eerste lid, en XXb, van Stb. 2019/33 bevatten overgangsrecht m.b.t. deze wijziging."
        self.history({"4": BORN + change("2020-06-01", paper="stb-2019-33", started="stb-2020-1", remark=remark) + change("2020-06-01")})
        self.paper("stb-2019-33", staatsblad(("XX", "Op een aanvraag van voor die dag beslist de havenmeester als voorheen."), ("XXb", "Een oude vergunning blijft geldig."), ("XXI", "Deze wet wordt aangehaald als: Liggeldwet.")))
        self.paper("stb-2020-1", staatsblad(("enig", "De Liggeldwet treedt in werking met ingang van 1 juni 2020.")))
        record, saved = self.compare("2010-01-01")
        for words in ("beslist de havenmeester als voorheen", "Een oude vergunning blijft geldig", "De Liggeldwet treedt in werking", RULE):
            self.assertIn(words, saved)
        self.assertNotIn("Deze wet wordt aangehaald", saved)
        self.assertEqual(record["gaps"], [])

    def test_a_named_rule_that_is_not_there_is_a_gap(self) -> None:
        self.history({"4": BORN + change("2020-06-01", remark="Artikel IX van Stb. 2020/90 bevat overgangsrecht m.b.t. deze wijziging.")})
        record, _ = self.compare("2010-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("name article IX of Stb. 2020, 90", record["gaps"][0])

    def test_an_act_that_cannot_be_read_is_a_gap(self) -> None:
        del self.site[f"{nl.REPOSITORY}officielepublicaties/stb/2020/stb-2020-90/1/xml/stb-2020-90.xml"]
        record, _ = self.compare("2010-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("https://zoek.officielebekendmakingen.nl/stb-2020-90.html", record["gaps"][0])

    def test_rules_for_other_provisions_are_only_named(self) -> None:
        self.paper("stb-2020-90", staatsblad(("II", RULE), ("III", "Artikel 9 van de Havenwet, zoals dat luidde voor 1 juni 2020, blijft van toepassing op boeien."), ("IV", "Onze Minister zendt na de inwerkingtreding een verslag over de doeltreffendheid."), ("V", STARTS)))
        record, saved = self.compare("2010-01-01")
        self.assertNotIn("op boeien", saved)
        self.assertNotIn("doeltreffendheid", saved)
        self.assertTrue(any("in its articles III:" in note for note in record["notes"]))

    def test_the_staatsblad_before_2009_has_another_form(self) -> None:
        self.paper("stb-2020-90", f"<staatsbl><frontm><intitule><soort>Wet</soort> van 1 februari</intitule></frontm><body><wart><kop><nr>ARTIKEL I</nr></kop><al>De Havenwet:</al><art><kop><nr>Artikel 4</nr></kop><al>{NEW}</al></art></wart><art><kop><nr>ARTIKEL II </nr></kop><lid><nr>1. </nr><al>{RULE}</al></lid></art></body></staatsbl>".encode())
        saved = self.compare("2010-01-01")[1]
        self.assertIn(f"### ARTIKELII — ARTIKEL II\n1 {RULE}", saved)
        self.assertNotIn("ARTIKEL I\n", saved)

    def test_the_acts_own_rule_and_not_every_kind_of_overgang(self) -> None:
        own = "Op een ligplaats van voor 1 juni 2020 blijft artikel 4 van toepassing zoals dat luidde op 31 mei 2020."
        self.put("2020-06-01_0", text(article("4", NEW, "2020-06-01"), article("9", own, "2020-06-01", title="Overgangsrecht"), article("10", "Bij overgang van een onderneming volgt de ligplaats.", "2020-06-01", title="Overgang van onderneming")))
        saved = self.compare("2010-01-01")[1]
        self.assertIn(own, saved)
        self.assertNotIn("Bij overgang van een onderneming", saved)

    def test_a_start_for_some_cases_only(self) -> None:
        self.history({"4": BORN + change("2020-06-01", remark="Treedt in werking op 1 juni 2020, met uitzondering van de zeehavens.")})
        self.assertIn("did not start for every case", self.compare("2010-01-01")[0]["gaps"][0])

    def test_the_letters_of_a_list_do_not_cut_the_rule_shown(self) -> None:
        self.paper("stb-2020-90", staatsblad(("II", "Artikel 4, zoals dat luidde voor 1 juni 2020, blijft van toepassing op: a. een ligplaats; b. een boei.")))
        record, _ = self.compare("2010-01-01")
        shown = kit.describe(self.dir, {**record, "path": self.file(record)}, set())
        self.assertIn('"a. een ligplaats;"', shown)

    # -- what the editors put into the text

    def test_the_editors_words_are_not_the_law(self) -> None:
        words = '<lid><lidnr>1</lidnr><al>Er is liggeld.</al></lid><lid><lidnr>2</lidnr><al><redactie type="vervanging">Dit lid is nog niet in werking getreden.</redactie></al></lid><lid><lidnr>3</lidnr><al>Kano\'s zijn vrij.</al></lid>'
        self.put("2020-06-01_0", text(article("4", words, "2020-06-01")))
        saved = self.text("2022-01-01")[1]
        self.assertIn("\n1 Er is liggeld.\n2 [no words of the law here, see the note below]\n3 Kano's zijn vrij.\n", saved)
        self.assertIn("> [BWB note, not law] 2 Dit lid is nog niet in werking getreden.", saved)

    def test_words_beside_the_law_for_some_cases(self) -> None:
        self.put("2020-06-01_0", text(article("4", f'<al>{NEW}</al><al><redactie type="extra">Voor overige gevallen luidt het artikel als volgt:</redactie></al><al>{OLD}</al>', "2020-06-01")))
        self.assertIn("Voor overige gevallen", self.compare("2022-01-01")[0]["gaps"][0])
        self.assertIn("CHECK: these words may not be the ones for your case", self.text("2022-01-01")[1])

    def test_lists_and_tables_keep_their_shape(self) -> None:
        words = '<lid><lidnr>1</lidnr><al>Vrij zijn:</al><lijst><li><li.nr>a.</li.nr><al>kano\'s in <extref doc="x">haven 2</extref>;</al></li></lijst><table><tgroup><tbody><row><entry><al>lengte</al></entry><entry><al>€ 5</al></entry></row></tbody></tgroup></table></lid>'
        self.put("2020-06-01_0", text(article("4", words, "2020-06-01")))
        self.assertIn("\n1 Vrij zijn:\na. kano's in haven 2;\nlengte | € 5\n", self.text("2022-01-01")[1])

    # -- names of provisions

    def test_ways_to_name_a_provision(self) -> None:
        self.put("2020-06-01_0", text(article("4:12a", NEW, "2020-06-01")))
        for said in ("4:12a", "Artikel 4:12a", "art. 4:12a", "4:12a, eerste lid", "artikel 4:12a lid 2", "#Hoofdstuk2_Artikel4:12a"):
            self.assertIn(NEW, self.text("2022-01-01", said)[1], said)

    def test_the_book_of_the_civil_code(self) -> None:
        self.history({"4": BORN + change("2020-06-01")}, title="Burgerlijk Wetboek Boek 7")
        record, saved = self.text("2022-01-01", "7:4")
        self.assertEqual(record["article"], "Artikel 7:4")
        self.assertIn("### Artikel4 — Artikel 7:4: Liggeld", saved)
        self.fails(EXIT_USAGE, "text", ACT, "--article", "6:4")

    def test_a_name_that_two_provisions_have(self) -> None:
        self.put("2020-06-01_0", text(article("1", OLD), article("1", NEW, element="1b", above="/Hoofdstuk3")))
        self.fails(EXIT_USAGE, "text", ACT, "--article", "1", "--as-of", "2022-01-01")
        self.assertIn(NEW, self.text("2022-01-01", "Hoofdstuk3/Artikel1")[1])

    def test_two_articles_of_one_number(self) -> None:
        first, second = article("10", OLD, element="a").replace("/Artikel10", "/Artikel10_1"), article("10", NEW, element="b").replace("/Artikel10", "/Artikel10_2")
        self.put("2020-06-01_0", text(first, second))
        self.fails(EXIT_USAGE, "text", ACT, "--article", "10", "--as-of", "2022-01-01")
        for said in ("Artikel10_2", "#Hoofdstuk2_Artikel10_2", "Hoofdstuk2/Artikel10_2"):
            saved = self.text("2022-01-01", said)[1]
            self.assertIn(NEW, saved, said)
            self.assertNotIn(OLD, saved, said)

    def test_a_number_that_went_to_another_article(self) -> None:
        self.put("2020-06-01_0", text(article("4", NEW, "2020-06-01", element="77")))
        self.history({"4": BORN, "77": change("2020-06-01", "nieuw")})
        self.assertIn("another provision had this number before", " ".join(self.compare("2010-01-01")[0]["gaps"]))

    def test_addresses_of_the_official_site(self) -> None:
        for address, provision in ((f"https://wetten.overheid.nl/{ACT}", ""), (f"https://wetten.overheid.nl/{ACT}/2010-01-01/0", ""), (f"https://wetten.overheid.nl/{ACT}/2001-05-01/?g=2010-01-01&z=2010-01-01#Hoofdstuk2_Artikel4", "#Hoofdstuk2_Artikel4")):
            named = act.recognise(address)
            self.assertEqual((named.jurisdiction, named.id, named.provision), ("nl", ACT, provision))
            self.assertIn(OLD, self.run_law("text", address, "--as-of", "2010-01-01")[1])
        self.assertIn(OLD, self.run_law("text", address)[1], "the day in the address counts")
        self.assertIsNone(act.recognise("BWBV0001000"), "treaties have a form of their own, which is not read")

    # -- what goes wrong

    def test_not_found_is_said_only_when_it_is_so(self) -> None:
        self.fails(EXIT_NOT_FOUND, "text", ACT, "--article", "99")
        self.fails(EXIT_NOT_FOUND, "applicable", ACT, "--article", "99", "--event", "a=2010-01-01")
        self.fails(EXIT_NOT_FOUND, "text", "BWBR0099999")

    def test_a_broken_page_or_an_error_is_the_fault_of_the_site(self) -> None:
        address = next(a for a in self.site if "2020-06-01_0" in a)
        for body in (b"<html>onderhoud</html>", b"<toestand><wetgev", b"<toestand/>"):
            self.site[address] = body
            self.fails(EXIT_UPSTREAM, "text", ACT, "--article", "4")
        del self.site[address]  # listed, and not there
        self.fails(EXIT_UPSTREAM, "text", ACT, "--article", "4")
        del self.site[f"{nl.REPOSITORY}bwb/{ACT}/{ACT}.WTI"]
        self.fails(EXIT_UPSTREAM, "text", ACT, "--article", "4")

    def test_an_unknown_address_that_leads_to_itself(self) -> None:
        plain = self.get

        def get(url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
            self.assertIs(how["follow_redirects"], False)
            status, *rest = plain(url, **how)
            return (301 if status == 404 else 503 if "0000001" in url else status, *rest)

        with self.subTest("no such act"), self.replaced(get):
            self.fails(EXIT_NOT_FOUND, "text", "BWBR0099999")
        self.site[f"{nl.REPOSITORY}bwb/BWBR0000001/manifest.xml"] = b"<work/>"
        with self.subTest("the site is down"), self.replaced(get):
            self.fails(EXIT_UPSTREAM, "text", "BWBR0000001")

    def replaced(self, get: object):  # noqa: ANN201
        from unittest import mock

        return mock.patch.object(nl, "cached_get", get)

    # -- search

    def answers(self, now: list[tuple[str, str, str, str]], ever: list[tuple[str, str, str, str]]) -> None:
        def get(url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
            self.assertEqual(how["headers"], {"Accept": "application/xml"}, "without it the search answers with HTTP 406")
            query = how["params"]["query"]
            self.asked.append(query)
            rows = now if "geldigheidsdatum" in query else ever
            records = "".join(
                f'<originalData xmlns="http://standaarden.overheid.nl/sru"><d:identifier>{i}</d:identifier><d:title>{t}</d:title><d:type>{k}</d:type><b:geldigheidsperiode_einddatum>{end}</b:geldigheidsperiode_einddatum></originalData>' for i, t, k, end in rows
            )
            return 200, f'<r xmlns="x" xmlns:d="http://purl.org/dc/terms/" xmlns:b="b"><numberOfRecords>{len(rows)}</numberOfRecords>{records}</r>'.encode(), {}, url

        patch = self.replaced(get)
        patch.start()
        self.addCleanup(patch.stop)

    def test_search_puts_the_act_itself_first(self) -> None:
        law = (ACT, "Havenwet", "wet", "9999-12-31")
        self.answers(
            [("BWBR0000002", "Besluit Havenwet", "AMvB", "9999-12-31"), ("BWBR0000003", "Wijzigingswet Havenwet", "wet", "9999-12-31"), law, ("BWBV0000001", "Havenwetverdrag", "verdrag", "9999-12-31")],
            [(ACT, "Havenwet", "wet", "2020-05-31"), ("BWBR0000004", "Havenwet 1950", "wet", "2001-04-30"), ("BWBR0000004", "Havenwet 1950", "wet", "1999-01-01")],
        )
        rows = self.search('havenwet" or x')
        self.assertEqual([r["id"] for r in self.search("havenwet")], [ACT, "BWBR0000002", "BWBR0000003", "BWBR0000004"])
        self.assertEqual([r["id"] for r in rows if r.get("vigencia_agotada")], ["BWBR0000004"])
        self.assertEqual(self.asked[1], 'overheidbwb.titel all "havenwet or x"', "a quotation mark cannot end the words asked for")

    def test_search_without_a_result_and_with_an_error(self) -> None:
        self.answers([], [])
        with self.assertRaises(SystemExit) as stop:
            self.search("xyzzy")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)
        with self.replaced(lambda url, **how: (406, b"<x/>", {}, url)), self.assertRaises(SystemExit) as stop:
            self.search("havenwet")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)
