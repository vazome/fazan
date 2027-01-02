"""Offline tests for fazan/fr_courts.py, on small invented decisions in the form the site of the French administrative courts gives them."""
from __future__ import annotations

from unittest import mock
from urllib.parse import unquote

import httpx

from fazan import doubts, evidence, fr_courts, recheck, sources
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from tests.test_es_sources import EsCase

HOST = "opendata.justice-administrative.fr"
API = "/recherche/api/"
ECLI = "ECLI:FR:CECHR:2023:999001.20230510"
TEXT = "$$$".join((
    "Vu la procédure suivante :", "Par une requête, enregistrée le 2 mars 2023, M. B... C... demande au tribunal d’annuler l’arrêté du maire.", "Il soutient que :", "- le cerf-volant rouge appartient au vent ;",
    "Vu les autres pièces du dossier ;", "Après avoir entendu en séance publique :", "- les conclusions de Mme Inventée, rapporteure publique.", "Considérant ce qui suit : ",
    "1. M. B... C... soutient que la ficelle était trop courte. Il ressort toutefois des pièces du dossier que la ficelle mesurait 30 mètres.", "2. Celui qui tient la  ficelle répond du cerf-volant [...].",
    "D E C I D E :", "--------------", "Article 1er : La requête est rejetée.", "",
))


def record(document: str = "DCE_999001_20230510", code: str = "CE", *, text: str | None = None, **more) -> dict:
    _, number, day = document.split("_")
    source = {
        "Identification": f"{document}.xml", "Code_Juridiction": code, "Nom_Juridiction": "Section du Contentieux" if code == "CE" else f"Tribunal Administratif {code}", "Numero_ECLI": f" {ECLI}" if code == "CE" else "undefined",
        "Code_Publication": "A" if code == "CE" else "", "Formation_Jugement": "6ème chambre", "Numero_Dossier": number, "Type_Decision": "Décision", "Date_Lecture": f"{day[:4]}-{day[4:6]}-{day[6:]}", "lastModified": "2023-05-18", **more,
    }
    return {"_id": f"{document}.xml_{code}", "_source": source | ({"paragraph": text} if text is not None else {})}


def answer(*records: dict, total: int | None = None) -> httpx.Response:
    return httpx.Response(200, json={"decisions": {"body": {"hits": {"total": {"value": len(records) if total is None else total}, "hits": list(records)}}}})


KITE = record()
KITE_ID = "CE/DCE_999001_20230510"


class CourtCase(EsCase):
    def ask(self, *argv: str, found: list[dict] | None = None, search=None, word=None, page=None):
        """found: what the search gives. search, word and page: another answer to the search by number or words, by the number as a word, and to the reading of a decision."""
        found = [KITE] if found is None else found

        def serve(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, HOST)
            path = unquote(request.url.raw_path.decode()).removeprefix(API)
            if path.startswith("elastic/"):
                return page or answer(*(record(f["_source"]["Identification"][:-4], f["_source"]["Code_Juridiction"], text=TEXT) for f in found if path.endswith(f"/{f['_source']['Code_Juridiction']}/{f['_source']['Identification'][:-4]}")))
            return word or answer() if path.startswith('Simple_Search/openData/+"999') else search or answer(*found)

        return self.run_cli(["fr-courts", *argv], serve)

    def paths(self) -> list[str]:
        return [unquote(r.url.raw_path.decode()).removeprefix(API) for r in self.requests]


