"""Offline tests for fazan/const_courts.py, on small invented decisions in the form of each court's site."""
from __future__ import annotations

import io
import json
from urllib.parse import parse_qsl
import zipfile

import httpx

from fazan import _law, evidence, recheck, sources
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
        path.write_text(f'{said}: "{quote}" [decision](out/{source.name}).\n', encoding="utf-8")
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


def archive(*records: dict, year: int = 2023, coding: str = "cp1252") -> httpx.Response:
    inner, outer = io.BytesIO(), io.BytesIO()
    with zipfile.ZipFile(inner, "w") as z:
        z.writestr(f"Cc_Opendata_Pronunce_{year}.json", json.dumps({"elenco_pronunce": records}, ensure_ascii=False).encode(coding))
    with zipfile.ZipFile(outer, "w") as z:
        z.writestr("Cc_Opendata_Pronunce_1999_json.zip", b"x")
        z.writestr(f"Cc_Opendata_Pronunce_{year}_json.zip", inner.getvalue())
    return httpx.Response(200, content=outer.getvalue(), headers={"content-type": "application/zip"})


class TestItaly(CourtCase):
    country = "it"
    END = (
        "per questi motivi\r\n LA CORTE COSTITUZIONALE\r\n dichiara non fondata la questione sull'aquilone.\r\n Così deciso in Roma, nella sede della Corte costituzionale, Palazzo della Consulta, il 20 dicembre 2022.\r\n F.to:\r\n"
        " Il Presidente\r\n Depositata in Cancelleria l' 8 gennaio 2023."
    )

    def record(self, **changed: str) -> dict:
        return {
            "collegio": "composta dai signori: Presidente;&#13;", "numero_pronuncia": "901", "anno_pronuncia": "2023", "data_decisione": "20/12/2022", "data_deposito": "08/01/2023", "ecli": "ECLI:IT:COST:2023:901",
            "epigrafe": "ha pronunciato la seguente&#13;nel giudizio sull'aquilone.&#13;", "tipologia_pronuncia": "S", "dispositivo": self.END,
            "testo": "1.- Il rimettente ritiene che l'aquilone sia del vento, e lo scrive in una lunga ordinanza che nessuno ha ancora letto fino in fondo.\r\n 2.- L’aquilone è di chi tiene il filo.&#13;", **changed,
        }

    def test_a_decision_is_cut_out_of_the_open_data(self) -> None:
        for asked in ("901/2023", "sentenza n. 901 del 2023", "ECLI:IT:COST:2023:901", "https://www.cortecostituzionale.it/actionSchedaPronuncia.do?anno=2023&numero=901"):
            with self.subTest(asked):
                code, rows, err = self.ask(asked, archive(self.record(numero_pronuncia="900", ecli="ECLI:IT:COST:2023:900"), self.record()))
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["json", "markdown_from_json"]), err)
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["type"], r["decision_date"], r["filed"], r["day_read_in"]), ("ECLI:IT:COST:2023:901", "judgment", True, "it", "Sentenza", "2022-12-20", "2023-01-08", "text"))
                self.assertEqual({q.url.host for q in self.requests}, {"dati.cortecostituzionale.it"})
        self.assertIn("ha pronunciato la seguente\n\nnel giudizio", self.saved())
        good = self.check("L’aquilone è di chi tiene il filo")
        self.assertEqual(good["result"], "passed")
        self.assertEqual(self.check("L’aquilone è di chi taglia il filo")["result"], "blocked")

    def test_the_day_of_the_text_counts_and_not_that_of_the_data(self) -> None:
        code, rows, err = self.ask("901/2023", archive(self.record(data_decisione="20/12/2023")))
        self.assertEqual((code, rows[1]["decision_date"]), (0, "2022-12-20"))
        self.assertIn("WARNING: the text says that the decision was made on 2022-12-20", err)
        code, rows, err = self.ask("901/2023", archive(self.record(dispositivo="per questi motivi LA CORTE COSTITUZIONALE dichiara.")))
        self.assertEqual((code, rows[1]["day_read_in"]), (0, "data of the court"))
        self.assertIn("gives no day of decision", err)

    def test_old_texts_cut_into_lines_become_paragraphs(self) -> None:
        text = "Ritenuto in fatto:            \r\n     L'aquilone  vola  sopra  il  \r\n mare.&#13;"
        self.ask("901/2023", archive(self.record(testo=text, dispositivo="per questi motivi\r\n        LA CORTE COSTITUZIONALE \r\n     dichiara  non  fondata \r\n la questione.\r\n     Così  deciso in Roma, il 20 \r\n dicembre 2022.")))
        for line in ("ha pronunciato la seguente", "nel giudizio sull'aquilone.", "L'aquilone vola sopra il mare.", "dichiara non fondata la questione."):
            self.assertIn(line, self.saved().splitlines())

    def test_what_does_not_prove_itself_is_not_saved(self) -> None:
        for name, answer, code in (
            ("no such number", archive(self.record(numero_pronuncia="902", ecli="ECLI:IT:COST:2023:902")), EXIT_NOT_FOUND), ("another ECLI", archive(self.record(ecli="ECLI:IT:COST:2023:902")), EXIT_NOT_FOUND),
            ("twice", archive(self.record(), self.record()), EXIT_NOT_FOUND), ("no court", archive(self.record(dispositivo="Così deciso il 20 dicembre 2022.")), EXIT_NOT_FOUND),
            ("days of another year", archive(self.record(dispositivo=self.END.replace("2022", "2012"), data_decisione="20/12/2012")), EXIT_NOT_FOUND), ("no days", archive(self.record(dispositivo="LA CORTE COSTITUZIONALE", data_decisione="", data_deposito="")), EXIT_NOT_FOUND),
            ("year missing", archive(self.record(), year=2022), EXIT_UPSTREAM), ("other fields", archive({"numero": "901"}), EXIT_UPSTREAM), ("no records", archive(), EXIT_UPSTREAM), ("a page", html("<p>Manutenzione</p>"), EXIT_UPSTREAM),
            ("gone", httpx.Response(404, text="x"), EXIT_UPSTREAM),
        ):
            with self.subTest(name):
                self.refused("901/2023", answer, code)
        self.assertIn("is a sentenza", self.refused("ordinanza 901/2023", archive(self.record()), EXIT_USAGE))
        self.refused("1/1950", archive(self.record()), EXIT_USAGE)
        self.refused("legge 1/2023", archive(self.record()), EXIT_USAGE)


