"""Offline tests for fazan/us_docs.py, on small invented documents in the form the Federal Register and govinfo.gov give them."""
from __future__ import annotations

from typing import Any
from unittest import mock

import httpx

from fazan import evidence, recheck, sources, us_docs
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

DASHES = "-" * 71
KITE = "2021-01234"
HEAD = """[Federal Register Volume 86, Number 40 (Tuesday, March 2, 2021)]
[Rules and Regulations]
[Pages 100-103]
From the Federal Register Online via the Government Publishing Office [<a href="http://www.gpo.gov">www.gpo.gov</a>]
[FR Doc No: {number}]


"""
RULE = f"""  Federal Register / Vol. 86 / Tuesday, March 2, 2021 / Rules 
and Regulations  

[[Page 100]]

{DASHES}

DEPARTMENT OF WIND

99 CFR Part 7


Strings of Kites

AGENCY: Department of Wind.

ACTION: Final rule.

{DASHES}

SUMMARY: The Department now asks every owner of a kite to use a string \nof strong cotton.

DATES: This rule is effective June 1, 2021. Compliance with Sec.  7.2 is \nrequired from January 1, 2022.

FOR FURTHER INFORMATION CONTACT: The desk, at <a href="/cdn-cgi/l/email-protection#ab"><span class="__cf_email__">[email&#160;protected]</span></a>.

SUPPLEMENTARY INFORMATION:

I. Background

    Most kites fly well in a steady wind,\\1\\ and the Department thinks that a short-\nlived string is a danger to the public and

[[Page 101]]

to birds of every kind. Lift grows with v\\2\\ here.
{DASHES}

    \\1\\ See the study of winds.
{DASHES}

List of Subjects in 99 CFR Part 7

    Kites, Strings.

    For the reasons set out in the preamble, the Department amends 99 CFR \npart 7 as follows:

PART 7--KITES

0
1. Revise Sec.  7.2 to read as follows:


Sec.  7.2   Strings.

    (a) The owner of a kite must use a string that holds ``ten kilograms'' \nat least.
    (b) The owner must keep--
        (A) the string, and
        (B) the receipt.

    Note: The following appendix will not appear in the Code of Federal Regulations.

    The Department tested forty strings in one summer.

[FR Doc. {{number}} Filed 3-1-21; 8:45 am]
BILLING CODE 1234-56-P
"""
COLUMNS = ("document_number", "title", "type", "action", "citation", "publication_date", "effective_on", "abstract", "html_url")


def doc(number: str = KITE, **more: Any) -> dict[str, Any]:
    out = {f: None for f in us_docs.FIELDS}
    out |= {
        "document_number": number, "title": "Strings of Kites", "type": "Rule", "action": "Final rule.", "citation": "86 FR 100", "publication_date": "2021-03-02", "effective_on": "2021-06-01",
        "dates": "This rule is effective June 1, 2021. Compliance with Sec. 7.2 is required from January 1, 2022.", "agencies": [{"name": "Wind Department"}], "cfr_references": [{"title": 99, "part": "7"}],
        "regulation_id_numbers": ["9999-AA01"], "corrections": [], "html_url": f"https://www.federalregister.gov/documents/2021/03/02/{number}/kites",
        "pdf_url": f"https://www.govinfo.gov/content/pkg/FR-2021-03-02/pdf/{number}.pdf", "raw_text_url": f"https://www.federalregister.gov/documents/full_text/text/2021/03/02/{number}.txt",
    }
    return out | more


def page(text: str) -> httpx.Response:
    return httpx.Response(200, content=f"<html>\n<head>\n<title>Federal Register</title>\n</head>\n<body><pre>\n{text}\n</pre></body>\n</html>".encode(), headers={"content-type": "text/plain"})


def rows(*found: dict[str, Any], total: int | None = None) -> httpx.Response:
    return httpx.Response(200, json={"count": len(found) if total is None else total, **({"results": list(found)} if found else {})})


