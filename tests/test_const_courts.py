"""Offline tests for fazan/const_courts.py, on small invented decisions in the form of each court's site."""
from __future__ import annotations

import httpx

from fazan import evidence, recheck, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase, html


class CourtCase(EsCase):
    country = ""

    def ask(self, number: str, page: httpx.Response) -> tuple[int, list[dict], str]:
        return self.run_cli(["const-courts", "text", self.country, number], lambda request: page)

    def saved(self) -> str:
        return evidence.read_source(next(self.out.glob("*.md")))[0]

    def check(self, quote: str, said: str = "The court held") -> dict:
        path, source = self.out.parent / "answer.md", next(self.out.glob("*.md"))
        path.write_text(f'{said}: "{quote}" [decision](out/{source.name}).\n')
        return evidence.verify(path, {}, general=True)

    def refused(self, number: str, page: httpx.Response, code: int) -> str:
        found, rows, err = self.ask(number, page)
        self.assertEqual((found, rows, self.out.exists()), (code, [], False), err)
        return err


class TestPortugal(CourtCase):
    country = "pt"
    HEAD = "<p>ACÓRDÃO Nº 901/2023</p><p>Processo n.º 1/2023</p>"
    TEXT = (
        "<p>Acordam, em conferência, na 3.ª Secção do Tribunal Constitu\u00adcional</p><p>I – Relatório</p><p>Diz a decisão recorrida: «Lisboa, 3 de fevereiro de 2023».</p>"
        "<p>II – Fundamentação</p><p>Quem segura o fio responde pelo papagaio de papel, mesmo sem vento.</p>"
    )
    SIGNED = "<p>Lisboa, 19 de maio de 2023 - <i>Relatora</i> - <i>Segundo Juiz</i> (vencido, nos termos da declaração junta)</p>"
    OPINION = "<p>DECLARAÇÃO DE VOTO</p><p>Votei vencido porque o vento é que responde pelo papagaio de papel.</p><p>Lisboa, 20 de maio de 2023</p>"

    def page(self, body: str) -> httpx.Response:
        return html(f"<html><body><p>TC &gt; Acordãos &gt; Acórdão 901/2023</p><div class='textoacordao tc18acordaos'><div id='acimport'>{body}</div></div><p>© Tribunal Constitucional</p></body></html>")

    def test_a_decision_is_saved_with_what_proves_it(self) -> None:
        for asked in ("901/2023", "Acórdão n.º 901/2023", "ACÓRDÃO DO TRIBUNAL CONSTITUCIONAL N.º 901/2023", "https://www.tribunalconstitucional.pt/tc/acordaos/20230901.html"):
            with self.subTest(asked):
                code, rows, err = self.ask(asked, self.page(self.HEAD + self.TEXT + self.SIGNED + self.OPINION))
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["html", "markdown_from_html"]), err)
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["decision_date"], r["version_or_as_of"], r["language"]), ("Acórdão 901/2023", "judgment", True, "pt", "2023-05-19", "2023-05-19", "Portuguese"))
                self.assertIn("archives", r["authentic"])
                self.assertEqual(self.requests[0].url.path, "/tc/acordaos/20230901.html")
        self.assertIn("Tribunal Constitucional", self.saved())
        self.assertNotIn("Acordãos >", self.saved())

    def test_right_words_pass_and_changed_ones_block(self) -> None:
        self.ask("901/2023", self.page(self.HEAD + self.TEXT + self.SIGNED + self.OPINION))
        good = self.check("Quem segura o fio responde pelo papagaio de papel, mesmo sem vento")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "own" in w]), ("passed", []))
        self.assertEqual(self.check("Quem larga o fio responde pelo papagaio de papel, mesmo sem vento")["result"], "blocked")
        self.assertIn("Separate opinion", " ".join(self.check("o vento é que responde pelo papagaio de papel")["warnings"]))
        self.assertEqual(recheck.fresh_command(evidence.read_source(next(self.out.glob("*.md")))[1]), ["law", "const-courts", "text", "pt", "901/2023"])

    def test_an_old_number_and_a_certificate_after_the_names(self) -> None:
        body = self.HEAD.replace("901/2023", "1/85") + self.TEXT + f"<p>Lisboa, 9 de Janeiro de 1985. — Relator</p><p>{'O relator certifica os votos de conformidade. ' * 8}</p>"
        code, rows, err = self.ask("1/85", self.page(body))
        self.assertEqual((code, rows[1]["id"], rows[1]["decision_date"]), (0, "Acórdão 1/1985", "1985-01-09"), err)
        self.assertNotIn("Separate opinion", self.saved())

    def test_a_dissent_without_a_title_is_set_apart(self) -> None:
        self.ask("901/2023", self.page(self.HEAD + self.TEXT + self.SIGNED + f"<p>{'Não acompanho a decisão sobre o papagaio. ' * 8}</p>"))
        self.assertIn("## Separate opinion", self.saved())

    def test_what_does_not_prove_itself_is_not_saved(self) -> None:
        whole = self.HEAD + self.TEXT + self.SIGNED
        for name, body in {
            "empty": "", "another number": whole.replace("901/2023", "902/2023"), "another year": whole.replace("901/2023", "901/2022"), "number only quoted": "<p>Vem este acórdão corrigir.</p>" * 13 + whole,
            "no day": self.HEAD + self.TEXT, "day of another year": whole.replace("19 de maio de 2023", "19 de maio de 2022"),
        }.items():
            with self.subTest(name):
                self.assertIn("nothing was saved", self.refused("901/2023", self.page(body), EXIT_NOT_FOUND))
        self.refused("901/2023", html("<html><body><h1>Manutenção</h1></body></html>"), EXIT_NOT_FOUND)
        self.refused("901/2023", httpx.Response(404, text="x"), EXIT_NOT_FOUND)
        self.refused("901/2023", httpx.Response(200, text=""), EXIT_UPSTREAM)
        self.refused("268-2023", self.page(whole), EXIT_USAGE)


