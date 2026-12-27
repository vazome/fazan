"""Offline tests for fazan/icj.py, on an invented case in the form of the Court's site and of its printed decisions."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest import mock

import httpx

from fazan import _law, evidence, recheck, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

FILES = "https://www.icj-cij.org/sites/default/files/case-related/901/901-20220722-"
NAME = "Flying of Kites (Kiteland v. Windland: 3 States intervening)"
RULE = "Whoever holds the string of a kite answers for the kite."
JUDGMENT = f"INTERNATIONAL COURT OF JUSTICE\n\nYEAR 2022\n\n22 July 2022\n\nFLYING OF KITES\n(KITELAND v.\nWINDLAND)\n\nPRELIMINARY OBJECTIONS\n\nJUDGMENT\n\n1. The Applicant argues much.\n\n2. {RULE}\n" + "More words. " * 40
DISSENT = "DISSENTING OPINION OF JUDGE XÚE\n\n1. The wind has no master and pays for nothing at all.\n" + "More words. " * 40


def paper(title: str, end: str, *subs: str, langs: tuple[str, ...] = ("English", "French")) -> str:
    buttons = "".join(f'<a href="{FILES}{end}-{lang[:2].lower()}.pdf" class="file-button">{lang}</a>' for lang in langs)
    return f'<div class="cases-document"><div class="title-wrapper"><a href="{FILES}{end}-en.pdf" class="title"><p>{title}</p></a></div><div class="file-buttons">{buttons}</div><div class="subdocuments">{"".join(subs)}</div></div>'


def opinion(title: str, end: str) -> str:
    return f'<div class="subdocument "><a href="{FILES}{end}-en.pdf"><h6><p>{title}</p></h6></a><div class="file-buttons "><a href="{FILES}{end}-en.pdf" class="file-button">English</a></div></div>'


def page(*papers: str, name: str = NAME) -> httpx.Response:
    return httpx.Response(200, html=f'<html><body><h1 class="title"><span class="field field--name-title">{name}</span></h1><div class="cases-documents">{"".join(papers)}</div></body></html>')


MAIN = paper("Judgment of 22 July 2022", "jud-01-00", opinion("Dissenting Opinion of Judge Xue", "jud-01-01"), opinion("Declaration of Judge ad hoc Kite", "jud-01-02"))


class TestIcj(EsCase):
    def ask(self, *argv: str, judgments: httpx.Response | None = None, orders: httpx.Response | None = None) -> tuple[int, list[dict], str]:
        def serve(request: httpx.Request) -> httpx.Response:
            self.assertFalse(request.url.path.endswith(".pdf"))  # they stand behind a check for people
            return {"judgments": judgments or page(MAIN), "orders": orders or page(paper("Order of 23 January 2020", "ord-01-00")), "advisory-opinions": page()}[request.url.path.rpartition("/")[2]]

        return self.run_cli(["icj", *argv], serve)

    def add(self, end: str = "jud-01-00-en", text: str = JUDGMENT, body: bytes = b"%PDF-1.7 x", **how: httpx.Response) -> tuple[int, list[dict], str]:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "saved.pdf").write_bytes(body)
        self.folder = folder / "sources"
        with mock.patch.object(_law, "pdf_text", return_value=text), mock.patch.object(_law, "told_scans", return_value={}):
            return self.ask("add", str(folder / "saved.pdf"), f"{FILES}{end}.pdf", "--out", str(self.folder), **how)

    def check(self, answer: str) -> dict:
        path = self.folder.parent / "answer.md"
        path.write_text(answer.format(f"sources/{next(self.folder.glob('*.md')).name}"), encoding="utf-8")
        return evidence.verify(path, {}, general=True)

    def test_the_list_sets_the_opinions_of_judges_apart(self) -> None:
        for asked in ("901", "https://www.icj-cij.org/case/901/judgments"):
            code, rows, err = self.ask("list", asked)
            self.assertEqual(code, 0, err)
            self.assertEqual([(r["type"], r["by"], r.get("added_to")) for r in rows], [
                ("Judgment", "International Court of Justice", None), ("Dissenting opinion", "one or more judges, not the Court", "Judgment of 22 July 2022"), ("Declaration", "one or more judges, not the Court", "Judgment of 22 July 2022"),
                ("Order", "International Court of Justice", None),
            ])
        self.assertEqual([r["title"] for r in self.ask("list", "901", "--date", "2020-01-23")[1]], ["Order of 23 January 2020"])
        self.assertEqual(self.ask("list", "901", "--date", "2021-01-23")[0], EXIT_NOT_FOUND)

    def test_an_address_leads_to_the_list(self) -> None:
        for address in ("https://www.icj-cij.org/case/901", f"{FILES}jud-01-00-en.pdf"):
            self.assertEqual(sources.find(address)[0]["use"], "fazan law icj list 901")

    def test_a_site_that_fails_is_no_empty_case(self) -> None:
        wrong = (
            httpx.Response(500, text="x"), httpx.Response(200, text=""), httpx.Response(200, html="<html>Just a moment...</html>"), page(paper("Press release", "jud-01-00")), page(paper("Judgment", "jud-01-00")), page(paper("Judgment of 22 July 2022", "jud-01-00", langs=())),
            page(MAIN.replace("case-related/901/", "case-related/902/")), page(MAIN, opinion("Dissenting Opinion of Judge Xue", "jud-02-01")), page(MAIN.replace("Dissenting Opinion of Judge Xue", "")),
        )
        for answer in wrong:
            code, rows, err = self.ask("list", "901", judgments=answer)
            self.assertEqual((code, rows), (EXIT_UPSTREAM, []), err)
        self.assertEqual(self.ask("list", "901", judgments=page(), orders=page())[0], EXIT_NOT_FOUND)
        for asked in ("0", "x", "https://kites.example/case/901"):
            self.assertEqual(self.ask("list", asked)[0], EXIT_USAGE)

    def test_a_judgment_that_the_user_saved(self) -> None:
        code, rows, err = self.add()
        self.assertEqual(code, 0, err)
        r = rows[1]
        self.assertEqual((r["kind"], r["id"], r["type"], r["decision_date"], r["identity"], r["via"], r["official"]), ("judgment", "ICJ 901", "Judgment", "2022-07-22", "confirmed", "user", True))
        self.assertEqual(self.check(f'The Court held: "{RULE}" [ICJ]({{}}).\n')["result"], "passed")
        self.assertEqual(self.check('The Court held: "Whoever cuts the string of a kite answers for the kite." [ICJ]({}).\n')["result"], "blocked")
        self.assertIsNone(recheck.fresh_command(r))  # reading the same file again would prove nothing

    def test_words_of_a_judge_are_not_those_of_the_court(self) -> None:
        code, rows, err = self.add("jud-01-01-en", DISSENT)
        self.assertEqual((code, rows[1]["kind"], rows[1]["type"], rows[1]["identity"]), (0, "document", "Dissenting opinion", "unconfirmed"), err)
        quote = '"The wind has no master and pays for nothing at all."'
        self.assertTrue(any("dissent" in w.lower() for w in self.check(f"The Court held: {quote} [ICJ]({{}}).\n")["warnings"]))
        self.assertFalse(any("so they" in w or "say so" in w for w in self.check(f"Judge Xue, dissenting, wrote: {quote} [ICJ]({{}}).\n")["warnings"]))

    def test_a_file_that_is_not_the_decision_is_not_saved(self) -> None:
        for end, text in (
            ("jud-01-00-en", DISSENT), ("jud-01-00-en", JUDGMENT.replace("22 July 2022", "23 July 2022")), ("jud-01-00-en", JUDGMENT.replace("WINDLAND", "CALMLAND")), ("jud-01-00-en", JUDGMENT.replace("JUDGMENT", "ORDER")),
            ("jud-01-00-en", JUDGMENT.replace("INTERNATIONAL COURT", "KITE COURT")), ("jud-01-01-en", JUDGMENT), ("jud-01-01-en", DISSENT.replace("DISSENTING", "SEPARATE")), ("jud-01-02-en", DISSENT), ("jud-01-00-en", ""),
        ):
            with self.subTest(end=end, text=text[:60]):
                code, rows, err = self.add(end, text)
                self.assertEqual((code, rows, self.folder.exists()), (EXIT_NOT_FOUND, [], False), err)
        self.assertEqual(self.add("jud-09-00-en")[0], EXIT_NOT_FOUND)  # the page does not name it
        self.assertEqual(self.add("jud-01-00-fr")[0], EXIT_USAGE)
        self.assertEqual(self.add(body=b"<html>Just a moment...</html>")[0], EXIT_USAGE)
        self.assertEqual(self.add(judgments=httpx.Response(403))[0], EXIT_UPSTREAM)


if __name__ == "__main__":
    unittest.main()