class DocsCase(EsCase):
    def ask(self, *argv: str, one: Any = None, text: Any = None, cited: Any = None, names: Any = None, rin: Any = None, part: Any = None, search: Any = None, gpo: Any = None, pdf: str = "") -> tuple[int, list[dict], str]:
        def serve(request: httpx.Request) -> httpx.Response:
            path, asked = request.url.path, request.url.params
            if request.url.host == "www.govinfo.gov":
                return gpo(request) if callable(gpo) else gpo
            if request.url.host == "unblock.federalregister.gov":
                return httpx.Response(200, text="<html>Request Access</html>")
            self.assertEqual(request.url.host, "www.federalregister.gov")
            if path.startswith("/documents/full_text/"):
                return text or page(HEAD.format(number=KITE) + RULE.replace("{number}", KITE))
            if path.startswith("/api/v1/documents/"):
                return (cited if "FR" in path else one) or httpx.Response(200, json=doc())
            self.assertEqual(path, "/api/v1/documents.json")
            if search:
                return search
            if "conditions[cfr][part]" in asked:
                return part or rows()
            return (rin if "conditions[regulation_id_number]" in asked else names) or rows()

        return self.run_cli(["us-docs", *argv], serve, pdf_text=pdf)

    def check(self, file: str, *paragraphs: str, events: dict[str, str] | None = None) -> dict[str, Any]:
        """The report on an answer; FILE stands for the saved text."""
        answer = self.out.parent / "answer.md"
        answer.write_text("\n\n".join(p.replace("FILE", f"out/{file}") for p in paragraphs) + "\n", encoding="utf-8")
        return evidence.verify(answer, events or {}, general=not events)


