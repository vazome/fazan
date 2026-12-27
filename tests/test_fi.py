"""Finnish law from Finlex, on a small invented act: what a provision said on each date, and what stops a wrong answer."""
from __future__ import annotations

import contextlib
import io
import json
from unittest import mock
import unittest

from fazan import fi, finlex, law, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from tests.country import CountryCase

OLD = "Satamamaksu on enintään neljäkymmentä euroa jokaiselta yöltä."
NEW = "Satamamaksu on enintään kuusikymmentä euroa jokaiselta yöltä."
RULE = "Ennen tämän lain voimaantuloa saapuneeseen veneeseen sovelletaan 2 luvun 1 §:ää sellaisena kuin se oli tämän lain voimaan tullessa."
AKN = 'xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0" xmlns:finlex="http://data.finlex.fi/schema/finlex"'
AKN_ACT = "/akn/fi/act"


def by(num: int) -> str:
    return f' finlex:originalVersion="@{num}"' if num else ""


def sub(eid: str, words: str, num: int = 0, tag: str = "subsection", no: str = "") -> str:
    return f'<{tag} eId="{eid}{f"v{num}" if num else ""}"{by(num)}>{f"<num>{no}</num>" if no else ""}<content><p>{words}</p></content></{tag}>'


def sec(eid: str, no: str, title: str, *parts: str, num: int = 0) -> str:
    head = f"<heading>{title}</heading>" if title else ""
    return f'<section eId="{eid}{f"v{num}" if num else ""}"{by(num)}><num>{no} §</num>{head}{"".join(parts)}</section>'


def remark(words: str) -> str:
    return f'<hcontainer name="noteAuthorial"><content><p>{words}</p></content></hcontainer>'


def chapter(no: str, *parts: str, num: int = 0) -> str:
    return f'<chapter eId="chp_{no.replace(" ", "")}{f"v{num}" if num else ""}"{by(num)}><num>{no} luku</num><heading>Luku {no}</heading>{"".join(parts)}</chapter>'


def entry(num: int, *lines: str) -> str:
    return f'<hcontainer eId="entryIntoForce_{num}" name="entryIntoForce"><heading>1.2.{num // 10000}/{num % 10000}:</heading><content>{"".join(f"<p>{x}</p>" for x in (*lines, "HE 1/2019, TyVM 2/2019, EV 3/2019"))}</content></hcontainer>'


def change(num: int, *days: str, says: str = "muutt. 2 luvun 1 §:ää", ends: str = "") -> str:
    told = "".join(f'<finlex:dateEntryIntoForce date="{d}"/>' for d in days) + (f'<finlex:dateInForceEnd date="{ends}"/>' if ends else "")
    return f'<finlex:statuteReference><finlex:ref href="{AKN_ACT}/statute/{num // 10000}/{num % 10000}">x</finlex:ref><finlex:inForce>{told}</finlex:inForce><finlex:noteEditorial>{says}</finlex:noteEditorial></finlex:statuteReference>'


FIRST = chapter("1", sec("chp_1__sec_1", "1", "Soveltamisala", sub("chp_1__sec_1__subsec_1", "Tätä lakia sovelletaan satamiin.")))
START = chapter("9", sec("chp_9__sec_1", "1", "Voimaantulo", sub("chp_9__sec_1__subsec_1", "Tämä laki tulee voimaan 1 päivänä toukokuuta 2010.")))
E2019 = entry(20190127, "Tämä laki tulee voimaan 1 päivänä heinäkuuta 2019.", RULE)
TWO = [sub("chp_2__sec_1__subsec_1", NEW, 20190127), remark("L:lla <ref>127/2019</ref> muutettu 1 momentti tulee voimaan 1.7.2019. Aiempi sanamuoto kuuluu:"), sub("chp_2__sec_1__subsec_1", OLD)]


def price(*parts: str, num: int = 0) -> str:
    return sec("chp_2__sec_1", "1", "Satamamaksu", *(parts or TWO), num=num)