class TestCzechia(CourtCase):
    country = "cz"
    TEXT = "Nález<br><br>pléna Ústavního soudu ze dne 22. března 2011 sp. zn. Pl. ÚS 901/10 ve věci papírového draka<br><br>Výrok<br>Drak patří tomu, kdo drží provázek.<br><br>Odůvodnění<br>1. Navrhovatel psal o větru.<br>2. Odlišně to vidí vítr."
    OPINION = "<br><br>1. Odlišné stanovisko soudce Prvního<br><br>Drak patří větru, a nikomu jinému."

    def page(self, body: str, sign: str = "Pl.ÚS 901/10 ze dne 22. 3. 2011") -> httpx.Response:
        return html(
            f"<html><body><form><table><tr><td><span id='lblRegistrySign'>{sign}</span></td></tr><tr><td><span id='lblPopularName'>Kauza Drak</span></td></tr><tr><td><span id='lblDecisionForm'>NÁLEZ</span></td></tr>"
            f"<tr><td class='DocContent'><table><tr><td>{body}</td></tr></table></td></tr></table></form></body></html>"
        )

    def ask(self, number: str, page: httpx.Response, second: httpx.Response | None = None) -> tuple[int, list[dict], str]:
        return self.run_cli(["const-courts", "text", "cz", number], lambda request: (second or self.page("", "")) if str(request.url).endswith("_2") else page)

    def test_a_decision_is_saved_and_opinions_are_set_apart(self) -> None:
        for asked in ("Pl. ÚS 901/10", "pl.ús 901/10", "sp. zn. Pl. US 901/10", "ECLI:CZ:US:2011:Pl.US.901.10.1", "https://nalus.usoud.cz/Search/GetText.aspx?sz=Pl-901-10_1"):
            with self.subTest(asked):
                code, rows, err = self.ask(asked, self.page(self.TEXT + self.OPINION))
                self.assertEqual((code, len(rows)), (0, 2), err)
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["type"], r["decision_date"], r["separate_opinions"]), ("Pl. ÚS 901/10", "judgment", True, "cz", "Nález", "2011-03-22", 1))
                self.assertIn("not an authentic text", r["credit"])
        self.assertIn("> [NALUS note, not law] Known as: Kauza Drak", self.saved())
        good = self.check("Drak patří tomu, kdo drží provázek")
        self.assertEqual((good["result"], [w for w in good["warnings"] if "own" in w]), ("passed", []))
        self.assertEqual(self.check("Drak patří tomu, kdo pustí provázek")["result"], "blocked")
        self.assertIn("Separate opinion", " ".join(self.check("Drak patří větru, a nikomu jinému")["warnings"]))

    def test_a_case_with_two_decisions_has_to_be_chosen(self) -> None:
        second = self.page(self.TEXT.replace("22. března", "23. března"), "Pl.ÚS 901/10 ze dne 23. 3. 2011")
        code, rows, err = self.ask("Pl. ÚS 901/10", self.page(self.TEXT), second)
        self.assertEqual((code, rows, self.out.exists()), (EXIT_USAGE, [], False))
        self.assertIn('"Pl. ÚS 901/10 #2"', err)
        code, rows, err = self.ask("Pl. ÚS 901/10 #2", self.page(self.TEXT), second)
        self.assertEqual((code, rows[1]["id"], rows[1]["decision_date"]), (0, "Pl. ÚS 901/10 #2", "2011-03-23"), err)

    def test_the_senates_and_the_opinions_of_the_full_court_have_addresses(self) -> None:
        for asked, address in {"III. ÚS 5/08": "3-5-08_1", "IV.ÚS 5/08": "4-5-08_1", "Pl. ÚS-st. 45/16": "St-45-16_1"}.items():
            self.ask(asked, self.page("", ""))
            self.assertEqual(self.requests[0].url.params["sz"], address)

    def test_a_case_of_the_first_years_has_an_address_without_a_last_number(self) -> None:
        def serve(second: httpx.Response):
            return lambda request: {"Pl-901-10": self.page(self.TEXT), "Pl-901-10_2": second}.get(request.url.params["sz"], self.page("", ""))

        for asked in ("Pl. ÚS 901/10", "ECLI:CZ:US:2011:Pl.US.901.10"):
            code, rows, err = self.run_cli(["const-courts", "text", "cz", asked], serve(self.page("", "")))
            self.assertEqual((code, [r["citation_url"].rpartition("=")[2] for r in rows]), (0, ["Pl-901-10"] * 2), err)
        self.assertEqual(self.run_cli(["const-courts", "text", "cz", "Pl. ÚS 901/10"], serve(self.page(self.TEXT)))[0], EXIT_USAGE)
        self.assertEqual(self.run_cli(["const-courts", "text", "cz", "Pl. ÚS 901/10 #1"], serve(self.page("", "")))[0], EXIT_NOT_FOUND)

    def test_what_does_not_prove_itself_is_not_saved(self) -> None:
        for name, page in {
            "unknown": self.page("", ""), "another number": self.page(self.TEXT, "Pl.ÚS 902/10 ze dne 22. 3. 2011"), "another senate": self.page(self.TEXT, "I.ÚS 901/10 ze dne 22. 3. 2011"), "no day": self.page(self.TEXT, "Pl.ÚS 901/10"),
            "another day in the text": self.page(self.TEXT.replace("22. března", "21. března")), "no text": self.page(""),
        }.items():
            with self.subTest(name):
                self.refused("Pl. ÚS 901/10", page, EXIT_NOT_FOUND)
        self.assertIn("as the ECLI says", self.refused("ECLI:CZ:US:2010:Pl.US.901.10.1", self.page(self.TEXT), EXIT_NOT_FOUND))
        self.refused("Pl. ÚS 901/10", html("<h1>Vyhledávání</h1>"), EXIT_UPSTREAM)
        self.refused("21 Cdo 1/2020", self.page(self.TEXT), EXIT_USAGE)


