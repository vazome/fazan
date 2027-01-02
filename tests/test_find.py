"""`fazan find`: laws ranked by their titles, articles by their words on a day. Invented laws; no site is asked."""
from __future__ import annotations

import contextlib
import io
from pathlib import Path
import re
import tempfile
import threading
import unittest
from unittest import mock

from fazan import audit, find, kit, law
from fazan._http import EXIT_NOT_FOUND, EXIT_OK, EXIT_UPSTREAM, EXIT_USAGE, Call, write_artifact

TITLES = [
    {"id": "BOE-A-1990-1", "titulo": "Ley 1/1990, de 2 de enero, de Faros y señales marítimas."},
    {"id": "BOE-A-1991-2", "titulo": "Real Decreto 2/1991, por el que se aprueba el Reglamento de los fareros y de otras profesiones del mar, de la costa y de los puertos de interés general del Estado."},
    {"id": "BOE-A-1992-3", "titulo": "Ley 3/1992, de Puertos."},
    {"id": "BOE-A-1993-4", "titulo": "Ley 4/1993, de medidas determinadas en materia general."},
]
FAROS = """
### pr — [preambulo] [vigente desde 19900101; norma BOE-A-1990-1]
El farero vive en el faro y recibe una indemnización.

### tii — TÍTULO II [vigente desde 19900101; norma BOE-A-1990-1]
Indemnización del farero.

### a1 — Artículo 1 [vigente desde 19900101; norma BOE-A-1990-1]
Artículo 1. Objeto.
Esta ley regula los faros.

### a2 — Artículo 2 [vigente desde 19900101; norma BOE-A-1990-1]
Artículo 2. Indemnización.
El farero que deje la vivienda recibirá una indemnización de cien pesetas por cada noche.

### a2 — Artículo 2 [vigente desde 20100101; norma BOE-A-2009-7]
Artículo 2. Indemnización.
El farero que deje la vivienda recibirá una indemnización de nueve euros por cada noche. Se pagará en junio.

### a3 — Artículo 3 [vigente desde 20200101; norma BOE-A-2019-8]
Artículo 3. Vivienda.
La vivienda del farero tendrá una ventana y el farero recibirá indemnización si no la tiene.

### a4 — Artículo 4 [vigente desde 19900101; norma BOE-A-1990-1]
Artículo 4. Indemnización de la vivienda del farero.
Indemnización del farero por la vivienda.

### a4 — Artículo 4 [vigente desde 20050101; norma BOE-A-2004-9]
(Derogado)
"""
FAROS += """
### a5 — Artículo 5 [REMOVED since 20130101, NOT IN FORCE; vigente desde 19900101; norma BOE-A-1990-1]
Artículo 5. Noche del farero.
Indemnización del farero por cada noche fuera de la vivienda.
"""
PUERTOS = """
### a1 — Artículo 1 [vigente desde 19920101; norma BOE-A-1992-3]
Artículo 1. Barcos.
Los barcos entran de día.
"""