class TestFrance(CourtCase):
    country = "fr"
    TEXT = (
        "<p>LE CONSEIL CONSTITUTIONNEL A ÉTÉ SAISI le 2 mars 2023, sous le n° 2023-9901 DC.<br>Les parties ont écrit.</p><p>LE CONSEIL CONSTITUTIONNEL S’EST FONDÉ SUR CE QUI SUIT :</p>"
        "<p>1. Les députés requérants soutiennent que le cerf-volant appartient au vent.</p><p>2. Le cerf-volant appartient à la personne qui en tient la ficelle.</p>"
        "<p>Jugé par le Conseil constitutionnel dans sa séance du 13 avril 2023.</p><p>Rendu public le 14 avril 2023.</p>"
    )
    END = "<p>JORF n°0089 du 15 avril 2023, texte n° 2<br>ECLI : FR : CC : 2023 : 2023.9901.DC</p>"

    def page(self, body: str, head: str = "Décision n° 2023-9901 DC du 14 avril 2023") -> httpx.Response:
        return html(
            f"<html><body><h1>Rechercher sur le site</h1><article><h1 class='title'>{head}</h1><p>Communiqué de presse</p><div class='wrapper-content'><div class='field field--name-field-contenu-original'>{body}</div></div>"
            "<div id='wrapper-abstrats'>Abstract : le cerf-volant est toujours rouge.</div></article></body></html>"
        )

    def test_a_decision_is_saved_without_the_abstracts(self) -> None:
        for asked in ("2023-9901 DC", "Décision n° 2023-9901 DC", "ECLI:FR:CC:2023:2023.9901.DC", "https://www.conseil-constitutionnel.fr/decision/2023/20239901DC.htm"):
            with self.subTest(asked):
                code, rows, err = self.ask(asked, self.page(self.TEXT + self.END))
                self.assertEqual((code, len(rows)), (0, 2), err)
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["decision_date"], r["ecli"], r["day_read_in"]), ("2023-9901 DC", "judgment", True, "fr", "2023-04-14", "ECLI:FR:CC:2023:2023.9901.DC", "text and heading"))
                self.assertEqual(self.requests[0].url.path, "/decision/2023/20239901DC.htm")
        self.assertNotIn("toujours rouge", self.saved())
        self.assertIn("> [Conseil constitutionnel note, not law] JORF n°0089", self.saved())

    def test_right_words_pass_and_others_block_or_warn(self) -> None:
        self.ask("2023-9901 DC", self.page(self.TEXT + self.END))
        good = self.check("Le cerf-volant appartient à la personne qui en tient la ficelle")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "own" in w]), ("passed", []))
        self.assertEqual(self.check("Le cerf-volant appartient à la personne qui en coupe la ficelle")["result"], "blocked")
        self.assertIn("a party", " ".join(self.check("le cerf-volant appartient au vent")["warnings"]))

    def test_joined_and_old_numbers(self) -> None:
        joined = self.page(self.TEXT + self.END.replace("2023.9901.DC", "2020.858.QPC"), "Décision n° 2020-858/859 QPC du 2 octobre 2020")
        code, rows, err = self.ask("2020-858/859 QPC", joined)
        self.assertEqual((code, self.requests[0].url.path, rows[1]["day_read_in"]), (0, "/decision/2020/2020858_859QPC.htm", "heading"), err)
        self.assertIn("WARNING: the day 2020-10-02", err)
        self.assertIn("all their numbers", self.refused("71-44 DC", httpx.Response(404, text="x"), EXIT_NOT_FOUND))
        self.assertEqual(self.requests[0].url.path, "/decision/1971/7144DC.htm")
        old = self.page(self.TEXT.replace("2023-9901", "99-419") + self.END.replace("2023.9901", "1999.419"), "Décision n° 99-419 DC du 9 novembre 1999")
        for asked in ("99-419 DC", "ECLI:FR:CC:1999:1999.419.DC"):
            self.assertEqual((self.ask(asked, old)[0], self.requests[0].url.path), (0, "/decision/1999/99419DC.htm"))

    def test_what_does_not_prove_itself_is_not_saved(self) -> None:
        whole = self.TEXT + self.END
        for name, page in {
            "another heading": self.page(whole, "Décision n° 2023-9902 DC du 14 avril 2023"), "another ECLI": self.page(whole.replace("2023.9901", "2023.9902")), "no text": self.page(""), "no day": self.page(whole, "Décision n° 2023-9901 DC"),
            "day of another year": self.page(whole, "Décision n° 2023-9901 DC du 14 avril 2013"), "no number in the text": self.page("<p>Le cerf-volant.</p>"), "a press release": html("<h1>Communiqué de presse</h1><p>2023-9901 DC du 14 avril 2023</p>"),
            "unknown": httpx.Response(404, text="x"),
        }.items():
            with self.subTest(name):
                self.refused("2023-9901 DC", page, EXIT_NOT_FOUND)
        self.refused("2023-9901 DC", httpx.Response(200, text=""), EXIT_UPSTREAM)
        self.refused("467982", self.page(whole), EXIT_USAGE)


class TestFind(CourtCase):
    def test_find_names_the_command(self) -> None:
        for asked, use in {
            "Acórdão do Tribunal Constitucional n.º 268/2023": 'pt "ACÓRDÃO DO TRIBUNAL CONSTITUCIONAL N.º 268/2023"',
            "https://www.tribunalconstitucional.pt/tc/acordaos/20230268.html": "pt 20230268",
            "2020-858/859 qpc": 'fr "2020-858/859 QPC"',
            "ECLI:FR:CC:2023:2023.849.DC": 'fr "ECLI:FR:CC:2023:2023.849.DC"',
            "https://www.conseil-constitutionnel.fr/decision/2023/2023849DC.htm": "fr 2023849DC",
        }.items():
            self.assertEqual(sources.find(asked)[0].get("use"), f"fazan law const-courts text {use}")
        self.assertNotIn("const-courts", str(sources.find("Acórdão n.º 4/2023")))  # other courts of Portugal number the same way