def broken(text: str) -> httpx.Response:
    return httpx.Response(500, content=text.encode(), headers={"content-type": "text/html; charset=utf-8"})


class SearchCase(CourtCase):
    def look(self, words: str, *pages: httpx.Response, more: tuple[str, ...] = ()) -> tuple[int, list[dict], str]:
        left = [*pages]
        return self.run_cli(["const-courts", "search", self.country, words, *more], lambda request: left.pop(0) if len(left) > 1 else left[0])

    def sent(self) -> dict[str, str]:
        return dict(parse_qsl(self.requests[-1].content.decode(), keep_blank_values=True))

    def fails(self, code: int, words: str, *pages: httpx.Response, more: tuple[str, ...] = ()) -> str:
        found, rows, err = self.look(words, *pages, more=more)
        self.assertEqual((found, rows), (code, []), err)
        return err


class TestSearchPortugal(SearchCase):
    country = "pt"
    NOTHING = "<p>Não resultou da pesquisa qualquer registo.</p>"

    def row(self, number: int = 901, year: int = 2023, link: str = "") -> str:
        link = link or f"http://www.tribunalconstitucional.pt/tc/acordaos/{year}{number:04d}.html"
        return f"<tr><td><a href='{link}'>{number}/{year}</a></td><td>{year}</td><td>1/{year}</td><td></td><td></td><td>1.ª Secção</td><td>RECURSO</td><td></td></tr>"

    def page(self, *rows: str, count: int | None = None) -> httpx.Response:
        return html(f"<p>Resultado da pesquisa: {len(rows) if count is None else count} registos.</p><table id='gridAcordaos'><tbody>{''.join(rows)}</tbody></table>")

    def test_the_results_name_the_command_that_opens_them(self) -> None:
        code, rows, err = self.look("“papagaio de papel” vento", self.page(self.row(), self.row(902)), more=("--from", "20230101", "--to", "20231231"))
        self.assertEqual((code, [r["id"] for r in rows]), (0, ["Acórdão 901/2023", "Acórdão 902/2023"]), err)
        self.assertEqual((rows[0]["fetch"], rows[0]["citation_url"]), ('fazan law const-courts text pt "901/2023"', "https://www.tribunalconstitucional.pt/tc/acordaos/20230901.html"))
        self.assertEqual(self.sent(), {"TextoAPesquisar": '"papagaio de papel" vento', "DataAcordaoInicio": "01-01-2023", "DataAcordaoFim": "31-12-2023"})
        self.assertEqual(self.requests[-1].headers["x-requested-with"], "XMLHttpRequest")
        self.assertIn("2 found, 2 shown", err)

    def test_only_the_sentence_of_the_site_means_nothing_found(self) -> None:
        self.assertIn("does not show that there is none", self.fails(EXIT_NOT_FOUND, "papagaio", html(self.NOTHING)))
        for name, page in {
            "error page": html("<h1>Ocorreu um erro</h1>"), "empty table": self.page(), "HTTP 500": broken(self.NOTHING), "every decision": self.page(*[self.row(n) for n in range(1, 11)], count=29922),
            "rows are missing": self.page(self.row(), count=3), "a link to another decision": self.page(self.row(link="http://www.tribunalconstitucional.pt/tc/acordaos/20230902.html")),
        }.items():
            with self.subTest(name):
                self.fails(EXIT_UPSTREAM, "papagaio", page)

    def test_days_that_the_site_did_not_read_are_seen(self) -> None:
        self.assertIn("other years", self.fails(EXIT_UPSTREAM, "papagaio", self.page(self.row(year=2019)), more=("--from", "20230101")))

    def test_where_the_site_stops_counting_the_reader_is_told(self) -> None:
        code, _, err = self.look("lei", self.page(*[self.row(n) for n in range(1, 11)], count=1000))
        self.assertEqual(code, 0)
        self.assertIn("leaves decisions out", err)