class TestText(CourtCase):
    def test_a_decision_is_read_by_every_number_it_has(self) -> None:
        for asked in ("999001", "n° 999 001", "N°999001", "CE n° 999001", ECLI, ECLI.lower(), KITE_ID, "DCE_999001_20230510", "DCE_999001_20230510.xml", f"https://{HOST}/recherche/shareFile/{KITE_ID}"):
            with self.subTest(asked):
                code, rows, err = self.ask("text", asked)
                self.assertEqual((code, [r["format"] for r in rows]), (0, ["json", "markdown_from_json"]), err)
                r = rows[1]
                self.assertEqual((r["id"], r["kind"], r["official"], r["jurisdiction"], r["identity"], r["court"], r["ecli"]), (KITE_ID, "judgment", True, "fr", "confirmed", "Conseil d'État, Section du Contentieux", ECLI))
                self.assertEqual((r["version_or_as_of"], r["decision_date"], r["citation_url"]), ("2023-05-10", "2023-05-10", f"https://{HOST}/recherche/shareFile/{KITE_ID}"))
        self.assertEqual(self.paths(), [f"elastic/decisions/{KITE_ID}"])
        self.ask("text", "999001")
        self.assertEqual(self.paths()[0], 'Simple_Search/openData/Numero_Dossier:"999001"/1000')

    def test_the_words_are_unchanged_and_the_terms_are_met(self) -> None:
        self.ask("text", KITE_ID)
        body, saved = evidence.read_source(next(self.out.glob("*.md")))
        self.assertEqual([line for line in body.splitlines() if line], [line.strip() for line in TEXT.split("$$$") if line.strip()])
        self.assertIn("M. B... C...", body)
        for told in ("Licence Ouverte 2.0", f"https://{HOST}", f"Document chargé sur le site source le {saved['retrieved_at'][:10]}"):
            self.assertIn(told, saved["credit"])
        self.assertIn("part of the decision", saved["terms"])
        self.assertEqual((saved["last_change_on_site"], saved["file_numbers"], saved["formation"], saved["published"]), ("2023-05-18", "999001", "6ème chambre", "A: published in the Recueil Lebon"))
        self.assertIn("Licence Ouverte", (self.out / saved["file"]).read_text(encoding="utf-8"))
        self.assertEqual(recheck.fresh_command(saved), ["law", "fr-courts", "text", KITE_ID])

    def test_right_words_pass_and_a_wrong_word_blocks(self) -> None:
        self.ask("text", KITE_ID)
        path = self.out.parent / "answer.md"

        def check(quote: str) -> dict:
            path.write_text(f'The court held: "{quote}" [n° 999001](out/FR_CE_DCE_999001_20230510.md).\n', encoding="utf-8")
            return evidence.verify(path, {}, general=True)

        self.assertEqual(check("Celui qui tient la ficelle répond du cerf-volant")["result"], "passed")
        self.assertNotIn("own", " ".join(check("Celui qui tient la ficelle répond du cerf-volant")["warnings"]))
        self.assertEqual(check("Celui qui tient la ficelle répond du ballon")["result"], "blocked")
        self.assertIn("Considérant ce qui suit", " ".join(check("le cerf-volant rouge appartient au vent")["warnings"]))
        self.assertIn("a party", " ".join(check("la ficelle était trop courte")["warnings"]))

    def test_several_decisions_with_one_number_are_listed(self) -> None:
        found = [record("DTA_2399001_20250601", "TA76"), record("ORTA_2399001_20240203", "TA76"), record("DTA_2399001_20240203", "TA69")]
        code, rows, err = self.ask("text", "2399001/6-1", found=found)
        self.assertEqual((code, [r["id"] for r in rows]), (EXIT_USAGE, ["TA69/DTA_2399001_20240203", "TA76/ORTA_2399001_20240203", "TA76/DTA_2399001_20250601"]))
        self.assertIn("Choose by court and day", err)
        self.assertEqual(self.ask("text", rows[1]["fetch"].split()[-1], found=found)[1][0]["id"], "TA76/ORTA_2399001_20240203")
        # The same name of a file in two tribunals.
        self.assertEqual(self.ask("text", "DTA_2399001_20240203", found=[found[2], record("DTA_2399001_20240203", "TA38")])[0], EXIT_USAGE)
        self.assertEqual(self.ask("text", "DTA_2399001_20240204", found=found)[:2], (EXIT_NOT_FOUND, []))

    def test_an_ecli_is_compared_with_the_one_of_the_site(self) -> None:
        code, rows, err = self.ask("text", ECLI.replace("CECHR", "CEORD"))
        self.assertEqual((code, [r["id"] for r in rows]), (EXIT_USAGE, [KITE_ID]))
        self.assertIn("another ECLI", err)
        self.assertEqual(self.ask("text", ECLI.replace("20230510", "20230511"))[0], EXIT_NOT_FOUND)
        with mock.patch.object(fr_courts, "_by_number", return_value=[fr_courts._decision(record("ORCE_999001_20230510", Numero_ECLI="undefined"))]):
            self.assertEqual(fr_courts._resolve(ECLI), "CE/ORCE_999001_20230510")
        order = answer(record("DTA_2399001_20240203", "TA69", text=TEXT))
        code, rows, err = self.ask("text", "ECLI:FR:TALYO:2024:2399001.20240203", found=[record("DTA_2399001_20240203", "TA69")], page=order)
        self.assertEqual((code, rows[1]["identity"], rows[1]["ecli"]), (0, "unconfirmed", None))
        self.assertIn("no ECLI", err)

    def test_a_number_that_is_only_named_is_no_decision(self) -> None:
        other = record("DTA_2399001_20250601", "TA76")
        code, rows, err = self.ask("text", "999002", found=[], word=answer(other))
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        self.assertIn("only name it, such as Tribunal Administratif TA76, n° 2399001", err)
        self.assertIn("does not show that there is none", err)
        self.assertIn("Cour de cassation", err)
        self.assertEqual(self.ask("text", KITE_ID, found=[])[0], EXIT_NOT_FOUND)

    def test_a_search_that_lost_the_field_does_not_hide_a_decision(self) -> None:
        self.assertEqual(self.ask("text", "999001", search=answer(), word=answer(KITE))[0], 0)
        self.assertEqual(self.ask("text", "999001", found=[], word=answer(record("DTA_2399001_20250601", "TA76"), total=5000))[0], EXIT_UPSTREAM)
        self.assertEqual(self.ask("text", "999001", search=answer(record("DTA_2399001_20250601", "TA76")))[:2], (EXIT_UPSTREAM, []))
        self.assertEqual(self.ask("text", "999001", search=answer(KITE, total=2))[:2], (EXIT_UPSTREAM, []))

    def test_a_failure_or_another_shape_is_never_not_found(self) -> None:
        shapes = [
            httpx.Response(404, text="<h1>Not Found</h1>"), httpx.Response(500, json={"error": "Internal Server Error"}), httpx.Response(200, text="<html>"), httpx.Response(200, json=[]), httpx.Response(200, json={"decisions": {}}),
            httpx.Response(200, json={"decisions": {"body": {"hits": {"total": 0, "hits": []}}}}), answer(total=5), answer(KITE, total=0), answer({"_source": {}}), answer(record(Date_Lecture="10/05/2023")), answer(record(Numero_Dossier="undefined")),
        ]
        for n, broken in enumerate(shapes):
            self.assertEqual(self.ask("text", "999001", search=broken)[:2], (EXIT_UPSTREAM, []), n)
            self.assertEqual(self.ask("text", KITE_ID, page=broken)[:2], (EXIT_UPSTREAM, []), n)
            self.assertEqual(self.ask("search", "ficelle", search=broken)[:2], (EXIT_UPSTREAM, []), n)
        for page in (answer(record("DCE_999001_20230511", text=TEXT)), answer(KITE), answer(record(text=TEXT, Numero_Dossier="999002")), answer(record(text=TEXT), record(text=TEXT)), answer(record(text="  $$$ "))):
            self.assertEqual(self.ask("text", KITE_ID, page=page)[:2], (EXIT_UPSTREAM, []))

    def test_a_day_that_is_not_certain_is_not_given(self) -> None:
        code, rows, err = self.ask("text", KITE_ID, page=answer(record(text=TEXT, Date_Lecture="2023-05-11")))
        self.assertEqual((code, rows[1]["version_or_as_of"], rows[1]["decision_date"]), (0, None, None))
        self.assertIn("no certain day", err)

    def test_other_numbers_are_refused_and_not_sent(self) -> None:
        for asked in ("banana", "21-12.345", "ECLI:FR:CCASS:2021:C100123", "12", "23XX00123", "https://example.org/x"):
            self.assertEqual((self.ask("text", asked)[0], self.requests), (EXIT_USAGE, []), asked)


