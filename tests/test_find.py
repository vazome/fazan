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
        self.assertEqual((code, "no law of Spain has one of these words in its title" in out), (EXIT_NOT_FOUND, True), out)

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
                self.assertEqual([x[1] for x in find.by_text("barcos muelle", "andalucia")], ["BOE-A-1992-3"], "the law of another region is no answer")
                self.assertEqual(len(find.by_text("barcos muelle", "murcia")), 2)
            asked.clear()
            self.assertNotIn("BOE-A-1992-3", self.call("barcos", "muelle", "--title", "faros", "--laws", "1")[1].partition("Their articles")[0])
            self.assertEqual(asked, [], "who says how many laws are read gets no more")

    def test_groups_of_terms(self) -> None:
        self.assertEqual(find.groups_in(["tabaco crudo, acta", "primas + intermediarios", "explotaciones apícolas"]), [["tabaco crudo", "acta"], ["primas", "intermediarios"], ["explotaciones apícolas"]])
        self.assertEqual(find.groups_in(["colmenas", "distancia"]), [], "single words are looked for in pairs")
        self.assertEqual(find.groups_in(["colmenas distancia señal aviso"]), [], "a list of words stands nowhere as it is")
        self.assertEqual(find.groups_in(['faro" OR (x), plazo, luz']), [["faro OR x", "luz"]], "a word of every law tells nothing, and no sign of the search gets through")
        self.assertEqual(len(find.groups_in(["a uno, b dos"] * 9)), find.GROUPS)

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
            self.assertEqual(asked[:2], ['texto:("muelle viejo" AND inspección)', "texto:(barcos AND velas)"])
            self.assertEqual(len(asked), 3, "one request for each group, and one for all titles")
            asked.clear()
            self.call("muelle viejo, inspección", "--title", "faros Murcia")
            self.assertEqual(asked[0], '(departamento:murcia) AND texto:("muelle viejo" AND inspección)')
            asked.clear()
            self.call("remos, velas", "--title", "faros Murcia")
            self.assertEqual(asked[1], "texto:(remos AND velas)", "a law of the State can decide in a region")
        with mock.patch.object(law, "run", lambda args, out=None: Call(code=EXIT_UPSTREAM, error="[law] ERROR: HTTP 503")):
            self.assertEqual(find.choose_by_groups([["a", "b"]], ["faros"], None), ([], [], "HTTP 503"))

    def test_the_law_of_a_region_that_no_guess_names_comes_later(self) -> None:
        records = [{"id": "BOE-A-1999-8", "titulo": "Ley de Faros.", "ambito": "Autonómico", "departamento": "Región de Murcia"}, {"id": "BOE-A-1999-9", "titulo": "Ley de Faros.", "ambito": "Estatal"}]
        with mock.patch.object(law, "run", lambda args, out=None: Call(records)):
            self.assertEqual([number for _, number, _ in find.choose_by_groups([["a", "b"]], ["faros"], None)[0]], ["BOE-A-1999-9", "BOE-A-1999-8"])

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
            self.assertEqual([x[1] for x in find.by_text("barcos muelle grúa")][0], "BOE-A-1992-3", "two common pairs are worth less than one rare one")
            self.assertEqual(find.by_text("plazo persona caso muelle"), [], "these stand everywhere")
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