class TestSearchFrance(SearchCase):
    country = "fr"
    ROW = (
        "<article class='node--type-decision node--view-mode-search-result'><a title='Décision n° 2023-9901 DC du 14 avril 2023' href='/decision/2023/20239901DC.htm'></a><div class='titre-complet'>Loi sur le cerf-volant</div></article>"
    )
    COMMENT = "<article class='node--type-page node--view-mode-search-result'><a title='Commentaire' href='/c.pdf'></a></article>"

    def page(self, *rows: str, count: int = 2) -> httpx.Response:
        return html(f"<p>{count} résultats Trier par date</p>{''.join(rows)}")

    def test_only_decisions_are_listed(self) -> None:
        code, rows, err = self.look("cerf-volant", self.page(self.ROW, self.COMMENT))
        self.assertEqual((code, [(r["id"], r["decision_date"], r["fetch"]) for r in rows]), (0, [("2023-9901 DC", "2023-04-14", 'fazan law const-courts text fr "2023-9901 DC"')]), err)
        self.assertEqual(self.requests[-1].url.params["text"], "cerf-volant")
        self.assertIn("1 of the first 2 are decisions", err)
        self.assertIn("no decision among the first ones", self.fails(EXIT_NOT_FOUND, "cerf-volant", self.page(self.COMMENT, count=30)))

    def test_only_the_sentence_of_the_site_means_nothing_found(self) -> None:
        self.fails(EXIT_NOT_FOUND, "cerf-volant", html("<p>Il n'y a pas de résultats correspondant à votre recherche</p>"))
        for page in (html("<h1>Recherche</h1>"), self.page(count=5), broken("")):
            self.fails(EXIT_UPSTREAM, "cerf-volant", page)

    def test_days_are_refused_and_not_left_out(self) -> None:
        self.assertIn("not asked by days", self.fails(EXIT_USAGE, "cerf-volant", self.page(self.ROW), more=("--from", "20230101")))
        self.assertEqual(self.requests, [])