class Ranking(unittest.TestCase):
    def test_the_words_that_are_asked_of_the_boe(self) -> None:
        faro, mar = "(titulo:faro* OR departamento:faros)", "(titulo:mar OR departamento:mar)"
        self.assertEqual(find.title_query("Ley de los Faros del mar"), f"({faro} AND {mar})")
        self.assertEqual(find.title_query("Ley de los Faros del mar", 1), f"({faro}) OR ({mar})")
        self.assertEqual(find.title_query("faros"), f"({faro})")
        self.assertEqual(find.title_query("faros señales mar").count(" AND "), 3, "any two of three")
        self.assertEqual(find.title_query("la ley general de la"), "")

    def test_words_without_their_endings(self) -> None:
        for alike in ("autorización autorizaciones autorizar autorizada", "pensión pensiones", "pública públicos", "agraria agrario agrarias", "Balears Baleares", "mes meses", "plazo plazos", "sanción sanciones sancionada"):
            self.assertEqual(len(set(find.stems(alike))), 1, (alike, find.stems(alike)))
        self.assertEqual(len(set(find.stems("autorización autoridad caza casa león"))), 5)

    def test_the_region_that_made_a_law_counts_as_its_title(self) -> None:
        two = [{"id": "BOE-A-1999-1", "titulo": "Ley de Puertos", "ambito": "Autonómico", "departamento": "Comunidad Autónoma de Galicia"}, {"id": "BOE-A-1999-2", "titulo": "Ley de Puertos", "ambito": "Estatal", "departamento": "Ministerio de Galicia"}]
        self.assertEqual([x[1] for x in find.rank_titles(two, "puertos Galicia", "")], ["BOE-A-1999-1", "BOE-A-1999-2"])

    def test_a_rare_word_in_a_short_title_comes_first(self) -> None:
        ranked = [x[1] for x in find.rank_titles(TITLES, "señales marítimas faros", "farero vivienda")]
        self.assertEqual(ranked[0], "BOE-A-1990-1")
        self.assertNotIn("BOE-A-1993-4", ranked)
        self.assertEqual(find.rank_titles(TITLES, "puertos", "")[0][1], "BOE-A-1992-3", "the shorter title is more about the word")
        two = [{"id": "BOE-A-1999-1", "titulo": "Ley de Puertos de Aragón"}, {"id": "BOE-A-1999-2", "titulo": "Ley de Puertos de Galicia"}]
        self.assertEqual(find.rank_titles(two, "puertos", "barcos en Galicia")[0][1], "BOE-A-1999-2", "words of the question decide between two")


    def test_a_heading_counts_more_and_a_better_title_too(self) -> None:
        one = lambda heading, *lines: [audit.Wording([heading, *lines], "", "19900101")]  # noqa: E731
        act = audit.Law("BOE-A-1990-1", "Ley", {"a1\tArtículo 1": one("Artículo 1. Luces.", "Barcos y boyas."), "a2\tArtículo 2": one("Artículo 2. Barcos.", "Luces y boyas.")})
        self.assertEqual([h.key for h in find.rank_articles([act], "barcos", "20200101", {})], ["a2", "a1"])
        other = audit.Law("BOE-A-1992-3", "Ley", {"a7\tArtículo 7": one("Artículo 7. Barcos.", "Luces y boyas.")})
        for better in ("BOE-A-1990-1", "BOE-A-1992-3"):
            self.assertEqual(find.rank_articles([act, other], "barcos", "20200101", {"BOE-A-1990-1": 0.6, "BOE-A-1992-3": 0.6, better: 1.0})[0].act, better)
        self.assertEqual(find.rank_articles([act], "sobre la ley de los", "20200101", {}), [], "such words stand everywhere")
        self.assertEqual(find.stems("sobre la ley de los faros"), ["faro"])