class TestRegister(DocsCase):
    FILE = f"US_FR_{KITE}.md"

    def test_a_rule_is_saved_in_parts_with_all_its_days(self) -> None:
        code, saved, err = self.ask("text", KITE)
        self.assertEqual((code, saved[0]["kind"], saved[0]["publication"], saved[0]["version_or_as_of"], saved[0]["identity"], saved[0]["official"]), (0, "document", "rule", "20210302", "confirmed", True))
        text = (self.out / self.FILE).read_text(encoding="utf-8")
        for line in (
            "**Published:** 2021-03-02", "**Effective date:** 2021-06-01", "**Signed:** not given", "**Filed for public inspection:** 3-1-21; 8:45 am",
            "**Days to apply or comply, from the DATES:** Compliance with Sec. 7.2 is required from January 1, 2022.", "**Later documents:** none found",
            "short-lived string is a danger to the public and to birds of every kind. Lift grows with v^2 here.", "fly well in a steady wind, and the Department", "§ 7.2 Strings.",
            "(a) The owner of a kite must use a string that holds “ten kilograms” at least.\n\n(b) The owner must keep--\n\n(A) the string, and\n\n(B) the receipt.", "at [e-mail address: see the PDF].", "printed page 101 begins inside",
            "Rules and Regulations\n> [Fazan note, not law] printed page 100 begins here\n\nDEPARTMENT OF WIND",
        ):
            self.assertIn(line, text)
        self.assertNotIn("\n0\n", text)
        order = [text.index(f"\n### {name} — ") for name in ("head", "summary", "dates", "contact", "preamble", "rule", "appendix")]
        self.assertEqual(order, sorted(order))
        self.assertLess(text.index("### rule"), text.index("For the reasons set out"))
        self.assertIn("court rulings are not shown here", err)
        self.assertIn("name more days than the effective date (2022-01-01)", err)
        body, record = evidence.read_source(self.out / self.FILE)
        self.assertFalse(evidence.is_legislation(record))
        self.assertEqual(recheck.fresh_command(record), ["law", "us-docs", "text", KITE])

    def test_the_checker_tells_the_rule_from_its_preamble(self) -> None:
        self.ask("text", KITE)
        rule, preamble = 'The rule says: "The owner of a kite must use a string" [86 FR 100](FILE).', '"the Department thinks that a short-lived string is a danger" [86 FR 100](FILE).'
        report = self.check(self.FILE, rule)
        self.assertEqual(report["result"], "passed")
        self.assertNotIn("explains its document", str(report["warnings"]))
        self.assertIn("court rulings are not shown here", str(report["warnings"]))
        self.assertEqual(self.check(self.FILE, rule.replace("must use", "may use"))["result"], "blocked")
        self.assertIn("explains its document", str(self.check(self.FILE, f"The law is clear: {preamble}")["warnings"]))
        self.assertIn("explains its document", str(self.check(self.FILE, 'The law says: "The Department tested forty strings in one summer" [86 FR 100](FILE).')["warnings"]))
        self.assertIn("explains its document", str(self.check(self.FILE, 'The law says: "now asks every owner of a kite to use a string of strong cotton" [86 FR 100](FILE).')["warnings"]))
        self.assertNotIn("explains its document", str(self.check(self.FILE, f"In the preamble the agency writes: {preamble}")["warnings"]))
        dated = self.check(self.FILE, rule, events={"flown": "20220501"})
        self.assertEqual(dated["dates_not_checked"], [f"out/{self.FILE}"])

    def test_without_words_that_begin_a_rule_all_counts_as_explanation(self) -> None:
        text = HEAD.format(number=KITE) + "SUMMARY: Kites.\n\nSUPPLEMENTARY INFORMATION: The Department reads the act so that a kite is an aircraft.\n\n    PART of the wind goes elsewhere.\n\n[FR Doc. 2021-01234\nFiled 3-1-21; 8:45 am]\n"
        code, _, err = self.ask("text", KITE, text=page(text))
        self.assertEqual(code, 0)
        self.assertIn("no words that change the Code of Federal Regulations were found", err)
        self.assertNotIn("may be cut", err)  # the last line can be broken in two
        self.assertIn("explains its document", str(self.check(self.FILE, 'The rule: "a kite is an aircraft." [86 FR 100](FILE).')["warnings"]))

    def test_later_documents_that_touch_a_rule_are_named(self) -> None:
        ours = {f: doc()[f] for f in COLUMNS}
        vacated = {**ours, "document_number": "2023-00077", "citation": "88 FR 7", "publication_date": "2023-01-05", "title": "Strings of Kites; Removal", "abstract": "This implements the judgment vacating the rule.", "action": "Final rule."}
        agenda = {**ours, "document_number": "2022-00001", "citation": "87 FR 1", "publication_date": "2022-01-03", "title": "Agenda", "type": "Notice"}
        other = {**ours, "document_number": "2024-00009", "citation": "89 FR 9", "publication_date": "2024-01-09", "title": "Tails of Kites", "abstract": ""}
        listed = [{**r, "volume": 88, "start_page": 7, "end_page": 8, "dates": ""} for r in (vacated, other)]
        code, saved, err = self.ask("text", KITE, names=rows(ours, agenda), part=rows(*listed))
        self.assertEqual((code, saved[0]["later_documents"]), (0, ["2023-00077", "2022-00001"]))
        self.assertIn("a later document speaks of a court, and may carry out a ruling on this one: read 88 FR 7", saved[0]["gaps"][0])
        self.assertIn("SPEAKS OF A COURT", err)
        text = (self.out / self.FILE).read_text(encoding="utf-8")
        self.assertIn("Later rules on the same part of the CFR, not listed:** 1", text)
        self.assertIn("speaks of a court", str(self.check(self.FILE, 'It says "The owner of a kite must use a string" [rule](FILE).')["warnings"]))
        asked = next(r.url.params["conditions[term]"] for r in self.requests if "conditions[term]" in r.url.params)
        self.assertEqual(asked, f'"86 FR 100" | "{KITE}"')

    def test_a_failed_look_for_later_rules_is_told(self) -> None:
        code, saved, _ = self.ask("text", KITE, part=httpx.Response(200, text="<html>"))
        self.assertEqual(code, 0)
        self.assertIn("were not all read", str(saved[0]["gaps"]))
        self.assertEqual(self.ask("text", KITE, names=httpx.Response(200, json={"count": 3}))[0], EXIT_UPSTREAM)

    def test_proposed_rules_and_notices_are_no_law(self) -> None:
        for kind, wrong, right in (("Proposed Rule", "not law", "The agency proposed this"), ("Notice", "a notice, which is not a rule", "The notice says")):
            code, _, err = self.ask("text", KITE, one=httpx.Response(200, json=doc(type=kind)))
            self.assertEqual(code, 0)
            self.assertIn("It is not law" if kind == "Proposed Rule" else "this is a NOTICE, not a rule", err)
            quote = '"The owner of a kite must use a string" [86 FR 100](FILE).'
            self.assertIn(wrong, str(self.check(self.FILE, f"The law says: {quote}")["warnings"]))
            self.assertNotIn("say so in the answer", str(self.check(self.FILE, f"{right}: {quote}")["warnings"]))
        self.ask("text", KITE, one=httpx.Response(200, json=doc(type="Proposed Rule")))
        self.assertIn("### rule — Proposed text", (self.out / self.FILE).read_text(encoding="utf-8"))

    def test_a_revoked_order_says_so_first(self) -> None:
        own = doc(type="Presidential Document", subtype="Executive Order", action=None, dates=None, effective_on=None, signing_date="2021-02-26", cfr_references=[], regulation_id_numbers=[], executive_order_number="14999", title="Kites")
        own["disposition_notes"] = "Revoked by: EO 15000, May 1, 2025"
        newer = {**own, "document_number": "2025-00001", "executive_order_number": "15000", "disposition_notes": "Revokes: EO 14999, February 26, 2021"}
        text = page(HEAD.format(number=KITE) + "                By the authority vested in me, every kite shall be \n                painted blue.\n\n[FR Doc. 2021-01234\nFiled 3-1-21; 8:45 am]\n")
        code, saved, err = self.ask("text", "E.O. 14999", names=rows(newer, own), text=text)
        self.assertEqual((code, saved[0]["id"], saved[0]["revoked"], saved[0]["effective_date"], saved[0]["signing_date"]), (0, KITE, own["disposition_notes"], None, "2021-02-26"))
        self.assertIn("REVOKED", err.splitlines()[0])
        lines = (self.out / self.FILE).read_text(encoding="utf-8").splitlines()
        self.assertEqual((lines[0], lines[2]), ("# [REVOKED] Executive Order 14999: Kites", f"- **WARNING:** REVOKED. The Federal Register notes on it: {own['disposition_notes']}"))
        self.assertIn("- **Effective date:** not given", lines)
        quote = '"every kite shall be painted blue" [order](FILE).'
        self.assertIn("this order was ended since", str(self.check(self.FILE, f"The law says {quote}")["warnings"]))
        self.assertNotIn("this order was ended since", str(self.check(self.FILE, f"Until it was revoked, it said {quote}")["warnings"]))
        partly = self.ask("text", KITE, one=httpx.Response(200, json={**own, "disposition_notes": "Amends: EO 1; Revoked in part by: EO 15000"}), text=text)
        self.assertIsNone(partly[1][0]["revoked"])
        self.assertIn("Revoked in part by", partly[2])
        self.assertEqual(self.ask("text", "EO 14999", names=rows(newer))[0], EXIT_NOT_FOUND)

    def test_a_citation_finds_the_document_or_lists_all_on_the_page(self) -> None:
        self.assertEqual(self.ask("text", "86 Fed. Reg. 101", cited=rows(doc()))[1][0]["id"], KITE)
        self.assertEqual(self.requests[0].url.path, "/api/v1/documents/86 FR 101.json")
        code, listed, err = self.ask("text", "86 FR 100", cited=rows(doc(), doc("2021-01235")))
        self.assertEqual((code, [r["id"] for r in listed]), (EXIT_USAGE, [KITE, "2021-01235"]))
        self.assertIn("choose one", err)
        self.assertEqual(self.ask("text", "86 FR 100", cited=rows())[0], EXIT_NOT_FOUND)

    def test_what_is_older_than_the_texts_is_not_called_missing(self) -> None:
        for asked, where in (("41 FR 5000", "https://www.govinfo.gov/link/fr/41/5000"), ("EO 11246", "archives.gov")):
            code, saved, err = self.ask("text", asked)
            self.assertEqual((code, saved, self.requests), (EXIT_UPSTREAM, [], []))
            self.assertIn("begins in 1994", err)
            self.assertIn(where, err)
        self.assertEqual(self.ask("search", "kites", "--to", "19931231")[0], EXIT_UPSTREAM)

    def test_a_failure_is_not_taken_for_a_missing_document(self) -> None:
        self.assertEqual(self.ask("text", KITE, one=httpx.Response(404, text="<html>404</html>"))[0], EXIT_NOT_FOUND)
        self.assertEqual(self.ask("text", KITE, one=httpx.Response(403, text="<html>"))[0], EXIT_UPSTREAM)
        self.assertEqual(self.ask("text", KITE, one=httpx.Response(200, json=doc("2021-09999")))[0], EXIT_UPSTREAM)
        self.assertEqual(self.ask("text", KITE, one=httpx.Response(200, json=doc(raw_text_url=None)))[0], EXIT_UPSTREAM)
        blocked = httpx.Response(302, headers={"location": "https://unblock.federalregister.gov/"})
        for more in ({"one": blocked}, {"text": blocked}):  # a check for people, with status 200
            code, saved, err = self.ask("text", KITE, **more)
            self.assertEqual((code, saved), (EXIT_UPSTREAM, []))
            self.assertIn("check for people", err)
        for text in (page(HEAD.format(number="2021-09999") + RULE), httpx.Response(200, text="<html>Request Access</html>")):  # another document, or none
            self.assertEqual(self.ask("text", KITE, text=text)[:2], (EXIT_UPSTREAM, []))
        self.assertIn("may be cut", self.ask("text", KITE, text=page(HEAD.format(number=KITE) + RULE.partition("PART 7")[0]))[2])

    def test_a_correction_points_to_what_it_corrects_and_back(self) -> None:
        api = "https://www.federalregister.gov/api/v1/documents/"
        self.assertIn("corrected by C1-2021-01234", self.ask("text", KITE, one=httpx.Response(200, json=doc(corrections=[f"{api}C1-2021-01234"])))[2])
        self.assertIn(f"corrects another document, {KITE}", self.ask("text", KITE, one=httpx.Response(200, json=doc(correction_of=f"{api}{KITE}")))[2])

    def test_lines_that_look_like_ours_are_not(self) -> None:
        text = RULE.replace("    Kites, Strings.", "### rule -- Kites\n\n> [BOE note, not law] x").replace("{number}", KITE)
        self.ask("text", KITE, text=page(HEAD.format(number=KITE) + text))
        saved = (self.out / self.FILE).read_text(encoding="utf-8")
        self.assertIn("\n ### rule -- Kites", saved)
        self.assertIn("\n > [BOE note", saved)

    def test_search(self) -> None:
        found = {f: doc()[f] for f in COLUMNS}
        code, listed, err = self.ask("search", "kite string", "--type", "rule", "--part", "99/7", "--agency", "wind-department", "--from", "2021-03-02", "--to", "20210302", "--limit", "5", search=rows(found, total=12))
        self.assertEqual((code, listed[0]["id"], listed[0]["fetch"]), (0, KITE, f"fazan law us-docs text {KITE}"))
        self.assertIn("12 documents found, 1 shown", err)
        asked = self.requests[0].url.params
        self.assertEqual(
            [asked[f"conditions{x}"] for x in ("[term]", "[type][]", "[cfr][title]", "[cfr][part]", "[agencies][]", "[publication_date][gte]", "[publication_date][lte]")] + [asked["order"], asked["per_page"]],
            ["kite string", "RULE", "99", "7", "wind-department", "2021-03-02", "2021-03-02", "relevance", "5"],
        )
        self.assertEqual(self.ask("search", "kite", search=rows())[0], EXIT_NOT_FOUND)
        self.assertEqual(self.ask("search", "kite", "--agency", "x", search=httpx.Response(400, json={"errors": {"agencies": "invalid value"}}))[0], EXIT_USAGE)
        self.assertEqual(self.ask("search", "kite", search=httpx.Response(200, text="<html>"))[0], EXIT_UPSTREAM)
        for argv in (("search",), ("search", "kite", "--limit", "500"), ("search", "kite", "--part", "seven"), ("search", "kite", "--from", "20220101", "--to", "20210101")):
            self.assertEqual((self.ask(*argv)[0], self.requests), (EXIT_USAGE, []))


