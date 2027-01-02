"""`fazan watch` against an invented BOE, an invented CELLAR and two invented laws of other countries. No network."""
from __future__ import annotations

import contextlib
from html import escape
import io
import json
from pathlib import Path
import re
import tempfile
import threading
import time
import unittest
from unittest import mock
from urllib.parse import unquote

from fazan import _http, audit, boe, eu, kit, law, quotes, watch
from fazan._http import RETRIEVED_AT

TODAY = "20330601"
ACT, OTHER = "BOE-A-2030-100", "BOE-A-2030-200"
BY, THEN_BY = "BOE-A-2033-50", "BOE-A-2033-60"
PLAIN = "El plazo para pedir la tarjeta del faro es de diez días."
LONGER = "El plazo para pedir la tarjeta del faro es de veinte días."
REG, AMENDS = "32030R0100", "32033R0500"


def wording(day: str, by: str, *lines: str, published: str = "", notes: tuple[str, ...] = ()) -> str:
    tail = "".join(f'<blockquote><p class="nota_pie">{escape(n)}</p></blockquote>' for n in notes)
    return f'<version id_norma="{by}" fecha_publicacion="{published or day}" fecha_vigencia="{day}">{"".join(f"<p>{escape(x)}</p>" for x in lines)}{tail}</version>'


def article(number: str, *wordings: str, **more: str) -> str:
    name = re.sub(r"\W", "", number)
    return f'<bloque id="a{name}" tipo="precepto" titulo="Artículo {number}"{"".join(f" {k}=\"{v}\"" for k, v in more.items())}>{"".join(wordings)}</bloque>'


def always(number: str, *lines: str) -> str:
    return article(number, wording("20300201", ACT, f"Artículo {number}.", *(lines or (PLAIN,))))