class Command(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.asked: list[list[str]] = []
        self.search = Call(TITLES)
        self.printing = threading.Lock()  # the laws are read at the same time, and only one of them can redirect the output

    def run_law(self, args: list[str], out: object = None) -> Call:
        self.asked.append(args)
        if args[1] == "search":
            return self.search
        body = {"BOE-A-1990-1": FAROS, "BOE-A-1992-3": PUERTOS}.get(args[2])
        if body is None:
            return Call(code=EXIT_UPSTREAM, error="[law] ERROR: HTTP 503")
        with self.printing, contextlib.redirect_stdout(io.StringIO()):
            write_artifact(Path(str(out)), f"{args[2]}.md", f"# {next(t['titulo'] for t in TITLES if t['id'] == args[2])}\n\n---\n{body}", kind="law", source_url="https://www.boe.es/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of="x", extra={"id": args[2], "jurisdiction": "es", "official": True, "act_status": "in_force"})
        return Call([{"path": str(Path(str(out)) / f"{args[2]}.md")}])

    def call(self, *words: str) -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch("sys.argv", ["fazan", "find", *words, "--folder", str(self.dir)]), mock.patch.object(law, "run", self.run_law), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), self.assertRaises(SystemExit) as stop:
            kit.main()
        return stop.exception.code, out.getvalue()

    def test_the_article_as_it_stood_on_the_day(self) -> None:
        code, out = self.call("indemnización farero vivienda noche", "--title", "faros señales", "--on", "2001-05-05")
        self.assertEqual(code, EXIT_OK)
        self.assertIn("1. BOE-A-1990-1 a2  Artículo 2. Indemnización. (in force since 1990-01-01, written by BOE-A-1990-1; 2 wordings)", out.replace("a4  Artículo 4", "a4"))
        self.assertIn("cien pesetas", out)
        self.assertNotIn("nueve euros", out)
        self.assertNotIn("a3 ", out, "it began in 2020")
        self.assertIn("fazan compare BOE-A-1990-1 a", out)
        later = self.call("indemnización farero vivienda noche", "--title", "faros señales", "--on", "2026-05-05")[1]
        self.assertIn("nueve euros", later)
        self.assertNotIn("a4 ", later, "it is repealed")
        self.assertNotIn("a5 ", later, "it was removed, though its words are still printed")
        self.assertNotRegex(later, r"\d\. BOE-A-1990-1 (?:pr|tii)", "headings and the preamble decide nothing")

    def test_an_article_of_which_only_the_heading_is_left(self) -> None:
        act = audit.Law("BOE-A-1990-1", title="Ley 1/1990", articles={f"a{n}\tArtículo {n}": [audit.Wording(lines, "x", "19900101")] for n, lines in enumerate((["Artículo 0. Barcos del puerto.", "(Derogado)"], ["Artículo 1. Barcos del puerto. (Derogado)"], ["Artículo 2. Barcos del puerto.", "Entran de día."]))})
        self.assertEqual([h.key for h in find.rank_articles([act], "barcos puerto", "20200101", {})], ["a2"])

    def test_words_of_the_text_are_enough_when_no_title_has_one(self) -> None:
        run = self.run_law
        with mock.patch.object(self, "run_law", lambda args, out=None: Call(TITLES[:1] if args[3].startswith("texto:") else []) if args[1] == "search" else run(args, out)):
            code, out = self.call("indemnización farero vivienda", "--title", "montes")
        self.assertEqual(code, EXIT_OK, out)
        self.assertIn("1. BOE-A-1990-1 ", out)
        self.search = Call([])
        code, out = self.call("indemnización farero vivienda", "--title", "montes")
        self.assertEqual((code, "no law of Spain that the BOE keeps up to date has one of these words in its title" in out), (EXIT_NOT_FOUND, True), out)

    def test_laws_that_were_not_read_are_told(self) -> None:
        code, out = self.call("indemnización farero", "--title", "fareros faros", "--laws", "2")
        self.assertEqual(code, EXIT_OK)
        self.assertRegex(out, r"(?m)^  BOE-A-1991-2  .*NOT READ: .*503")
        code, out = self.call("indemnización farero", "--title", "profesiones puertos", "--laws", "1")
        self.assertEqual(code, EXIT_UPSTREAM, "the law that was not read can have the article")
        self.assertIn("Not the right law? Others with your words in the title or the text, not read:\n  BOE-A-1992-3 Ley 3/1992, de Puertos\n", out)
        self.assertIn("NOTHING IN FORCE THAT DAY", self.call("barcos", "--law", "BOE-A-1992-3", "--on", "1980-01-01")[1])

    def test_one_word_is_enough_when_few_titles_have_two(self) -> None:
        self.call("farero", "--title", "faros señales", "--laws", "1")
        self.assertEqual([" AND " in a[3] for a in self.asked if a[1] == "search"], [True, False])
        self.asked.clear()
        self.search = Call([{"id": f"BOE-A-2000-{n}", "titulo": f"Ley de Faros y señales de {n}"} for n in range(20)])
        self.call("farero", "--title", "faros señales", "--laws", "1")
        self.assertEqual([" AND " in a[3] for a in self.asked if a[1] == "search"], [True])

    def test_each_guess_at_the_title_has_its_laws_read(self) -> None:
        """One guess at the subject misses a wider law, such as the agrarian act of a region that has the fines for its cheese."""
        code, out = self.call("barcos", "--title", "faros señales", "--title", "puertos", "--laws", "2")
        self.assertEqual(code, EXIT_OK)
        self.assertEqual([a[2] for a in self.asked if a[1] == "text"], ["BOE-A-1990-1", "BOE-A-1992-3"])
        self.assertRegex(out, r"(?s)read as they stood on.*\n  BOE-A-1990-1 .*\n  BOE-A-1992-3 .*1\. BOE-A-1992-3 a1")
        rows = [[(4.0, "A", "a"), (2.0, "B", "b"), (1.0, "C", "c")], [], [(9.0, "D", "d"), (3.0, "A", "a")]]
        self.assertEqual(find.by_turns(rows), [(1.0, "A", "a"), (1.0, "D", "d"), (0.5, "B", "b"), (0.25, "C", "c")])

    def test_the_laws_of_a_region_are_ranked_among_themselves(self) -> None:
        """On 2 January 2027 a small model asked for "arrendamientos rústicos Comunidad Valenciana". The act that decides has neither word in its title."""
        of = {"ambito": "Autonómico", "departamento": "Comunidad Autónoma de Galicia"}
        region = [{"id": "BOE-A-1992-3", "titulo": "Ley 3/1992, de Puertos.", **of}, {"id": "BOE-A-2013-9", "titulo": "Ley 9/2013, de contratos del campo.", **of}]
        state = [{"id": "BOE-A-1990-1", "titulo": "Ley 1/1990, de 2 de enero, de Faros y señales marítimas.", "ambito": "Estatal"}, {"id": "BOE-A-1999-8", "titulo": "Ley de Faros de Murcia.", "ambito": "Autonómico", "departamento": "Murcia"}]
        run = self.run_law
        with mock.patch.object(self, "run_law", lambda args, out=None: Call(region) if args[1] == "search" and "departamento:galicia" == args[3] else Call(state) if args[1] == "search" else run(args, out)):
            code, out = self.call("barcos", "--title", "faros Galicia", "--laws", "2")
        self.assertEqual(code, EXIT_OK, out)
        self.assertRegex(out, r"  BOE-A-1992-3 .*\n  BOE-A-1990-1 ")
        self.assertIn("  BOE-A-2013-9 Ley 9/2013, de contratos del campo\n", out, "no guess hits it, and it can be chosen from the list")
        self.assertNotIn("BOE-A-1999-8", out, "the law of another region")
        for said, word in (("agraria Castilla y León", "leon"), ("caza Castilla-La Mancha", "mancha"), ("función pública gallega", "galicia"), ("Illes Balears", "balears OR departamento:baleares"), ("Comunitat Valenciana", "valenciana"), ("arrendamientos urbanos", ""), ("galería de tiro", "")):
            self.assertEqual(find.region_of([said]), word, said)

    def test_a_law_is_found_by_its_text_when_its_title_says_nothing(self) -> None:
        """On 2 January 2027 the decree on bee-keeping was missed twice: no guess at its title had the word that bee-keepers use."""
        run, asked = self.run_law, []

        def answer(args: list[str], out: object = None) -> Call:
            if args[1] == "search" and args[3].startswith("texto:"):
                asked.append(args[3])
                return Call([{"id": "BOE-A-1992-3", "titulo": "Ley 3/1992, de Puertos."}, {"id": "BOE-A-1999-8", "titulo": "Ley de Murcia.", "ambito": "Autonómico", "departamento": "Región de Murcia"}] if "barcos" in args[3] and "muelle" in args[3]
                            else [{"id": f"BOE-A-2000-{n}", "titulo": "x"} for n in range(find.TOO_MANY)] if "barcos" in args[3] else [])
            return Call(TITLES[:1]) if args[1] == "search" else run(args, out)
        with mock.patch.object(self, "run_law", answer):
            code, out = self.call(*"los barcos del muelle inspecciones".split(), "--title", "faros")
            self.assertEqual(code, EXIT_OK, out)
            self.assertIn("  BOE-A-1992-3  Ley 3/1992, de Puertos.\n", out.partition("Their articles")[0])
            self.assertNotIn("BOE-A-2000-", out, "a pair that so many laws have tells nothing")
            self.assertEqual(len(asked), 3, "three pairs of three words")
            self.assertIn('"barcos muelle"~40 OR "barcos muelles"~40 OR "barco muelle"~40', "".join(asked))
            self.assertIn('"muelle inspección"~40', "".join(asked), "one and many")
            with mock.patch.object(law, "run", answer):
                self.assertEqual([x[1] for x in find.by_text(find.Asked(), "barcos muelle", "andalucia")], ["BOE-A-1992-3"], "the law of another region is no answer")
                self.assertEqual(len(find.by_text(find.Asked(), "barcos muelle", "murcia")), 2)
            asked.clear()
            self.assertNotIn("BOE-A-1992-3", self.call("barcos", "muelle", "--title", "faros", "--laws", "1")[1].partition("Their articles")[0])
            self.assertEqual(asked, [], "who says how many laws are read gets no more")

    def test_groups_of_terms(self) -> None:
        only = lambda *given: find.groups_in(list(given))[0]  # noqa: E731
        self.assertEqual(only("tabaco crudo, acta", "primas + intermediarios", "explotaciones apícolas"), [["tabaco crudo", "acta"], ["primas", "intermediarios"], ["explotaciones apícolas"]])
        self.assertEqual(only("colmenas", "distancia"), [], "single words are looked for in pairs")
        self.assertEqual(only("colmenas distancia señal aviso"), [], "a list of words stands nowhere as it is")
        self.assertEqual(only('faro" OR x, luz'), [["faro OR x", "luz"]], "no quotation mark gets through: each term is asked for between two")

    def test_no_term_of_a_group_vanishes_without_a_word(self) -> None:
        """"artificios pirotécnicos, F1" was looked for without F1, and a decimal comma cut the number in two."""
        self.assertEqual(find.groups_in(["artificios pirotécnicos, F1", "IVA, 21 %", "concentración, 2,5 mg", "visado, NOT"]), ([["artificios pirotécnicos", "F1"], ["IVA", "21 %"], ["concentración", "2,5 mg"], ["visado", "NOT"]], []))
        self.assertEqual(find.groups_in(["faro, plazo, luz", "a uno, b dos, c tres, d cuatro"]), ([["faro", "luz"], ["a uno", "b dos", "c tres"]], ["plazo", "d cuatro"]), "a word that every law has tells nothing")
        groups, left = find.groups_in([f"uno{n}, dos" for n in range(7)])
        self.assertEqual((len(groups), left), (find.GROUPS, ["uno5, dos", "uno6, dos"]))
        self.assertIn("Not looked for in the texts: plazo. At most 5 groups of 3 terms", self.call("farero, vivienda, plazo", "--title", "faros")[1])

    def test_a_group_that_is_given_twice_counts_once(self) -> None:
        self.assertEqual(find.groups_in(["faro, luz", "barco, vela", "Luz, faro"])[0], [["faro", "luz"], ["barco", "vela"]])

    def test_a_law_that_has_a_group_of_terms_goes_before_a_title(self) -> None:
        """The decree on raw tobacco: no title was guessed, and two of its terms together stand in no other law."""
        run, asked = self.run_law, []

        def answer(args: list[str], out: object = None) -> Call:
            if args[1] != "search":
                return run(args, out)
            asked.append(args[3])
            if "texto:" in args[3]:
                return Call([{"id": "BOE-A-1992-3", "titulo": "Ley 3/1992, de Puertos."}] if "muelle" in args[3] else [{"id": f"BOE-A-2000-{n}", "titulo": "x"} for n in range(find.GROUP_TELLS)] if "barcos" in args[3] else [], code=EXIT_OK if "muelle" in args[3] or "barcos" in args[3] else EXIT_NOT_FOUND)
            return Call([{"id": "BOE-A-1999-8", "titulo": "Ley de Faros de Murcia.", "ambito": "Autonómico", "departamento": "Región de Murcia"}, *TITLES[:1]])
        with mock.patch.object(self, "run_law", answer):
            code, out = self.call("muelle viejo, inspección", "barcos, velas", "--title", "contratos campo", "--like", "El capitán paga la inspección del muelle.")
            self.assertEqual(code, EXIT_OK, out)
            self.assertIn("\n  BOE-A-1992-3  Ley 3/1992, de Puertos.\n", out.partition("Their articles")[0])
            self.assertNotIn("BOE-A-2000-", out, "a group that so many laws have tells nothing")
            self.assertEqual(asked[:2], ['texto:("muelle viejo" AND "inspección")', 'texto:("barcos" AND "velas")'], "NOT alone would be an order to the search")
            self.assertIn('Laws with each group of terms: "muelle viejo, inspección" 1; "barcos, velas" 200 or more, too many to help\n', out)
            self.assertEqual(len(asked), 3, "one request for each group, and one for all titles")

    def test_in_a_region_the_law_of_the_state_is_found_too(self) -> None:
        """The first search looked only among the laws of the region, and stopped there when it found one."""
        of = lambda number, made_by="": {"id": number, "titulo": "Ley de Puertos"} | ({"ambito": "Autonómico", "departamento": made_by} if made_by else {})  # noqa: E731
        murcia, navarra, aragon, state = of("BOE-A-1999-8", "Región de Murcia"), of("BOE-A-1999-7", "Comunidad Foral de Navarra"), of("BOE-A-1999-6", "Comunidad Autónoma de Aragón"), of("BOE-A-1990-1")
        queries: list[str] = []

        def answer(args: list[str], out: object = None) -> Call:
            queries.append(args[3])
            return Call([murcia, navarra, aragon, state, *many] if args[3].startswith("texto:") else [murcia] if "texto:" in args[3] else [])
        many: list[dict[str, str]] = []
        with mock.patch.object(law, "run", answer):
            score, have = find.by_groups(find.Asked(), [["remos", "velas"]], region := find.region_of(["puertos Murcia", "puertos Navarra"]))
            self.assertEqual((set(score), have, len(queries)), ({"BOE-A-1999-8", "BOE-A-1999-7", "BOE-A-1990-1"}, [3], 1), "both regions that are named, no other, and the State")
            many = [of(f"BOE-A-2000-{n}") for n in range(find.GROUP_TELLS)]
            self.assertEqual(set(find.by_groups(find.Asked(), [["remos", "velas"]], region)[0]), {"BOE-A-1999-8"}, "too many laws of the country have them: those of the region can still tell")
            self.assertEqual(queries[-1], '(departamento:murcia OR departamento:navarra) AND texto:("remos" AND "velas")')

    def test_what_the_boe_did_not_answer_is_told(self) -> None:
        """A group whose request failed was left out without a word, and a region that could not be asked became "no such law"."""
        run, down = self.run_law, "remos"

        def answer(args: list[str], out: object = None) -> Call:
            if args[1] != "search":
                return run(args, out)
            return Call(code=EXIT_UPSTREAM, error="[law] ERROR: HTTP 503") if down in args[3] else Call(TITLES[:1] if "farero" in args[3] else [], code=EXIT_OK if "farero" in args[3] else EXIT_NOT_FOUND)
        with mock.patch.object(self, "run_law", answer):
            code, out = self.call("farero, vivienda", "remos, velas", "--title", "montes")
            self.assertEqual(code, EXIT_OK, out)
            self.assertIn('INCOMPLETE: the BOE did not answer for the texts with "remos, velas": HTTP 503. The right law can be missing: run this again', out)
            self.assertIn('"farero, vivienda" 1; "remos, velas" ?\n', out)
            self.assertEqual(self.call("ballena, arpón", "remos, velas", "--title", "montes")[0], EXIT_UPSTREAM, "no law was found, and not all was asked")
            down = "titulo:"
            self.assertIn("INCOMPLETE: the BOE did not answer for the titles: HTTP 503", self.call("farero, vivienda", "--title", "montes")[1])
            self.assertIn('INCOMPLETE: the BOE did not answer for the titles with "montes": HTTP 503', self.call("farero", "vivienda", "--title", "montes")[1], "also without groups")
            down = "departamento:murcia"
            code, out = self.call("ballena, arpón", "--title", "Murcia")
            self.assertEqual((code, "could not be asked" in out), (EXIT_UPSTREAM, True), out)

    def test_a_law_that_came_later_or_had_ended_takes_no_place(self) -> None:
        """Asked about 2004, the search read the decree of 2022 and named the one of 2002, which was the law, among those that it had not read."""
        self.search = Call([{"id": "BOE-A-2022-9", "titulo": "Ley de faros y fareros", "publicada": "20220216"}, *TITLES[:1]])
        for words in (["farero, vivienda"], ["farero", "vivienda"]):
            code, out = self.call(*words, "--title", "faros fareros", "--on", "2004-06-01", "--laws", "1")
            self.assertEqual(code, EXIT_OK, out)
            self.assertIn("  BOE-A-1990-1  Ley 1/1990", out)
            self.assertIn("Not read, as they were not the law that day: BOE-A-2022-9 (published 2022-02-16)\n", out)
        self.search = Call([{"id": "BOE-A-1980-9", "titulo": "Ley de faros y fareros", "publicada": "19800101", "vigencia_agotada": "S"}])
        code, out = self.call("farero, vivienda", "--title", "faros")
        self.assertEqual((code, "and that was law on" in out, "(not BOE-A-1980-9, no longer in force)" in out), (EXIT_NOT_FOUND, True, True), out)
        self.assertIn("NOT READ", self.call("farero, vivienda", "--title", "faros", "--on", "1990-05-05")[1], "on an earlier day it can have been the law")

    def test_the_next_law_is_read_in_the_place_of_one_that_had_ended(self) -> None:
        """An act that was repealed as a whole in 2022 was ranked as the law of 2024: the BOE leaves the dates of its articles as they were."""
        one = lambda number, dates: audit.Law(number, title=number, dates=dates, articles={"a1\tArtículo 1": [audit.Wording(["Artículo 1. Barcos.", "Los barcos entran de día."], "x", "19970501")]})  # noqa: E731
        laws = {"BOE-A-1997-8": one("BOE-A-1997-8", {"fecha_vigencia": "19970501", "fecha_derogacion": "20221229"}), "BOE-A-1992-3": one("BOE-A-1992-3", {"fecha_vigencia": "19920301"})}
        self.search = Call([{"id": "BOE-A-1997-8", "titulo": "Ley de barcos"}, {"id": "BOE-A-1992-3", "titulo": "Ley de barcos, redes y otras cosas del mar"}])
        with mock.patch.object(audit, "_spain", lambda number, out, run: laws[number]):
            code, out = self.call("barcos, día", "--title", "barcos", "--on", "2024-06-01", "--laws", "1")
            self.assertEqual(code, EXIT_OK, out)
            self.assertIn("  BOE-A-1997-8  BOE-A-1997-8  ACT NOT IN FORCE since 2022-12-29\n", out)
            self.assertIn("1. BOE-A-1992-3 a1", out)
            self.assertNotIn(" BOE-A-1997-8 a1", out)
            self.assertIn("1. BOE-A-1997-8 a1", self.call("barcos, día", "--title", "barcos", "--on", "2020-06-01", "--laws", "1")[1])
            laws["BOE-A-1997-8"].dates["note"] = "Norma derogada, con efectos de 2 de octubre de 2016, por la Ley 39/2015."
            self.assertIn("CHECK: act repealed from 2016-10-02, only some provisions lasted longer", self.call("barcos", "--law", "BOE-A-1997-8", "--on", "2018-06-01")[1])
            code, out = self.call("barcos", "--law", "BOE-A-1997-8", "--on", "2024-06-01")
            self.assertEqual((code, "ACT NOT IN FORCE since 2022-12-29" in out), (EXIT_NOT_FOUND, True), out)

    def test_the_dates_of_an_act_come_with_its_text(self) -> None:
        def answer(args: list[str], out: object = None) -> Call:
            with contextlib.redirect_stdout(io.StringIO()):
                write_artifact(self.dir, "x.md", f"# Ley de barcos\n\n---\n{PUERTOS}", kind="law", source_url="https://www.boe.es/x", retrieved_at="2027-01-01T00:00:00Z", version_or_as_of="x", extra={"id": args[2], "jurisdiction": "es", "official": True, "act_status": "not_in_force", "act_dates": {"fecha_vigencia": "19920301", "fecha_derogacion": "20221229"}})
            return Call([{"path": str(self.dir / "x.md")}])
        act = audit._spain("BOE-A-1992-3", self.dir, answer)
        self.assertEqual([bool(act.out_of_force(day)) for day in ("19920229", "19920301", "20221228", "20221229")], [True, False, False, True])

    def test_the_best_law_by_its_text_is_read_however_many_titles_fit(self) -> None:
        records = [{"id": f"BOE-A-2000-{n}", "titulo": f"Ley de señales marítimas {n}"} for n in range(8)]
        with mock.patch.object(law, "run", lambda args, out=None: Call([{"id": "BOE-A-1990-1", "titulo": "Ley de costas"}] if args[3].startswith("texto:") else records)):
            chosen, others, _ = find.choose_by_groups(find.Asked(), [["farero", "vivienda"]], ["señales marítimas"], None)
            self.assertEqual((len(chosen), chosen[-1][1], len(others)), (find.READ_BY_GROUPS, "BOE-A-1990-1", 3))
            self.assertNotEqual(find.choose_by_groups(find.Asked(), [["farero", "vivienda"]], ["señales marítimas"], 1)[0][0][1], "BOE-A-1990-1")

    def test_the_law_of_a_region_that_no_guess_names_comes_later(self) -> None:
        records = [{"id": "BOE-A-1999-8", "titulo": "Ley de Faros.", "ambito": "Autonómico", "departamento": "Región de Murcia"}, {"id": "BOE-A-1999-9", "titulo": "Ley de Faros.", "ambito": "Estatal"}]
        with mock.patch.object(law, "run", lambda args, out=None: Call(records)):
            self.assertEqual([number for _, number, _ in find.choose_by_groups(find.Asked(), [["a", "b"]], ["faros"], None)[0]], ["BOE-A-1999-9", "BOE-A-1999-8"])

    def test_a_rare_pair_counts_more_and_no_law_is_named_twice(self) -> None:
        run = self.run_law

        def answer(args: list[str], out: object = None) -> Call:
            if args[1] != "search":
                return run(args, out)
            if not args[3].startswith("texto:"):
                return Call([{"id": f"BOE-A-2000-{n}", "titulo": f"Ley {n}/2000, de faros"} for n in range(9)])
            rare = [{"id": "BOE-A-1992-3", "titulo": "Ley 3/1992, de Puertos."}, *({"id": f"BOE-A-2000-{n}", "titulo": "Ley de faros"} for n in also)]
            return Call(rare if '"barcos muelle"' in args[3] else [{"id": f"BOE-A-2000-{n}", "titulo": "Ley de faros"} for n in range(300)])
        also: tuple[int, ...] = ()
        with mock.patch.object(law, "run", answer):
            self.assertEqual([x[1] for x in find.by_text(find.Asked(), "barcos muelle grúa")][0], "BOE-A-1992-3", "two common pairs are worth less than one rare one")
            self.assertEqual(find.by_text(find.Asked(), "plazo persona caso muelle"), [], "these stand everywhere")
        also = (5, 6, 7, 8)  # found by their titles too
        with mock.patch.object(self, "run_law", answer):
            out = self.call("barcos muelle", "--title", "faros")[1]
        numbers = re.findall(r"(?m)^  (BOE-A-\d+-\d+) ", out)
        self.assertEqual(len(numbers), len(set(numbers)), out)

    def test_titles_that_fit_as_well_are_listed_to_choose_from(self) -> None:
        self.search = Call([{"id": "BOE-A-1990-1", "titulo": "Ley de Faros de Ejemplo"}, *({"id": f"BOE-A-2000-{n}", "titulo": f"Ley {n}/2000, de 3 de mayo, de {name} de Ejemplo."} for n, name in enumerate(["Caza", "Pesca", "Montes", "Aguas", "Juego", "Ferias", "Minas", "Deporte", "Museos", "Archivos", "Turismo"]))])
        listed = self.call("farero", "--title", "ejemplo", "--laws", "1")[1].partition("not read:\n")[2]
        self.assertEqual(listed.count("\n  BOE-A-2000-") + listed.startswith("  BOE-A-2000-"), 11)
        self.assertIn("  BOE-A-2000-10 Ley 10/2000, de Turismo de Ejemplo\n", listed)

    def test_one_law_that_is_named_is_read_without_a_search(self) -> None:
        code, out = self.call("barcos", "--law", "BOE-A-1992-3")
        self.assertEqual((code, [a[1] for a in self.asked]), (EXIT_OK, ["text"]))
        self.assertIn("1. BOE-A-1992-3 a1  Artículo 1. Barcos.", out)
        self.assertEqual(self.call("ballena", "--law", "BOE-A-1992-3")[0], EXIT_NOT_FOUND)

    def test_a_site_that_is_down_says_nothing_on_the_law(self) -> None:
        self.search = Call(code=EXIT_UPSTREAM, error="[law] ERROR: HTTP 503")
        code, out = self.call("farero", "--title", "faros")
        self.assertEqual(code, EXIT_UPSTREAM)
        self.assertIn("says nothing on whether there is such a law", out)
        self.search = Call(code=EXIT_NOT_FOUND, error="[law] ERROR: nothing")
        self.assertEqual(self.call("farero", "--title", "ballenas")[0], EXIT_NOT_FOUND)

    def test_wrong_calls(self) -> None:
        for words in (["de la"], ["farero", "--title", "ley de la"], ["farero", "--on", "2026-02-30"], ["farero", "--law", "LAU"], ["farero", "--law", "de/bgb"]):
            self.assertEqual(self.call(*words)[0], EXIT_USAGE, words)
        self.assertEqual(self.asked, [])


if __name__ == "__main__":
    unittest.main()
