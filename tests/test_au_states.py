"""Laws of Queensland and Tasmania in the XML of their sites, on small invented acts: what a section said on each date, and what stops a wrong answer."""
from __future__ import annotations

import json
import unittest
from unittest import mock

from fazan import au_states, au_states_xml
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.au_states import LIMITS
from fazan.passages import RULES
from tests.country import CountryCase

OLD = "The keeper of a jetty must light one lantern for every forty metres of the jetty."
NEW = "The keeper of a jetty must light one lantern for every twenty metres of the jetty."
RULE = "Section 7 as amended applies only to a jetty built after the commencement of this section."
OTHER = "Section 12 as amended applies only to boats that arrive after the commencement of this section."
NOTHING = "E3705-AS: The present operation failed.\ncaused by\nE6489-CS: Present request for 1 records starting at 1 is out of range. (The result set 'link' contains 0 records.)"


def told(value: str) -> dict[str, str]:
    return {"__type__": "UniString", "__value__": value}


class States(CountryCase):
    module = au_states
    year = "2010"
    broken: tuple[str, ...] = ()  # addresses that hold one of these answer with HTTP 500

    @property
    def number(self) -> str:
        return self.act.partition("/")[2]

    @property
    def root(self) -> str:
        return f"https://{au_states_xml.SITES[self.place].host}/"

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        status, body, headers, address = super().get(url, **how)
        if any(part in address for part in self.broken):
            return 500, b"The server is busy", headers, address
        if status == 404 and "/projectdata" in address:
            return (200, b'{"totalCount": {"__type__": "Integer", "__value__": 0}}', headers, address) if "Title=" in address else (500, NOTHING.encode(), headers, address)
        return status, body, headers, address

    def contents(self, *versions: tuple[str, str | None], status: str = "inforce/current/", number: str = "", **facts: object) -> None:
        number = number or self.number
        rows = [{"print.type": told("act.reprint"), "first.valid.date": a, **({"end.valid.date": b} if b else {})} for a, b in versions]
        record = {"id": told(number), "title": told("Jetties Act 2010"), "repealed": told("N"), "version.info": [{"print.type": told("act.new")}, *rows], **facts}
        self.site[f"{self.root}projectdata?ds={au_states_xml.SITES[self.place].contents}&expression=view/html/{status}{number}&subset=search"] = json.dumps(record).encode()

    def titles(self, *rows: tuple[str, str], words: str, repealed: bool = False) -> None:
        """An answer of the index of titles: a single row comes without a list around it."""
        found = [{"id": told(number), "title": told(title)} for number, title in rows]
        for call in self.index(words, repealed):
            self.site[call] = json.dumps({"data": found[0] if len(found) == 1 else found, "totalCount": {"__value__": len(found)}}).encode()

    def index(self, words: str, repealed: bool) -> list[str]:
        asked: list[str] = []
        with mock.patch.object(au_states, "cached_get", lambda url, **how: (asked.append(url + "?" + "&".join(f"{k}={v}" for k, v in how["params"].items())), (200, b'{"totalCount": 0}', {}, url))[1]):
            for limit in (30, 40):
                au_states_xml._titles(self.place, words.split(), limit, repealed=repealed)
        return asked

    def stops(self, code: int, call: object, *args: str, **how: str) -> str:
        with self.assertRaises(SystemExit) as stop, mock.patch.object(au_states, "die", side_effect=au_states.die) as one, mock.patch.object(au_states_xml, "die", side_effect=au_states_xml.die) as two:
            call(*args, **how)  # type: ignore[operator]
        said = str(one.call_args or two.call_args)
        self.assertEqual(stop.exception.code, code, said)
        return said

    def gaps(self, record: dict[str, object]) -> str:
        """The open points besides the fixed one."""
        self.assertIn(LIMITS, record["gaps"])
        return " ".join(g for g in record["gaps"] if g != LIMITS)

    def rest(self, record: dict[str, object], rule: str = RULE) -> str:
        file = self.file(record)
        return (f'"{rule}" [rule]({file}#rule). ' if rule else "") + " ".join(f"This was not looked into [open point]({file}#{gap_id(g)})." for g in record["gaps"])


# -- Queensland