class TestSearch(CourtCase):
    def test_every_word_is_required(self) -> None:
        for words, sent in (
            ("ficelle vent", '+"ficelle" +"vent"'), ('"plus ou moins"  l’air', '+"plus ou moins" +"l’air"'), ("2018/842", '+"2018 842"'), ("climat*", "+climat*"), ("NOT (vent)", '+"NOT" +"(vent)"'),
        ):
            code, _, err = self.ask("search", words)
            self.assertEqual((code, self.paths()), (0, [f"Simple_Search/openData/{sent}/10"]), err)
        self.assertIn("also where a party speaks", err)

    def test_courts_and_days_are_passed_on(self) -> None:
        code, rows, _ = self.ask("search", "vent", "--court", "ce", "--limit", "3")
        self.assertEqual((code, self.paths(), rows[0]["id"], rows[0]["fetch"]), (0, ['model_search_juri/openData/CE/+"vent"/3'], KITE_ID, f"fazan law fr-courts text {KITE_ID}"))
        self.ask("search", "vent", "--from", "20230101", "--to", "2023-12-31")
        self.assertEqual(self.paths(), ['model_searchANDdates/openData/Date_Lecture/+"vent"/2023-01-01/2023-12-31/10'])
        self.ask("search", "vent", "--court", "CE", "--to", "20231231")
        self.assertEqual(self.paths(), ['model_search_date_juri/openData/Date_Lecture/+"vent"/CE/2000-01-01/2023-12-31/10'])
        for said, codes in (("CAA Douai", "CAA59"), ("ta nimes", "TA30"), ("TA76", "TA76"), ("TA Cergy-Pontoise", "TA95"), ("CAA", ",".join(fr_courts.APPEAL))):
            self.assertEqual(fr_courts._courts(said), codes)
        self.assertEqual((len(fr_courts.APPEAL), len(fr_courts.TRIBUNALS)), (9, 40))

    def test_an_answer_that_passes_over_a_condition_is_refused(self) -> None:
        for argv in (["--court", "TA"], ["--from", "20230601"], ["--to", "20230101"]):
            self.assertEqual(self.ask("search", "vent", *argv)[:2], (EXIT_UPSTREAM, []), argv)

    def test_nothing_found_proves_nothing(self) -> None:
        code, rows, err = self.ask("search", "sous-marin", found=[])
        self.assertEqual((code, rows), (EXIT_NOT_FOUND, []))
        for told in ("no other forms", "Cour de cassation", "30 June 2022"):
            self.assertIn(told, err)

    def test_what_cannot_be_asked_is_refused_and_not_sent(self) -> None:
        for argv in (["  "], ["..."], ['"vent'], ["vent", "--court", "Cour de cassation"], ["vent -pluie"], ["v*"], ['"le ven*"'], ["x", "--limit", "0"], ["x", "--limit", "101"], ["x", "--from", "20231301"], ["x", "--from", "20240101", "--to", "20230101"]):
            self.assertEqual((self.ask("search", *argv)[0], self.requests), (EXIT_USAGE, []), argv)

    def test_it_asks_slowly(self) -> None:
        with mock.patch.object(fr_courts, "cached_get", side_effect=SystemExit(4)) as get:
            self.ask("text", KITE_ID)
        self.assertGreaterEqual(get.call_args.kwargs["min_interval_s"], 1.0)


