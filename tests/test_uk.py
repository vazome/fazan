"""UK law from legislation.gov.uk, on small invented acts: what a provision said on each date, and what stops a wrong answer."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock

from fazan import evidence, kit, passages, uk
from fazan._http import EXIT_NOT_FOUND, RETRIEVED_AT, Call
from tests.test_saved_source import as_an_older_edition_wrote_it

XMLNS = (
    'xmlns="http://www.legislation.gov.uk/namespaces/legislation" xmlns:ukm="http://www.legislation.gov.uk/namespaces/metadata" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:atom="http://www.w3.org/2005/Atom"'
)
OLD = "The harbour master may charge a mooring fee of not more than forty pounds for each night."
NEW = "The harbour master may charge a mooring fee of not more than sixty pounds for each night."
SAVING = "The amendment of section 4 does not affect a mooring that began before the commencement day."
ACT, CHANGER, ORDER = "ukpga/2001/7", "ukpga/2020/9", "uksi/2020/300"
CHANGE_NOTE = (
    'S. 4 {what} (1.6.2020) by <Citation URI="http://www.legislation.gov.uk/id/ukpga/2020/9">Harbours Act 2020 (c. 9)</Citation>, '
    '<CitationSubRef URI="http://www.legislation.gov.uk/id/ukpga/2020/9/section/2">s. 2</CitationSubRef> (with '
    '<CitationSubRef URI="http://www.legislation.gov.uk/id/ukpga/2020/9/schedule/1/paragraph/3">Sch. 1 para. 3</CitationSubRef>); '
    '<Citation URI="http://www.legislation.gov.uk/id/uksi/2020/300">S.I. 2020/300</Citation>, '
    '<CitationSubRef URI="http://www.legislation.gov.uk/id/uksi/2020/300/regulation/2">reg. 2</CitationSubRef>'
)


def page(act: str, provisions: str, *, title: str = "Harbours Act 2001", born: str = "2001-03-01", effects: str = "", notes: str = "", status: str = "revised", starts: str = "", versions: tuple[str, ...] = ()) -> bytes:
    held = "".join(f'<Commentary id="{n}" Type="{t}"><Para><Text>{words}</Text></Para></Commentary>' for n, t, words in notes) if notes else ""
    links = "".join(f'<atom:link rel="http://purl.org/dc/terms/hasVersion" title="{v}" href="x"/>' for v in versions)
    begun = f'<ukm:ComingIntoForce><ukm:DateTime Date="{starts}"/></ukm:ComingIntoForce>' if starts else ""
    return (
        f'<Legislation {XMLNS} IdURI="http://www.legislation.gov.uk/id/{act}"><ukm:Metadata><dc:title>{title}</dc:title>{links}'
        f'<ukm:DocumentStatus Value="{status}"/><ukm:EnactmentDate Date="{born}"/>{begun}<ukm:UnappliedEffects>{effects}</ukm:UnappliedEffects></ukm:Metadata>'
        f"<Body>{provisions}</Body><Commentaries>{held}</Commentaries></Legislation>"
    ).encode()


def provision(pid: str, words: str, start: str = "", end: str = "", extra: str = "", title: str = "Mooring fees", ref: str = "") -> str:
    marks = f'RestrictStartDate="{start}" ' * bool(start) + f'RestrictEndDate="{end}" ' * bool(end) + extra
    mark = f'<CommentaryRef Ref="{ref}"/>' * bool(ref)
    return f'<P1group {marks}><Title>{title}</Title><P1 id="{pid}"><Pnumber>{mark}{pid.split("-")[-1]}</Pnumber><P1para><Text>{words}</Text></P1para></P1></P1group>'


def effect(ref: str, kind: str, date: str, title: str = "Ports Act 2022", *, prospective: bool = False, spans: str = "") -> str:
    """A change that the site has not worked in. `ref`: the parts it names, with spaces between them; none for "Act"."""
    named = "".join(f'<ukm:Section Ref="{r}"/>' for r in ref.split()) + spans
    starts = '<ukm:InForce Applied="false" Prospective="true" Qualification=""/>' * prospective + f'<ukm:InForce Date="{date}"/>' * bool(date)
    return (
        f'<ukm:UnappliedEffect Type="{kind}" RequiresApplied="true" AffectingURI="http://www.legislation.gov.uk/id/ukpga/2022/5" AffectingProvisions="s. 8" AffectedProvisions="s. 4">'
        f'<ukm:AffectedProvisions>{named}</ukm:AffectedProvisions><ukm:AffectingTitle>{title}</ukm:AffectingTitle>'
        f'<ukm:InForceDates>{starts}</ukm:InForceDates></ukm:UnappliedEffect>'
    )


class Uk(unittest.TestCase):
    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir = Path(held.name)
        self.asked: list[str] = []
        note = [("n1", "F", CHANGE_NOTE.format(what="words substituted"))]
        self.site = {
            f"{ACT}/section/4/2010-01-01": page(ACT, provision("section-4", OLD, "2001-05-01", "2020-06-01")),
            f"{ACT}/section/4": page(ACT, provision("section-4", NEW, "2020-06-01", ref="n1"), notes=note),
            f"{CHANGER}/schedule/1/paragraph/3": page(CHANGER, provision("schedule-1-paragraph-3", SAVING, "2020-06-01", title="Moorings under way"), title="Harbours Act 2020", born="2020-02-01"),
            f"{ORDER}/regulation/2": page(ORDER, provision("regulation-2", "Section 2 of the Act comes into force on 1st June 2020."), title="The Harbours Act 2020 (Commencement) Regulations 2020", born="2020-05-01", status="final", starts="2020-05-02"),
        }
        for patch in (mock.patch.object(uk, "cached_get", self.get), mock.patch.object(uk._law, "_today8", lambda: "20261225"), mock.patch("os.getcwd", lambda: str(self.dir))):
            patch.start()
            self.addCleanup(patch.stop)

    def get(self, url: str, **_: object) -> tuple[int, bytes, dict[str, str], str]:
        self.asked.append(url.removeprefix(uk.SITE).removesuffix("/data.xml"))
        path = self.asked[-1]
        if path not in self.site and (dated := re.fullmatch(r"(.*)/(\d{4}-\d\d-\d\d)", path)):  # the text of a later day
            path = dated[1] if dated[2] >= "2020-06-01" else path
        body = self.site.get(path)
        return (200 if body else 404), body or b"<html/>", {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, url

    def run_uk(self, *args: str) -> tuple[dict[str, object], str]:
        from fazan import law

        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.argv", ["law", "uk", *args, "--out", str(self.dir / "sources"), "--json"]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            law.main()
        record = json.loads(out.getvalue().splitlines()[-1])
        return record, (self.dir / "sources" / Path(str(record["path"])).name).read_text()

    def compare(self, *days: str, article: str = "4", act: str = ACT) -> tuple[dict[str, object], str]:
        return self.run_uk("applicable", act, "--article", article, *(part for n, day in enumerate(days) for part in ("--event", f"day{n + 1}={day}")))

    def check(self, answer: str, *days: str) -> str:
        (self.dir / "answer.md").write_text(answer)
        report = evidence.verify(self.dir / "answer.md", {f"day{n + 1}": day.replace("-", "") for n, day in enumerate(days)})
        return report["result"] + " " + " ".join(p["problem"] for p in report["problems"]) + "".join(report["dates_not_checked"])

    # -- the wording on each date

    def test_two_wordings_and_the_saving_that_chooses_between_them(self) -> None:
        record, text = self.compare("2010-01-01", "2022-01-01")
        self.assertEqual(record["decision"], "choose")
        self.assertIn(OLD, text)
        self.assertIn(NEW, text)
        self.assertIn(SAVING, text)
        self.assertIn("comes into force on 1st June 2020", text)
        self.assertEqual(record["gaps"], [])
        self.assertFalse(any("2022" in asked for asked in self.asked), "today's text already stood in 2022")

    def test_an_answer_needs_the_right_wording_and_the_rule(self) -> None:
        record, _ = self.compare("2010-01-01", "2022-01-01")
        file, days = f"sources/{Path(str(record['path'])).name}", ("2010-01-01", "2022-01-01")
        rule = f'"{SAVING}" [the saving]({file}#rule).'
        self.assertEqual(self.check(f'It said "{OLD}" [s. 4]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'It said "{OLD}" [s. 4]({file}#day2). {rule}', *days))
        self.assertIn("quote the deciding sentence", self.check(f'It said "{OLD}" [s. 4]({file}#day1).', *days))

    def test_what_the_person_sees_first_is_the_rule_that_names_the_section(self) -> None:
        self.site[f"{CHANGER}/section/2"] = page(CHANGER, provision("section-2", "This Act binds the Crown."), title="Harbours Act 2020")
        self.site[f"{ACT}/section/4"] = self.site[f"{ACT}/section/4"].replace(b"</CitationSubRef>);", b'</CitationSubRef>, <CitationSubRef URI="http://www.legislation.gov.uk/id/ukpga/2020/9/section/2">s. 2</CitationSubRef>);')
        record, _ = self.compare("2010-01-01")
        shown = kit.describe(self.dir, {**record, "path": f"sources/{Path(str(record['path'])).name}"}, set())
        main, _, other = shown.partition("Other rules")
        self.assertIn("Section 4", main)
        self.assertIn(SAVING, main)
        self.assertNotIn("binds the Crown", main)
        self.assertIn("binds the Crown", other)

    def test_a_provision_repealed_for_some_cases_never_reads_as_unchanged(self) -> None:
        gone = f'<Repeal CommentaryRef="n1" RetainText="true">{OLD}</Repeal>'
        note = [("n1", "F", CHANGE_NOTE.format(what="omitted").replace("(1.6.2020)", "(1.6.2020 for specified purposes)"))]
        self.site[f"{ACT}/section/4"] = page(ACT, provision("section-4", gone, "2020-06-01"), notes=note)
        record, text = self.compare("2010-01-01", "2022-01-01")
        self.assertEqual(record["decision"], "choose")
        self.assertIn(uk.SOME_CASES, text)
        self.assertIn("for some cases only", record["gaps"][0])
        file = f"sources/{Path(str(record['path'])).name}"
        self.assertIn("open gap", self.check(f'It says "{OLD}" [s. 4]({file}#day2). "{SAVING}" [saving]({file}#rule).', "2010-01-01", "2022-01-01"))

    def test_a_start_in_steps_is_open_until_the_last_step(self) -> None:
        for words, gaps in (("S. 4 in force at 1.5.2001 for specified purposes", 1), ("S. 4 wholly in force at 1.6.2020; s. 4 in force for specified purposes at 1.5.2001", 0)):
            self.site[f"{ACT}/section/4"] = page(ACT, provision("section-4", NEW, "2020-06-01", ref="n1"), notes=[("n1", "I", words)])
            self.assertEqual(len(self.compare("2022-01-01")[0]["gaps"]), gaps, words)

    def test_a_part_repealed_for_some_cases_is_marked_where_it_stands(self) -> None:
        self.site[f"{ACT}/section/4"] = page(ACT, provision("section-4", f'{NEW} <Repeal CommentaryRef="n1">No fee is due on Sundays.</Repeal>', "2020-06-01"))
        self.assertIn(f"{NEW} [repealed for some cases: No fee is due on Sundays.]", self.compare("2022-01-01")[1])

    def test_a_repealed_provision_is_not_in_force(self) -> None:
        self.site[f"{ACT}/section/4"] = page(ACT, provision("section-4", ". . . . . .", "2020-06-01", extra='Status="Repealed"'))
        record, text = self.compare("2010-01-01", "2022-01-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: repealed from 20200601", text)

    def test_before_the_start_and_before_the_act(self) -> None:
        self.site[f"{ACT}/section/4/2001-04-01"] = self.site[f"{ACT}/section/4/2010-01-01"]
        record, text = self.compare("1999-01-01", "2001-04-01")
        self.assertEqual(record["act_status"], {"day1": "not_published", "day2": "not_yet_in_force", "today": "in_force"})
        self.assertIn("the act was not passed yet", text)
        self.assertIn("NOT YET IN FORCE on this date: starts 20010501", text)

    # -- what the site has not worked in

    def test_a_change_not_in_the_text_is_told_and_blocks_a_plain_page(self) -> None:
        self.site[f"{ACT}/section/4"] = page(ACT, provision("section-4", NEW, "2020-06-01"), effects=effect("section-4", "words substituted", "2022-04-01") + effect("section-9", "words inserted", "2022-04-01"))
        record, _ = self.compare("2021-01-01")
        self.assertEqual(len(record["gaps"]), 1)
        self.assertIn("Ports Act 2022 (ukpga/2022/5), s. 8: s. 4 words substituted, in force 2022-04-01", record["gaps"][0])
        self.assertEqual(self.run_uk("text", ACT, "--article", "4", "--as-of", "2021-01-01")[0]["unmerged_changes"], [])
        (self.dir / "sources").rename(self.dir / "old")
        record, _ = self.run_uk("text", ACT, "--article", "4", "--as-of", "2023-01-01")
        self.assertIn("does not hold the changes", self.check(f'It says "{NEW}" [s. 4](sources/{Path(str(record["path"])).name}#day1).', "2023-01-01"))

    def lacking(self, *effects: str, days: tuple[str, ...] = ("2021-01-01",)) -> dict[str, object]:
        """A comparison of words that stand unchanged since 2020, when the site lists these changes as not worked in."""
        self.site[f"{ACT}/section/4"] = page(ACT, provision("section-4", NEW, "2020-06-01"), effects="".join(effects))
        return self.compare(*days)[0]

    def test_a_change_in_force_that_the_text_lacks_makes_the_comparison_incomplete(self) -> None:
        self.assertEqual(self.lacking()["decision"], "same")
        for kind in ("words substituted", "inserted", "repealed"):
            record = self.lacking(effect("section-4", kind, "2022-04-01", prospective=True))
            self.assertEqual((record["decision"], len(record["gaps"])), ("incomplete", 1), kind)
        said = f'It says "{NEW}" [s. 4](sources/{Path(str(record["path"])).name}#day1).'
        self.assertIn("an incomplete comparison cannot pass", self.check(said, "2021-01-01"))
        # Also when the change started before the first date, or the words differ anyway.
        self.assertEqual(self.lacking(effect("section-4", "inserted", "2020-07-01"))["decision"], "incomplete")
        self.assertEqual(self.lacking(effect("section-4", "inserted", "2022-04-01"), days=("2010-01-01",))["decision"], "incomplete")

    def test_a_change_that_starts_after_the_last_date_leaves_the_comparison_as_it_is(self) -> None:
        for late in (effect("section-4", "words substituted", "2027-01-01", prospective=True), effect("section-4", "words substituted", "", prospective=True)):
            record = self.lacking(late)
            self.assertEqual((record["decision"], record["gaps"]), ("same", []))
            self.assertIn("Ports Act 2022", " ".join(record["notes"]))
        # The last date can be a future one of the case.
        self.assertEqual(self.lacking(effect("section-4", "words substituted", "2027-01-01"), days=("2021-01-01", "2027-02-01"))["decision"], "incomplete")

    def test_a_change_without_a_day_or_a_provision_is_not_known_and_blocks(self) -> None:
        for unknown, told in ((effect("section-4", "words inserted", ""), "does not say from which day"), (effect("", "words substituted", "2022-04-01"), "does not name the provisions")):
            record = self.lacking(unknown)
            self.assertEqual(record["decision"], "incomplete")
            self.assertIn(told, record["gaps"][0])

    def test_what_changes_no_words_of_the_provision_does_not_make_it_incomplete(self) -> None:
        for other in (
            effect("section-9", "words inserted", "2022-04-01"),
            effect("section-4", "applied (with modifications)", "2022-04-01"),
            effect("section-4", "savings for amendments by 2022 c. 5", "2022-04-01"),
            effect("", "amendment to earlier affecting provision S.I. 2008/3 reg. 3(4)", "2022-04-01"),
        ):
            self.assertEqual(self.lacking(other)["decision"], "same", other)

    def test_a_change_of_one_paragraph_of_a_schedule_is_not_one_of_its_neighbours(self) -> None:
        def decision(refs: str, spans: str = "") -> object:
            body = f'<Schedule id="schedule-2">{provision("schedule-2-paragraph-3", NEW, "2020-06-01")}</Schedule>'
            self.site[f"{ACT}/schedule/2/paragraph/3"] = page(ACT, body, effects=effect(refs, "words substituted", "2022-04-01", spans=spans))
            return self.compare("2021-01-01", article="schedule 2 paragraph 3")[0]["decision"]

        run = '<ukm:SectionRange Start="schedule-2-paragraph-{}" End="schedule-2-paragraph-{}"/>'
        self.assertEqual(decision("schedule-2 schedule-2-paragraph-6-2D"), "same")
        self.assertEqual(decision("schedule-2", run.format("5", "7")), "same")
        for refs, spans in (("schedule-2", ""), ("schedule-2 schedule-2-paragraph-3-1", ""), ("schedule-2 schedule-2-part-1", ""), ("schedule-2", run.format("2", "7")), ("schedule-2", run.format("2-1", "7-4"))):
            self.assertEqual(decision(refs, spans), "incomplete", refs + spans)

    def test_a_uk_comparison_from_before_this_is_made_again(self) -> None:
        record = self.lacking()
        said = f'It says "{NEW}" [s. 4](sources/{Path(str(record["path"])).name}#day1).'
        self.assertNotIn("older version", self.check(said, "2021-01-01"))
        manifest = Path(str(record["path"])).parent / "manifest.jsonl"
        manifest = manifest if manifest.is_absolute() else self.dir / "sources/manifest.jsonl"
        manifest.write_text(re.sub(r'"edition": \d+', '"edition": 7', manifest.read_text()))
        self.assertIn("older version", self.check(said, "2021-01-01"))

    def test_a_repeal_in_one_nation_only_is_an_open_point(self) -> None:
        note = [("n1", "F", "S. 4 revoked (S.) (1.6.2020) by some Order")]
        self.site[f"{ACT}/section/4"] = page(ACT, provision("section-4", f'<Repeal CommentaryRef="n1">{OLD}</Repeal>', "2020-06-01"), notes=note)
        self.assertIn("revoked (S.)", self.compare("2022-01-01")[0]["gaps"][0])

    def test_a_whole_act_keeps_the_parts_without_numbered_provisions(self) -> None:
        schedules = (
            '<Schedules><Schedule id="schedule-1"><Number>SCHEDULE 1</Number><TitleBlock><Title>Berths</Title></TitleBlock><ScheduleBody>'
            '<Chapter id="schedule-1-chapter-1"><Number>Article 2</Number><Title>Right to a berth</Title><P><Text>Every ship has a right to a berth.</Text></P></Chapter>'
            '<Chapter id="schedule-1-chapter-2"><Number>Article 3</Number><Title>Limits</Title><P1 id="schedule-1-chapter-2-paragraph-1"><Pnumber>1</Pnumber><P1para><Text>No ship may stay a year.</Text></P1para></P1></Chapter>'
            '</ScheduleBody></Schedule></Schedules>'
        )
        self.site[ACT] = page(ACT, provision("section-4", NEW, "2020-06-01")).replace(b"<Commentaries>", schedules.encode() + b"<Commentaries>")
        self.site[f"{ACT}/schedule/1"] = self.site[ACT]
        text = self.run_uk("text", ACT, "--as-of", "2022-01-01")[1]
        self.assertIn("Open Government Licence v3.0", text.partition("\n---\n")[0])
        for words in (NEW, "Schedule 1 chapter 1: Article 2 Right to a berth", "Every ship has a right to a berth.", "chapter 2 paragraph 1: Article 3 Limits", "\nNo ship may stay a year."):
            self.assertIn(words, text)
        self.assertIn("1. No ship may stay a year.", self.run_uk("text", ACT, "--article", "schedule 1", "--as-of", "2022-01-01")[1])

    # -- names, addresses, kinds of law

    def test_ways_to_name_a_provision(self) -> None:
        for act, said, path in (
            (ACT, "21", "section/21"), (ACT, "s. 80F(1)(a)", "section/80F"), (ACT, "Schedule 2 paragraph 1", "schedule/2/paragraph/1"), (ACT, "Sch. 2 para. 1(3)", "schedule/2/paragraph/1"),
            (ACT, "schedule 1 part i", "schedule/1/part/I"), ("uksi/2013/1", "29", "regulation/29"), ("uksi/2013/1", "art 3", "article/3"), ("eur/2016/679", "17", "article/17"),
        ):
            self.assertEqual(uk.paths(act, said)[0], path)
        self.assertEqual(uk.split_reference("https://www.legislation.gov.uk/ukpga/Geo5/15-16/20/section/146/2020-01-31"), ("ukpga/Geo5/15-16/20", "section/146"))
        self.assertEqual(uk.split_reference("ssi/2026/115/schedule/part/1"), ("ssi/2026/115", "schedule/part/1"))
        self.assertIsNone(uk.split_reference("BOE-A-2009-1"))

    def test_the_date_in_an_address_counts(self) -> None:
        self.assertIn(OLD, self.run_uk("text", f"{uk.SITE}{ACT}/section/4/2010-01-01")[1])

    def test_an_instrument_says_itself_which_contracts_it_covers(self) -> None:
        act, own = "uksi/2014/80", "These Regulations apply to berths let after 1st June 2014."
        whole = {"title": "The Berths Regulations 2014", "born": "2014-02-01"}
        self.site |= {
            f"{act}/regulation/5": page(act, provision("regulation-5", NEW, "2014-06-01"), **whole),
            f"{act}/contents": page(act, f'<Contents><ContentsItem IdURI="http://www.legislation.gov.uk/id/{act}/regulation/1"><ContentsTitle>Citation and commencement</ContentsTitle></ContentsItem></Contents>', **whole),
            f"{act}/regulation/1": page(act, provision("regulation-1", own, "2014-06-01"), **whole),
        }
        record, text = self.compare("2014-03-01", act=act, article="5")
        self.assertIn(own, text.partition(passages.RULES)[2])
        self.assertEqual(record["act_status"]["day1"], "not_yet_in_force")

    def test_kept_eu_law_sends_older_dates_to_the_eu_act(self) -> None:
        self.site["eur/2016/1/article/4"] = page("eur/2016/1", provision("article-4", NEW, "2016-06-01"), born="2016-05-01")
        for day, gaps in (("2019-01-01", 1), ("2022-01-01", 0)):
            self.site[f"eur/2016/1/article/4/{day}"] = self.site["eur/2016/1/article/4"]
            self.assertEqual(sum("this was EU law" in g for g in self.compare(day, act="eur/2016/1")[0]["gaps"]), gaps)

    def test_only_a_page_read_with_its_dates_counts_as_checked(self) -> None:
        """A page saved with `sources get` says nothing of the dates; one from `law uk` does."""
        record, _ = self.run_uk("text", ACT, "--article", "4")
        manifest = self.dir / "sources" / "manifest.jsonl"
        answer = f'It says "{NEW}" [s. 4](sources/{Path(str(record["path"])).name}#today).'
        (self.dir / "answer.md").write_text(answer)
        unchecked = lambda: len(evidence.verify(self.dir / "answer.md", {"day1": "20220101"})["dates_not_checked"])  # noqa: E731
        self.assertEqual(unchecked(), 0)
        rows = [json.loads(line) for line in manifest.read_text().splitlines()]
        for row in rows:
            row.pop("act_status", None)
        manifest.write_text("".join(json.dumps(r) + "\n" for r in rows))
        self.assertEqual(unchecked(), 1)

    def test_what_the_commands_save_can_be_quoted(self) -> None:
        text, _ = self.run_uk("text", ACT, "--article", "4")
        compared, _ = self.compare("2022-01-01")
        names = [f"sources/{Path(str(r['path'])).name}" for r in (text, compared)]
        self.assertEqual({(r["jurisdiction"], r["official"]) for r in (text, compared)}, {("uk", True)})
        for step in (lambda: None, lambda: as_an_older_edition_wrote_it(self.dir / "sources")):
            step()
            for name in names:
                self.assertEqual(self.check(f'It says "{NEW}" [s. 4]({name}#day1,today).', "2022-01-01").strip(), "passed", name)
                self.assertIn("blocked", self.check(f'It says "{NEW.replace("night", "week")}" [s. 4]({name}#day1,today).', "2022-01-01"))

    def test_a_provision_that_does_not_exist(self) -> None:
        for act, article in ((ACT, "99"), ("ukpga/2001/9999", "1")):
            with self.assertRaises(SystemExit) as stop:
                self.compare("2022-01-01", article=article, act=act)
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)


class Search(unittest.TestCase):
    def test_a_word_that_no_title_has_does_not_hide_the_law(self) -> None:
        asked: list[list[str]] = []

        def run(args: list[str]) -> Call:
            asked.append(args)
            rows = {"BOE-A-1": "Ley 3/2003, de pesca marítima.", "BOE-A-2": "Ley 8/2009, de pesca marítima y licencias.", "BOE-A-3": "Ley 5/2001, de licencias de confianza."} if "--raw" in args else {}
            return Call([{"id": k, "titulo": v, "vigencia_agotada": "N"} for k, v in rows.items()], code=0 if rows else EXIT_NOT_FOUND)

        out, err = io.StringIO(), io.StringIO()
        with mock.patch("fazan.law.run", run), mock.patch("sys.argv", ["fazan", "search", "ley", "pesca", "maritima", "licencias", "fianza"]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as stop:
                kit.main()
        self.assertEqual(stop.exception.code, 0)
        self.assertEqual(out.getvalue().split()[0], "BOE-A-2")
        self.assertNotIn("BOE-A-3", out.getvalue())
        self.assertIn("No title has all these words", err.getvalue())
        self.assertNotIn("titulo:ley", asked[1][2])


if __name__ == "__main__":
    unittest.main()