class TestSearchItaly(SearchCase):
    country = "it"

    def years(self, *records: dict) -> httpx.Response:
        """The archive since 2001, with these records in 2023 and one other in every other year."""
        outer = io.BytesIO()
        with zipfile.ZipFile(outer, "w") as z:
            for year in range(2001, int(_law._today8()[:4]) + 1):
                held = [*records] if year == 2023 else [self.record(anno_pronuncia=str(year), ecli=f"ECLI:IT:COST:{year}:1", numero_pronuncia="1", testo="Nulla.", epigrafe="Nulla.", dispositivo="Nulla.", data_decisione=f"01/02/{year}")]
                inner = io.BytesIO()
                with zipfile.ZipFile(inner, "w") as one:
                    one.writestr("x.json", json.dumps({"elenco_pronunce": held}))
                z.writestr(f"Cc_Opendata_Pronunce_{year}_json.zip", inner.getvalue())
        return httpx.Response(200, content=outer.getvalue(), headers={"content-type": "application/zip"})

    record = TestItaly.record
    END = TestItaly.END

    def test_words_are_looked_for_in_the_whole_text(self) -> None:
        held = self.years(self.record(), self.record(numero_pronuncia="902", ecli="ECLI:IT:COST:2023:902", testo="La società vola.", epigrafe="", dispositivo="", data_decisione="03/03/2023"))
        for words, ids in {
            "AQUILONE": [901], "l'aquilone filo": [901], '"tiene il filo"': [901], "aquilon*": [901], "societa": [902], "vola OR": None, "aquilon": [], '"filo il tiene"': [], "aquilone vola": [],
        }.items():
            with self.subTest(words):
                if ids is None or "'" in words:
                    self.assertEqual(self.look(words, held)[0], EXIT_USAGE)
                    continue
                code, rows, err = self.look(words, held)
                self.assertEqual((code, [r["id"] for r in rows]), (0 if ids else EXIT_NOT_FOUND, [f"ECLI:IT:COST:2023:{n}" for n in ids]), err)
                self.assertIn("searched: the decisions since 2001", err.replace("Searched", "searched"))

    def test_the_days_are_those_of_the_decision(self) -> None:
        held = self.years(self.record())  # number 901 of 2023, decided on 20 December 2022
        self.assertEqual(self.look("aquilone", held, more=("--from", "20221201", "--to", "20221231"))[0], 0)
        self.fails(EXIT_NOT_FOUND, "aquilone", held, more=("--from", "20230101", "--to", "20231231"))

    def test_an_archive_that_cannot_be_read_is_not_nothing(self) -> None:
        for page in (httpx.Response(200, content=b"<html>", headers={"content-type": "text/html"}), broken(""), self.years()):
            self.fails(EXIT_UPSTREAM, "aquilone", page)