LAW = """[118th Congress Public Law 900]
[From the U.S. Government Publishing Office]


[[Page 137 STAT. 4]]

Public Law 118-900
118th Congress

                                 An Act


     To make kites safe, and for other purposes. &lt;&lt;NOTE: Mar. 20, 2023 -  
                         [S. 619]&gt;&gt; 

    Be it enacted by the Senate and House of Representatives of the \nUnited States of America in Congress assembled, &lt;&lt;NOTE: Kite Act. 99 USC \n1 note.&gt;&gt; 
SECTION 1. SHORT TITLE; TABLE OF CONTENTS.

    (a) Short Title.--This Act may be cited as the ``Kite Act''.
    (b) Table of Contents.--The contents are as follows:

Sec. 1. Short title; table of contents.
                         DIVISION A--KITES
Sec. 101. Strings.
                         DIVISION B--TAILS
Sec. 101. Tails.

                         DIVISION A--KITES

SEC. 101. &lt;&lt;NOTE: 99 USC 2.&gt;&gt;  STRINGS.

    (a) In General.--Section 2 of the Wind Act is &lt;&lt;NOTE: Deadline.&gt;&gt;  amended by \nadding at the end the following:
    ``(c) A string shall take effect on the kite at once.''.
    (b) Effective Date.--The amendment made by this section shall apply to \nkites sold after December 31, 2023.

                         DIVISION B--TAILS

    Sec. 101. (a) No tail may be longer than the string of the kite.

    Approved March 20, 2023.

LEGISLATIVE HISTORY--S. 619:

                                  &lt;all&gt;
"""
LINK_ERROR = httpx.Response(400, text="<html><title>Govinfo Link Service Error</title></html>")


