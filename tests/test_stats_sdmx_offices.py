"""UNdata, ISTAT, stats.swiss and INSEE in `fazan stats`. No network: the answers are invented, in the form each office uses."""
from __future__ import annotations

import unittest

from fazan import _http, stats_sdmx
from tests.test_stats_sources import Case, structure

FLOWS = {"data": {"dataflows": [{"agencyID": "X", "id": "DF_A", "version": "1.0", "name": "Apples"}]}}
HEAD = "DATAFLOW,REF_AREA,SEX,TIME_PERIOD,OBS_VALUE,OBS_STATUS\n"


class NsiTest(Case):
    def data(self, body: object, *argv: str, office: str = "undata"):
        return self.run_stats({"allstubs": FLOWS, "referencepartial": structure(False), "/data/": body}, office, "data", "X,DF_A", "--out", self.out, *argv)

    def test_good_answer(self) -> None:
        for office in ("undata", "istat", "stats-swiss"):
            code, (r,), err = self.data(HEAD + "X:DF_A(1.0),ESP,F,2025,3,A\nX:DF_A(1.0),ESP,F,2026,4,A\n", "--filter", "ref_area=ESP", "--filter", "SEX=F", "--since", "2025", "--until", "2026", office=office)
            self.assertEqual((code, r["complete"], r["rows"], r["key"], r["dataset"]), (0, True, 2, "ESP.F", f"{office}:X:DF_A(1.0)"), err)
            url, how = self.asked[-1]
            self.assertTrue(url.endswith("/data/X,DF_A,1.0/ESP.F"))
            self.assertEqual((how["params"], how["headers"]["Accept"]), ({"startPeriod": "2025", "endPeriod": "2026"}, "application/vnd.sdmx.data+csv;version=1.0.0"))

    def test_wrong_answers(self) -> None:
        for body, code in ((HEAD + "X:DF_B(1.0),ESP,F,2025,3,A\n", 4), (HEAD + "X:DF_A(1.0),FRA,F,2025,3,A\n", 4), (HEAD + "X:DF_A(1.0),ESP,F,2010,3,A\n", 4), (HEAD.replace("DATAFLOW", "FLOW"), 4),
                           (HEAD + "X:DF_A(1.0),ESP,F\n", 4), (HEAD, 3), ((404, "NoRecordsFound"), 3)):
            got, records, _ = self.data(body, "--filter", "REF_AREA=ESP", "--since", "2025")
            self.assertEqual((got, records), (code, []), body)

    def test_istat_is_asked_slowly(self) -> None:
        self.data(HEAD + "X:DF_A(1.0),ESP,F,2025,3,A\n", "--filter", "REF_AREA=ESP", office="istat")
        self.assertEqual({how["min_interval_s"] for _, how in self.asked}, {13.0})
        self.assertGreaterEqual(5 * stats_sdmx.ISTAT.pause, 60)


def xml(*series: str) -> str:
    return f'<?xml version="1.0" encoding="UTF-8"?><m:S xmlns:m="urn:m"><m:DataSet>{"".join(series)}</m:DataSet></m:S>'


def line(idbank: str, *points: tuple[str, str], title: str = "Loyers", more: str = "", quality: str = "DEF") -> str:
    points_ = "".join(f'<Obs TIME_PERIOD="{p}" OBS_VALUE="{v}" OBS_STATUS="A" OBS_QUAL="{quality}" DATE_JO="2026-10-16"/>' for p, v in points)
    return f'<Series IDBANK="{idbank}" FREQ="T" TITLE_FR="{title}" LAST_UPDATE="2026-10-15" {more}>{points_}</Series>'


class InseeTest(Case):
    FLOWS = ('<m:S xmlns:m="urn:m" xmlns:c="urn:c"><m:Dataflow id="IRL"><c:Annotations><c:Annotation><c:AnnotationURL>https://www.insee.fr/x</c:AnnotationURL></c:Annotation><c:Annotation>'
             '<c:AnnotationText>Nombre de séries : 1 234</c:AnnotationText></c:Annotation></c:Annotations><c:Name xml:lang="fr">Loyers</c:Name><c:Name xml:lang="en">Rents</c:Name></m:Dataflow></m:S>')

    def data(self, body: object, *argv: str, series: str = "001515333"):
        return self.run_stats({"SERIES_BDM": body}, "insee", "data", series, "--out", self.out, *argv)

    def test_good_answer(self) -> None:
        code, (r,), _ = self.data(xml(line("001515333", ("2026-Q3", "148.1"), ("2026-Q2", "148.4"))), "--since", "2026-Q2", "--until", "2026-Q3")
        self.assertEqual((code, r["complete"], r["first_period"], r["last_update"]), (0, True, "2026-Q2", "2026-10-15"))
        self.assertIn("2026-Q3,148.1,A,DEF,2026-10-16", self.saved(r))

    def test_what_is_missing_or_not_final_is_said(self) -> None:
        good = ("2026-Q3", "148.1")
        for body, series, words in ((line("001515333", good), "001515333,001515334", "no figure for series 001515334"), (line("001515333", good, quality="P"), "001515333", "provisional"),
                                    (line("001515333", good, title="Loyers - Série arrêtée"), "001515333", "no longer continues"), (line("001515333", good, more='SERIE_ARRETEE="TRUE"'), "001515333", "no longer continues"),
                                    (line("001515333", good, ("2026-Q1", "1")), "001515333", "nothing between 2026-Q1 and 2026-Q3")):
            _, (r,), err = self.data(xml(body), series=series)
            self.assertFalse(r["complete"])
            self.assertIn(words, err)

    def test_wrong_answers(self) -> None:
        for body, code in ((xml(line("001515334", ("2026-Q3", "1"))), 4), (xml(line("001515333", ("2020-Q3", "1"))), 4), (xml(line("001515333", ("soon", "1"))), 4), (xml(), 3), ("no xml", 4),
                           (xml(line("001515333", ("2026-Q3", "NaN"))), 3), ((404, "x"), 3), ((413, "x"), 2)):
            got, records, _ = self.data(body, "--since", "2026")
            self.assertEqual((got, records), (code, []), body)
        self.asked.clear()
        for series in ("IRL", "001515333/../x", "1515333"):
            self.assertEqual(self.data("", series=series)[0], _http.EXIT_USAGE)
        self.assertEqual(self.asked, [])

    def test_search_and_series(self) -> None:
        self.assertEqual(self.run_stats({"dataflow/FR1": self.FLOWS}, "insee", "search", "rents")[1],
                         [{"dataset": "IRL", "title": "Loyers", "title_en": "Rents", "series": 1234, "page": "https://www.insee.fr/x"}])
        answers = {"dataflow/FR1": self.FLOWS, "data/IRL": xml(line("000000001", title="Loyers - Série arrêtée"), line("000000002"))}
        self.assertEqual([(r["series"], r["stopped"]) for r in self.run_stats(answers, "insee", "series", "irl")[1]], [("000000002", False), ("000000001", True)])
        code, _, err = self.run_stats({**answers, "data/IRL": (413, "x")}, "insee", "series", "irl")
        self.assertEqual(code, _http.EXIT_USAGE)
        self.assertIn("https://www.insee.fr/x", err)
        self.assertEqual(self.run_stats(answers, "insee", "series", "NONE")[0], _http.EXIT_NOT_FOUND)


if __name__ == "__main__":
    unittest.main()