class WatchCase(unittest.TestCase):
    def setUp(self) -> None:
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.dir = Path(held.name)
        self.asked: list[str] = []
        self.acts: dict[str, bytes] = {}
        self.pages: dict[str, str] = {}
        self.eu_acts: dict[str, dict[str, object]] = {}
        self.broken: set[str] = set()
        for patch in (
            mock.patch("fazan._law._today8", lambda: TODAY),
            mock.patch.object(boe, "cached_get", self.get),
            mock.patch.object(eu, "cached_get", self.get),
            mock.patch.object(eu, "_cellar_sparql", self.catalogue),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    # the sites

    def get(self, url: str, **_: object) -> tuple[int, bytes, dict[str, str], str]:
        self.asked.append(url)
        name = unquote(url.rpartition("/")[2])
        if name in self.broken:
            return 503, b"busy", {RETRIEVED_AT: "2033-06-01T08:00:00Z"}, url
        if name in self.pages:
            body = f"<html><head><title>{name}</title></head><body>{''.join(f'<p>{escape(x)}</p>' for x in self.pages[name].splitlines())}</body></html>".encode()
        else:
            body = self.acts.get(name) or b""
        return (200 if body else 404), body or b"not found.", {RETRIEVED_AT: "2033-06-01T08:00:00Z", "content-type": "application/xhtml+xml"}, url

    def boe_act(self, *articles: str, number: str = ACT, later: tuple[tuple[str, str, str], ...] = (), **meta: str) -> None:
        facts = {"identificador": number, "titulo": "Ley 1/2030, de 20 de enero, del faro", "fecha_vigencia": "20300201", "vigencia_agotada": "N", "estado_consolidacion": "Finalizado"} | meta
        listed = "".join(f"<posterior><id_norma>{n}</id_norma><relacion>{escape(r)}</relacion><texto>{escape(t)}</texto></posterior>" for n, r, t in later)
        self.acts[number] = (
            f"<response><data><metadatos>{''.join(f'<{k}>{escape(v)}</{k}>' for k, v in facts.items())}</metadatos><analisis><referencias><posteriores>{listed}</posteriores></referencias></analisis>"
            f"<texto>{''.join(articles)}</texto></data></response>"
        ).encode()

    def eu_act(self, celex: str, *articles: str, made: str = "2030-01-10", entry: tuple[str, ...] = ("2030-02-01",), end: tuple[str, ...] = ("9999-12-31",), **more: object) -> None:
        kind, year, number = celex[5], celex[1:5], int(celex[6:])
        self.eu_acts[celex] = {"made": made, "entry": entry, "end": end, "versions": [], "amends": (), "repeals": (), "corrects": {}} | more
        name = {"R": "REGULATION", "L": "DIRECTIVE"}[kind]
        self.pages[celex] = "\n".join([f"{name} (EU) {year}/{number}", "of 10 January 2030", "on lighthouses", "HAS ADOPTED THIS REGULATION:", *articles, "This Regulation shall be binding in its entirety.", "Done at Brussels, 10 January 2030."])

    def consolidated(self, celex: str, day: str, *articles: str, by: tuple[str, ...] = ()) -> None:
        name = f"0{celex[1:]}-{day.replace('-', '')}"
        self.eu_acts[celex]["versions"].append((name, day))
        lines = [f"02030R0100 — EN — {'.'.join(reversed(day.split('-')))} — 001.001", "REGULATION (EU) 2030/100", "of 10 January 2030"]
        for n, other in enumerate(by, 1):
            lines += [f"►M{n}", f"REGULATION (EU) {other[1:5]}/{int(other[6:])} of 1 March 2033"]
        self.pages[name] = "\n".join([*lines, "HAS ADOPTED THIS REGULATION:", *articles, "This Regulation shall be binding in its entirety."])

    def catalogue(self, query: str, **_: object) -> tuple[list[str], list[dict[str, str]]]:
        self.asked.append(query)
        if "CELLAR" in self.broken:
            raise _http.Stop(_http.EXIT_UPSTREAM, "CELLAR SPARQL HTTP 503")
        rows: list[dict[str, str]] = []
        for act in [a for a in self.eu_acts if f'"{a}"' in query]:
            facts = self.eu_acts[act]
            if "act_consolidated_based_on" in query:
                rows += [{"act": act, "cons_celex": n, "date": d} for n, d in facts["versions"]]
            elif "?p ?c ?d ?entry" in query or "?c ?d" in query and "resource_legal_amends" in query:
                for c, other in self.eu_acts.items():
                    for relation in ("amends", "repeals"):
                        if act in other[relation] and (relation == "amends" or "?p" in query):
                            rows += [{"act": act, "p": f"cdm:resource_legal_{relation}_resource_legal", "c": c, "d": other["made"], "entry": e} for e in other["entry"]]
            elif "corrects" in query:
                rows += [{"act": act, "c": c, "d": d, "l": "http://x/ENG"} for c, d in facts["corrects"].items()]
            elif "?doc" in query:
                rows += [{"act": act, "doc": facts["made"], "entry": e, "end": x} for e in facts["entry"] for x in facts["end"]]
        return [], rows

    # the command

    def watch(self, *what: str, since: str = "2032-06-01", more: tuple[str, ...] = ()) -> str:
        out, err, self.code = io.StringIO(), io.StringIO(), 0
        argv = ["fazan", "watch", *what, *(["--since", since] if since else []), "--sources", str(self.dir / "sources"), *more]
        with mock.patch("sys.argv", argv), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                kit.main()
            except SystemExit as exc:
                self.code = exc.code
        self.err = err.getvalue()
        return out.getvalue()

    def register(self, text: str) -> str:
        (self.dir / "ours.txt").write_text(text, encoding="utf-8")
        return str(self.dir / "ours.txt")

    def told(self, *what: str, **how: str) -> str:
        """What is told of a single rule, without its name; "" when it is the same."""
        lines = self.watch(*what, **how).splitlines()
        counts = next(i for i, line in enumerate(lines) if re.match(r"\d+ rules? since", line))
        self.assertLessEqual(counts, 1, lines)
        return lines[0].split("  ", 1)[1].strip() if counts else ""


class Register(WatchCase):
    def setUp(self) -> None:
        super().setUp()
        self.boe_act(always("1"), always("2"), always("3 bis"), article("4", wording("20300201", ACT, "Artículo 4.", PLAIN), wording("20330101", BY, "Artículo 4.", LONGER)))

    def test_a_file_with_comments_and_empty_lines(self) -> None:
        said = self.watch(self.register(f"# our register\n\n{ACT} 1\n{ACT} 2  # the card\nhttps://www.boe.es/buscar/act.php?id={ACT} 3.bis\n   \n{ACT} 4\n"))
        self.assertIn("\n4 rules since 2032-06-01: 3 the same words (as the official sites stood today), 1 changed\n", said)
        self.assertEqual(self.code, 1)

    def test_rules_given_as_for_compare_and_by_the_standard_input(self) -> None:
        self.assertIn("2 rules since 2032-06-01: 2 the same words", self.watch(ACT, "1", "3 bis"))
        self.assertEqual(self.code, 0)
        with mock.patch("sys.stdin", io.StringIO(f"{ACT} 1\n{ACT} 4\n")):
            self.assertIn("2 rules since 2032-06-01: 1 the same words (as the official sites stood today), 1 changed", self.watch("-"))

    def test_an_unknown_name_is_refused_for_its_rule_only(self) -> None:
        said = self.watch(self.register(f"LFARO 9\n{ACT} 1\n{ACT} 4\n"))
        self.assertRegex(said, r"(?m)^LFARO 9\s+NOT READ: 'LFARO' is not the number of a law Fazan knows")
        self.assertIn("3 rules since 2032-06-01: 1 the same words (as the official sites stood today), 1 changed, 1 not read", said)
        self.assertEqual(self.code, _http.EXIT_USAGE)
        # Behind another act, its articles must not be read as articles of that act.
        self.assertIn("'LFARO' is not the number", self.watch(ACT, "1", "LFARO", "2"))

    def test_the_one_place_where_a_table_of_names_goes(self) -> None:
        with mock.patch.object(watch, "resolve_name", lambda name: ACT if name == "LFARO" else None):
            self.assertIn(f"{ACT} 4", self.watch(self.register("LFARO 4\n")))
            self.assertIn(f"{ACT} 4", self.watch("LFARO", "4"))

    def test_laws_named_as_people_write_them(self) -> None:
        for line, wanted in {
            "1. Ley de Arrendamientos Urbanos, art. 12": [("BOE-A-1994-26003", "12")],
            "LAU, artículo 9.1": [("BOE-A-1994-26003", "9.1")],
            "LAU 9": [("BOE-A-1994-26003", "9")],
            "art. 5 del Código Civil": [("BOE-A-1889-4763", "5")],
            "7) GDPR, Article 30(5)": [("32016R0679", "30(5)")],
            "Regulation (EU) 2016/679, Articles 6 and 7": [("32016R0679", "6"), ("32016R0679", "7")],
            "§ 573 BGB": [("de/bgb", "573")],
            "§ 573 Abs. 2 BGB": [("de/bgb", "573(2)")],
        }.items():
            self.assertEqual([(r.act, r.article) for r in watch.read_register(line)], wanted, line)
        with mock.patch.object(audit, "number_of", lambda act, text, run: (ACT, "") if act.number == "Ley 9/2030" else ("", "two laws bear this number")):
            self.assertEqual([(r.act, r.article) for r in watch.read_register("Ley 9/2030 de faros, art. 4")], [(ACT, "4")])
            self.assertEqual([r.fault for r in watch.read_register("Ley 8/2030 de faros, art. 4")], ["two laws bear this number"])
            said = self.watch(self.register(f"12. Ley 9/2030 de faros, art. 4\n{ACT} 4\n"))
        self.assertIn(f"12. Ley 9/2030 de faros, art. 4 [{ACT} 4]  CHANGED", said)
        self.assertRegex(said, rf"(?m)^{ACT} 4 +CHANGED")

    def test_a_whole_act_and_a_wrong_call_are_refused(self) -> None:
        self.assertIn("name an article", self.told(ACT))
        for what, how in (((self.register("# nothing\n"),), {}), (("lost.txt",), {}), ((ACT, "1"), {"since": "2033-06-01"}), ((ACT, "1"), {"since": "1 June"})):
            self.assertEqual((self.watch(*what, **how), self.code), ("", _http.EXIT_USAGE), what)

    def test_one_year_back_unless_a_day_is_given(self) -> None:
        self.assertIn("1 rule since 2032-06-01:", self.watch(ACT, "1", since=""))

    def test_rules_of_one_act_with_one_message_share_a_line(self) -> None:
        self.boe_act(always("1"), always("2"), fecha_derogacion="20330101")
        self.assertRegex(self.watch(ACT, "1", "2"), rf"(?m)^{ACT} 1, 2 +THE WHOLE ACT IS REPEALED, since 2033-01-01\n2 rules .* 2 repealed$")


class Spain(WatchCase):
    def one(self, *wordings: str, asked: str = "4", **how: object) -> str:
        self.boe_act(article("4", *wordings), always("5"), **how)
        return self.told(ACT, asked)

    def first(self, *lines: str) -> str:
        return wording("20300201", ACT, "Artículo 4.", *(lines or (PLAIN,)))

    def test_changed_words_with_their_day_and_act(self) -> None:
        self.assertEqual(self.one(self.first(), wording("20330101", BY, "Artículo 4.", LONGER)), f'CHANGED 2033-01-01 by {BY}: -"diez" +"veinte"')
        self.assertEqual(self.code, 1)
        self.assertIn(" 2033-01-01 by BOE-A-2033-50, 2033-02-01 by BOE-A-2033-60: ", self.one(self.first(), wording("20330101", BY, "Artículo 4.", "Otra."), wording("20330201", THEN_BY, "Artículo 4.", LONGER)))

    def test_a_change_before_the_period_is_none(self) -> None:
        self.assertEqual(self.one(self.first(), wording("20310101", BY, "Artículo 4.", LONGER)), "")
        self.assertEqual(self.code, 0)

    def test_a_new_version_with_the_same_words_is_no_change(self) -> None:
        self.assertEqual(self.one(self.first(), wording("20330101", BY, "Artículo 4.", PLAIN)), f"SAME WORDS in a new version of 2033-01-01 by {BY}")
        self.assertEqual(self.code, 0)
        self.assertIn("1 the same words (as the official sites stood today), 1 of them in a new version", self.watch(ACT, "4"))

    def test_words_that_came_and_went_again(self) -> None:
        self.assertIn("today it has the words of 2032-06-01 again", self.one(self.first(), wording("20330101", BY, "Artículo 4.", LONGER), wording("20330201", THEN_BY, "Artículo 4.", PLAIN)))

    def test_the_paragraph_that_was_asked_for(self) -> None:
        old, new = ("1. Uno.", "2. Diez días.", "3. Tres."), ("1. Uno.", "2. Veinte días.", "3. Tres.")
        both = (self.first(*old), wording("20330101", BY, "Artículo 4.", *new))
        self.assertIn('in paragraph 2: -"Diez" +"Veinte"', self.one(*both, asked="4.2"))
        self.assertIn('elsewhere in the article, paragraph 3 has the same words; -"Diez" +"Veinte"', self.one(*both, asked="4(3)"))
        self.assertIn("1 changed in another paragraph", self.watch(ACT, "4(3)"))
        self.assertEqual(self.code, 1)
        self.assertIn("NO PARAGRAPH 7 in this article today; it has 1, 2, 3", self.one(*both, asked="4(7)"))

    def test_a_point_of_a_list_is_not_the_paragraph(self) -> None:
        text = ["§ 5 Lampe", "(1) Eins.", "(2) Er darf, wenn:", "1. sie brennt,", "2. sie raucht.", "3. sie steht.", "(4) Vier."]
        self.assertEqual(watch.paragraph(text, ("2",)), (2, 6), "'2.' stands below '(2)'")
        self.assertEqual(watch.paragraph(text, ("2", "2")), (4, 5))
        self.assertEqual(watch.paragraph(text, ("3",)), ["1", "2", "4"], "'3.' is no paragraph")
        self.assertEqual(watch.paragraph(["Artículo 4.", "1. Uno.", "2. Dos:", "(1) a", "(2) b", "3. Tres."], ("2",)), (2, 5))

    def test_an_article_with_a_dot_in_its_number(self) -> None:
        self.boe_act(always("9"), article("9.1", wording("20300201", ACT, "Artículo 9.1.", PLAIN), wording("20330101", BY, "Artículo 9.1.", LONGER)))
        self.assertIn("CHANGED 2033-01-01", self.told(ACT, "9.1"))

    def test_the_line_is_short(self) -> None:
        long = [f"{n}. En el caso número {n} se pide la tarjeta con {n * 7} días de tiempo y {'muchas ' * 9}palabras." for n in range(1, 30)]
        said = self.one(self.first(*long), wording("20330101", BY, "Artículo 4.", *(x.replace("días", "meses").replace("tarjeta", "llave") for x in long)))
        self.assertLess(len(said), 300)
        self.assertRegex(said, r"and \d+ more places$")

    def test_a_coming_wording(self) -> None:
        said = self.one(self.first(), wording("20330901", BY, "Artículo 4.", LONGER, published="20330520"))
        self.assertEqual(said, f'WILL CHANGE 2033-09-01 by {BY}: -"diez" +"veinte"')
        self.assertEqual(self.code, 1)
        self.assertIn("1 will change", self.watch(ACT, "4"))

    def test_a_coming_repeal_and_a_coming_article(self) -> None:
        self.assertEqual(self.one(self.first(), wording("20330901", BY, "Artículo 4.", "(Derogado)", published="20330520")), f"WILL BE REPEALED 2033-09-01 by {BY}")
        self.assertEqual(self.one(wording("20330901", BY, "Artículo 4.", PLAIN, published="20330520")), f"NOT YET IN FORCE, starts 2033-09-01 by {BY}")

    def test_repealed_articles(self) -> None:
        for words in ("(Derogado)", "(Suprimido)", "Sin contenido."):
            self.assertEqual(self.one(self.first(), wording("20330101", BY, "Artículo 4.", words)), f"REPEALED 2033-01-01 by {BY}", words)
        self.assertIn("1 repealed", self.watch(ACT, "4"))
        self.assertIn("REPEALED already on 2032-06-01", self.one(self.first(), wording("20310101", BY, "Artículo 4.", "(Derogado)")))
        self.assertIn("paragraph 2 is REPEALED", self.one(self.first("1. Uno.", "2. Dos."), wording("20330101", BY, "Artículo 4.", "1. Uno.", "2. (Derogado)"), asked="4.2"))

    def test_an_article_that_ends_without_a_last_wording(self) -> None:
        self.boe_act(article("4", self.first(), fecha_caducidad="20330101"), always("5"))
        self.assertEqual(self.told(ACT, "4"), "REPEALED by an act published 2033-01-01; the BOE does not say from which day: read that act")
        self.boe_act(article("4", self.first(), fecha_caducidad="20330101"), article("5", wording("20300201", ACT, "Artículo 5.", PLAIN), wording("20330120", BY, "Artículo 5.", LONGER, published="20330101")))
        self.assertEqual(self.told(ACT, "4"), "REPEALED 2033-01-20")

    def test_a_repealed_act(self) -> None:
        self.assertEqual(self.one(self.first(), fecha_derogacion="20330101"), "THE WHOLE ACT IS REPEALED, since 2033-01-01")
        self.assertEqual(self.one(self.first(), fecha_derogacion="20310101"), "THE WHOLE ACT IS REPEALED already, since 2031-01-01")
        self.assertEqual(self.one(self.first(), fecha_derogacion="20330901"), "THE WHOLE ACT ENDS 2033-09-01")

    def test_an_act_repealed_but_for_some_provisions(self) -> None:
        """BOE's data call it not repealed, and only its opening note tells the repeal: it was "the same words"."""
        def told(spared: str, day: str) -> str:
            note = f"<p>Norma derogada, salvo {spared}, por la disposición derogatoria única de la Ley 3/2033, de 1 de enero.</p>"
            self.boe_act(f'<bloque id="no" tipo="nota_inicial" titulo=""><version id_norma="{BY}" fecha_publicacion="{day}" fecha_vigencia="{day}">{note}</version></bloque>', article("4", self.first()), always("5"))
            return self.told(ACT, "4")

        self.assertEqual(told("las disposiciones finales 2 y 3", "20330101"), "THE WHOLE ACT IS REPEALED, since 2033-01-01")
        self.assertIn("NOT CERTAIN: act repealed from 20330101, only some provisions lasted longer", told("el art. 4", "20330101"))
        self.assertIn("THE ACT ENDS 2033-09-01 but for some provisions: Norma derogada, salvo el art. 4", told("el art. 4", "20330901"))

    def test_a_new_article(self) -> None:
        self.assertEqual(self.one(wording("20330101", BY, "Artículo 4.", PLAIN)), f"NEW, in force since 2033-01-01 by {BY}")

    def test_a_correction_of_errors_has_no_wording_of_its_own(self) -> None:
        for words, mine in (("en el art. 4, en BOE núm. 30, de 4 de febrero de 2033", True), ("en el art. 5, en BOE núm. 30, de 4 de febrero de 2033", False), ("en BOE núm. 30, de 4 de febrero de 2033", True), ("en el art. 4, en BOE núm. 30, de 4 de febrero de 2031", False)):
            said = self.one(self.first(), later=(("BOE-A-2033-70", "CORRECCIÓN de errores", words),))
            self.assertEqual("CORRECTION OF ERRORS 2033-02-04 (BOE-A-2033-70)" in said, mine, words)
            self.assertEqual(self.code, int(mine))

    def test_a_later_act_that_the_boe_lists_and_has_not_worked_in(self) -> None:
        said = self.one(self.first(), later=(("BOE-A-2033-71", "SE MODIFICA", "el art. 4, por Ley 3/2033, de 1 de mayo"),))
        self.assertIn("NOT CERTAIN: the BOE lists BOE-A-2033-71 and shows no wording of it", said)
        self.assertEqual(self.one(self.first(), later=(("BOE-A-2033-71", "SE MODIFICA", "el art. 5, por Ley 3/2033, de 1 de mayo"),)), "")
        self.assertIn("marks its text of this act as out of date", self.one(self.first(), estado_consolidacion="Desactualizado"))

    def test_words_that_a_court_annulled_stay_printed(self) -> None:
        note = "Se declara inconstitucional y nulo el apartado 1 por Sentencia del TC 9/2033, de 4 de febrero. Ref. BOE-A-2033-72"
        said = self.one(wording("20300201", ACT, "Artículo 4.", PLAIN, notes=(note,)))
        self.assertIn("COURT RULING BOE-A-2033-72", said)
        self.assertEqual(self.code, 1)

    def test_a_wording_that_applies_later_than_its_date(self) -> None:
        note = f"Téngase en cuenta que esta modificación, establecida por el art. 1 de la Ley 2/2033. Ref. {BY}, tendrá efectos desde el 1 de octubre de 2033."
        said = self.one(self.first(), wording("20330101", BY, "Artículo 4.", LONGER, notes=(note,)))
        self.assertIn("NOT YET APPLIED IN FULL, a part starts 2033-10-01", said)
        self.assertIn("CHANGED 2033-01-01", said)

    def test_a_change_with_effect_back_to_a_day_before_the_period(self) -> None:
        said = self.one(self.first(), wording("20320101", BY, "Artículo 4.", LONGER, published="20330201"))
        self.assertIn('-"diez" +"veinte"', said)
        self.assertIn("published 2033-02-01", said)

    def test_words_that_were_printed_before_they_applied(self) -> None:
        """A wording published later that begins earlier held the words of this change already, so no two wordings differ on its day."""
        said = self.one(self.first(), wording("20330301", BY, "Artículo 4.", LONGER, published="20320301"), wording("20320501", THEN_BY, "Artículo 4.", LONGER, published="20320415"))
        self.assertIn(f"CHANGED 2033-03-01 by {BY}, in words that the BOE had printed before that day", said)

    def test_no_such_article(self) -> None:
        said = self.one(self.first(), asked="44")
        self.assertRegex(said, r"^NO SUCH ARTICLE; nearest: Artículo [45]")
        self.assertEqual(self.code, _http.EXIT_NOT_FOUND)

    def test_one_request_for_an_act_and_the_texts_are_saved(self) -> None:
        self.boe_act(*(always(str(n)) for n in range(1, 30)), article("40", wording("20300201", ACT, "Artículo 40.", PLAIN), wording("20330101", BY, "Artículo 40.", LONGER)))
        self.watch(ACT, *map(str, range(1, 30)), "40")
        self.assertEqual(len(self.asked), 1)
        answer = self.dir / "answer.md"
        names = {p.name for p in (self.dir / "sources").glob("*.md")}
        self.assertTrue({f"{ACT}_a40_asof_20320601.md", f"{ACT}_a40_asof_20330601.md", f"{ACT}_a7_asof_20330601.md"} <= names, names)
        answer.write_text(f"Artículo 40 of {ACT} says: «{LONGER}»\n", encoding="utf-8")
        out = io.StringIO()
        with mock.patch("sys.argv", ["fazan", "quotes", str(answer), "--sources", str(self.dir / "sources")]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), contextlib.suppress(SystemExit):
            kit.main()
        self.assertNotIn("NOT FOUND", out.getvalue())
        self.assertTrue(quotes.flat(LONGER) in quotes.flat((self.dir / "sources" / f"{ACT}_a40_asof_20330601.md").read_text(encoding="utf-8")))

    def test_a_site_without_an_answer(self) -> None:
        self.boe_act(always("1"))
        self.boe_act(article("4", self.first(), wording("20330101", BY, "Artículo 4.", LONGER)), number=OTHER)
        self.broken.add(ACT)
        said = self.watch(ACT, "1", "2", OTHER, "4")
        self.assertRegex(said, rf"(?m)^{ACT} 1, 2 +NOT READ: BOE HTTP 503")
        self.assertIn("3 rules since 2032-06-01: 0 the same words (as the official sites stood today), 1 changed, 2 not read", said)
        self.assertEqual(self.code, _http.EXIT_UPSTREAM)

    def test_a_slow_site_does_not_hold_up_the_others(self) -> None:
        self.boe_act(always("1"))
        get, free = self.get, []

        def slow(url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
            end = time.monotonic() + 3
            while url.endswith(OTHER) and not free and time.monotonic() < end:
                time.sleep(0.01)
            return get(url, **how)

        with mock.patch.object(boe, "cached_get", slow), mock.patch.object(kit, "_leave", lambda code: free.append(code)):
            said = self.watch(ACT, "1", OTHER, "4", more=("--wait", "0.3"))
            for late in set(threading.enumerate()) - {threading.current_thread()}:
                late.join(5)
        self.assertIn("NOT READ: its site had not answered after 0.3 seconds", said)
        self.assertIn("1 the same words (as the official sites stood today), 1 not read", said)
        self.assertEqual(self.code, _http.EXIT_UPSTREAM)

    def test_an_answer_for_programs(self) -> None:
        self.one(self.first(), wording("20330101", BY, "Artículo 4.", LONGER))
        got = json.loads(self.watch(ACT, "4", "5", more=("--json",)))
        self.assertEqual((got["since"], got["today"], got["counts"]["changed"], got["counts"]["same"], self.code), ("2032-06-01", "2033-06-01", 1, 1, 1))
        self.assertEqual(got["rules"][0]["changes"], [{"state": "changed", "day": "2033-01-01", "by": BY, "words": [["diez", "veinte"]]}])
        self.assertEqual(sum(got["counts"].values()), len(got["rules"]))

    def test_a_hundred_rules_fit_in_two_thousand_characters(self) -> None:
        changed = {20, 40, 60, 80, 100}
        long = [f"{n}. En el caso número {n} se pide la tarjeta con {n * 7} días de tiempo." for n in range(1, 9)]
        self.boe_act(*(article(str(n), wording("20300201", ACT, f"Artículo {n}.", *long), *([wording("20330101", BY, f"Artículo {n}.", *(x.replace("días", "meses").replace("tarjeta", "llave") for x in long))] if n in changed else [])) for n in range(1, 101)))
        said = self.watch(ACT, *map(str, range(1, 101)))
        self.assertIn("100 rules since 2032-06-01: 95 the same words (as the official sites stood today), 5 changed", said)
        self.assertLess(len(said.replace(str(self.dir), "")), 2000)


ONE, TWO = "Article 1\nSubject\nThis Regulation sets rules for lighthouses.", "Article 2\nKeepers\n1. A keeper with fewer than 20 lamps shall keep no book.\n2. The book is blue."
TWO_NEW = TWO.replace("20 lamps", "50 lamps")
LAST = "Article 3\nEntry into force\nThis Regulation shall enter into force on 1 February 2030."
ORDER = "Article 1\nAmendments to Regulation (EU) 2030/100\nRegulation (EU) 2030/100 is amended as follows:\n(1)\nin Article 2, paragraph 1 is replaced by the following:\n‘1. A keeper with fewer than 50 lamps shall keep no book.’;"
STARTS = "Article 2\nEntry into force\nThis Regulation shall enter into force on 1 September 2033."


class Europe(WatchCase):
    def setUp(self) -> None:
        super().setUp()
        self.eu_act(REG, ONE, TWO, LAST)

    def amending(self, *articles: str, entry: tuple[str, ...] = ("2033-09-01",), celex: str = AMENDS) -> None:
        self.eu_act(celex, *articles, made="2033-03-01", entry=entry, amends=(REG,))

    def test_the_same_words(self) -> None:
        self.assertEqual(self.told(REG, "2"), "")
        self.assertEqual(self.code, 0)

    def test_changed_words(self) -> None:
        self.amending(ORDER, STARTS.replace("September", "April"), entry=("2033-04-01",))
        self.consolidated(REG, "2033-04-01", ONE, TWO_NEW, LAST, by=(AMENDS,))
        self.assertEqual(self.told(REG, "2"), f'CHANGED 2033-04-01 by {AMENDS}: -"20 lamps" +"50 lamps"')
        self.assertEqual(self.told(REG, "2(2)"), f'CHANGED 2033-04-01 by {AMENDS}: elsewhere in the article, paragraph 2 has the same words; -"20 lamps" +"50 lamps"')
        self.assertEqual(self.told(REG, "1"), "")

    def test_a_published_act_that_is_in_no_consolidated_text(self) -> None:
        self.amending(ORDER, STARTS)
        self.assertEqual(self.told(REG, "2(1)"), f'WILL CHANGE 2033-09-01 by {AMENDS}: -"20 lamps" +"50 lamps"')
        self.assertEqual(self.code, 1)
        self.assertIn("elsewhere in the article, not in paragraph 2; ", self.told(REG, "2(2)"))
        self.assertEqual(self.told(REG, "1"), "")
        self.assertTrue(list((self.dir / "sources").glob(f"*{AMENDS}*")), "the amending act is saved too")

    def test_an_act_that_applies_already_and_is_in_no_consolidated_text(self) -> None:
        self.amending(ORDER, STARTS.replace("September", "May"), entry=("2033-05-01",))
        self.assertEqual(self.told(REG, "2"), f'CHANGED 2033-05-01 by {AMENDS}, which no consolidated text holds yet: paragraph 1: -"20 lamps" +"50 lamps"')

    def test_a_day_with_exceptions_is_open(self) -> None:
        self.amending(ORDER, STARTS + "\nIt shall apply from 1 October 2033. However, Article 1, point (1), shall apply from 1 January 2035.")
        said = self.told(REG, "2")
        self.assertIn("WILL CHANGE on a day that is open (Article 2 of it names", said)
        self.assertIn("2035-01-01", said)

    def test_a_day_of_application_counts_before_the_day_of_entry(self) -> None:
        self.amending(ORDER, STARTS + "\nIt shall apply from 1 October 2033.")
        self.assertIn("WILL CHANGE 2033-10-01", self.told(REG, "2"))

    def test_an_act_in_stages_is_listed_before_all_of_it_applies(self) -> None:
        """The list of acts worked in names it from its first stage on: the later orders must still be told."""
        later = "Article 2\nAmendments to Regulation (EU) 2030/100 with effect from 1 January 2035\nRegulation (EU) 2030/100 is amended as follows:\n(1)\nin Article 1, the following paragraph is added:\n‘2. It sets no rules for buoys.’;"
        self.amending(ORDER, later, "Article 3\nEntry into force\nThis Regulation shall enter into force on 1 April 2033.", entry=("2033-04-01",))
        self.consolidated(REG, "2033-04-01", ONE, TWO_NEW, LAST, by=(AMENDS,))
        self.assertIn(f"WILL CHANGE 2035-01-01 by {AMENDS}", self.told(REG, "1"))
        self.assertNotIn("WILL CHANGE", self.told(REG, "2"))

    def test_an_order_that_is_in_the_words_of_today_is_not_told_as_coming(self) -> None:
        second = ORDER + "\n(2)\nin Article 1, the following paragraph is added:\n‘2. It sets no rules for buoys.’;"
        self.amending(second, "Article 2\nEntry into force\nThis Regulation shall enter into force on 1 April 2033. However, Article 1, point (2), shall apply from 1 January 2035.", entry=("2033-04-01",))
        self.consolidated(REG, "2033-04-01", ONE, TWO_NEW, LAST, by=(AMENDS,))
        self.assertEqual(self.told(REG, "2"), f'CHANGED 2033-04-01 by {AMENDS}: -"20 lamps" +"50 lamps"')
        self.assertIn("WILL CHANGE on a day that is open (Article 2 of it names 2035-01-01)", self.told(REG, "1"))

    def test_a_consolidated_text_of_a_coming_day(self) -> None:
        self.amending("Article 1\nRegulation (EU) 2030/100 is changed by the table in the Annex.", STARTS)
        self.consolidated(REG, "2033-09-01", ONE, TWO_NEW, LAST, by=(AMENDS,))
        self.assertIn(f'WILL CHANGE 2033-09-01 by {AMENDS}: -"20 lamps" +"50 lamps"', self.told(REG, "2"))

    def test_an_amending_act_that_cannot_be_read_is_told(self) -> None:
        self.amending(ORDER, STARTS)
        del self.pages[AMENDS]
        self.assertIn(f"NOT CERTAIN: {AMENDS} amends this act on a day that is open (the catalogue names 2033-09-01), and its text could not be read", self.told(REG, "1"))
        self.amending("Article 1\nThe rules on lighthouses are changed as the Annex says.", STARTS)
        self.assertIn("which articles it changes could not be told", self.told(REG, "1"))
        self.assertEqual(self.code, 1)

    def test_articles_that_come_and_go(self) -> None:
        new = "Article 2a\nBuoys\n1. A buoy is no lighthouse."
        self.amending("Article 1\nIn Regulation (EU) 2030/100, the following article is inserted:\n‘" + new + "’.", STARTS)
        self.assertIn(f"NEW ARTICLE 2033-09-01 by {AMENDS}", self.told(REG, "2a"))
        self.amending("Article 1\nAmendments to Regulation (EU) 2030/100\nRegulation (EU) 2030/100 is amended as follows:\n(1)\nArticle 2 is deleted;", STARTS)
        self.assertIn("WILL CHANGE 2033-09-01", self.told(REG, "2"))
        self.amending(ORDER, STARTS.replace("September", "April"), entry=("2033-04-01",))
        self.consolidated(REG, "2033-04-01", ONE, LAST, by=(AMENDS,))
        self.assertIn("REPEALED 2033-04-01", self.told(REG, "2"))
        self.assertEqual(self.told(REG, "2", since="2033-05-01"), "REPEALED already on 2033-05-01: it stood in the act as published, and a later act took it out")
        self.assertRegex(self.told(REG, "9"), "^NO SUCH ARTICLE in the text of today; nearest: ")
        self.assertEqual(self.code, _http.EXIT_NOT_FOUND)

    def test_a_repealed_act(self) -> None:
        self.eu_act(REG, ONE, TWO, LAST, end=("2033-01-31",))
        self.eu_act("32033R0007", ONE, made="2033-01-02", entry=("2033-02-01",), repeals=(REG,))
        self.assertEqual(self.told(REG, "2"), "THE WHOLE ACT IS REPEALED: in force until 2033-01-31, by 32033R0007")
        self.eu_act(REG, ONE, TWO, LAST, end=("2034-01-31",))
        self.assertIn("THE WHOLE ACT ENDS after 2034-01-31", self.told(REG, "2"))

    def test_a_corrigendum_in_the_period(self) -> None:
        for day, place, mine in (("2033-02-02", "On page 3, Article 2(1):", True), ("2033-02-02", "On page 3, Article 1:", False), ("2031-02-02", "On page 3, Article 2(1):", False), ("2033-02-02", "On page 3:", True)):
            self.eu_act(REG, ONE, TWO, LAST, corrects={f"{REG}R(01)": day})
            self.pages[f"{REG}R(01)"] = f"Corrigendum to Regulation (EU) 2030/100\n(Official Journal L 5 of 12 January 2030)\n{place}\nfor: ‘10 lamps’\nread: ‘20 lamps’"
            with mock.patch.object(eu, "_eu_identity", lambda *_: "confirmed"):
                self.assertEqual("CORRIGENDUM" in self.told(REG, "2"), mine, (day, place))

    def test_parts_of_the_act_that_start_later(self) -> None:
        self.eu_act(REG, ONE, TWO, "Article 3\nEntry into force and application\nThis Regulation shall enter into force on 1 February 2030. It shall apply from 1 March 2030. However, Article 2 shall apply from 1 January 2036.")
        self.assertIn("NOT YET APPLIED IN FULL, parts start 2036-01-01", self.told(REG, "2"))
        self.assertEqual(self.told(REG, "1"), "")

    def test_few_questions_for_many_acts(self) -> None:
        one = self.asked_for(REG)
        for n in range(200, 212):
            self.eu_act(f"32030R0{n}", ONE, TWO, LAST)
        every = self.asked_for(REG, *(f"32030R0{n}" for n in range(200, 212)))
        self.assertEqual(every, one, "the catalogue is asked for all acts together")

    def asked_for(self, *acts: str) -> int:
        self.asked.clear()
        self.watch(*(word for act in acts for word in (act, "1", "2")))
        return sum("SELECT" in q for q in self.asked)

    def test_a_catalogue_without_an_answer(self) -> None:
        self.broken.add("CELLAR")
        self.assertIn("NOT READ: CELLAR", self.told(REG, "2"))
        self.assertEqual(self.code, _http.EXIT_UPSTREAM)

    def test_a_number_that_nobody_gave(self) -> None:
        self.assertIn("does not know this number", self.told("32030R0999", "1"))
        self.assertEqual(self.code, _http.EXIT_NOT_FOUND)


class OtherCountries(WatchCase):
    """Any country of `fazan compare`: the command is faked, and with it what a reader prints."""

    def compared(self, then: list[str] | None, now: list[str] | None, decision: str = "different", code: int = 0, **record: object) -> str:
        from fazan.passages import SECTION, heading

        def run(argv: list[str], out: object = None) -> _http.Call:
            self.asked.append(" ".join(argv))
            if code:
                return _http.Call([], "", code, "[law] ERROR: the site sent nothing")
            body = []
            for name, day, lines in (("since", "20320601", then), ("today", TODAY, now)):
                body += [f"{SECTION}{day} ({name})", heading("s9 — Section 9", ["in force"]), *(lines or ["[no words on this date]"]), ""]
            path = Path(str(out)) / "ukpga_2030_15.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("head\n---\n" + "\n".join(body), encoding="utf-8")
            states = {name: "in_force" if lines else "unknown" for name, lines in (("since", then), ("today", now))}
            return _http.Call([{"path": str(path), "id": "ukpga/2030/15", "act_status": states, "decision": decision, "gaps": [], "doubts": [], "changing_acts": []} | record], "", 0, "")

        with mock.patch.object(law, "run", run):
            return self.told("ukpga/2030/15", "9")

    def test_changed_and_the_same(self) -> None:
        self.assertIn('-"ten days" +"20 days"', self.compared(["(1) Pay within ten days."], ["(1) Pay within 20 days."]))
        self.assertEqual(self.compared(["(1) Pay within ten days."], ["(1) Pay within ten days."], "same"), "")
        self.assertIn("Coming changes were looked for in Spanish and EU acts only, not in: United Kingdom", self.last)

    def told(self, *what: str, **how: str) -> str:
        said = super().told(*what, **how)
        self.last = self.watch(*what)
        return said

    def test_words_that_could_not_be_read_are_not_other_words(self) -> None:
        for gone in ("[not known]", "[could not be read]", "[the words of 2032-06-01 could not be read]", "[no words on this date]"):
            for decision in ("different", "incomplete", "same"):
                for then, now in (([gone], ["(1) Pay within ten days."]), (["(1) Pay within ten days."], [gone]), ([gone], [gone])):
                    said = self.compared(None if "no words" in gone and then == [gone] else then, None if "no words" in gone and now == [gone] else now, decision, gaps=["the register has no text of that day"])
                    self.assertIn("NOT READ: the words of ", said, (gone, decision))
                    self.assertEqual(self.code, _http.EXIT_UPSTREAM)

    def test_a_comparison_that_is_not_complete_is_never_the_same(self) -> None:
        said = self.compared(["(1) Pay within ten days."], ["(1) Pay within ten days."], "incomplete", gaps=["a change of 2033 could not be read"])
        self.assertIn("NOT READ: a change of 2033 could not be read", said)

    def test_open_points_stand_behind_a_change(self) -> None:
        said = self.compared(["(1) Pay within ten days."], ["(1) Pay within 20 days."], gaps=["a court struck this down", "two", "three"])
        self.assertIn("NOT CERTAIN: a court struck this down (and 2 more open points: see `fazan compare`)", said)

    def test_a_site_without_an_answer(self) -> None:
        self.assertEqual(self.compared(None, None, code=_http.EXIT_UPSTREAM), "NOT READ: the site sent nothing")
        self.assertEqual(self.code, _http.EXIT_UPSTREAM)


if __name__ == "__main__":
    unittest.main()