class TestSearchCzechia(SearchCase):
    country = "cz"
    FORM = html(
        "<form id='aspnetForm'><input type='hidden' name='__VIEWSTATE' value='s1'><input type='text' name='ctl00$MainContent$text'><input type='text' name='ctl00$MainContent$decidedFrom'><input type='text' name='ctl00$MainContent$decidedTo'>"
        "<select name='ctl00$MainContent$resultsPageSize'><option selected value='20'>20</option><option value='40'>40</option><option value='80'>80</option></select>"
        "<input type='checkbox' name='on1' checked><input type='checkbox' name='off1'><input type='submit' name='ctl00$MainContent$but_clear' value='x'></form>"
    )
    NOTHING = "<p>Pro zadaná kritéria nebyly nalezeny žádné záznamy</p>"

    def row(self, sign: str = "Pl.ÚS 901/10", address: str = "Pl-901-10_1", ecli: str = "ECLI:CZ:US:2011:Pl.US.901.10.1", day: str = "22. 3. 2011") -> str:
        return (
            f"<tr><td>1</td><td><a href='ResultDetail.aspx?id=1'>{sign}</a><br>{ecli}</td><td></td><td><b>{day}</b></td><td></td><td>Nález<br>3</td><td>vyhověno</td></tr>"
            f"<tr><td><input onclick=\"window.open('https://nalus.usoud.cz:443/Search/GetText.aspx?sz={address}')\"></td></tr>"
        )

    def page(self, *rows: str, count: int | None = None) -> httpx.Response:
        n = len(rows) if count is None else count
        return html(f"<p>Výsledky 1 - {len(rows)} z celkem {n} </p><table>{''.join(rows)}</table>")

    def test_the_form_is_sent_as_a_browser_sends_it(self) -> None:
        code, rows, err = self.look('papírový "§ 57"', self.FORM, self.page(self.row()), more=("--from", "20110101", "--to", "20111231", "--limit", "30"))
        self.assertEqual(code, 0, err)
        self.assertEqual({k: rows[0][k] for k in ("id", "decision_date", "title", "ecli", "citation_url", "fetch")}, {
            "id": "Pl. ÚS 901/10 #1", "decision_date": "2011-03-22", "title": "Nález: vyhověno", "ecli": "ECLI:CZ:US:2011:Pl.US.901.10.1",
            "citation_url": "https://nalus.usoud.cz/Search/GetText.aspx?sz=Pl-901-10_1", "fetch": 'fazan law const-courts text cz "Pl. ÚS 901/10 #1"',
        })
        name = "ctl00$MainContent$"
        self.assertEqual(self.sent(), {
            "__VIEWSTATE": "s1", "on1": "on", name + "text": 'papírový "§ 57"', name + "decidedFrom": "01.01.2011", name + "decidedTo": "31.12.2011", name + "resultsPageSize": "40", name + "but_search": "Vyhledat",
        })

    def test_full_court_opinions_and_old_cases_are_listed_too(self) -> None:
        rows = self.look("drak", self.FORM, self.page(
            self.row("Pl.ÚS-st. 45/16", "St-45-16_1", "ECLI:CZ:US:2016:Pl.US-st.45.16.1", "1. 2. 2016"), self.row("Pl.ÚS 27/95", "Pl-27-95", "ECLI:CZ:US:1995:Pl.US.27.95", "1. 11. 1995"),
        ))[1]
        self.assertEqual([(r["id"], r["ecli"]) for r in rows], [("Pl. ÚS-st. 45/16 #1", "ECLI:CZ:US:2016:Pl.US-st.45.16.1"), ("Pl. ÚS 27/95", "ECLI:CZ:US:1995:Pl.US.27.95")])

    def test_only_the_sentence_of_the_site_means_nothing_found(self) -> None:
        self.fails(EXIT_NOT_FOUND, "drak", self.FORM, html(self.NOTHING))
        for name, page in {
            "error page": html("<h1>Chyba</h1>"), "the form again": self.FORM, "HTTP 500": broken(self.NOTHING), "count without rows": self.page(count=7), "rows are missing": self.page(self.row(), count=2),
            "the row of another case": self.page(self.row(address="Pl-902-10_1")), "no day": self.page(self.row(day="")),
        }.items():
            with self.subTest(name):
                self.fails(EXIT_UPSTREAM, "drak", self.FORM, page)
        self.assertIn("no search form", self.fails(EXIT_UPSTREAM, "drak", html("<h1>Odstávka</h1>")))
        self.assertIn("no field", self.fails(EXIT_UPSTREAM, "drak", html("<form id='aspnetForm'>Hledat <input name='q'></form>")))

    def test_days_that_the_site_did_not_read_are_seen(self) -> None:
        self.assertIn("other days", self.fails(EXIT_UPSTREAM, "drak", self.FORM, self.page(self.row()), more=("--from", "20110323")))