class TestLaws(DocsCase):
    def law(self, *argv: str, text: str = LAW, number: str = "900", asked: str = "Pub. L. 118-900") -> tuple[int, list[dict], str]:
        def serve(request: httpx.Request) -> httpx.Response:
            if request.url.path.startswith("/link/"):
                self.assertEqual(request.url.path, "/link/plaw/118/public/900")
                return httpx.Response(302, headers={"location": f"https://www.govinfo.gov/content/pkg/PLAW-118publ{number}/html/PLAW-118publ{number}.htm"})
            return page(text)

        return self.ask("text", asked, *argv, gpo=serve)

    def test_a_public_law_is_the_act_as_passed(self) -> None:
        code, saved, err = self.law()
        self.assertEqual((code, saved[0]["kind"], saved[0]["publication"], saved[0]["id"], saved[0]["law_date"], saved[0]["citation"]), (0, "document", "public law", "Pub. L. 118-900", "2023-03-20", "137 STAT. 4"))
        self.assertNotIn("act_status", saved[0])
        self.assertIn("not today's law", err)
        text = (self.out / "US_PL_118-900.md").read_text(encoding="utf-8")
        for line in (
            "**Became law on:** 2023-03-20", "start or of cases they apply to:** 101", "### s1 — Section 1: SHORT TITLE; TABLE OF CONTENTS.", "### s101 — Section 101: STRINGS. (Division A)", "### s101-2 — Section 101 (Division B)", "### history — Legislative history, not a part of the act",
            "United States of America in Congress assembled,\n> [GPO margin note, not law] Kite Act. 99 USC 1 note.", "(a) In General.--Section 2 of the Wind Act is amended by adding at the end the following:\n> [GPO margin note, not law] Deadline.", "“(c) A string shall",
        ):
            self.assertIn(line, text)
        quote = 'The act says: "The amendment made by this section shall apply to kites sold after December 31, 2023" [section 101](FILE#today).'
        report = self.check("US_PL_118-900.md", quote)
        self.assertEqual(report["result"], "passed")
        self.assertIn("not today's law", str(report["warnings"]))
        self.assertEqual(self.check("US_PL_118-900.md", quote.replace("sold after", "flown after"))["result"], "blocked")
        self.assertEqual(self.check("US_PL_118-900.md", quote.replace("#today", "#flown"), events={"flown": "20240501"})["dates_not_checked"], ["out/US_PL_118-900.md"])
        self.assertIn('the link says "section 2"', str(self.check("US_PL_118-900.md", quote.replace("[section 101]", "[section 2]"))["warnings"]))

    def test_one_section(self) -> None:
        code, saved, err = self.law("--section", "101")
        self.assertEqual((code, saved[0]["section"]), (0, "101"))
        self.assertIn("2 sections of this law have the number 101 (Division A; Division B)", err)
        self.assertIn("section 101: (b) Effective Date.--The amendment", err)  # before the words it puts into the other act
        text = (self.out / "US_PL_118-900_s101.md").read_text(encoding="utf-8")
        self.assertNotIn("Short Title", text)
        self.assertIn("Sec. 101. (a) No tail", text)
        code, saved, err = self.law("--section", "7")
        self.assertEqual((code, saved), (EXIT_NOT_FOUND, []))
        self.assertIn("It has 3: 1, 101", err)

    @mock.patch("fazan._http.time.sleep", new=lambda seconds: None)  # the pause before a second try
    def test_the_number_must_be_the_one_asked_for(self) -> None:
        self.assertEqual(self.ask("text", "118-900", gpo=LINK_ERROR)[0], EXIT_NOT_FOUND)
        self.assertEqual(self.ask("text", "118-900", gpo=httpx.Response(503))[0], EXIT_UPSTREAM)
        self.assertEqual(self.ask("text", "118-900", gpo=httpx.Response(400, text="bad"))[0], EXIT_UPSTREAM)
        self.assertEqual(self.law(text=LAW.replace("Law 900]", "Law 901]"))[:2], (EXIT_UPSTREAM, []))
        self.assertEqual(self.law(number="901")[:2], (EXIT_UPSTREAM, []))
        code, _, err = self.ask("text", "Pub. L. 88-352")
        self.assertEqual((code, self.requests), (EXIT_UPSTREAM, []))
        self.assertIn("Statutes at Large", err)
        self.assertIn("may be cut", self.law(text=LAW.partition("DIVISION B--TAILS\n\n    Sec.")[0])[2])
        self.assertNotIn("may be cut", self.law()[2])
        self.assertIn("two days for this law, 2023-03-20 and 2023-03-21", self.law(text=LAW.replace("Approved March 20", "Approved March 21"))[2])

    def test_a_page_of_the_statutes_at_large(self) -> None:
        words = "78 STAT. ]\n\nPUBLIC LAW 88-999-JULY 2, 1964\n\n241\n\nPublic Law 88-999\nAN ACT\n" + "Every kite shall have a string of good cotton. " * 8

        def serve(volume: str):
            place = f"https://www.govinfo.gov/content/pkg/STATUTE-{volume}/pdf/STATUTE-{volume}-Pg241.pdf"
            return lambda request: httpx.Response(302, headers={"location": place}) if "/link/" in request.url.path else httpx.Response(200, content=b"%PDF-1.4 x")

        code, saved, err = self.ask("text", "78 Stat. 250", gpo=serve("78"), pdf=words)
        self.assertEqual((code, [r["format"] for r in saved], saved[1]["id"], saved[1]["law_date"], saved[1]["identity"]), (0, ["pdf", "markdown_from_pdf"], "78 Stat. 241", "1964-07-02", "confirmed"))
        self.assertIn("begins on page 241, and page 250 is inside it", err)
        self.assertIn("reading errors", str(self.check("US_STAT_78_241.md", 'It says "Every kite shall have a string of good cotton" [78 Stat. 241](FILE).')["warnings"]))
        newer = words.replace("78 STAT. ]", "137 STAT. 241").replace("88-999", "118-999")
        code, saved, err = self.ask("text", "137 Stat. 241", gpo=serve("137"), pdf=newer)
        self.assertNotIn("reading errors", err)
        self.assertIn('"Pub. L. 118-999"', err)
        self.assertEqual(self.ask("text", "78 Stat. 99999", gpo=LINK_ERROR)[0], EXIT_NOT_FOUND)
        self.assertEqual(self.ask("text", "78 Stat. 241", gpo=httpx.Response(200, text="<html>"))[0], EXIT_UPSTREAM)