class Finnish(CountryCase):
    module = fi
    act, article = "fi/2010/300", "2:1"

    def setUp(self) -> None:
        super().setUp()
        self.changes = [change(20190127, "2019-07-01")]
        self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW, 20190127))), START, latest=True)
        self.put(20100300, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", OLD))), START)
        self.newer()

    # -- the invented site

    def document(self, num: int, *body: str, changes: list[str] | None = None, start: str = "2010-05-01", end: str = "", force: str = "", entries: str = E2019, act: str = "2010/300", title: str = "Satamalaki", said: str = "") -> str:
        ends = f'<finlex:dateInForceEnd date="{end}"/>' if end else ""
        begins = f'<finlex:dateEntryIntoForce date="{start}"/>' if start else ""
        return f"""<akomaNtoso {AKN}><act><meta><identification><FRBRWork><FRBRuri value="{AKN_ACT}/statute-consolidated/{act}"/><FRBRdate date="2010-03-01" name="dateIssued"/></FRBRWork>
            <FRBRExpression><FRBRuri value="{AKN_ACT}/statute-consolidated/{act}/fin@{num}"/><FRBRversionNumber value="20180050"/></FRBRExpression></identification>
            <proprietary><finlex:isInForce value="{'false' if end else 'true'}"/><finlex:inForce>{begins}{ends}{f'<finlex:noteEditorial>{force}</finlex:noteEditorial>' if force else ''}</finlex:inForce>
            <finlex:amendedBy>{''.join(self.changes if changes is None else changes)}</finlex:amendedBy></proprietary></meta><preface><p><docNumber>x</docNumber><docTitle>{title}</docTitle></p>{said}</preface>
            <body><hcontainer name="statuteProvisionsWrapper">{''.join(body)}</hcontainer><hcontainer name="amendmentEntryIntoForceAndApplianceProvisions">{entries}</hcontainer></body></act></akomaNtoso>"""

    def put(self, num: int, *body: str, latest: bool = False, **how: object) -> None:
        for name in (str(num), *(("latest",) if latest else ())):
            self.site[f"{fi.API}statute-consolidated/2010/300/fin@{name}"] = self.document(num, *body, **how).encode()

    def versions(self, after: int, *nums: int) -> None:
        """The list of versions from one number on, with those of the Swedish text behind them."""
        rows = [{"akn_uri": f"https://x{AKN_ACT}/statute-consolidated/2010/300/{lang}@{n}"} for lang in ("fin", "swe") for n in nums]
        self.site[f"{fi.API}statute-consolidated/list?format=json&limit=10&startYear=2010&endYear=2010&documentNumber=300&lastSeen={AKN_ACT}/statute-consolidated/2010/300/fin@{after}"] = json.dumps(rows).encode()

    def newer(self, *acts: str, year: int = 2019) -> None:
        """The acts published since that year with these words in the title."""
        rows = [{"akn_uri": f"https://x{AKN_ACT}/statute/{a}/fin@"} for a in acts]
        self.site[f"{fi.API}statute/list?format=json&limit=10&langAndVersion=fin@&startYear={year}&titleContains=satamala"] = json.dumps(rows).encode()
        self.site[f"{fi.API}statute/list?format=json&limit=10&langAndVersion=fin@&startYear={year}&titleContains=Satamala"] = json.dumps(rows).encode()

    def amending(self, act: str, what: str, *lines: str, target: str = "2010/300") -> None:
        self.site[f"{fi.API}statute/{act}/fin@"] = f"""<akomaNtoso {AKN}><act><meta><identification><FRBRWork><FRBRuri value="{AKN_ACT}/statute/{act}"/></FRBRWork></identification><proprietary/></meta>
            <preface><p><docTitle>Laki satamalain muuttamisesta</docTitle></p></preface><preamble><formula><blockContainer><block name="substitutions">muutetaan satamalain (<affectedDocument href="{AKN_ACT}/statute/{target}">x</affectedDocument>) {what} seuraavasti:</block></blockContainer></formula></preamble>
            <body><hcontainer eId="entryIntoForce" name="entryIntoForce"><content>{''.join(f'<p>{x}</p>' for x in lines)}</content></hcontainer></body></act></akomaNtoso>""".encode()

    def stopped(self, *args: str) -> int:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        return stop.exception.code

    def words(self, day: str, article: str = "2:1") -> str:
        return self.run_law("text", self.act, "--article", article, "--as-of", day)[1]

    # -- the wording on each date

    def test_two_wordings_and_the_rule_that_chooses(self) -> None:
        days = ("2018-06-01", "2020-01-01")
        record, saved = self.compare(*days)
        self.assertEqual((record["decision"], record["gaps"], record["article"], record["recent"]), ("choose", [], "2 luku 1 §", ["fi/2019/127"]))
        self.assertIn("### chp_2__sec_1 — 2 luku 1 §: Satamamaksu [in force since 20100501]", saved)
        self.assertIn("### chp_2__sec_1 — 2 luku 1 §: Satamamaksu [in force since 20190701]", saved)
        file = self.file(record)
        rule = f'"{RULE}" [Sääntö]({file}#rule).'
        self.assertEqual(self.check(f'Laissa sanottiin "{OLD}" [2:1]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("not of", self.check(f'Laissa sanottiin "{OLD}" [2:1]({file}#day2). {rule}', *days))
        self.assertIn("not found word for word", self.check(f'Laissa sanottiin "{OLD.replace("neljä", "viisi")}" [2:1]({file}#day1). {rule}', *days))
        self.assertIn("blocked", self.check(f'"HE 1/2019, TyVM 2/2019, EV 3/2019" [HE]({file}#rule). {rule}', *days))

    def test_the_first_day_of_a_change_is_its_own(self) -> None:
        self.assertIn(OLD, self.words("20190630"))
        self.assertIn(NEW, self.words("20190701"))

    def test_a_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        record, saved = self.run_law("text", self.act, "--article", "2 luvun 1 §", "--as-of", "2018-06-01")
        self.assertEqual((record["jurisdiction"], record["official"], record["act_status"], record["unmerged_changes"], record["version_or_as_of"]), ("fi", True, "in_force", [], "20180601"))
        self.assertIn("in Finnish", saved)
        rule = f'"{RULE}" [Sääntö]({self.file(self.compare("2018-06-01")[0])}#rule).'
        quoted = f'Laissa sanottiin "{OLD}" [2:1]({self.file(record)}#day1). {rule}'
        self.assertEqual(self.check(quoted, "2018-06-01"), "passed ")
        self.assertIn("not for 20200101", self.check(quoted, "2020-01-01"))

    def test_an_unchanged_section_is_the_same(self) -> None:
        record, _ = self.compare("2018-06-01", "2020-01-01", article="1:1")
        self.assertEqual((record["decision"], record["gaps"]), ("same", []))

    # -- before, after, not at all

    def test_before_the_act_and_before_its_start(self) -> None:
        record, saved = self.compare("2010-01-01", "2010-04-01")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"], record["decision"]), ("not_published", "not_yet_in_force", "choose"))
        self.assertIn("NOT YET IN FORCE on this date: the act starts 20100501", saved)
        self.assertEqual(record["changing_acts"][0], {"id": self.act, "rules": 1}, "the act's own section on its start")
        self.assertEqual(self.stopped("text", self.act, "--article", "2:1", "--as-of", "20100401"), EXIT_NOT_FOUND)

    def test_an_act_that_ended(self) -> None:
        self.put(20190127, FIRST, chapter("2", price()), START, latest=True, end="2021-12-31", said='<block name="noteAuthorial">Tämä laki on kumottu.</block>')
        record, saved = self.compare("2021-12-31", "2022-01-01")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("in_force", "not_in_force"))
        self.assertIn("NOT IN FORCE on this date: the last day of the act was 20211231", saved)
        self.assertIn("Tämä laki on kumottu.", " ".join(record["notes"]))
        self.assertEqual(self.stopped("text", self.act, "--as-of", "20220101"), EXIT_NOT_FOUND)

    def test_a_repealed_section(self) -> None:
        gone = '<section eId="chp_2__sec_1v20190127" finlex:originalVersion="@20190127"><num>1 §</num><content><p>1 § on kumottu L:lla <ref>1.2.2019/127</ref>.</p></content></section>'
        self.put(20190127, FIRST, chapter("2", gone), START, latest=True)
        record, saved = self.compare("2018-06-01", "2020-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("[NOT IN FORCE on this date: repealed from 20190701]", saved)
        self.assertIn("> [Finlex note, not law] 1 § on kumottu", saved)

    def test_a_repealed_part_does_not_end_what_it_stands_in(self) -> None:
        """The words "1 momentti on kumottu" stand at the head of a section of which the rest holds."""
        first = '<subsection eId="chp_2__sec_1__subsec_1v20190127" finlex:originalVersion="@20190127"><content><p><i>1 momentti on kumottu L:lla 1.2.2019/127.</i></p></content></subsection>'
        self.put(20190127, FIRST, chapter("2", sec("chp_2__sec_1", "1", "", first, sub("chp_2__sec_1__subsec_2", OLD))), START, latest=True)
        saved = self.words("20200101")
        self.assertIn("### chp_2__sec_1 — 2 luku 1 § [in force since 20190701]\n" + OLD, saved)
        self.assertIn("> [Finlex note, not law] 1 momentti on kumottu", saved)

    def test_a_section_inserted_later(self) -> None:
        added = sec("chp_2__sec_1a", "1 a", "Hinnat", sub("chp_2__sec_1a__subsec_1", "Hinnat ovat esillä laiturilla."), num=20190127)
        self.put(20190127, FIRST, chapter("2", price(), added), START, latest=True)
        record, saved = self.compare("2018-06-01", "2020-01-01", article="2:1a")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "in_force"})
        self.assertIn("[NOT YET IN FORCE on this date: starts 20190701]", saved)

    def test_a_repealed_chapter_keeps_no_sections(self) -> None:
        self.put(20190127, FIRST, '<chapter eId="chp_2v20190127" finlex:originalVersion="@20190127"><num>2 luku</num><content><p>2 luku on kumottu L:lla 1.2.2019/127.</p></content></chapter>', START, latest=True)
        record, saved = self.compare("2018-06-01", "2020-01-01")
        self.assertEqual(record["act_status"]["day2"], "not_in_force")
        self.assertIn("repealed from 20190701", saved)
        self.assertEqual(self.stopped("text", self.act, "--article", "2:1"), EXIT_NOT_FOUND)
        self.assertIn("name a day on which it was in force", self.err("text", self.act, "--article", "2:1"))

    def err(self, *args: str) -> str:
        """What a command that stops says."""
        out = io.StringIO()
        with mock.patch("sys.argv", ["law", "fi", *args]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), self.assertRaises(SystemExit):
            law.main()
        return out.getvalue()

    def test_what_does_not_exist_and_what_fails(self) -> None:
        self.assertEqual(self.stopped("text", self.act, "--article", "2:77"), EXIT_NOT_FOUND)
        self.assertEqual(self.stopped("text", "fi/2010/999"), EXIT_NOT_FOUND)
        self.assertIn("fi/1889/39-001", self.err("text", "fi/1889/39"))
        self.assertEqual(self.stopped("text", self.act, "--article", "1"), EXIT_USAGE, "each chapter has a section 1")
        self.assertIn('"1:1", "2:1", "9:1"', self.err("text", self.act, "--article", "1"))
        address = f"{fi.API}statute-consolidated/2010/300/fin@latest"
        whole = self.site[address]
        for broken in (whole[:900], b"<html>maintenance</html>", b"", whole.replace(b"consolidated/2010/300", b"consolidated/2010/301")):
            self.site[address] = broken
            self.assertEqual(self.stopped("text", self.act), EXIT_UPSTREAM)
        self.site[address] = whole
        with mock.patch.object(fi, "cached_get", lambda url, **how: (503, b"", {RETRIEVED_AT: ""}, url)):
            self.assertEqual(self.stopped("text", self.act), EXIT_UPSTREAM)

    # -- the traps of the source

    def test_a_version_holds_the_words_that_had_not_begun(self) -> None:
        """An act with a later number began earlier, so its version holds both wordings, the later one first."""
        self.changes.append(change(20190200, "2019-04-01", says="muutt. 1 luvun 1 §:ää"))
        self.newer()
        for num in (20190127, 20190200):
            self.put(num, FIRST, chapter("2", price()), START, latest=num == 20190200)
        record, saved = self.compare("2019-05-01", "2019-08-01")
        old, new = (part.partition("\n\n")[2] for part in [saved.partition(passages.RULES)[0].split(passages.SECTION)[n] for n in (1, -1)])
        self.assertTrue(OLD in old and NEW not in old and NEW in new and OLD not in new, saved)
        self.assertEqual(record["gaps"], [])

    def test_the_later_words_without_the_note_are_not_the_words_of_the_day(self) -> None:
        """Finlex takes a note out once the change has begun: then the version before that act is read."""
        self.changes.append(change(20190200, "2019-04-01", says="muutt. 1 luvun 1 §:ää"))
        self.put(20190200, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW, 20190127))), START, latest=True)
        self.assertIn(OLD, self.words("20190501"))
        del self.site[f"{fi.API}statute-consolidated/2010/300/fin@20100300"]
        self.versions(20100299, 20190127, 20190200)
        self.assertEqual(self.stopped("text", self.act, "--article", "2:1", "--as-of", "20190501"), EXIT_UPSTREAM)

    def test_a_change_that_an_older_version_left_out(self) -> None:
        """Finlex put it into the later versions only."""
        self.changes = [change(20150010, "2015-02-01"), change(20180050, "2018-02-01", says="muutt. 1 luvun 1 §"), *self.changes]
        self.put(20180050, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", OLD))), START)
        self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW, 20190127), sub("chp_2__sec_1__subsec_2", "Alennus on viisi euroa.", 20150010))), START, latest=True)
        record, saved = self.compare("2018-06-01")
        self.assertIn("CHECK: the newest version of Finlex holds a change by act 10/2015", saved)
        self.assertEqual((record["decision"], len(record["gaps"])), ("incomplete", 1))
        self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW, 20150010))), START, latest=True)
        record, saved = self.compare("2018-06-01")
        self.assertIn("CHECK: the newest version of Finlex prints other words for this date", saved)
        self.assertIn("marked", self.check(f'Laissa sanottiin "{OLD}" [2:1]({self.file(record)}#day1).', "2018-06-01"))
        gone = '<subsection eId="chp_2__sec_1__subsec_2v20150010" finlex:originalVersion="@20150010"><content><p><i>2 momentti on kumottu L:lla 1.2.2015/10.</i></p></content></subsection>'
        self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW, 20190127), gone)), START, latest=True)
        self.assertEqual(self.compare("2018-06-01")[0]["gaps"], [], "older versions do not always mark what was repealed")

    def test_the_number_of_a_version_is_in_its_address(self) -> None:
        """The field for it names an older act."""
        self.assertEqual(finlex.Document(self.document(20190127, FIRST).encode()).num, 20190127)

    def test_words_that_held_for_a_time(self) -> None:
        passing = remark("1 § on L:lla 127/2019 väliaikaisesti muutetussa muodossaan voimassa 1.7.2019–31.12.2019. Aiempi sanamuoto kuuluu:")
        self.changes = [change(20190127, "2019-07-01", ends="2019-12-31")]
        self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW), num=20190127), passing, price(sub("chp_2__sec_1__subsec_1", OLD))), START, latest=True)
        for day, words in (("20190701", NEW), ("20191231", NEW), ("20200101", OLD)):
            self.assertIn(words, self.words(day), day)
        self.changes = [change(20190127, "2019-07-01")]  # the list gives no end when another part of the act holds on
        for told in (passing, passing.replace("§ on", "§ oli")):
            self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW), num=20190127), told, price(sub("chp_2__sec_1__subsec_1", OLD))), START, latest=True)
            saved = self.words("20200101")
            self.assertTrue(OLD in saved and NEW not in saved and "CHECK" not in saved)
        self.changes = [change(20190127, "2019-07-01", ends="2019-12-31"), change(20200300, "2020-03-01", says="muutt. 1 luvun 1 §")]  # a later version no longer holds the words
        self.newer(year=2020)
        self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW), num=20190127), passing, price(sub("chp_2__sec_1__subsec_1", OLD))), START)
        self.put(20200300, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", OLD))), START, latest=True)
        saved = self.words("20190801")
        self.assertTrue(NEW in saved and "CHECK" not in saved)
        self.changes = [change(20190127, "2019-07-01", ends="2020-06-30")]  # another act made the time longer
        self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW), num=20190127), passing, price(sub("chp_2__sec_1__subsec_1", OLD))), START, latest=True)
        saved = self.words("20200301")
        self.assertIn(NEW, saved)
        self.assertIn("CHECK: the note on act 127/2019 and Finlex's list of changes give different days", saved)

    def test_the_older_words_do_not_always_follow_at_once(self) -> None:
        """A new subsection 2 was put in before the changed one: the two older ones stand together behind."""
        two, three = "Maksu peritään lähtiessä.", "Maksun perii satamavahti."
        note = "L:lla 127/2019 {} momentti tuli voimaan 1.7.2019."
        eid = "chp_2__sec_1__subsec_"
        body = price(
            sub(eid + "1", OLD), sub(eid + "2", two, 20190127), remark(note.format("lisätty 2")), sub(eid + "3", three, 20190127), remark(note.format("muutettu 3") + " Aiempi sanamuoto kuuluu:"),
            sub(eid + "2", "Vanha toinen."), sub(eid + "3", "Vanha kolmas."),
        )
        self.changes.append(change(20190200, "2019-04-01", says="muutt. 1 luvun 1 §:ää"))
        self.put(20190200, FIRST, chapter("2", body), START, latest=True)
        before, after = self.words("20190501"), self.words("20190801")
        self.assertTrue("Vanha toinen." in before and "Vanha kolmas." in before and two not in before and three not in before)
        self.assertTrue("Vanha" not in after.partition("### ")[2] and two in after and three in after)

    def test_older_words_that_only_a_note_holds(self) -> None:
        intro = '<intro eId="chp_2__sec_1__subsec_1__introv20190127" finlex:originalVersion="@20190127"><p>Uusi johdanto:</p></intro>' + remark("L:lla 127/2019 muutettu johdantokappale tulee voimaan 1.7.2019. Aiempi sanamuoto kuuluu: Vanha johdanto:")
        body = price(f'<subsection eId="chp_2__sec_1__subsec_1">{intro}{sub("chp_2__sec_1__subsec_1__para_1", "vene;", tag="paragraph", no="1)")}</subsection>')
        self.changes.append(change(20190200, "2019-04-01", says="muutt. 1 luvun 1 §:ää"))
        self.put(20190200, FIRST, chapter("2", body), START, latest=True)
        self.assertIn("Vanha johdanto:\n1) vene;", self.words("20190501"))
        self.assertIn("Uusi johdanto:\n1) vene;", self.words("20190801"))

    def test_a_repeal_that_begins_later_keeps_the_section(self) -> None:
        gone = '<section eId="chp_2__sec_1v20190127" finlex:originalVersion="@20190127"><num>1 §</num><content><p>1 § on kumottu L:lla 1.2.2019/127, joka tulee voimaan 1.7.2019. Aiempi sanamuoto kuuluu:</p></content></section>'
        self.changes.append(change(20190200, "2019-04-01", says="muutt. 1 luvun 1 §:ää"))
        self.put(20190200, FIRST, chapter("2", gone, price(sub("chp_2__sec_1__subsec_1", OLD))), START, latest=True)
        self.assertIn(OLD, self.words("20190501"))
        self.assertIn("repealed from 20190701", self.words("20190801"))

    def test_an_unknown_note_or_an_unknown_start_is_marked(self) -> None:
        for note, says in (
            ("Momentti tulee voimaan myöhemmin.", "could not be read"),
            ("L:lla 127/2019 muutettu 1 momentti tulee voimaan asetuksella säädettävänä ajankohtana. Aiempi sanamuoto kuuluu:", "different days"),
        ):
            self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW, 20190127), remark(note))), START, latest=True)
            record, saved = self.run_law("text", self.act, "--article", "2:1")
            self.assertIn(says, saved)
            self.assertIn("marked", self.check(f'Laissa sanotaan "{NEW}" [2:1]({self.file(record)}#day1).', "2026-12-25"))
        self.changes = [change(20190127)]
        self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW, 20190127))), START, latest=True, entries="")
        self.assertIn("CHECK: Finlex gives no day for the start of act 127/2019", self.words("20200101"))

    def test_the_start_of_an_act_that_the_list_leaves_out(self) -> None:
        """The act says it itself, also when parts of it start later than the list says."""
        self.changes = [change(20190127)]
        self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW, 20190127))), START, latest=True)
        self.assertIn("[in force since 20190701]", self.words("20200101"))
        self.changes = [change(20190127, "2019-07-01")]
        self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW, 20190127))), START, latest=True, entries=entry(20190127, "Tämä laki tulee voimaan 1 päivänä heinäkuuta 2019. Sen 2 luku tulee kuitenkin voimaan vasta 1 päivänä tammikuuta 2020."))
        self.assertIn("CHECK: Finlex gives no single day for the start of act 127/2019", self.words("20190801"))
        self.assertIn("[in force since 20200101]", self.words("20200101"))

    def test_how_long_an_act_holds_is_not_when_it_starts(self) -> None:
        self.assertEqual(finlex.start_days(["Tämä laki tulee voimaan 1 päivänä huhtikuuta 2020 ja on voimassa 31 päivään joulukuuta 2020."]), ["20200401"])

    def test_a_day_before_the_oldest_version(self) -> None:
        """The oldest version there is shows a provision as it was, when neither a mark nor the list tells of a change."""
        self.changes = [change(20120100, "2012-06-01", says="muutt. 1 luvun 1 §"), change(20160200, "2016-02-01", says="lis. 3 a luku"), change(20190127, "2019-07-01")]
        for num in (20160200, 20190127):
            self.put(num, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", *((NEW, 20190127) if num == 20190127 else (OLD,))))), START, latest=num == 20190127)
        self.versions(20120099, 20160200, 20190127)
        record, saved = self.compare("2013-01-01")
        self.assertIn(OLD, saved)
        self.assertEqual((record["gaps"], record["decision"]), ([], "choose"))
        self.assertTrue(any("no version of its own" in n for n in record["notes"]))
        for says in ("muutt. 2 luvun 1 §:ää", "", "muutt. 2 luvun 1–3 §:ää", "muutt. 2 luku"):  # then the words of 2013 are not known
            self.changes[1] = change(20160200, "2016-02-01", says=says)
            self.put(20190127, FIRST, chapter("2", price(sub("chp_2__sec_1__subsec_1", NEW, 20190127))), START, latest=True)
            record, saved = self.compare("2013-01-01")
            self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"), says)
            self.assertIn("[the words of 2013-01-01 could not be read]", saved)
        self.assertEqual(self.stopped("text", self.act, "--article", "2:1", "--as-of", "20130101"), EXIT_UPSTREAM)

    def test_a_change_for_a_time_that_an_old_version_no_longer_shows(self) -> None:
        self.changes = [change(20120100, "2012-06-01", ends="2013-12-31"), change(20190127, "2019-07-01")]
        self.put(20190127, FIRST, chapter("2", price()), START, latest=True)
        self.versions(20120099, 20190127)
        self.assertEqual(self.compare("2013-01-01")[0]["decision"], "incomplete")

    def test_which_provisions_an_act_changed(self) -> None:
        def touched(says: str, no: str, chapter: str = "7") -> bool | None:
            return finlex.Amendment(20190127, ("20190701",), says=says).touches(finlex.Provision("section", "x", no, chapter))

        says = "muutt. 7 luvun 12 ja 12 a §:ää, 9 luvun 3 a ja 3 b § sekä 13 luvun 3, 7 ja 12 §:ää sekä 8 ja 10 §; lis. 2 luvun 7 a–7 d §"
        self.assertEqual([touched(says, no, c) for no, c in (("12", "7"), ("12 a", "7"), ("3 a", "9"), ("3 a", "7"), ("8", "13"), ("7 b", "2"), ("7 e", "2"), ("12 b", "7"))], [True, True, True, False, True, True, False, False])
        self.assertEqual([touched("muutt. 11 luku", "3", c) for c in ("11", "1")], [True, False])
        self.assertEqual([touched("lis. 11 a luku", "11", c) for c in ("11 a", "11")], [True, False])
        self.assertIs(touched("muutt. L 167/2020 voimaantulosäännöstä", "167"), False)
        self.assertEqual([touched(s, "3") for s in ("", "muutt.", "muutt. II osa", "kumottu, ks. L 1070/2026")], [None, None, None, None])

    def test_a_change_that_is_not_worked_in(self) -> None:
        self.newer("2019/127", "2019/90", "2026/700")
        self.amending("2026/700", "2 luvun 1 §", "Tämä laki tulee voimaan 1 päivänä lokakuuta 2026.")
        record, _ = self.run_law("text", self.act, "--article", "2:1")
        self.assertEqual(len(record["unmerged_changes"]), 1)
        self.assertIn("act 700/2026", record["unmerged_changes"][0])
        self.assertEqual(self.run_law("text", self.act, "--article", "2:1", "--as-of", "20200101")[0]["unmerged_changes"], [], "it had not begun")
        self.assertEqual(self.run_law("text", self.act, "--article", "1:1")[0]["unmerged_changes"], [], "it changes another section")
        self.assertTrue(any("not in the text yet" in g for g in self.compare("2020-01-01")[0]["gaps"]))
        self.amending("2026/700", "2 luvun 1 §", "Tämä laki tulee voimaan 1 päivänä lokakuuta 2027.")
        self.assertTrue(any("changes again: act 700/2026" in n for n in self.compare("2020-01-01")[0]["notes"]))
        self.amending("2026/700", "2 luvun 1 §", "Tämä laki tulee voimaan 1 päivänä lokakuuta 2026.", target="2011/12")
        self.assertEqual(self.run_law("text", self.act, "--article", "2:1")[0]["unmerged_changes"], [], "it changes another act")
        self.newer(*(f"2026/{n}" for n in range(700, 706)))
        self.assertIsNone(self.run_law("text", self.act, "--article", "2:1")[0]["unmerged_changes"])

    def test_a_change_in_force_that_the_text_lacks_makes_the_comparison_incomplete(self) -> None:
        self.assertEqual(self.compare("2020-01-01")[0]["decision"], "same")
        self.newer("2019/127", "2019/90", "2026/700")
        for start, changed, decision in (("2026", "2 luvun 1 §", "incomplete"), ("2027", "2 luvun 1 §", "same"), ("2026", "1 luvun 1 §", "same")):
            self.amending("2026/700", changed, f"Tämä laki tulee voimaan 1 päivänä lokakuuta {start}.")
            record, _ = self.compare("2020-01-01")
            self.assertEqual((record["decision"], len(record["gaps"])), (decision, int(decision != "same")), (start, changed))
            self.assertEqual("an incomplete comparison cannot pass" in self.check(f'Laissa sanotaan "{NEW}" [2:1]({self.file(record)}#day1).', "2020-01-01"), decision != "same")
        self.amending("2026/700", "2 luvun 1 §", "Tämä laki tulee voimaan 1 päivänä lokakuuta 2027.")
        self.assertEqual(self.compare("2020-01-01", "2027-11-01")[0]["decision"], "incomplete", "the last date can be a future one of the case")

    def test_a_subsection_put_in_before_one_that_kept_its_name(self) -> None:
        eid = "chp_2__sec_1__subsec_1"
        self.put(20190127, FIRST, chapter("2", price(sub(eid, "Vahti neuvoo veneilijöitä pyynnöstä maksutta.", 20190127), sub(eid, OLD))), START, latest=True)
        saved = self.words("20200101")
        self.assertTrue("Vahti neuvoo" in saved and OLD in saved and "CHECK" not in saved)
        self.put(20190127, FIRST, chapter("2", price(sub(eid, NEW, 20190127), sub(eid, OLD))), START, latest=True)
        self.assertIn("CHECK: Finlex prints two wordings", self.words("20200101"))

    def test_images_tables_and_annexes(self) -> None:
        annex = '<hcontainer name="attachments"><hcontainer eId="attachment_1" name="attachment"><heading>Liite 1</heading><content><p>Merkit <ref href="#entryIntoForce_20190127">(1.2.2019/127)</ref></p><block name="image"><img src="media/1.gif"/></block><table><tr><td><p>Vene</p></td><td><p>40</p></td></tr></table></content></hcontainer></hcontainer>'
        self.put(20190127, FIRST, chapter("2", price()), START, annex, latest=True)
        saved = self.words("20200101", "liite 1")
        self.assertIn("### attachment_1 — Liite 1 [CHECK: a part is an image and missing here: open the page; in force since 20190701]\nMerkit\n[IMAGE: see the page]\nVene | 40", saved)

    def test_a_whole_act(self) -> None:
        record, saved = self.run_law("text", self.act, "--as-of", "20180601")
        self.assertEqual([p.provision for p in passages.read(saved) if p.heading], ["chp_1__sec_1", "chp_2__sec_1", "chp_9__sec_1"])
        self.assertIn(OLD, saved)
        self.assertEqual((record["article"], record["gaps"], record["unmerged_changes"]), (None, [], []))
        self.assertFalse([p.heading for p in passages.read(saved) if p.unknown_marks])

    # -- numbers and search

    def test_numbers_and_addresses(self) -> None:
        for said in ("fi/2010/300", "https://www.finlex.fi/fi/lainsaadanto/2010/300", "https://www.finlex.fi/sv/lagstiftning/2010/300", "https://data.finlex.fi/eli/sd/2010/300/ajantasa"):
            self.assertEqual((recognise(said).source, recognise(said).id), ("fi", "fi/2010/300"))
        self.assertEqual(recognise("fi/1889/39-001").id, "fi/1889/39-001")
        self.assertEqual(recognise("ukpga/2010/300").source, "uk")
        self.assertEqual(self.run_law("text", "https://www.finlex.fi/fi/lainsaadanto/2010/300#chp_2__sec_1")[0]["article"], "2 luku 1 §")

    def test_how_people_write_a_section(self) -> None:
        for said, meant in (("7:2", ("section", "7", "2")), ("7 luku 2 a §", ("section", "7", "2 a")), ("7 luvun 2 §:n 1 momentti", ("section", "7", "2")), ("27", ("section", "", "27")), ("11 a:3b", ("section", "11 a", "3b")), ("Liite 3.1", ("attachment", "", "3.1")), ("chp_7__sec_2a", ("id", "", "chp_7__sec_2a"))):
            self.assertEqual(fi._asked(said), meant)
        self.assertEqual(self.stopped("text", self.act, "--article", "toinen"), EXIT_USAGE)

    def test_the_words_that_stay_in_the_titles_of_changing_acts(self) -> None:
        for title, stem in (("Satamalaki", "Satamala"), ("Laki asuinhuoneiston vuokrauksesta", "asuinhuoneiston vuokrauksesta"), ("Valtioneuvoston asetus satamista", "satamista"), ("Satama-asetus", "Satama-asetu"), ("Oikeudenkäymiskaari", "Oikeudenkäymiskaar")):
            self.assertEqual(fi._stem(title), stem)

    def test_search(self) -> None:
        def address(text: str, years: str = "startYear=1980", kind: str = "&typeStatute=act&isInForce=true&") -> str:
            return f"{fi.API}statute-consolidated?limit=10&langAndVersion=fin@latest{kind}{years}{'&' if years else ''}titleContains={text}"

        def results(*docs: str) -> bytes:
            return f"<AknXmlList><Results>{''.join(docs)}</Results></AknXmlList>".encode()

        self.site[address("satama")] = results(self.document(20190127, FIRST, act="2009/5", title="Laki satamalain voimaanpanosta"), self.document(20190127, FIRST))
        self.assertEqual([r["id"] for r in self.search("satama")], ["fi/2010/300", "fi/2009/5"])
        for word in ("kuu", "kuu laki", "laki"):
            for years, kind in (("startYear=1980", "&typeStatute=act&isInForce=true&"), ("endYear=1979", "&typeStatute=act&isInForce=true&"), ("", "&")):
                self.site[address(word, years, kind)] = results()
        for asked in ("kuu", "kuu laki"):
            with self.assertRaises(SystemExit) as stop:
                self.search(asked)
            self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)
        self.site[address("satama")] = b"<html>maintenance</html>"
        with self.assertRaises(SystemExit) as stop:
            self.search("satama")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)


if __name__ == "__main__":
    unittest.main()
