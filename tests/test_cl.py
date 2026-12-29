"""Law of Chile from Ley Chile, on a small invented law in the form of its answers."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import unittest
from unittest import mock

import httpx

from fazan import _http, cl, dated_text
from fazan._http import EXIT_CREDS, EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from tests.country import CountryCase

ACT = "cl/5001"
SECRET = "k-Zq9/7+a chile"
OLD = "El arrendador entrega un casco al cliente."
NEW = "El arrendador entrega al cliente un casco y una luz."
RULE = "Los contratos celebrados antes de la vigencia de esta ley se regirán por las normas anteriores."
MARGIN = '<span class="n" id="n_1"><a href="navegar?idNorma=6001">Ley 21900<br>Art. 1<br>D.O. 02.03.2020</a></span>'
ANSWER = "“{}” [Artículo 2]({}#day{})."


def version(begins: str, ends: str = "", kind: str = "Intermedio") -> dict[str, str]:
    return {"desde": begins, "hasta": ends, "tipo_version": "1", "tipo_version_s": kind}


VERSIONS = [version("2020-04-01", kind="Última Versión"), version("2010-05-22", "2020-03-31", "Texto Original")]


def part(code: int, name: str, *lines: str, kind: int | None = 6, more: str = "", below: tuple = ()) -> tuple[dict, dict]:
    """(its words, its name), as the service gives them in two lists."""
    words = {"i": code, "t": "<div>" + "<br>".join(f'<div class="p">&nbsp; &nbsp;  {x}</div>' for x in lines) + more + "</div>"}
    name_ = {"i": code, "n": name, **({"t": kind} if kind is not None else {})}
    if below:
        words["h"], name_["h"] = [b[0] for b in below], [b[1] for b in below]
    return words, name_


def law(*parts: tuple[dict, dict], number: str = "5001", of: tuple[str, str] = ("2020-04-01", ""), versions: list | None = None, name: str = "SOBRE ARRENDAMIENTO DE BICICLETAS", no: str = "20500", **more: object) -> bytes:
    said = {
        "html": [p[0] for p in parts], "estructura": [p[1] for p in parts], "alertas": [],
        "metadatos": {
            "id_norma": number, "titulo_norma": name, "tipos_numeros": [{"numero": no, "abreviacion": "LEY", "descripcion": "Ley"}], "derogado": False, "derogacion_tacita": [],
            "fecha_publicacion": "2010-05-22", "fecha_version": "1999-01-01", "vigencias": versions or VERSIONS, "vigencia": {"inicio_vigencia": of[0], "fin_vigencia": of[1]}, **more,
        },
    }
    return json.dumps(said).encode()


def rows(number: str, *versions: tuple[str, str, str, list[tuple[str, str, str]]]) -> bytes:
    """The answer of service 80: (first day, last day, kind, the acts listed under it: number of the record, number, day of start)."""
    out = []
    for begins, ends, kind, acts in versions:
        named = "".join(f"<Modificatoria tipoModificacion='MODIFICACION' tipoNorma='LEY' idNorma='{i}' nroNorma='{no}' fechaPublicacion='02-MAR-2020' inicioVigencia='{day}'/>" for i, no, day in acts)
        out.append(f"<Version vigenteDesde='{begins}' {f'vigenteHasta={ends!r}' if ends else ''} tipoVersion='{kind}'><Modificatorias>{named}</Modificatorias></Version>")
    return f"<?xml version='1.0' encoding='UTF-8'?><Versiones id_norma='{number}'>{''.join(out)}</Versiones>".encode()


CHANGED = [("6001", "21900", "2020-04-01")]
HEAD = part(10, "Encabezado", "LEY NÚM. 20.500", kind=None)
ONE = part(11, "Artículo 1", "Artículo 1º.- Esta ley regula el arriendo de bicicletas.")
THREE = part(13, "Artículo 3 BIS", "Artículo 3º bis.- El cliente paga una garantía.")
TWO_OLD, TWO_NEW = part(12, "Artículo 2", f"Artículo 2.- {OLD}"), part(12, "Artículo 2", f"Artículo 2.- El arrendador entrega al cli{MARGIN}ente un casco y{MARGIN} una luz.")


class Chile(CountryCase):
    module, act, article = cl, ACT, "2"

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.dict(os.environ, {cl.KEY: SECRET})
        patch.start()
        self.addCleanup(patch.stop)
        self.status: dict[str, tuple[int, bytes]] = {}
        self.put(law(HEAD, ONE, TWO_NEW, THREE))
        self.put(law(HEAD, ONE, TWO_OLD, THREE, of=("2010-05-22", "2020-03-31")), day="2010-05-22")
        self.dates(12, ("2020-04-01", "", "Última Versión", []), ("2010-05-22", "2020-03-31", "Texto Original", CHANGED))
        for code in (11, 13):
            self.dates(code, ("2010-05-22", "", "Única", []))
        self.put(law(part(1, "Artículo único", "Artículo único.- Reemplázase el artículo 2."), part(2, "Artículo primero Transitorio", f"Artículo primero.- {RULE}"), number="6001", of=("2020-04-01", ""), no="21900"), number="6001")

    def get(self, url: str, **how: object):  # noqa: ANN201
        self.assertEqual(how["secret"], {"secret": SECRET})
        self.assertGreaterEqual(how["min_interval_s"], 1.0)
        self.assertNotIn(SECRET, url + str(how["params"]))
        self.assertNotIn("/servicio/7/", url)  # it cuts articles
        status, body, headers, address = super().get(url, **how)
        if address in self.status:
            return *self.status[address], headers, address
        return (500, b"Error", headers, address) if status == 404 else (status, body, headers, address)

    def text(self, number: str = "5001", day: str = "") -> str:
        return f"{cl.API}/7.2/?idNorma={number}" + (f"&idVersion={day}" if day else "")

    def put(self, body: bytes, number: str = "5001", day: str = "") -> None:
        self.site[self.text(number, day)] = body

    def dates(self, code: int, *versions: tuple, number: str = "5001") -> None:
        self.site[f"{cl.API}/80/?idNorma={number}&idParte={code}"] = rows(number, *versions)

    def stops(self, code: int, *args: str) -> str:
        err = io.StringIO()
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()), mock.patch("sys.argv", ["law", "cl", *args]):
            from fazan import law as commands
            commands.main()
        self.assertEqual(stop.exception.code, code, (args, err.getvalue()))
        return err.getvalue()

    def decided(self, *days: str, **how: str) -> str:
        self.record, self.saved = self.compare(*days, **how)
        self.gaps = " ".join(self.record["gaps"])
        return str(self.record["decision"])

    # ---------------- two dates ----------------

    def test_two_wordings_and_the_rule_of_the_changing_act(self) -> None:
        self.assertEqual(self.decided("2020-03-31", "2020-04-01"), "choose")
        for words in (OLD, NEW, "in force since 20100522", "in force since 20200401", RULE, "Ley 21.900, published on 2020-03-02", "The text was read on 2026-12-25"):
            self.assertIn(words, self.saved)
        self.assertNotIn("D.O.", self.saved)
        file, days = self.file(self.record), ("2020-03-31", "2020-04-01")
        rest = f" “{RULE}” [rule]({file}#rule). {self.told(self.record)}"
        self.assertTrue(self.check(ANSWER.format(OLD, file, 1) + rest, *days).startswith("passed"), self.check(ANSWER.format(OLD, file, 1) + rest, *days))
        self.assertIn("blocked", self.check(ANSWER.format(OLD, file, 2) + rest, *days))
        self.assertIn("not found word for word", self.check(ANSWER.format(NEW.replace("luz", "bomba"), file, 2) + rest, *days))

    def test_an_article_that_did_not_change_is_the_same_and_the_delay_is_told(self) -> None:
        self.assertEqual(self.decided("2020-03-31", "2020-04-01", article="3 bis"), "same")
        self.assertIn("does not say how soon", self.gaps)
        record, _ = self.run_law("text", ACT, "--article", "3 bis")
        self.assertIsNone(record["unmerged_changes"])
        self.assertEqual(self.run_law("text", ACT, "--article", "3 bis", "--as-of", "2015-01-01")[0]["unmerged_changes"], [])

    def test_the_day_of_effect_counts_and_no_other(self) -> None:
        """`fecha_version` is older than the law here, and the changing act is listed under the version that it ended."""
        for day, words in (("2020-03-31", OLD), ("2020-04-01", NEW)):
            self.assertIn(words, self.run_law("text", ACT, "--article", "art. 2", "--as-of", day)[1])
        self.decided("2015-01-01", "2020-04-01")
        self.assertEqual([a["id"] for a in self.record["changing_acts"]], ["cl/6001"])

    def test_another_version_than_the_one_asked_for_stops(self) -> None:
        for of in ("2020-04-01", "2015-01-01", ""):  # "" is what the service says of a day before the first version
            self.put(law(HEAD, TWO_NEW, of=(of, "")), day="2010-05-22")
            self.assertIn("another version", self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2", "--as-of", "2015-01-01"))
        self.put(law(HEAD, TWO_OLD, number="5002", of=("2010-05-22", "")), day="2010-05-22")
        self.assertIn("not the law that was asked for", self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2", "--as-of", "2015-01-01"))

    def test_before_the_law(self) -> None:
        self.put(law(HEAD, ONE, TWO_NEW, refunde_a="DFL-7, D.O. 24.01.1994"))
        self.assertEqual(self.decided("2009-01-01", "2021-01-01"), "choose")
        self.assertEqual(self.record["act_status"]["day1"], "not_yet_in_force")
        self.assertIn("names the older text: DFL-7", self.gaps)
        self.decided("2011-01-01", "2021-01-01")
        self.assertNotIn("DFL-7", self.gaps)
        old = [version("2020-04-01"), version("2010-05-22", "2020-03-31")]  # the first version that is kept is not the original
        self.put(law(HEAD, ONE, TWO_NEW, versions=old))
        self.assertEqual(self.decided("2009-01-01", "2021-01-01"), "incomplete")

    def test_days_that_no_version_covers(self) -> None:
        self.put(law(HEAD, ONE, TWO_NEW, versions=[version("2020-04-01"), version("2010-05-22", "2015-12-31", "Texto Original")]))
        self.assertEqual(self.decided("2018-01-01"), "incomplete")
        self.assertIn("changed on 2016-01-01", self.gaps)
        self.put(law(HEAD, ONE, TWO_NEW, of=("2020-04-01", "2024-12-31"), versions=[version("2020-04-01", "2024-12-31"), VERSIONS[1]]))  # over, and nothing after it
        self.assertEqual(self.decided("2023-01-01"), "incomplete")
        self.assertIn("changed on 2025-01-01", self.gaps)

    def test_an_article_that_another_took_the_place_of(self) -> None:
        """Then the acts stand in the list of the part that ended, and the new part names none."""
        self.put(law(HEAD, ONE, part(99, "Artículo 2", f"Artículo 2.- {NEW}")))
        self.dates(99, ("2020-04-01", "", "Única", []))
        self.dates(12, ("2010-05-22", "2020-03-31", "Única", CHANGED))
        self.assertEqual(self.decided("2015-01-01", "2021-01-01"), "choose")
        self.assertIn(RULE, self.saved)
        self.put(law(HEAD, ONE))  # taken out, with nothing in its place
        self.assertEqual(self.decided("2015-01-01", "2021-01-01"), "choose")
        self.assertIn(RULE, self.saved)

    # ---------------- what must not become "same" ----------------

    def test_a_new_date_with_the_same_words_is_a_doubt(self) -> None:
        self.put(law(HEAD, ONE, TWO_NEW, of=("2010-05-22", "2020-03-31")), day="2010-05-22")
        self.assertEqual(self.decided("2015-01-01", "2021-01-01"), "incomplete")
        self.assertIn("gives the same words before and after that day", self.gaps)

    def test_a_note_about_time_is_never_the_same_while_it_can_matter(self) -> None:
        def noted(words: str) -> None:
            note = f'<div class="np" id="np0"><a href="#rnp0">NOTA:</a> <br>{words}</div>'
            self.put(law(HEAD, ONE, part(12, "Artículo 2", "Artículo 2.- La jornada es de cuarenta ho<div class=\"n rnp\" id=\"rnp0\"><a href=\"#np0\">NOTA:</a></div>ras.", more=note)))

        noted("La modificación de la ley 21900, publicada el 26.04.2023, se implementará de forma gradual hasta el quinto año.")
        self.assertEqual(self.decided("2025-01-01"), "choose")
        self.assertIn("speaks of when these words or a change of them apply, by an act of 2023-04-26", self.gaps)
        self.assertIn("cuarenta horas.", self.saved)
        self.assertNotIn("quinto año", self.saved)  # the note is the work of the Library
        record, _ = self.run_law("text", ACT, "--article", "2", "--as-of", "2025-01-01")
        self.assertIn("blocked", self.general(f"“La jornada es de cuarenta horas.” [2]({self.file(record)}#today)."))
        self.assertIn("CHECK: something about these words is open", self.run_law("text", ACT, "--as-of", "2025-01-01")[1])
        noted("La derogación regirá a contar de 90 días después de su publicación.")  # without a day
        self.assertEqual(self.decided("2025-01-01"), "choose")
        noted("La ley 19945, publicada el 25.05.2004, interpreta este artículo.")
        self.assertEqual(self.decided("2025-01-01"), "same")
        self.assertIn("a note on Artículo 2 that names 2004-05-25", self.gaps)
        noted("La ley 21950, publicada el 25.05.2026, interpreta este artículo.")
        self.assertEqual(self.decided("2025-01-01"), "choose")

    def test_a_change_in_steps_without_a_note(self) -> None:
        """The changing act names no day, only years after its publication."""
        steps = "Artículo primero.- Esta ley entrará en vigencia en forma gradual: el artículo 2 al primer año y al quinto año de su publicación."
        self.put(law(part(2, "Artículo primero Transitorio", steps), number="6001", no="21900", fecha_publicacion="2020-03-02"), number="6001")
        self.assertEqual(self.decided("2023-06-01"), "choose")
        self.assertIn(steps, self.saved)
        self.put(law(part(2, "Artículo primero Transitorio", "Artículo primero.- Esta ley entrará en vigencia al publicarse."), number="6001", no="21900"), number="6001")
        self.assertEqual(self.decided("2023-06-01"), "same")

    def test_a_changing_act_that_could_not_be_read(self) -> None:
        del self.site[self.text("6001")]
        self.assertEqual(self.decided("2021-01-01"), "incomplete")
        self.assertIn("Ley 21.900, published on 2020-03-02, which changed the provision, could not be read here", self.gaps)
        self.assertEqual(self.decided("2015-01-01", "2021-01-01"), "choose")
        with mock.patch.object(dated_text, "MAX_RULES", 0):
            self.assertEqual(self.decided("2021-01-01"), "incomplete")

    def test_an_own_transitional_article_with_a_later_day(self) -> None:
        late = part(20, "Artículo 1 Transitorio", "Artículo 1.- El artículo 2 regirá a contar del 1 de enero de 2026 para las municipalidades.")
        self.put(law(HEAD, ONE, TWO_NEW, late))
        self.assertEqual(self.decided("2025-06-01"), "choose")
        self.assertIn("1 de enero de 2026", self.saved)

    def test_a_law_that_starts_in_steps_is_open_until_the_last_one(self) -> None:
        late = part(20, "Artículo 1 Transitorio", "Artículo 1.- La presente ley entrará en vigencia de inmediato, salvo el artículo 2, que regirá seis meses después.")
        self.put(law(HEAD, ONE, TWO_NEW, late, of=("2024-04-01", ""), versions=[version("2024-04-01", kind="Única")], fecha_publicacion="2024-04-01"))
        self.dates(12, ("2024-04-01", "", "Única", []))
        self.assertEqual(self.decided("2024-05-01"), "incomplete")
        self.assertNotEqual(self.decided("2025-05-01"), "incomplete")

    def test_what_makes_the_words_of_an_article_doubtful(self) -> None:
        cut = "Artículo 2.- En la audiencia de arriendo el arrendador muestra al cliente el estado de la bicicl"
        late = f'Artículo 2.- {OLD}<span class="n">Ley 21999<br>D.O. 05.05.2026</span>'
        for lines, told in (((cut,), "ends without a full stop"), ((), "gives no words"), (('Artículo 2.- <span class="zz">Ver</span> texto.',), "marks that this program does not know"), (('Véase</div><div class="ab"><a href="x.pdf">Descargar</a>',), "only in a PDF")):
            with self.subTest(told):
                self.put(law(HEAD, ONE, part(12, "Artículo 2", *lines)))
                self.assertEqual(self.decided("2021-01-01"), "incomplete")
                self.assertIn(told, self.gaps)
                self.assertRegex(self.run_law("text", ACT)[1], r"### art-2 — Artículo 2 \[CHECK: something about these words is open")
        self.put(law(HEAD, ONE, part(12, "Artículo 2", late), of=("2010-05-22", "2020-03-31")), day="2010-05-22")
        self.put(law(HEAD, ONE, TWO_NEW))
        self.assertEqual(self.decided("2015-01-01", "2021-01-01"), "incomplete")
        self.assertIn("already names an act published on 2026-05-05", self.gaps)

    def test_a_list_of_versions_that_does_not_fit(self) -> None:
        later = ("2022-01-01", "", "Última Versión", []), ("2020-04-01", "2021-12-31", "Intermedio", [])
        ended = (("2010-05-22", "2015-01-01", "Única", []),)
        for held, told in ((later, "other words of Artículo 2 from 2022-01-01"), (ended, "ended on 2015-01-01"), ((("2023-01-01", "", "Única", []),), "from 2023-01-01"), ((("2222-02-02", "", "Con Vigencia Diferida por Evento", []),), "older than the first day")):
            with self.subTest(told):
                self.dates(12, *held)
                self.assertEqual(self.decided("2021-01-01"), "incomplete")
                self.assertIn(told, self.gaps)
        del self.site[f"{cl.API}/80/?idNorma=5001&idParte=12"]
        self.assertEqual(self.decided("2021-01-01"), "incomplete")
        self.assertIn("no list of the versions", self.gaps)

    def test_a_date_without_an_act_is_told(self) -> None:
        self.dates(12, ("2020-04-01", "", "Última Versión", []), ("2010-05-22", "2020-03-31", "Texto Original", []))
        self.decided("2021-01-01")
        self.assertIn("names no act for them", self.gaps)

    # ---------------- the state of a law ----------------

    def test_a_change_that_waits_for_an_event_has_no_day(self) -> None:
        event = version("2222-02-02", kind="Con Vigencia Diferida por Evento")
        self.put(law(HEAD, ONE, TWO_NEW, versions=[event, version("2027-06-01", "2222-02-01", "Con Vigencia Diferida por Fecha"), version("2020-04-01", "2027-05-31"), VERSIONS[1]]))
        self.dates(12, ("2222-02-02", "", "Con Vigencia Diferida por Evento", []), ("2027-06-01", "2222-02-01", "Con Vigencia Diferida por Fecha", [("6002", "21950", "2222-02-02")]), ("2020-04-01", "2027-05-31", "Intermedio", [("6003", "21960", "2027-06-01")]), ("2010-05-22", "2020-03-31", "Texto Original", CHANGED))
        self.decided("2021-01-01")
        record, text = self.run_law("text", ACT, "--article", "2")
        for told in (self.gaps, " ".join(record["gaps"])):
            self.assertIn("wait for an event, so the day of their start is open (Ley 21.950", told)
            self.assertIn("start on 2027-06-01 (Ley 21.960", told)
        self.assertNotRegex(json.dumps([self.record, record]) + self.saved + text + self.said, "2222|9999")
        self.assertNotIn("2222", " ".join(self.asked))

    def test_a_law_that_waits_for_an_event_as_a_whole(self) -> None:
        self.put(law(HEAD, ONE, TWO_NEW, of=("2222-02-02", ""), versions=[version("2222-02-02", kind="Con Vigencia Diferida por Evento")]))
        self.assertEqual(self.decided("2025-01-01"), "choose")
        self.assertEqual(set(self.record["act_status"].values()), {"not_yet_in_force"})
        self.assertIn("the day of its start is open", self.gaps)
        record, text = self.run_law("text", ACT, "--article", "2")
        self.assertEqual(record["act_status"], "not_yet_in_force")
        self.assertIn("has no day of its start yet", self.stops(EXIT_NOT_FOUND, "text", ACT))
        self.assertNotRegex(json.dumps([self.record, record]) + self.saved + text + self.said, "2222|9999")

    def test_a_repealed_law_and_the_act_that_repealed_it(self) -> None:
        self.put(law(HEAD, ONE, TWO_NEW, of=("2024-03-05", ""), versions=[version("2024-03-05"), version("2020-04-01", "2024-03-04"), VERSIONS[1]], derogado=True, fecha_derogacion="2024-03-05"))
        self.put(law(HEAD, ONE, TWO_NEW, of=("2020-04-01", "2024-03-04")), day="2020-04-01")
        self.site[f"{cl.API}/80/?idNorma=5001"] = rows("5001", ("2024-03-05", "", "Última Versión", []), ("2020-04-01", "2024-03-04", "Intermedio", [("6001", "21900", "2024-03-05")]))
        self.assertEqual(self.decided("2024-03-04", "2024-03-05"), "choose")
        self.assertEqual(self.record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("was repealed on 2024-03-05", self.gaps)
        self.assertIn(RULE, self.saved)
        self.assertEqual(self.run_law("text", ACT, "--article", "2")[0]["act_status"], "not_in_force")
        self.put(law(HEAD, ONE, TWO_NEW, derogado=True))  # and no day
        self.assertEqual(self.decided("2021-01-01"), "incomplete")

    def test_a_law_replaced_by_a_consolidated_text_or_perhaps_repealed(self) -> None:
        self.put(law(HEAD, ONE, TWO_NEW, refundido_por="DFL 1 16-01-2023"))
        self.assertEqual(self.decided("2021-01-01"), "incomplete")
        self.assertIn("a consolidated text took the place of cl/5001: DFL 1, published on 2023-01-16", self.gaps)
        self.assertNotIn("consolidated text", str(self.run_law("text", ACT, "--article", "2", "--as-of", "2023-01-15")[0]["gaps"]))
        self.assertIn("consolidated text", str(self.run_law("text", ACT, "--as-of", "2023-01-16")[0]["gaps"]))
        self.put(law(HEAD, ONE, TWO_NEW, derogacion_tacita=["x"]))
        self.assertEqual(self.decided("2021-01-01"), "incomplete")

    def test_a_law_that_exists_only_as_a_pdf(self) -> None:
        only = part(10, "Encabezado", "Texto disponible solamente en formato PDF", kind=None, more='<div class="ab"><a href="Navegar/pdf/1.PDF">Descargar</a></div>')
        self.put(law(only, versions=[version("2010-05-22", kind="Única")], of=("2010-05-22", ""), refundido_por="DFL 1 16-01-2023"))
        for args in (("text", ACT), ("text", ACT, "--article", "2"), ("applicable", ACT, "--article", "2", "--event", "a=2012-01-01")):
            self.assertRegex(self.stops(EXIT_UPSTREAM, *args), "only as a PDF.*DFL 1")
        self.put(law(HEAD, ONE, TWO_NEW))
        self.put(law(only, of=("2010-05-22", "2020-03-31")), day="2010-05-22")
        self.assertEqual(self.decided("2015-01-01", "2021-01-01"), "incomplete")

    # ---------------- answers that are none ----------------

    def test_what_the_service_does_not_have_and_what_failed(self) -> None:
        self.status[self.text()] = 500, "El id de la Norma proporcionado (5001) no se encuentra en nuestra Base de Datos.".encode()
        self.assertIn("has no cl/5001", self.stops(EXIT_NOT_FOUND, "text", ACT))
        self.status[self.text()] = 200, b""
        self.assertIn("has no cl/5001", self.stops(EXIT_NOT_FOUND, "text", ACT))
        self.status[self.text()] = 500, b"Error"
        self.assertIn("HTTP 500", self.stops(EXIT_UPSTREAM, "text", ACT))
        self.status.clear()
        for bad in ((500, b"Error"), (200, b"")):
            self.status[self.text(day="2010-05-22")] = bad
            self.assertIn("says nothing about the law", self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2", "--as-of", "2015-01-01"))
        for args in (("text", "Ley 20.500"), ("text", ACT, "--as-of", "2024-13-45"), ("text", ACT, "--as-of", "20270101")):
            self.stops(EXIT_USAGE, *args)
        self.assertIn("has no 77", self.stops(EXIT_NOT_FOUND, "text", ACT, "--article", "77"))

    def test_an_answer_in_another_form_stops(self) -> None:
        whole = json.loads(law(HEAD, ONE, TWO_NEW))
        for change in ({"html": whole["html"][:2]}, {"estructura": whole["estructura"][:2]}, {"metadatos": {**whole["metadatos"], "vigencias": []}}, {"metadatos": {**whole["metadatos"], "vigencias": [{"hasta": ""}]}}, {"metadatos": None}):
            self.put(json.dumps({**whole, **change}).encode())
            self.assertIn("was not understood", self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2"))

    def test_the_two_kinds_of_401(self) -> None:
        self.status[self.text()] = 401, b"<html>API con autenticacion mediante API-KEY</html>"
        self.assertIn("did not accept the key in LEYCHILE_API_KEY", self.stops(EXIT_CREDS, "text", ACT))
        self.status[self.text()] = 401, b""
        said = self.stops(EXIT_UPSTREAM, "text", ACT)
        self.assertIn("refused this program", said)
        self.assertNotIn(cl.KEY, said)

    def test_without_a_key_nothing_is_asked(self) -> None:
        for value in ("", "  ", "ké", "a\nb"):
            with mock.patch.dict(os.environ, {cl.KEY: value}):
                for args in (("text", ACT), ("search", "bicicletas"), ("applicable", ACT, "--article", "2", "--event", "a=2015-01-01")):
                    said = self.stops(EXIT_CREDS, *args)
                    self.assertIn(cl.KEY, said)
                    self.assertTrue(value.strip() or cl.GET_KEY in said)
        self.assertEqual(self.asked, [])

    # ---------------- words and numbers ----------------

    def test_notes_go_out_exactly_and_no_word_of_the_law_with_them(self) -> None:
        words = cl.words_of(
            '<div><div class="p">&nbsp; Artículo 1.o Las normas d<div class="n rnp" id="rnp2"><a href="#np2">NOTA:</a></div>e este código<span class="n">L. 18620<br>Art. 1<br>D.O. 06.07.1987</span>, y <a href="x">la ley 21.000</a>:</div>'
            '<br><div class="p">a) Uno;<span class="n"></span></div><div class="p"><img class="img-responsive" src="t.jpg"></div>Final.<div class="np" id="np2"><a href="#rnp2">NOTA:</a> <br>Del <span class="n">12.12.2012</span> 01.02.2003.</div> Cola</div>'
        )
        self.assertEqual(words.lines, ("Artículo 1.o Las normas de este código, y la ley 21.000:", "a) Uno;", dated_text.IMAGE, "Final. Cola"))
        self.assertEqual((words.cited, words.odd, len(words.notes)), (("19870706",), "", 1))

    def test_how_people_write_the_number_of_an_article(self) -> None:
        for name, asked in (
            ("Artículo 1", ("1", "1º", "art. 1.o", "artículo primero", "1 inciso segundo", "1 N° 3")), ("Artículo 152 QUÁTER O BIS", ("152 quáter O bis", "152 quater o bis")), ("Artículo 183 Ñ", ("183-Ñ", "183 ñ")),
            ("Artículo 1545", ("1.545",)), ("Artículo 4.1.10", ("4.1.10",)), ("Artículo primero Transitorio", ("1 transitorio", "primero transitorio", "transitorio 1", "1º transitorio")), ("Artículo final", ("final",)),
            ("Disposición Transitoria DECIMOQUINTA Transitorio", ("disposición transitoria decimoquinta", "15 transitoria", "décimo quinta transitoria")), ("Artículo único", ("único",)), ("Artículo vigésimo primero", ("21",)),
        ):
            for said in asked:
                with self.subTest(name=name, said=said):
                    number = cl._split(name)[0]
                    unit = dated_text.Unit("x", name, "", ("y",), number)
                    self.assertEqual(cl.find([unit, dated_text.Unit("z", "Artículo 999", "", (), "999")], said), [unit])
        self.assertNotEqual(cl._key("183 N"), cl._key("183 Ñ"))
        self.assertNotEqual(cl._key("4.1.10"), cl._key("4.11.0"))
        self.assertNotEqual(cl._key("1"), cl._key("1 transitorio"))
        self.assertEqual(cl._split("ARTICULOS TRANSITORIOS"), ("", ""))

    def test_a_law_that_holds_other_laws(self) -> None:
        inner = part(31, "Artículo 1 (DEL ART. 2)", "Art. 1.- Regla del código."), part(32, "Artículo 7 (DEL ART. 2)", "Art. 7.- Otra regla.")
        self.put(law(HEAD, ONE, part(30, "ARTÍCULO 2 (CÓDIGO DE BICICLETAS)", "Artículo 2.- Fíjase el código:", below=inner)))
        for code in (30, 31, 32):
            self.dates(code, ("2020-04-01", "", "Única", []))
        self.assertEqual(self.decided("2021-01-01", article="1"), "incomplete")
        self.assertIn("several provisions with the number 1", self.gaps)
        self.assertIn("31 for Artículo 1 (DEL ART. 2)", self.gaps)
        for asked in ("1 (del art. 2)", "1 del art. 2"):
            self.assertEqual(self.decided("2021-01-01", article=asked), "same")
            self.assertIn("Regla del código", self.saved)
        self.assertEqual(self.decided("2021-01-01", article="2 (código de bicicletas)"), "incomplete")
        self.assertIn("holds 2 other parts, which are not shown", self.gaps)
        self.assertIn("Otra regla", self.run_law("text", ACT, "--article", "7")[1])

    def test_an_article_that_only_says_that_it_is_repealed(self) -> None:
        for words in ("Art. 2. Derogado.", "ART. 2. Derogado.-", "Artículo 2.- SUPRIMIDO", "Art. 2.o DEROGADO"):
            self.put(law(HEAD, ONE, part(12, "Artículo 2", words)))
            self.assertEqual(self.run_law("text", ACT, "--article", "2")[0]["act_status"], "not_in_force", words)
        self.put(law(HEAD, ONE, part(12, "Artículo 2", "Artículo 2.- El reglamento queda derogado.")))
        self.assertEqual(self.run_law("text", ACT, "--article", "2")[0]["act_status"], "in_force")

    def test_names_of_a_law(self) -> None:
        for said in (ACT, "https://www.bcn.cl/leychile/navegar?idNorma=5001&idVersion=2020-04-01", "https://www.leychile.cl/Navegar?idNorma=5001", "https://www.leychile.cl/N?i=5001&f=2020-04-01&p=12", "https://www.bcn.cl/leychile/navegar?idVersion=2020-04-01&idNorma=5001#x"):
            self.assertEqual(recognise(said).id, ACT, said)

    def test_search_puts_the_law_of_that_number_first(self) -> None:
        def norma(ident: str, kind: str, no: str, title: str) -> str:
            return f"<Norma><IdNorma>{ident}</IdNorma><TiposNumeros><TipoNumero><Numero>{no}</Numero><Abreviacion>{kind}</Abreviacion></TipoNumero></TiposNumeros><FechaPublicacion>15-ENE-2024</FechaPublicacion><TituloNorma>{title}</TituloNorma><InicioDeVigencia>2222-02-02</InicioDeVigencia></Norma>"

        found = f"<Normas total='90'>{norma('7', 'LEY', '21', 'OTRA')}{norma('8', 'DTO', '20500', 'UN DECRETO')}{norma('5001', 'LEY', '20500', 'BICICLETAS')}</Normas>".encode()
        self.site[f"{cl.API}/61/?cadena=20500&cantidad={cl.FOUND}"] = found
        for said in ("20500", "Ley 20.500", "ley N° 20.500"):
            rows_ = self.search(said)
            self.assertEqual([r["id"] for r in rows_], [ACT, "cl/8", "cl/7"], said)
        self.assertEqual(rows_[0], {"id": ACT, "title": "Ley 20.500, BICICLETAS", "published": "2024-01-15", "citation_url": "https://www.bcn.cl/leychile/navegar?idNorma=5001"})
        self.assertNotIn("2222", json.dumps(rows_))
        self.site[f"{cl.API}/61/?cadena=nada&cantidad={cl.FOUND}"] = b"<Normas total='0'/>"
        self.stops(EXIT_NOT_FOUND, "search", "nada")
        self.stops(EXIT_UPSTREAM, "search", "falla")


class TheKey(unittest.TestCase):
    """With the real `cached_get`: the key leaves with the request and stands nowhere else."""

    def run_all(self, answer: object, *args: str) -> tuple[str, list[httpx.Request], Path]:
        import tempfile

        from fazan import law as commands

        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        folder, sent, said = Path(held.name), [], io.StringIO()

        def serve(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            return answer(request)  # type: ignore[operator]

        def client(**how: object) -> httpx.Client:
            return httpx.Client(transport=httpx.MockTransport(serve), headers={"User-Agent": _http.USER_AGENT}, follow_redirects=bool(how.get("follow_redirects", True)))

        with (
            mock.patch.dict(os.environ, {cl.KEY: SECRET, "XDG_CACHE_HOME": str(folder / "cache")}), mock.patch.object(_http, "make_client", client), mock.patch.object(_http.time, "sleep"),
            mock.patch("sys.argv", ["law", "cl", *args, "--out", str(folder / "sources")]), contextlib.redirect_stdout(said), contextlib.redirect_stderr(said), contextlib.suppress(SystemExit),
        ):
            commands.main()
        return said.getvalue(), sent, folder

    def clean(self, said: str, folder: Path) -> int:
        files = [p for p in folder.rglob("*") if p.is_file()]
        for form in (SECRET, *(quoted(SECRET) for quoted in (_http.quote, _http.quote_plus, lambda s: _http.quote(s, safe="")))):
            self.assertNotIn(form, said)
            for p in files:
                self.assertNotIn(form.encode(), p.read_bytes(), p)
                self.assertNotIn(form, str(p))
        return len(files)

    def test_it_is_in_no_file_no_name_and_no_message(self) -> None:
        def answer(request: httpx.Request) -> httpx.Response:
            if "/80/" in request.url.path:
                return httpx.Response(200, content=rows("5001", ("2020-04-01", "", "Última Versión", [])))
            return httpx.Response(200, content=law(HEAD, ONE, TWO_NEW), headers={"x-echo": SECRET})

        said, sent, folder = self.run_all(answer, "text", ACT, "--article", "2")
        self.assertTrue(sent)
        for request in sent:
            self.assertEqual((request.url.params["secret"], request.url.host, request.headers["user-agent"]), (SECRET, "www.bcn.cl", _http.USER_AGENT))
        self.assertTrue(list((folder / "cache").rglob("*.entry")) and list((folder / "sources").glob("*.md")), said)
        self.assertGreaterEqual(self.clean(said, folder), 4)

    def test_nor_when_the_request_fails_or_the_server_repeats_it(self) -> None:
        def broken(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"no way to {request.url}")

        for answer in (
            broken, lambda r: httpx.Response(500, text=f"Error {r.url}"), lambda r: httpx.Response(401, text=f"API-KEY {SECRET}"), lambda r: httpx.Response(302, headers={"location": str(r.url)}),
            lambda r: httpx.Response(200, text=f"<html>{r.url}</html>"), lambda r: httpx.Response(200, content=law(HEAD, ONE, part(12, "Artículo 2", f"Artículo 2.- {SECRET}."))),
        ):
            said, sent, folder = self.run_all(answer, "text", ACT, "--article", "2")
            self.assertTrue(sent and said)
            self.clean(said, folder)


if __name__ == "__main__":
    unittest.main()