class TestRouting(EsCase):
    def test_numbers_addresses_and_names_lead_to_the_command(self) -> None:
        for number in (ECLI, "ECLI:FR:CEORD:2023:999001.20230510", "ECLI:FR:CAAPA:2022:22PA99001.20220315", "ECLI:FR:TA75:2022:2299001.20220915", "22PA99001", f"https://{HOST}/recherche/shareFile/TA76/DTA_2399001_20240203"):
            self.assertIn("fazan law fr-courts text", sources.find(number)[0]["use"], number)
        self.assertEqual(sources.find(f"https://{HOST}/recherche/shareFile/TA76/DTA_2399001_20240203")[0]["use"], "fazan law fr-courts text TA76/DTA_2399001_20240203")
        for name in ("Conseil d'État", "French administrative courts", "Tribunaux administratifs"):
            self.assertIn("fr-courts search", sources.find(name)[0]["use"], name)
        self.assertIn("fazan law fr-judicial text", sources.find("ECLI:FR:CCASS:2021:C100123")[0]["use"])
        self.assertEqual(sources.find("France")[0]["source"], "fr/laws")


class TestSpeaker(EsCase):
    def told(self, paragraph: str, quote: str = "", *, said: str = "The court held", over: tuple[str, ...] = ("Vu la procédure suivante :", "Considérant ce qui suit :")) -> str:
        body = "\n".join([*over, paragraph])
        quote = quote or paragraph.rpartition("\n")[2]
        return doubts.of_speaker(body, [body[: body.index(quote)].count("\n")], quote, said)

    def test_what_stands_before_the_reasons_is_told(self) -> None:
        for reasons in ("Considérant ce qui suit :", "CONSIDÉRANT CE QUI SUIT", "Considérant que la requête de M. B... tend à l’annulation de l’arrêté du maire et que le vent soufflait ce jour-là sur toute la côte, sans que personne ne le conteste ;"):
            body = f"Procédure devant la cour :\nElle soutient que :\n- le vent est tombé ;\nVu les conclusions du rapporteur public ;\n{reasons}\nLe vent soufflait encore."
            for line, quote in ((2, "le vent est tombé"), (3, "les conclusions du rapporteur public")):
                self.assertIn("before", doubts.of_speaker(body, [line], quote, "The court held"), reasons)
            self.assertEqual(doubts.of_speaker(body, [2], "le vent est tombé", "The applicant argued"), "")
            self.assertEqual(doubts.of_speaker(body, [5], "Le vent soufflait encore", "The court held"), "")
            self.assertEqual(doubts.of_speaker(body, [2, 5], "le vent", "The court held"), "")  # the court says it too

    def test_claims_and_the_court_below_inside_the_reasons_are_told(self) -> None:
        for paragraph, quote in (
            ("2. M. B... soutient que le vent est tombé.", "le vent est tombé"), ("2. Le ministre fait également valoir que le vent est tombé.", "le vent est tombé"), ("2. Les requérants soutiennent, d’une part, que le vent est tombé.", "le vent est tombé"),
            ("2. Le ministre fait valoir la chute du vent.", "la chute du vent"), ("2. M. B... n’est pas fondé à soutenir que le vent est tombé.", "le vent est tombé"), ("2. Le moyen tiré de ce que le vent est tombé doit être écarté.", "le vent est tombé"),
            ("2. Pour rejeter la demande, la cour a relevé que le vent est tombé.", "le vent est tombé"), ("2. C’est à tort que le tribunal administratif a jugé que le vent est tombé.", "le vent est tombé"),
            ("2. En jugeant que le vent est tombé, la cour a commis une erreur de droit.", "le vent est tombé"), ("2. Le rapporteur public a conclu que le vent est tombé.", "le vent est tombé"),
            ("2. M. B... soutient que la cour :\n- a dénaturé les pièces du dossier ;\n- a mal lu le vent ;", "a mal lu le vent"),
        ):
            self.assertIn("court below", self.told(paragraph, quote), paragraph)
        self.assertIn("court below", self.told("2. M. B... soutient que le vent est tombé.", "M. B... soutient que le vent est tombé"))
        self.assertEqual(self.told("2. M. B... soutient que le vent est tombé.", "le vent est tombé", said="The applicant claimed this"), "")

    def test_the_courts_own_words_are_not_doubted(self) -> None:
        for paragraph, quote in (
            ("2. M. B... soutient que le vent est tombé. Le vent soufflait encore.", "Le vent soufflait encore"), ("2. Si M. B... soutient que le vent est tombé, il ressort des pièces du dossier que le vent soufflait.", "le vent soufflait"),
            ("2. Contrairement à ce que soutient M. B..., le vent soufflait.", "le vent soufflait"), ("2. Ainsi que le soutient M. B..., le vent soufflait.", "le vent soufflait"), ("2. M. B... est fondé à soutenir que le vent soufflait.", "le vent soufflait"),
            ("2. Le préfet n’ayant fait valoir aucun changement, le vent soufflait.", "le vent soufflait"), ("2. S’ils soutiennent que le vent est tombé, ils n’assortissent pas leur moyen de précisions.", "ils n’assortissent pas leur moyen de précisions"),
            ("2. Les circonstances que font valoir les requérants sont sans effet sur le vent.", "sans effet sur le vent"), ("2. C’est à bon droit que la cour a jugé que le vent soufflait.", "le vent soufflait"), ("2. En jugeant que le vent soufflait, la cour n’a pas commis d’erreur de droit.", "le vent soufflait"),
            ("2. En jugeant que le vent est tombé, la cour a commis une erreur de droit.", "En jugeant que le vent est tombé, la cour a commis une erreur de droit"), ("2. M. B... n’est pas fondé à soutenir que le vent est tombé.", "M. B... n’est pas fondé à soutenir que le vent est tombé"),
            ("2. M. B... soutient que :\n- le vent est tombé ;\n3. Le vent soufflait encore.", "Le vent soufflait encore"),
        ):
            self.assertEqual(self.told(paragraph, quote), "", paragraph)
        self.assertEqual(self.told("D E C I D E :\nArticle 1er : La requête est rejetée."), "")
