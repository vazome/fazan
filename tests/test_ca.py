"""Canadian federal law from the department's files on GitHub, on small invented acts: what a section said on each date, and what stops a wrong answer."""
from __future__ import annotations

import json
import re
import unittest
from unittest import mock

from fazan import ca
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from fazan.applicable import gap_id
from fazan.passages import RULES
from fazan.stored import official
from tests.country import CountryCase

OLD = "A ferry must carry one life jacket for every forty passengers on board."
NEW = "A ferry must carry one life jacket for every twenty passengers on board."
RULE = "Section 4 of the Ferries Act, as it read before that day, applies to a voyage that began before that day."
FIRST_HISTORY = ("R.S., c. F-77, s. 4", "2003-01-01")
CHANGE = ("2023, c. 5, s. 9", "2023-06-01")
XMLNS = 'xmlns:lims="http://justice.gc.ca/lims"'


def dated(day: str) -> str:
    return f' lims:inforce-start-date="{day}"' if day else ""


def section(words: str, since: str, label: str = "4", *, history: tuple[tuple[str, str], ...] = (FIRST_HISTORY,), title: str = "Life jackets", more: str = "", attributes: str = "") -> str:
    items = "".join(f"<HistoricalNoteSubItem{dated(day)}>{told}</HistoricalNoteSubItem>" for told, day in history)
    return (
        f"<Section{dated(since)}{attributes}><MarginalNote{dated(since)}>{title}</MarginalNote><Label>{label}</Label><Text>{words}</Text>{more}"
        + f"<HistoricalNote>{items}</HistoricalNote>" * bool(items) + "</Section>"
    )


def repealed(since: str, told: str = "2024, c. 8, s. 2", label: str = "4") -> str:
    return f"<Section{dated(since)}><Label>{label}</Label><Text><Repealed>[Repealed, {told}]</Repealed></Text></Section>"


def beside(which: str, cite: str, words: str) -> str:
    return f'<Schedule id="{which}"><ScheduleFormHeading><TitleText>X</TitleText></ScheduleFormHeading><BillPiece><RelatedOrNotInForce><Heading level="5"><TitleText>\n — {cite}</TitleText></Heading>{words}</RelatedOrNotInForce></BillPiece></Schedule>'


def act(current: str, *body: str, after: str = "", made: str = "", changes: tuple[str, ...] = (), number: str = "F-77", top: str = "") -> bytes:
    y, m, d = made.split("-") if made else ("", "", "")
    assent = f'<BillHistory><Stages stage="assented-to"><Date><YYYY>{y}</YYYY><MM>{int(m)}</MM><DD>{int(d)}</DD></Date></Stages></BillHistory>' if made else ""
    recent = "".join(f"<Amendment><AmendmentCitation>x</AmendmentCitation><AmendmentDate>{day}</AmendmentDate></Amendment>" for day in changes)
    return (
        f'<?xml version="1.0" encoding="utf-8"?><Statute lims:current-date="{current}" in-force="yes" xml:lang="en" {XMLNS}><Identification><ShortTitle>Ferries Act</ShortTitle>{assent}'
        f'<Chapter><ConsolidatedNumber official="yes">{number}</ConsolidatedNumber></Chapter></Identification>{top}<Body><Heading level="1"><TitleText>Safety</TitleText></Heading>{"".join(body)}</Body>{after}'
        + f"<RecentAmendments>{recent}</RecentAmendments>" * bool(recent) + "</Statute>"
    ).encode()


def listed(*laws: tuple[str, str], regulations: tuple[tuple[str, str], ...] = (("SOR/2001-9", "Ferry Safety Regulations"),), lang: str = "en", day: str = "20261208") -> bytes:
    rest = f"<LastConsolidationDate>{day}</LastConsolidationDate>"
    return (
        "<Database><Statutes>" + "".join(f"<Statute><ChapterNumber>{n}</ChapterNumber><OfficialNumber>{n}</OfficialNumber><Language>{lang}</Language><ShortTitle>{t}</ShortTitle>{rest}</Statute>" for n, t in laws)
        + "</Statutes><Regulations>" + "".join(f"<Regulation><AlphaNumber>{n}</AlphaNumber><Language>{lang}</Language><ShortTitle>{t}</ShortTitle>{rest}</Regulation>" for n, t in regulations) + "</Regulations></Database>"
    ).encode()