def clause(number: str, title: str, *words: str, note: str = "", state: str = "", kind: str = "other") -> str:
    subs = "".join(f'<subclause provision.type="other"><no>({n})</no><block><txt break.before="0">{w}</txt></block></subclause>' for n, w in enumerate(words, 1)) if len(words) > 1 else "".join(f"<block><txt>{w}</txt></block>" for w in words)
    held = subs if state != "repealed" else "<repealed><repealedtxt/></repealed>"
    return f'<clause id="sec.{number}" {f"""status="{state}" """ if state else ""}provision.type="{kind}"><no>{number}</no><heading>{title}</heading>{held}{f"<historynote><txt>{note}</txt></historynote>" if note else ""}</clause>'


def by(number: str, year: str = "2023", section: str = "4") -> str:
    act = f"act-{year}-{int(number):03d}"
    return f'<b>s 7</b> amd <legref type="act" target.doc.id="{act}">{year} No.&#160;{number}</legref> <legref type="act" refid="sec.{section}" target.doc.id="{act}">s&#160;{section}</legref>'


def part(number: str, title: str, *inside: str, note: str = "", tag: str = "part") -> str:
    return f'<{tag}><no>{number}</no><heading>{title}</heading>{f"<historynote><txt>{note}</txt></historynote>" if note else ""}{"".join(inside)}</{tag}>'


def queensland(start: str, *body: str, number: str = "act-2010-044", title: str = "Jetties Act 2010", state: str = "allinforce", cover: str = "", schedules: str = "", made: str = "2010-03-01") -> bytes:
    begins = f'first.valid.date="{start}T00:00:00+10:00" ' if start else ""
    return (
        f'<?xml version="1.0" encoding="utf-8"?><!DOCTYPE act PUBLIC "-//OQPC//DTD QuILLS Act//EN" "Act.dtd"><act title="{title}" {begins}in.force="{state}" assent.date="{made}T00:00:00+10:00" id="{number}">'
        f'<coverdata>{cover}</coverdata><wrapper><front><shorttitle>{title}</shorttitle><longtitle><block><txt>An Act about jetties</txt></block></longtitle></front><body>{"".join(body)}</body>{f"<schedules>{schedules}</schedules>" if schedules else ""}</wrapper></act>'
    ).encode()


TRANSITIONAL = part("Part 9", 'Transitional provisions for <legref type="act" target.doc.id="act-2023-050">Jetties Amendment Act 2023</legref>', clause("90", "Lanterns", RULE), clause("91", "Boats", OTHER), note=by("50"))