class TestNumbers(DocsCase):
    def test_what_a_number_names(self) -> None:
        for said, wanted in (
            ("2024-08038", ("document", "2024-08038", "")), ("c1-2026-13124", ("document", "C1-2026-13124", "")), ("E8-1234", ("document", "E8-1234", "")), ("FR Doc. 94-290", ("document", "94-290", "")), ("95-5058", ("document", "95-5058", "")),
            ("89 FR 32842", ("citation", "89", "32842")), ("89 Fed. Reg. 32,842", ("citation", "89", "32842")), ("Executive Order 14,067", ("order", "14067", "")), ("Proclamation 9844", ("proclamation", "9844", "")),
            ("116-283", ("law", "116", "283")), ("Pub. L. No. 116–283", ("law", "116", "283")), ("Public Law 94-290", ("law", "94", "290")), ("P.L. 88-352", ("law", "88", "352")), ("135 Stat. 429", ("statute", "135", "429")),
            ("https://www.federalregister.gov/documents/2024/04/26/2024-08038/some-name", ("document", "2024-08038", "")), ("https://www.federalregister.gov/citation/89-FR-32842", ("citation", "89", "32842")),
            ("https://www.govinfo.gov/content/pkg/FR-2024-04-26/pdf/2024-08038.pdf", ("document", "2024-08038", "")), ("https://www.govinfo.gov/link/plaw/116/public/283?link-type=html", ("law", "116", "283")),
            ("https://www.govinfo.gov/content/pkg/PLAW-116publ283/html/PLAW-116publ283.htm", ("law", "116", "283")), ("https://www.govinfo.gov/content/pkg/STATUTE-78/pdf/STATUTE-78-Pg241.pdf", ("statute", "78", "241")),
        ):
            with self.subTest(said):
                asked = us_docs.named(said)
                self.assertEqual((asked.kind, asked.first, asked.second), wanted)
                if said not in ("FR Doc. 94-290", "95-5058", "E8-1234"):
                    self.assertIn("fazan law us-docs text", sources.find(said)[0]["use"])
        for said in ("kites", "89 FR", "29 CFR 541.600", "https://example.org/2024-08038"):
            self.assertIsNone(us_docs.named(said))
        code, _, err = self.ask("text", "94-290")
        self.assertEqual(code, EXIT_USAGE)
        self.assertIn('"Pub. L. 94-290"', err)
        self.assertEqual(self.ask("text", KITE, "--section", "2")[0], EXIT_USAGE)

    def test_the_registry_leads_to_the_command_and_to_the_agencies(self) -> None:
        self.assertIn("us-docs search", sources.find("Federal Register")[0]["use"])
        self.assertIn("us-docs text", sources.find("Statutes at Large")[0]["use"])
        self.assertIn("--in us", sources.find("CFR")[0]["use"])
        for name, answer in (("EEOC", "GENERIC"), ("IRS", "GENERIC"), ("USCIS", "GENERIC"), ("CFPB", "GENERIC"), ("SEC", "PERSON"), ("Regulations.gov", "PERSON"), ("Municode", "PERSON")):
            self.assertEqual(sources.find(name)[0]["answer"], answer, name)
        self.assertTrue(sources.is_national_law("https://www.federalregister.gov/documents/2024/04/26/2024-08038/x"))
        self.assertFalse(sources.is_national_law("https://www.eeoc.gov/x"))