RELATED = beside("RelatedProvs", "2023, c. 5, s. 12", f"<Section><MarginalNote>Voyages under way</MarginalNote><Label>12</Label><Text>{RULE}</Text></Section>")
BEFORE = ("2021-02-26", act("2020-08-11", section(OLD, "2003-01-01")))
AFTER = ("2023-07-10", act("2023-06-20", section(NEW, "2023-06-01", history=(FIRST_HISTORY, CHANGE)), after=RELATED))


class Canada(CountryCase):
    module = ca
    act = "ca/F-77"
    article = "4"
    path = "eng/acts/F-77.xml"

    def setUp(self) -> None:
        super().setUp()
        self.answers: dict[str, tuple[int, bytes]] = {}  # an address, or a part of it -> what GitHub answers instead
        self.site[f"{ca.FILES}main/{ca.CURRENT}"] = listed(("F-77", "Ferries Act"), ("B-7", "Boats and Ferries Fees Act"))
        self.site[f"{ca.FILES}main/{ca.EVERY}"] = listed(("F-77", "Ferries Act"), ("R-7", "Rowing Act"))
        self.files(BEFORE, AFTER)

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        status, body, headers, address = super().get(url, **how)
        status, body = next((told for part, told in self.answers.items() if part in address), (status, body))
        return status, body, {**headers, RETRIEVED_AT: "2026-12-25T00:00:00Z"}, address

    def files(self, *held: tuple[str, bytes | None], path: str = "") -> None:
        """The commits of an act, oldest first: (day of the commit, the file); None: the commit took it out."""
        path = path or self.path
        rows = []
        for n, (day, body) in enumerate(held):
            sha = f"{n + 1:040x}"
            rows.insert(0, {"sha": sha, "commit": {"committer": {"date": f"{day}T12:00:00Z"}}})
            address = f"{ca.FILES}{sha}/{path}"
            self.site.pop(address, None)
            if body is not None:
                self.site[address] = body
        self.site[f"{ca.COMMITS}?path={path}&per_page=100&page=1"] = json.dumps(rows).encode()

    def stops(self, code: int, call: object, *args: str, **how: str) -> str:
        """What the program says when it ends with this code."""
        with self.assertRaises(SystemExit) as stop, mock.patch.object(ca, "die", side_effect=ca.die) as die:
            call(*args, **how)  # type: ignore[operator]
        self.assertEqual(stop.exception.code, code, die.call_args)
        return str(die.call_args)

    def gaps(self, record: dict[str, object]) -> list[str]:
        """The open points besides the fixed one."""
        self.assertIn(ca.LIMITS, record["gaps"])
        return [g for g in record["gaps"] if g != ca.LIMITS]

    def told(self, record: dict[str, object]) -> str:
        return " ".join(f"This was not looked into [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])

    # -- the wording on each date

    def test_two_wordings_and_the_rule_of_the_act_between_them(self) -> None:
        record, text = self.compare("2022-01-01", "2024-01-01")
        self.assertEqual((record["decision"], record["article"], record["id"], record["jurisdiction"], record["official"]), ("choose", "Section 4", "ca/F-77", "ca", True))
        self.assertEqual(self.gaps(record), [])
        for words in (OLD, NEW, "### 4 — Section 4: Life jackets [in force since 20030101]", "[in force since 20230601]"):
            self.assertIn(words, text)
        self.assertIn(RULE, text.partition(RULES)[2])
        self.assertEqual(record["changing_acts"], [{"id": "2023-c-5", "rules": 1}])

    def test_an_answer_needs_the_words_of_its_day_the_rule_and_the_open_point(self) -> None:
        days = ("2022-01-01", "2024-01-01")
        record, _ = self.compare(*days)
        file = self.file(record)
        rest = f'"{RULE}" [rule]({file}#rule). {self.told(record)}'
        self.assertEqual(self.check(f'It said "{OLD}" [s. 4]({file}#day1). {rest}', *days), "passed ")
        self.assertIn("not of 20240101", self.check(f'It said "{OLD}" [s. 4]({file}#day2). {rest}', *days))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("forty", "fifty")}" [s. 4]({file}#day1). {rest}', *days))
        self.assertIn("court rulings", self.check(f'It said "{OLD}" [s. 4]({file}#day1). "{RULE}" [rule]({file}#rule).', *days))

    def test_the_same_words_on_every_date(self) -> None:
        self.files(("2021-02-26", act("2020-08-11", section(OLD, "2003-01-01"))))
        record, _ = self.compare("2022-01-01")
        self.assertEqual((record["decision"], record["gaps"]), ("same", [ca.LIMITS]))

    def test_the_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        record, text = self.run_law("text", self.act, "--article", "s. 4(1)", "--as-of", "2022-01-01")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["kind"], record["official"], record["version_or_as_of"]), ("in_force", [], "law", True, "20220101"))
        self.assertIn(OLD, text)
        self.assertIn("Open Government Licence", text)
        compared, _ = self.compare("2022-01-01")
        rest = f'"{RULE}" [rule]({self.file(compared)}#rule). {self.told(compared)}'
        self.assertEqual(self.check(f'It said "{OLD}" [s. 4]({self.file(record)}#day1). {rest}', "2022-01-01"), "passed ")
        self.compare("2024-01-01")
        self.assertIn("20240101", self.check(f'It said "{OLD}" [s. 4]({self.file(record)}#day1). {rest}', "2024-01-01"))

    # -- the day of a commit is no date of the law

    def test_a_day_between_the_start_of_the_words_and_their_commit(self) -> None:
        """The words began on 1 June and their file came on 10 July; the one before was current to August 2020."""
        for day, words in (("2023-05-31", OLD), ("2023-06-01", NEW), ("2023-07-01", NEW)):
            _, text = self.run_law("text", self.act, "--article", "4", "--as-of", day)
            self.assertIn(words, text, day)

    def test_a_file_can_speak_for_an_older_day_than_its_commit(self) -> None:
        """The file of March was current to January only: it says nothing of February, and the next one does."""
        self.files(BEFORE, ("2023-03-01", act("2023-01-15", section(OLD, "2003-01-01"))), ("2023-05-01", act("2023-04-01", section(NEW, "2023-02-10", history=(FIRST_HISTORY, ("2023, c. 5, s. 9", "2023-02-10"))))))
        _, text = self.run_law("text", self.act, "--article", "4", "--as-of", "2023-02-20")
        self.assertIn(NEW, text)

    def test_a_wording_that_began_and_ended_between_two_files_is_open(self) -> None:
        third = ("2023, c. 6, s. 1", "2023-06-15")
        self.files(BEFORE, ("2023-07-10", act("2023-06-20", section("A ferry must carry one life jacket for each passenger.", "2023-06-15", history=(FIRST_HISTORY, CHANGE, third)))))
        record, text = self.compare("2023-06-10")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("tells of a change on 2023-06-01 whose words it does not keep", " ".join(self.gaps(record)))
        self.assertNotIn(OLD, text)
        self.assertIn("whose words it does not keep", self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "4", "--as-of", "2023-06-10"))

    def test_a_repeal_takes_the_history_away(self) -> None:
        """Whether the words had changed again before the repeal is told by the list of recent changes, or by nothing."""
        gone = repealed("2023-06-15")
        self.files(BEFORE, ("2023-07-10", act("2023-06-20", gone)))
        record, _ = self.compare("2023-06-10")
        self.assertEqual(record["decision"], "incomplete")
        self.files(BEFORE, ("2023-07-10", act("2023-06-20", gone, changes=("2023-06-15", "2019-01-01"))))
        record, text = self.compare("2023-06-10")
        self.assertEqual((record["decision"], self.gaps(record)[1:]), ("choose", []))
        self.assertIn(OLD, text)
        self.files(BEFORE, ("2023-07-10", act("2023-06-20", gone, changes=("2023-06-15", "2023-06-05", "2019-01-01"))))
        self.assertEqual(self.compare("2023-06-10")[0]["decision"], "incomplete")

    def test_a_change_inside_counts_when_the_day_of_the_section_stays_old(self) -> None:
        inside = f'<Subsection lims:inforce-start-date="2023-06-01"><Label>(2)</Label><Text>{NEW}</Text></Subsection>'
        self.files(BEFORE, ("2023-07-10", act("2023-06-20", section("General rule.", "2003-01-01", more=inside, history=(FIRST_HISTORY, CHANGE)))))
        record, text = self.compare("2023-05-01", "2023-06-05")
        self.assertEqual(record["decision"], "choose")
        self.assertIn(OLD, text)
        self.assertIn("[in force since 20230601]", text)
        self.assertIn(f"(2) {NEW}", text)

    def test_a_change_made_for_the_past_is_open(self) -> None:
        """The file of the day has the old words; the newest dates the new ones to before the day."""
        self.files(BEFORE, ("2022-03-01", act("2022-02-15", section(OLD, "2003-01-01"))), ("2023-07-10", act("2023-06-20", section(NEW, "2022-01-01", history=(FIRST_HISTORY, ("2023, c. 5, s. 9", "2022-01-01"))))))
        record, text = self.compare("2022-02-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("made for the past", " ".join(self.gaps(record)))
        self.assertNotIn(OLD, text)

    def test_words_corrected_without_a_date_are_told(self) -> None:
        self.files(BEFORE, ("2023-07-10", act("2023-06-20", section(OLD.replace("forty", "forty-one"), "2003-01-01"))))
        record, _ = self.compare("2020-08-01")
        self.assertIn("the files give no day for a change", " ".join(self.gaps(record)))

    # -- before the files begin

    def test_a_day_before_the_first_file(self) -> None:
        self.files(("2021-02-26", act("2020-08-11", section(NEW, "2019-06-01"))))
        record, text = self.compare("2019-07-01")
        self.assertEqual(record["decision"], "same", "the words themselves say that they had started")
        record, text = self.compare("2019-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("keeps no older file", " ".join(self.gaps(record)))
        self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "4", "--as-of", "2019-01-01")

    # -- not in force

    def test_text_to_come_with_the_number_of_a_section_is_never_the_law(self) -> None:
        coming = "A ferry must carry one life jacket for every passenger."
        later = beside("NifProvs", "2025, c. 3, s. 7", f'<Section type="amending"><Label>7</Label><Text>Section 4 of the Act is replaced by the following:</Text><AmendedText><Section><Label>4</Label><Text>{coming}</Text></Section></AmendedText></Section>')
        self.files(BEFORE, (AFTER[0], act("2023-06-20", section(NEW, "2023-06-01", history=(FIRST_HISTORY, CHANGE)), after=RELATED + later)))
        record, text = self.compare("2024-01-01")
        self.assertNotIn(coming, text)
        self.assertIn("enacted and not in force on 2023-06-20, it can concern this provision: 2025, c. 3, s. 7", " ".join(record["notes"]))
        for args in ((), ("--article", "4")):
            _, text = self.run_law("text", self.act, *args)
            self.assertNotIn(coming, text)
            self.assertNotIn(RULE, text, "nor is a transitional rule of another act a part of this one")
            self.assertEqual(text.count("\n### "), 1)

    def test_a_section_among_the_others_can_wait_for_its_start(self) -> None:
        """A new act stands in its file before it is in force: in-force="no", without a day."""
        waiting = section(OLD, "", history=(), attributes=' in-force="no"')
        started = section(OLD, "2024-01-01", history=())
        starts = section("This Act comes into force on January 1, 2024.", "2023-05-11", "9", title="Coming into force", history=(), attributes=' type="CIF"')
        self.files(("2023-05-26", act("2023-05-17", waiting, starts, made="2023-05-11")), ("2024-02-05", act("2024-01-22", started, starts, made="2023-05-11")))
        record, text = self.compare("2023-01-01", "2023-05-15", "2023-12-01", "2024-06-01")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "not_yet_in_force", "day3": "not_yet_in_force", "day4": "in_force", "today": "in_force"})
        self.assertIn("the act was made on 20230511", text)
        self.assertIn("This Act comes into force on January 1, 2024.", text.partition(RULES)[2])
        self.assertEqual(self.gaps(record), [])
        self.assertNotIn(OLD, text.partition("20240601")[0])

    def test_a_part_that_waits_inside_a_section_is_only_a_note(self) -> None:
        waits = '<Subsection in-force="no"><Label>(2)</Label><Text>It must also carry a raft.</Text></Subsection>'
        self.files(("2021-02-26", act("2020-08-11", section(OLD, "2003-01-01", more=waits))))
        record, text = self.run_law("text", self.act, "--article", "4")
        self.assertIn("> [Justice Laws note, not law] not in force on the day of this file: (2) It must also carry a raft.", text)
        self.assertIn("blocked", self.check(f'"It must also carry a raft." [s. 4]({self.file(record)}#today)'))

    def test_a_provision_inserted_later(self) -> None:
        self.files(BEFORE, ("2023-07-10", act("2023-06-20", section(OLD, "2003-01-01"), section(NEW, "2023-06-01", "4.1", history=(CHANGE,)))))
        record, text = self.compare("2022-01-01", article="4.1")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "today": "in_force"})
        self.assertIn("NOT YET IN FORCE on this date: in force from 20230601", text)

    def test_a_repealed_provision(self) -> None:
        self.files(BEFORE, ("2024-07-10", act("2024-06-20", repealed("2024-06-01"), changes=("2024-06-01", "2018-01-01"))))
        record, text = self.compare("2022-01-01", "2024-06-10")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: repealed, since 20240601", text)
        self.assertIn("note, not law] [Repealed, 2024, c. 8, s. 2]", text)

    def test_a_repealed_act_says_in_its_file_that_it_is_in_force(self) -> None:
        over = '<Repealed lims:inforce-start-date="2024-06-01">[Repealed, 2024, c. 8, s. 1]</Repealed>'
        empty = act("2024-06-20", top=over, changes=("2024-06-01", "2018-01-01")).replace(b"<Body>", b"<!--").replace(b"</Body>", b"-->")
        self.files(BEFORE, ("2024-07-10", empty))
        record, text = self.compare("2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_in_force"})
        self.assertIn("the whole act was repealed, since 20240601", text)
        for args in (("--article", "4"), ()):
            self.assertEqual(self.run_law("text", self.act, *args)[0]["act_status"], "not_in_force")

    def test_a_joint_heading_of_repealed_sections(self) -> None:
        self.files(("2021-02-26", act("2020-08-11", section(OLD, "2003-01-01"), repealed("2003-01-01", label="5 to 8"))))
        record, _ = self.run_law("text", self.act, "--article", "6")
        self.assertEqual((record["article"], record["act_status"]), ("Section 5 to 8", "not_in_force"))
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", self.act, "--article", "9")

    # -- how far the files go

    def test_a_day_that_the_department_has_not_reached(self) -> None:
        record, _ = self.compare("2026-12-20")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("the files speak for days up to 2026-12-07", " ".join(self.gaps(record)))
        record, _ = self.run_law("text", self.act, "--article", "4", "--as-of", "2026-12-20")
        self.assertIsNone(record["unmerged_changes"])
        self.assertIn("blocked", self.check(f'"{NEW}" [s. 4]({self.file(record)}#day1)', "2026-12-20"))
        self.assertEqual(self.run_law("text", self.act, "--article", "4")[0]["version_or_as_of"], "20261207", "without a day: the last one the files speak for")

    def test_a_file_taken_out_of_the_repository(self) -> None:
        self.files(BEFORE, AFTER, ("2026-02-05", None))
        record, _ = self.compare("2022-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("no longer lists this law, and its last file is current to 2023-06-20", " ".join(self.gaps(record)))
        self.assertIn("whether it is still in force is not told", self.run_law("text", self.act, "--article", "4")[1])

    # -- nothing there, or no answer

    def test_not_found_and_failed_are_two_things(self) -> None:
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", self.act, "--article", "99")
        self.stops(EXIT_NOT_FOUND, self.compare, "2022-01-01", article="99")
        self.site[f"{ca.COMMITS}?path=eng/acts/Z-9.xml&per_page=100&page=1"] = b"[]"
        self.stops(EXIT_NOT_FOUND, self.run_law, "text", "ca/Z-9")
        newest = f"{2:040x}/eng/acts"
        for part, answer in (
            (ca.COMMITS, (500, b"")), (ca.COMMITS, (200, b"<html>")), (ca.COMMITS, (404, b'{"message": "Not Found"}')), (newest, (500, b"")), (newest, (200, b"<html/>")), (newest, (200, AFTER[1][:300])),
            (newest, (200, act("2023-06-20", section(NEW, "2023-06-01"), number="F-78"))), (ca.CURRENT, (404, b"")), (ca.CURRENT, (200, b"<Database/>")),
        ):
            self.answers = {part: answer}
            with self.subTest(part=part, answer=answer[1][:20]):
                self.stops(EXIT_UPSTREAM, self.run_law, "text", self.act, "--article", "99")

    def test_the_limit_of_github_is_told(self) -> None:
        self.answers = {ca.COMMITS: (403, b'{"message": "API rate limit exceeded for 192.0.2.1."}')}
        said = self.stops(EXIT_UPSTREAM, self.compare, "2022-01-01")
        self.assertIn("60 questions an hour", said)

    def test_one_comparison_asks_the_api_once(self) -> None:
        self.compare("2022-01-01", "2024-01-01")
        self.assertEqual(sum(a.startswith("https://api.github.com/") for a in self.asked), 1)
        self.assertFalse([a for a in self.asked if "justice.gc.ca" in a], "the site for readers is never asked")

    # -- the source

    def test_only_the_repository_of_the_department_is_official(self) -> None:
        for address in ("https://raw.githubusercontent.com/someone/laws-lois-xml/main/eng/acts/C-46.xml", f"{ca.FILES}main/eng/acts/C-46.xml", "https://github.com/justicecanada-laws/x"):
            self.assertIsNone(official({"source_url": address}), "the host alone says nothing")
        self.compare("2022-01-01")
        self.run_law("text", self.act)
        self.assertTrue(all(a.startswith(("https://raw.githubusercontent.com/justicecanada/laws-lois-xml/", "https://api.github.com/repos/justicecanada/laws-lois-xml/")) for a in self.asked))
        for number in ("ca/../../someone/x", "ca/F-77/../../x", "https://github.com/someone/laws-lois-xml/blob/main/eng/acts/F-77.xml", "https://raw.githubusercontent.com/someone/laws-lois-xml/main/eng/acts/F-77.xml"):
            self.assertNotEqual(getattr(recognise(number), "source", ""), "ca", number)

    def test_numbers_and_addresses(self) -> None:
        for said, number in (
            ("ca/C-46", "ca/C-46"), ("ca/c-17.21", "ca/C-17.21"), ("SOR/2002-227", "ca/SOR-2002-227"), ("ca/DORS-2002-227", "ca/SOR-2002-227"), ("ca/TR-2019-1", "ca/SI-2019-1"), ("ca/SOR-81-33a", "ca/SOR-81-33a"),
            ("C.R.C., c. 870", "ca/CRC-870"), ("ca/C.R.C.,_c._870", "ca/CRC-870"), ("https://laws-lois.justice.gc.ca/fra/reglements/C.R.C.,_ch._870/index.html", "ca/CRC-870"),
            ("https://laws-lois.justice.gc.ca/eng/acts/C-46/page-1.html", "ca/C-46"),
        ):
            self.assertEqual((recognise(said).id, recognise(said).source), (number, "ca"), said)
        self.assertEqual(ca.Act("ca/CRC-870", "fr").path, "fra/reglements/C.R.C.,_ch._870.xml")
        self.assertEqual(ca.Act("ca/SOR-2002-227", "fr").path, "fra/reglements/DORS-2002-227.xml")
        self.assertEqual(ca.Act("ca/SOR-2002-227", "en").path, "eng/regulations/SOR-2002-227.xml")
        self.stops(EXIT_USAGE, self.run_law, "text", "ukpga/1988/50")
        record, _ = self.run_law("text", "https://laws-lois.justice.gc.ca/eng/acts/F-77/section-4-20210601.html")
        self.assertEqual((record["article"], record["version_or_as_of"]), ("Section 4", "20210601"))

    def test_french(self) -> None:
        words = "Le traversier porte un gilet pour quarante passagers."
        self.files(("2021-02-26", act("2020-08-11", section(words, "2003-01-01", title="Gilets"))), path="fra/lois/F-77.xml")
        self.site[f"{ca.FILES}main/{ca.CURRENT}"] = listed(("F-77", "Loi sur les traversiers"), lang="fr")
        record, text = self.run_law("text", self.act, "--article", "art. 4", "--lang", "fr")
        self.assertEqual((record["article"], record["text_language"]), ("Article 4", "fr"))
        self.assertIn(words, text)
        self.assertEqual(record["citation_url"], "https://laws-lois.justice.gc.ca/fra/lois/F-77/article-4.html")
        self.assertEqual(self.search("traversiers", "--lang", "fr")[0]["id"], "ca/F-77")

    def test_search_puts_acts_first_and_tells_a_law_that_is_over(self) -> None:
        self.assertEqual([r["id"] for r in self.search("ferr")], ["ca/F-77", "ca/B-7", "ca/SOR-2001-9"])
        self.assertEqual(self.search("rowing")[0]["title"], "Rowing Act (not among the laws in force)")
        self.stops(EXIT_NOT_FOUND, self.search, "submarine")

    # -- how the words are printed

    def test_tables_figures_notes_and_schedules(self) -> None:
        inside = (
            '<Subsection><MarginalNote>Area</MarginalNote><Label>(2)</Label><Text>A deck of 15 cm<Sup>2</Sup> or more:</Text><Paragraph><Label>(a)</Label><Text>is <Emphasis style="italic">wide</Emphasis>.</Text></Paragraph></Subsection>'
            r'<TableGroup><table><tgroup cols="2"><tbody><row><entry>Length</entry><entry>Rafts</entry></row><row><entry>10 m</entry><entry>2</entry></row></tbody></tgroup></table></TableGroup><ImageGroup><Image source="img\deck.jpg"/></ImageGroup>'
        )
        schedule = '<Schedule lims:inforce-start-date="2003-01-01"><ScheduleFormHeading><Label>SCHEDULE 1</Label><TitleText>Ports</TitleText></ScheduleFormHeading><List><Item><Text>Port Example</Text></Item></List></Schedule>'
        self.files(("2021-02-26", act("2020-08-11", section(OLD, "2003-01-01", more=inside), after=schedule)))
        _, text = self.run_law("text", self.act)
        for line in ("(2) A deck of 15 cm^2 or more:", "(a) is wide.", "Length | Rafts", "10 m | 2", "[IMAGE deck.jpg: see the page]", "> [Justice Laws note, not law] marginal note: Area", "### schedule-1 — SCHEDULE 1: Ports [in force since 20030101]", "Port Example"):
            self.assertIn(line + "\n", text)
        self.assertNotRegex(text, r"(?m)^Safety$")
        self.assertEqual(self.run_law("text", self.act, "--article", "Schedule 1")[0]["article"], "SCHEDULE 1")

    def test_a_whole_act_on_a_day_takes_each_section_by_its_own_dates(self) -> None:
        self.files(BEFORE, ("2023-07-10", act("2023-06-20", section(NEW, "2023-06-01", history=(FIRST_HISTORY, CHANGE)), section("New rule.", "2023-06-10", "5", history=(("2023, c. 5, s. 10", "2023-06-10"),)))))
        _, text = self.run_law("text", self.act, "--as-of", "2023-05-01")
        self.assertIn(OLD, text)
        self.assertNotIn("New rule.", text)
        self.assertRegex(text, r"### 5 — Section 5 \[NOT YET IN FORCE")

    def test_two_provisions_of_one_name_are_not_followed(self) -> None:
        schedule = lambda words, since: f'<Schedule lims:inforce-start-date="{since}"><ScheduleFormHeading><Label>SCHEDULE</Label></ScheduleFormHeading><Provision><Text>{words}</Text></Provision></Schedule>'  # noqa: E731
        self.files(BEFORE, ("2023-07-10", act("2023-06-20", section(OLD, "2003-01-01"), after=schedule("First list.", "2003-01-01") + schedule("Second list.", "2023-06-01"))))
        self.stops(EXIT_USAGE, self.run_law, "text", self.act, "--article", "schedule")
        record, text = self.run_law("text", self.act, "--as-of", "2023-05-01")
        self.assertIn("First list.", text)
        self.assertNotIn("Second list.", text)
        self.assertEqual(len(re.findall(r"### schedule-no\.-\d .*", text)), 2)
        self.assertIn("CHECK:", text)

    def test_a_rule_with_a_later_day_needs_a_choice(self) -> None:
        related = beside("RelatedProvs", "2023, c. 5, s. 12", "<Section><Label>12</Label><Text>Section 4 applies to small ferries from January 1, 2025.</Text></Section>")
        self.files(("2023-07-10", act("2023-06-20", section(NEW, "2023-06-01", history=(FIRST_HISTORY, CHANGE)), after=related)))
        self.assertEqual(self.compare("2024-01-01")[0]["decision"], "choose")
        self.assertEqual(self.compare("2025-06-01")[0]["decision"], "same")

    def test_a_change_without_its_act_is_told(self) -> None:
        self.files(BEFORE, ("2023-07-10", act("2023-06-20", section(NEW, "2023-06-01"))))
        record, _ = self.compare("2022-01-01")
        self.assertIn("a change to 2023-06-01 and does not name the act", " ".join(self.gaps(record)))


if __name__ == "__main__":
    unittest.main()