class TestSearchWords(SearchCase):
    def test_words_that_a_site_answers_with_nothing_are_refused_before_it_is_asked(self) -> None:
        for self.country in ("pt", "fr", "it", "cz"):
            for words in ("§ 913", "čl. 36", "drak,", "(drak)", '"drak', 'drak"', '""', "  ", "§", "drak OR vítr", "NOT drak", "dr*k", "%"):
                with self.subTest(self.country, words=words):
                    self.fails(EXIT_USAGE, words, html("<p>nothing</p>"))
                    self.assertEqual(self.requests, [])

    def test_the_limit_and_the_days_are_checked(self) -> None:
        self.country = "cz"
        for more in (("--limit", "0"), ("--limit", "81"), ("--from", "20240230"), ("--from", "20240102", "--to", "20240101")):
            with self.subTest(more):
                self.fails(EXIT_USAGE, "drak", html(""), more=more)
                self.assertEqual(self.requests, [])


class TestFind(CourtCase):
    def test_find_names_the_command(self) -> None:
        for asked, use in {
            "Acórdão do Tribunal Constitucional n.º 268/2023": 'pt "ACÓRDÃO DO TRIBUNAL CONSTITUCIONAL N.º 268/2023"',
            "https://www.tribunalconstitucional.pt/tc/acordaos/20230268.html": "pt 20230268",
            "ECLI:IT:COST:2020:1": "it ECLI:IT:COST:2020:1",
            "https://www.cortecostituzionale.it/actionSchedaPronuncia.do?anno=2020&numero=1": 'it "anno=2020&numero=1"',
            "I. ÚS 1849/08": 'cz "I. ÚS 1849/08"',
            "https://nalus.usoud.cz/Search/GetText.aspx?sz=Pl-19-08_1": "cz Pl-19-08_1",
            "ECLI:CZ:US:1995:Pl.US.29.95": "cz ECLI:CZ:US:1995:PL.US.29.95",
            "ECLI:CZ:US:2008:Pl.US-st.26.08.1": "cz ECLI:CZ:US:2008:PL.US-ST.26.08.1",
            "2020-858/859 qpc": 'fr "2020-858/859 QPC"',
            "ECLI:FR:CC:2023:2023.849.DC": 'fr "ECLI:FR:CC:2023:2023.849.DC"',
            "https://www.conseil-constitutionnel.fr/decision/2023/2023849DC.htm": "fr 2023849DC",
        }.items():
            self.assertEqual(sources.find(asked)[0].get("use"), f"fazan law const-courts text {use}")
        self.assertNotIn("const-courts", str(sources.find("Acórdão n.º 4/2023")))  # other courts of Portugal number the same way