class Queensland(States):
    place = "au-qld"
    act = "au-qld/act-2010-044"
    article = "7"

    def setUp(self) -> None:
        super().setUp()
        self.contents(("2010-07-01", "2010-07-01"), ("2010-07-01", "2023-06-01"), ("2023-06-01", None))
        self.text("2010-07-01", clause("7", "Lanterns", OLD))
        self.text("2023-06-01", clause("7", "Lanterns", NEW, note=by("50")), TRANSITIONAL)
        self.site[f"{self.root}view/xml/asmade/act-2023-050"] = queensland(
            "", clause("2", "Commencement", "This Act commences on 1 June 2023.", kind="commence"),
            clause("4", "Replacement of pt 9, hdg (Transitional provisions)", "Part 9—") , number="act-2023-050", title="Jetties Amendment Act 2023",
        )

    def text(self, start: str, *body: str, **how: str) -> None:
        self.site[f"{self.root}view/xml/inforce/{start}/{self.number}"] = queensland(start, *body, number=self.number, **how)

    def test_two_wordings_and_the_rule_in_the_act_itself(self) -> None:
        record, text = self.compare("2022-01-01", "2024-01-01")
        self.assertEqual((record["decision"], record["article"], record["id"], record["jurisdiction"], record["official"]), ("choose", "Section 7", self.act, "au-qld", True))
        for words in (OLD, NEW, "### 7 — Section 7: Lanterns [text of the act since 20100701]", "[text of the act since 20230601]", "This Act commences on 1 June 2023."):
            self.assertIn(words, text)
        rules = text.partition(RULES)[2]
        self.assertIn(RULE, rules)
        self.assertNotIn(OTHER, rules)
        self.assertNotIn("Part 9—", rules, "a provision that only changes a text is no rule")
        self.assertIn("Section 91 (Boats)", self.gaps(record))
        self.assertEqual(record["changing_acts"], [{"id": self.act, "rules": 1}, {"id": "au-qld/act-2023-050", "rules": 0}])

    def test_an_answer_needs_the_words_of_its_day_and_the_rule(self) -> None:
        days = ("2022-01-01", "2024-01-01")
        record, _ = self.compare(*days)
        file, rest = self.file(record), self.rest(record)
        self.assertEqual(self.check(f'It said "{OLD}" [s 7]({file}#day1). {rest}', *days), "passed ")
        self.assertIn("not of 20240101", self.check(f'It said "{OLD}" [s 7]({file}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("forty", "fifty")}" [s 7]({file}#day1). {rest}', *days))

    def test_the_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        record, text = self.run_law("text", self.act, "--article", "s 7(1)", "--as-of", "2022-01-01")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["kind"], record["official"], record["version_or_as_of"]), ("in_force", [], "law", True, "20220101"))
        self.assertIn(OLD, text)
        self.assertIn("State of Queensland", text)
        compared, _ = self.compare("2022-01-01")
        self.assertEqual(self.check(f'It said "{OLD}" [s 7]({self.file(record)}#day1). {self.rest(compared)}', "2022-01-01"), "passed ")

    def test_the_day_of_a_change_has_the_new_words(self) -> None:
        for day, words in (("2023-05-31", OLD), ("2023-06-01", NEW)):
            self.assertIn(words, self.run_law("text", self.act, "--article", "7", "--as-of", day)[1], day)

    def test_the_same_words(self) -> None:
        self.text("2023-06-01", clause("7", "Lanterns", OLD))
        self.assertEqual((self.compare("2022-01-01")[0]["decision"]), "same")

    def test_a_section_that_the_site_marks_as_not_started(self) -> None:
        self.text("2010-07-01", clause("7", "Lanterns", OLD, state="uncommenced"), state="partuncommenced")
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "today": "in_force"})
        self.assertNotIn(OLD, text)
        self.assertEqual(self.run_law("text", self.act, "--as-of", "2022-01-01")[1].count(OLD), 0)
        self.text("2023-06-01", clause("7", "Lanterns", OLD))
        self.assertNotIn("does not name the law", self.gaps(self.compare("2022-01-01")[0]), "the start of the act itself")

    def test_a_part_that_has_not_started_hides_its_sections_and_a_subsection_is_a_note(self) -> None:
        self.text("2010-07-01", f'<part status="uncommenced"><no>Part 1</no><heading>Lights</heading>{clause("7", "Lanterns", OLD)}</part>', state="partuncommenced")
        self.assertEqual(self.compare("2022-01-01")[0]["act_status"]["day1"], "not_yet_in_force")
        two = clause("7", "Lanterns", OLD, "A lantern must be green.").replace('<subclause provision.type="other"><no>(2)', '<subclause status="uncommenced"><no>(2)')
        self.text("2010-07-01", two, state="partuncommenced")
        text = self.run_law("text", self.act, "--article", "7", "--as-of", "2022-01-01")[1]
        self.assertIn(f"(1) {OLD}", text)
        self.assertIn("note, not law] not in force yet, so left out above: (2)A lantern must be green.", text)

    def test_a_state_of_the_act_that_is_not_known_here_blocks(self) -> None:
        self.text("2010-07-01", clause("7", "Lanterns", OLD), state="notinforce")
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertNotIn(OLD, text)

    def test_a_repealed_section(self) -> None:
        self.text("2023-06-01", clause("7", "", note=by("50"), state="repealed"), TRANSITIONAL)
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: the site marks it as repealed", text)
        self.assertIn(RULE, text)

    def test_a_section_inserted_later_and_one_that_is_gone(self) -> None:
        self.text("2010-07-01", clause("7", "Lanterns", OLD), clause("8", "Bells", "A jetty must have a bell."))
        self.text("2023-06-01", clause("7", "Lanterns", OLD), clause("7A", "Colour of lanterns", NEW, note=by("50")))
        record, text = self.compare("2022-01-01", article="7A")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "today": "in_force"})
        self.assertIn("not in the act yet", text)
        record, _ = self.compare("2022-01-01", article="8")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("does not name the law that did it", self.gaps(record))

    def test_an_old_version_that_is_a_converted_pdf_blocks(self) -> None:
        page = f'<html xmlns="http://www.w3.org/1999/xhtml" id="Act-2010-044" first.valid.date="2010-07-01"><body><span>{OLD}</span></body></html>'
        self.site[f"{self.root}view/xml/inforce/2010-07-01/{self.number}"] = page.encode()
        record, text = self.compare("2022-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("converted PDF", self.gaps(record))
        self.assertNotIn(OLD, text)
        self.assertIn("converted PDF", self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "7", "--as-of", "2022-01-01"))

    def test_a_note_on_modifications_is_an_open_point(self) -> None:
        cover = "<statusrecord><heading>Reprint note</heading><block><txt>The Storm Act 2020 modified this legislation until 30 April 2022.</txt></block></statusrecord>"
        self.text("2010-07-01", clause("7", "Lanterns", OLD), cover=cover)
        self.assertIn("The Storm Act 2020 modified this legislation", self.gaps(self.compare("2022-01-01")[0]))

    def test_an_empty_note_is_no_open_point(self) -> None:
        self.text("2010-07-01", clause("7", "Lanterns", OLD), cover="<statusrecord><heading/></statusrecord>")
        self.assertNotIn("the site says of the version", self.gaps(self.compare("2022-01-01")[0]))

    def test_changes_that_wait_for_their_start_are_only_a_note(self) -> None:
        cover = "<statusrecord><heading>Amendments not yet in force</heading><block><txt>2026 Act No. 24.</txt></block></statusrecord>"
        self.text("2023-06-01", clause("7", "Lanterns", NEW, note=by("50")), TRANSITIONAL, cover=cover)
        record, _ = self.compare("2024-01-01")
        self.assertIn("2026 Act No. 24", " ".join(record["notes"]))
        self.assertNotIn("2026 Act No. 24", self.gaps(record))

    def test_before_the_act_and_before_the_first_text(self) -> None:
        self.assertEqual(self.compare("2009-01-01")[0]["act_status"]["day1"], "not_yet_in_force")
        self.assertEqual(self.compare("2010-02-01")[0]["act_status"]["day1"], "not_yet_in_force")
        record, _ = self.compare("2010-05-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("texts of the site begin on 2010-07-01", self.gaps(record))

    def test_a_hole_between_two_versions_and_two_for_one_day_block(self) -> None:
        for versions in ((("2010-07-01", "2020-01-01"), ("2023-06-01", None)), (("2010-07-01", "2023-06-01"), ("2015-01-01", "2023-06-01"), ("2023-06-01", None))):
            self.contents(*versions)
            record, _ = self.compare("2022-01-01")
            self.assertEqual(record["decision"], "incomplete")
            self.assertIn("no single version", self.gaps(record))

    def test_a_text_of_other_days_than_asked_blocks(self) -> None:
        self.site[f"{self.root}view/xml/inforce/2010-07-01/{self.number}"] = queensland("2023-06-01", clause("7", "Lanterns", NEW))
        self.assertIn("a text of other days", self.gaps(self.compare("2022-01-01")[0]))

    def test_a_repealed_act(self) -> None:
        del self.site[next(a for a in self.site if "inforce/current" in a)]
        self.contents(("2010-07-01", "2023-06-01"), ("2023-06-01", "2023-06-01"), status="repealed/current/", repealed=told("Y"), **{"repeal.date": "2023-06-01T00:00:00"})
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("repealed or expired, from 20230601", text)
        self.assertIn("does not say here which act ended it", self.gaps(record))

    def test_a_code_in_the_schedule(self) -> None:
        code = part("Schedule 1", "The Jetties Code", part("Part 1", "Crimes", clause("7", "Meaning of jetty", "A jetty is a place where boats land."), clause("302", "Arson", "A person who burns a jetty commits a crime.")), tag="schedule")
        for start in ("2010-07-01", "2023-06-01"):
            self.text(start, clause("7", "Lanterns", OLD), schedules=code)
        record, _ = self.compare("2022-01-01", article="302")
        self.assertEqual((record["decision"], record["article"]), ("same", "Schedule 1, provision 302"))
        record, text = self.compare("2022-01-01")
        self.assertIn(OLD, text)
        self.assertIn("The code in its schedule has that number too: Schedule 1, provision 7", self.gaps(record))
        self.assertIn("where boats land", self.run_law("text", self.act, "--article", "Schedule 1 section 7")[1])
        self.assertIn("burns a jetty", self.run_law("text", self.act, "--article", "Schedule 1")[1])

    def test_a_number_that_the_act_has_twice(self) -> None:
        self.text("2023-06-01", clause("7", "Lanterns", NEW), clause("7", "Bells", "A jetty must have a bell."))
        record, text = self.compare("2024-01-01")
        self.assertIn("2 provisions with the number Section 7", self.gaps(record))
        self.assertIn("### 7-no-2 — Section 7: Bells", text)

    def test_lists_tables_and_penalties(self) -> None:
        inside = (
            '<block><txt>A keeper must have—</txt><list><li><no>(a)</no><block><txt>a rope; or</txt></block></li></list></block><penalty><block><txt>Maximum penalty—5 penalty units.</txt></block></penalty>'
            "<table><tgroup><tbody><row><entry><block><txt>Rope</txt></block></entry><entry><block><txt>10 m<sup>2</sup></txt></block></entry></row></tbody></tgroup></table><graphic/>"
        )
        self.text("2023-06-01", f"<clause><no>7</no><heading>Ropes</heading>{inside}</clause>")
        text = self.run_law("text", self.act, "--article", "7")[1]
        self.assertIn("A keeper must have—\n(a) a rope; or\nMaximum penalty—5 penalty units.\nRope | 10 m^2\n[IMAGE without a description: see the page]", text)

    def test_the_site_fails_or_has_no_such_act(self) -> None:
        self.assertIn("no Section 99", self.stops(EXIT_NOT_FOUND, self.compare, "2022-01-01", article="99"))
        self.assertIn("has no act-2010-999", self.stops(EXIT_NOT_FOUND, self.compare, "2022-01-01", act="au-qld/act-2010-999"))
        self.contents(status="asmade/", number="act-2023-050")
        self.assertIn("only as it was made", self.stops(EXIT_UPSTREAM, self.compare, "2022-01-01", act="au-qld/act-2023-050"))
        self.stops(EXIT_USAGE, self.compare, "2099-01-01")
        self.site[f"{self.root}view/xml/inforce/2010-07-01/{self.number}"] = b"<!doctype html><title>Loading"
        self.stops(EXIT_UPSTREAM, self.compare, "2022-01-01")
        self.broken = ("projectdata",)
        self.stops(EXIT_UPSTREAM, self.compare, "2022-01-01")

    def test_a_page_that_asks_for_a_human_is_not_an_answer(self) -> None:
        for address in [a for a in self.site if "projectdata" in a]:
            self.site[address] = b"<HTML><HEAD><TITLE>Loading</TITLE></HEAD><BODY>Loading</BODY></HTML>"
        self.assertIn("that check is yours to make", self.stops(EXIT_UPSTREAM, self.compare, "2022-01-01"))

    def test_an_amending_act_that_cannot_be_read(self) -> None:
        del self.site[f"{self.root}view/xml/asmade/act-2023-050"]
        self.assertEqual(self.compare("2022-01-01")[0]["decision"], "choose", "the rules on its change stand in the act itself")
        self.text("2023-06-01", clause("7", "Lanterns", NEW, note=by("50")))
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("act-2023-050 changed this provision", self.gaps(record))

    def test_search(self) -> None:
        self.titles(("sl-2011-0012", "Jetties Regulation 2011"), ("Act-2010-044", "Jetties Act 2010"), words="jetties boats")
        self.assertEqual([r["id"] for r in self.search("jetties and boats")], [self.act, "au-qld/sl-2011-0012"], "acts first, and `and` is no word of its search language")
        self.titles(("act-1990-001", "Wharves Act 1990"), words="wharves", repealed=True)
        self.assertEqual([r["title"] for r in self.search("wharves")], ["Wharves Act 1990 (not in force: repealed)"])
        self.stops(EXIT_NOT_FOUND, self.search, "zebra")
        self.stops(EXIT_USAGE, self.search, "and")

    def test_numbers_and_addresses(self) -> None:
        for said in ("au-qld/act-2010-044", "AU-QLD/Act-2010-044", "https://www.legislation.qld.gov.au/view/html/inforce/current/act-2010-044", "https://www.legislation.qld.gov.au/view/whole/html/inforce/2022-01-01/act-2010-044/lh"):
            self.assertEqual(recognise(said).id, self.act)
        self.assertIsNone(recognise("act-2010-044"))
        record, text = self.run_law("text", "https://www.legislation.qld.gov.au/view/html/inforce/2022-01-01/act-2010-044#sec.7")
        self.assertEqual((record["article"], record["version_or_as_of"]), ("Section 7", "20220101"))
        self.assertIn(OLD, text)


# -- Tasmania


def section(number: str, title: str, words: str, *notes: str, omitted: str = "NOOMIT", kind: str = "OTHER") -> str:
    return f'<SECTION OMITTED="{omitted}" SECNO="{number}" TYPE="{kind}"><HEADNOTE>{title}</HEADNOTE>{"".join(notes)}<SUBSECTION OMITTED="{omitted}" SUBSECNO="1"><TEXT>{words}</TEXT></SUBSECTION></SECTION>'


def affected(number: str, year: str, start: str) -> str:
    return f'<HOWAFFECTED YEAR="{year}" ACTNO="{number}" APPLYTIME="{start}000000"><FRAGSPEC>Section 7</FRAGSPEC><TEXT>Amended by No. {number} of {year}, s. 4</TEXT></HOWAFFECTED>'


def tasmania(start: str, *body: str, number: str = "act-2010-004", title: str = "Jetties Act 2010", made: str = "2010-03-01", tail: str = "") -> bytes:
    begins = f'FIRST.VALID.DATE="{start}" ' if start else ""
    return f'<!DOCTYPE ACT SYSTEM "act.dtd"[]><ACT ID="{number}" {begins}ASSENT.DATE="{made}" TITLE="{title}"><FRONT><TITLE>{title}</TITLE><LONGTITLE><TEXT>An Act about jetties</TEXT></LONGTITLE></FRONT><BODY>{"".join(body)}</BODY><TAIL>{tail}</TAIL></ACT>'.encode()


START = section("2", "Commencement", "This Act commences on a day to be proclaimed.", kind="COMMENCE")


class Tasmania(States):
    place = "au-tas"
    act = "au-tas/act-2010-004"
    article = "7"

    def setUp(self) -> None:
        super().setUp()
        self.contents(("2010-07-01", "2023-06-01"), ("2023-06-01", "9999-11-02"), ("9999-11-02", "9999-11-02"))
        self.text("2010-07-01", START, section("7", "Lanterns", OLD))
        self.text("2023-06-01", START, section("7", "Lanterns", NEW, affected("50", "2023", "20230601")), section("30", "Transitional provision for lanterns", RULE, affected("50", "2023", "20230601")))
        self.site[f"{self.root}view/xml/asmade/act-2023-050"] = tasmania("", section("2", "Commencement", "This Act commences on 1 June 2023.", kind="COMMENCE"), section("9", "Repeal of Act", "This Act is repealed.", kind="TRANSITION"), number="act-2023-050", title="Jetties Amendment Act 2023")

    def text(self, start: str, *body: str, **how: str) -> None:
        self.site[f"{self.root}view/xml/inforce/{start}/{self.number}"] = tasmania(start, *body, **how)

    def proclaimed(self, words: str = 'fix <DATE DAY="1" MONTH="JULY" YEAR="2010" HOUR="H00"/> as the day on which that Act commences.') -> None:
        self.titles(("sr-2010-020", "Proclamation under the Jetties Act 2010"), ("sr-2010-021", "Proclamation under the Jetties Amendment Act 2010"), words="Proclamation Jetties Act 2010")
        self.site[f"{self.root}view/xml/inforce/current/sr-2010-020"] = f'<GOVMINRULES ID="sr-2010-020" FIRST.VALID.DATE="2010-06-20"><FRONT><OPENINGWORDS><TEXT>I, the Governor, {words}</TEXT></OPENINGWORDS></FRONT><TAIL/></GOVMINRULES>'.encode()

    def test_two_wordings_and_the_rule_of_the_change(self) -> None:
        days = ("2022-01-01", "2024-01-01")
        record, text = self.compare(*days)
        self.assertEqual((record["decision"], record["jurisdiction"], record["rules_found"]), ("choose", "au-tas", 1))
        self.assertIn(RULE, text.partition(RULES)[2])
        self.assertIn("Amended by No. 50 of 2023, s. 4, applied from 2023-06-01", text)
        self.assertIn("no day of its start yet", " ".join(record["notes"]))
        self.assertEqual(self.gaps(record), "")
        file, rest = self.file(record), self.rest(record)
        self.assertEqual(self.check(f'It said "{OLD}" [s 7]({file}#day1). {rest}', *days), "passed ")
        self.assertIn("not of 20240101", self.check(f'It said "{OLD}" [s 7]({file}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("forty", "fifty")}" [s 7]({file}#day1). {rest}', *days))

    def test_the_site_does_not_mark_what_has_not_started(self) -> None:
        """In the first two years nothing is shown, up to ten it is an open point, and a proclamation for the whole act settles both."""
        record, text = self.compare("2011-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertNotIn(OLD, text)
        self.assertIn("day to be proclaimed", text)
        self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "7", "--as-of", "2011-01-01")
        record, _ = self.compare("2015-01-01")
        self.assertEqual(record["act_status"]["day1"], "in_force")
        self.assertIn("does not mark sections that have not started", self.gaps(record))
        self.proclaimed()
        record, text = self.compare("2011-01-01", "2010-05-01")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("in_force", "not_yet_in_force"))
        self.assertIn("the act started on 20100701", text)
        self.assertNotIn("does not mark", self.gaps(record))

    def test_a_proclamation_for_a_part_of_the_act_settles_nothing(self) -> None:
        self.proclaimed('fix <DATE DAY="1" MONTH="JULY" YEAR="2010"/> as the day on which Part 2 of that Act commences.')
        record, text = self.compare("2011-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("fix 1 July 2010 as the day on which Part 2", text, "the date stands in the attributes only")

    def test_a_search_that_fails_leaves_the_start_open(self) -> None:
        self.broken = ("Title=",)
        self.assertEqual(self.compare("2011-01-01")[0]["decision"], "incomplete")

    def test_an_act_that_names_the_day_of_its_start(self) -> None:
        for words in ("This Act commences on 1 July 2010.", "This Act commences on the day on which this Act receives the Royal Assent."):
            for start in ("2010-07-01", "2023-06-01"):
                self.text(start, section("2", "Commencement", words, kind="COMMENCE"), section("7", "Lanterns", OLD))
            self.assertEqual(self.compare("2011-01-01")[0]["decision"], "same", words)

    def test_omitted_provisions_and_the_signs_of_the_file(self) -> None:
        inside = (
            '<SUBSECTION SUBSECNO="1" OMITTED="NOOMIT"><TEXT>The words <QUOTE>old jetty</QUOTE>&#160;&#150;</TEXT><PARAGRAPH PARANO="a" OMITTED="NOOMIT"><TEXT>mean a pier; and</TEXT></PARAGRAPH></SUBSECTION>'
            '<SUBSECTION SUBSECNO="2" OMITTED="YESOMIT"><HOWAFFECTED YEAR="2023" ACTNO="50"><TEXT>Omitted by No. 50 of 2023</TEXT></HOWAFFECTED><TEXT/></SUBSECTION>'
            '<DEFINITION><DEFINEDTERM>keeper</DEFINEDTERM><TEXT> means a person;</TEXT></DEFINITION><PENALTY><TEXT>Fine not exceeding 5 penalty units.</TEXT></PENALTY>'
        )
        self.text("2023-06-01", f'<SECTION SECNO="7" OMITTED="NOOMIT"><HEADNOTE>Words</HEADNOTE>{inside}</SECTION>', section("8", "", "", affected("50", "2023", "20230601"), omitted="YESOMIT"))
        text = self.run_law("text", self.act, "--article", "7")[1]
        self.assertIn('(1) The words "old jetty" –\n(a) mean a pier; and\nkeeper means a person;\nPenalty: Fine not exceeding 5 penalty units.\n> [legislation.tas.gov.au note, not law] Omitted by No. 50 of 2023', text)
        self.assertEqual(self.compare("2024-01-01", article="8")[0]["act_status"]["day1"], "not_in_force")


if __name__ == "__main__":
    unittest.main()
