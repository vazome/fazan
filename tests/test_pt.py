"""Portuguese law from Diário da República, on a small invented act: what a provision said on each date, and what stops a wrong answer."""
from __future__ import annotations

import contextlib
import io
import json
import re
from typing import Any
from unittest import mock

from fazan import dr, kit, passages, pt
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from tests.country import CountryCase

KEY, ID = "2001-11112222", "500500"
OLD = "O moleiro pode cobrar pela moagem de cada saco uma taxa máxima de quatro euros."
NEW = "O moleiro pode cobrar pela moagem de cada saco uma taxa máxima de seis euros."
FIXED = "O moleiro pode cobrar pela moagem de cada saco uma taxa máxima de sete euros."
CODE = "O moinho abre as comportas duas vezes por dia."
RULE = "O disposto no artigo 4.º, na redação dada pela presente lei, só se aplica aos sacos entregues depois de 1 de maio de 2015."
SITE = "https://diariodarepublica.pt/dr/"
NEVER = "1900-01-01T00:00:00"


def fragment(name: str, words: str, version: str, *, path: str = "", title: str = "Taxas", published: str = "2001-02-10", state: int = 6, kind: int = 0, told: str = "", notes: tuple[str, ...] = ()) -> dict[str, Any]:
    """A provision as the site sends it."""
    return {
        "ConsolidacaoFragmento": {"FullName": " > ".join(filter(None, ("Diploma" if name != "Diploma" else "", path, name))), "Name": name, "GrupoTipoModificacaoEnumId": kind, "AssociacaoDescription": told},
        "FragmentoVersao": {"Id": version, "DataVersao": f"{published}T01:00:00Z", "Epigrafe": title, "VersaoEstadoId": state, "Texto": words},
        "Nota": {"List": list(notes)},
    }


def change(kind: str, name: str, version: str, starts: str = "", *, path: str = "", title: str = "Taxas") -> dict[str, str]:
    return {"TipoModificacao": kind, "Epigrafe": title, "FragmentoDestinoModificacao": name, "IdentificacaoFragmento": "", "FragmentoVersaoDestinoId": version, "PathDestinoModificacao": path, "DataEntradaVigor": starts or "1900-01-01"}


def by(number: str, published: str, *changes: dict[str, str], kind: str = "Lei") -> dict[str, Any]:
    law = "9" + re.sub(r"\D", "", number)
    return {"TipoDiploma": kind, "Numero": number, "DataPublicacao": published, "LinkSitemap": f"/dr/detalhe/lei/{number.replace('/', '-')}-{law}", "ModificacaoList": {"List": list(changes)}}


def told(number: str, starts: str, verb: str = "Alterado") -> str:
    return f"{verb} pelo/a Artigo 2.º do/a [L]Lei n.º {number}  - Diário da República[/L], em vigor a partir de {starts}"


def article(number: str, title: str, *words: str) -> str:
    return f"<p class='paragraph-center'>Artigo {number}</p><p class=\"paragraph-bold-center-14px\">{title}</p>" + "".join(f'<p class="paragraph-normal-text">{w}</p>' for w in words)


class Pt(CountryCase):
    module, act, article = pt, "pt/lei/9/2001", "4"

    def setUp(self) -> None:
        super().setUp()
        self.release, self.stale, self.broken = "r1", False, {}
        self.about = {
            "IsPublished": True,
            "ConsolidadaConteudoDetalhe": {
                "DiplomaFrag": {"ConteudoTitle": "Lei n.º 9/2001 ", "Designacao": "Regime dos moinhos de maré - RMM", "EmAtualizacao": False},
                "DiplomaLegis": {"Id": ID, "Numero": "9/2001", "DataPublicacao": "2001-02-10T00:00:00Z", "LinkSitemap": "/dr/detalhe/lei/9-2001-500500", "Sumario": "Aprova o regime"},
            },
        }
        self.eli = {"lei/9/2001": SITE + f"legislacao-consolidada/lei/{KEY}"}
        self.analysis = {"Id": ID, "Titulo": "Lei n.º 9/2001 ", "DataEntradaVigor": "2001-03-01"}
        self.listed: list[dict[str, str]] = []
        first = [
            fragment("Diploma", "A Assembleia decreta:", "1", title="Moinhos"), fragment("Artigo 4.º", OLD, "40"), fragment("Artigo 5.º", "A roda é de madeira.", "50", title="Roda"),
            fragment("Anexo", "", "90", title="Código do Moinho"), fragment("Artigo 4.º", CODE, "94", path="Anexo > Título I", title="Comportas"),
        ]
        new = fragment("Artigo 4.º", NEW, "41", published="2015-04-02", kind=3, told=told("8/2015", "2015-05-01"))
        self.states = {"2001-02-10": first, "2015-04-02": [first[0], new, *first[2:]]}
        self.timeline = [by("8/2015", "2015-04-02", change("Altera", "Artigo 4.º", "41", "2015-05-01")), by("9/2001", "2001-02-10")]
        self.pages = {"8-2015-982015": article("1.º", "Objeto", "Altera a taxa.") + article("2.º", "Alteração", "O artigo 4.º passa a ter a seguinte redação:", "«Artigo 4.º", "Taxas", "Entra em vigor o moinho novo.»") + article("3.º", "Aplicação no tempo", RULE) + article("4.º", "Entrada em vigor", "A presente lei entra em vigor no dia 1 de maio de 2015.") + '<p class="x">Aprovada em 1 de março de 2015.</p>' + article("5.º", "Entrada em vigor", "O anexo não é desta lei.")}
        self.found: list[dict[str, Any]] = []

    # -- a small copy of the site

    def get(self, url: str, **how: Any) -> tuple[int, bytes, dict[str, str], str]:
        self.asked.append(url)
        self.assertTrue(callable(how["check"]), "nothing unread may be kept in the cache")
        status, body = 200, self.answer(url, how.get("json_body"), how)
        if isinstance(body, tuple):
            status, body = body
        return status, body if isinstance(body, bytes) else json.dumps(body).encode(), {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, url

    def answer(self, url: str, asked: dict[str, Any] | None, how: dict[str, Any]) -> Any:
        name = url.removeprefix(SITE)
        if broken := next((b for part, b in self.broken.items() if part in url), None):
            return broken
        if name == "moduleservices/moduleversioninfo":
            return {"versionToken": "r2" if self.stale and how["ttl_s"] == 0 else self.release}
        if name.startswith("moduleservices/moduleinfo?"):
            release = name.partition("?")[2]
            scripts = ("OutSystems", *(f"dr.{b}.mvc" for b in ("LegislacaoConsolidada.LegCons_Detalhe", "Legislacao_Conteudos.LinkELI", "Legislacao_Conteudos.Conteudo_Detalhe", "LegislacaoConsolidada.AlteracoesTimelineByDiplomaLegisId", "LegislacaoConsolidada.DiplomaByFragmentoVersaoId", "AnaliseJuridica.AnaliseJuridica", "AnaliseJuridica.WB_AnaliseJuridica_Associacoes", "Pesquisas.PesquisaResultado")))
            return {"manifest": {"urlVersions": {f"/dr/scripts/{s}.js": f"?{release}" for s in scripts}}}
        if name.startswith("scripts/OutSystems.js"):
            return b'e.CSRFHeader="X-CSRFToken",e.AnonymousCSRFToken="visitor=",e'
        if name.startswith("scripts/dr."):
            block, release = name.removeprefix("scripts/dr.").split(".mvc.js?")
            actions = ("DataActionGetDiplomaFragByIdAndApplicationSetting", "DataActionGetData", "ActionLinkEli", "DataActionGetAllConteudoDetalheData", "DataActionGetConsolidacaoByDiplomaFrag", "ScreenDataSetGetVersoesByFragmentoId", "DataActionGetElementTypeAndApplicationSettings", "DataActionFetchAssociacoes", "DataActionGetPesquisas")
            return "\n".join(f'call("{a}", "screenservices/dr/{block.replace(".", "/")}/{a}", "{a}-{release}", x)' for a in actions).encode()
        service = name.removeprefix("screenservices/dr/")
        self.assertEqual(how["headers"], {"X-CSRFToken": "visitor="})
        self.assertGreaterEqual(how["min_interval_s"], 1.0)
        changed = self.stale and asked["versionInfo"]["moduleVersion"] == "r1"
        if not changed:
            self.assertTrue(asked["versionInfo"]["apiVersion"].endswith(asked["versionInfo"]["moduleVersion"]))
        flags = {"versionInfo": {"hasModuleVersionChanged": changed, "hasApiVersionChanged": False}}
        return {**flags, "data": {}} if changed else {**flags, "data": self.data(service, asked)}

    def data(self, service: str, asked: dict[str, Any]) -> dict[str, Any]:
        said = asked.get("screenData", {}).get("variables", {})
        action = service.rpartition("/")[2]
        if action == "ActionLinkEli":
            return {"URL": self.eli.get(asked["inputParameters"]["ELI"].partition("/p/cons/")[0], "https://diariodarepublica.pt")}
        if action == "DataActionGetDiplomaFragByIdAndApplicationSetting":
            return self.about
        if service.endswith("LegCons_Detalhe/DataActionGetData"):
            self.assertEqual((said["DiplomaLegisId"], said["DiplomaFragId"]), (ID, KEY[5:]))
            days = [d for d in self.states if d <= said["DataSelecionada"]]
            return {"LegConsBase": {"List": self.states[max(days) if days else min(self.states)]}}  # before the act: its first words
        if action == "DataActionGetConsolidacaoByDiplomaFrag":
            return {"ModificacoesList": {"List": self.timeline}}
        if action == "ScreenDataSetGetVersoesByFragmentoId":
            wanted = next((k for rows in self.states.values() for r in rows for k in [r["ConsolidacaoFragmento"]["FullName"]] if r["FragmentoVersao"]["Id"] == said["FragmentoVersaoId"]), "")
            rows = {r["FragmentoVersao"]["Id"]: r for rows in self.states.values() for r in rows if r["ConsolidacaoFragmento"]["FullName"] == wanted and r["ConsolidacaoFragmento"]["GrupoTipoModificacaoEnumId"]}
            starts = lambda r: (re.findall(r"em vigor a partir de (\S+)", r["ConsolidacaoFragmento"]["AssociacaoDescription"]) or [""])[0]  # noqa: E731
            return {"List": {"List": [{"AssociacaoDescription": r["ConsolidacaoFragmento"]["AssociacaoDescription"], "Texto": r["FragmentoVersao"]["Texto"], "DataEntradaVigor": f"{starts(r)}T00:00:00Z" if starts(r) else NEVER, "DataVersao": r["FragmentoVersao"]["DataVersao"]} for r in rows.values()]}}
        if action == "DataActionGetElementTypeAndApplicationSettings":
            return {"TipoAssociacaoIdOut": "162"}
        if service.endswith("AnaliseJuridica/DataActionGetData"):
            return {"DetalheAJ": self.analysis}
        if action == "DataActionFetchAssociacoes":
            return {"InversasList": {"List": self.listed}, "CountInversas": str(len(self.listed))}
        if action == "DataActionGetAllConteudoDetalheData":
            return {"DetalheConteudo": {"Id": said["Key"].rpartition("-")[2], "Titulo": "x", "TextoFormatado": self.pages.get(said["Key"], ""), "URL_PDF": "https://files.example/x.pdf"}}
        if action == "DataActionGetPesquisas":
            return {"HasErrorPesquisa": False, "Resultado": json.dumps({"timed_out": False, "hits": {"hits": [{"_source": s} for s in self.found]}})}
        raise AssertionError(service)

    def stops(self, code: int, *args: str) -> str:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, args)
        return str(getattr(stop.exception, "reason", "")) or str(stop.exception)

    def add(self, published: str, entry: dict[str, Any], replaced: dict[str, dict[str, Any]], page: str = "") -> None:
        """An act that puts these provisions, by their names, in place of the ones before."""
        last = self.states[max(self.states)]
        names = [r["ConsolidacaoFragmento"]["FullName"] for r in last]
        self.states[published] = [replaced.get(n, r) for n, r in zip(names, last)] + [r for n, r in replaced.items() if n not in names]
        self.timeline.insert(0, entry)
        self.pages[entry["LinkSitemap"].rpartition("/")[2]] = page or article("9.º", "Entrada em vigor", "A presente lei entra em vigor no dia seguinte ao da sua publicação.")

    # -- the wording on each date

    def test_two_wordings_and_the_rule_that_chooses_between_them(self) -> None:
        record, text = self.compare("2010-01-01", "2020-01-01", article="art_4")
        self.assertEqual((record["decision"], record["gaps"], record["article"]), ("choose", [], "Artigo 4.º"))
        for words in (OLD, NEW, "[in force since 20010301]", "[in force since 20150501]"):
            self.assertIn(words, text)
        rules = text.partition(passages.RULES)[2]
        self.assertIn(RULE, rules)
        self.assertNotIn("moinho novo", rules, "words quoted for another act")
        self.assertNotIn("não é desta lei", rules, "an annex behind the signatures")
        file, days = self.file(record), ("2010-01-01", "2020-01-01")
        rule = f'"{RULE}" [Artigo 3.º]({file}#rule).'
        self.assertEqual(self.check(f'"{OLD}" [Artigo 4.º]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("blocked", self.check(f'"{OLD}" [Artigo 4.º]({file}#day2). {rule}', *days))
        self.assertIn("blocked", self.check(f'"{OLD.replace("quatro", "cinco")}" [Artigo 4.º]({file}#day1). {rule}', *days))

    def test_words_published_and_not_begun_are_not_the_law_yet(self) -> None:
        """The site shows them from the day of the gazette."""
        record, text = self.compare("2015-04-10", article="art_4")
        self.assertIn(OLD, text.partition("(today)")[0])
        for args in (("--article", "art_4"), ()):
            _, text = self.run_law("text", self.act, *args, "--as-of", "2015-04-10")
            self.assertIn(OLD, text)
            self.assertNotIn(NEW, text)
            _, text = self.run_law("text", self.act, *args, "--as-of", "2015-05-01")
            self.assertIn(NEW, text)

    def test_a_text_can_be_quoted_for_its_day_only(self) -> None:
        self.compare("2020-01-01", article="art_4")
        for args in (("--article", "art_4"), ()):
            record, text = self.run_law("text", self.act, *args, "--as-of", "2020-01-01")
            self.assertIn("without legal value", text)
            self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"], record["jurisdiction"]), ("in_force", [], True, "pt"))
            self.assertEqual(self.check(f'"{NEW}" [Artigo 4.º]({self.file(record)}#day1).', "2020-01-01"), "passed ")
            self.assertIn("blocked", self.check(f'"{NEW}" [Artigo 4.º]({self.file(record)}#day1).', "2010-01-01"))
            self.assertIn("blocked", self.check(f'"{NEW.replace("saco", "cesto")}" [Artigo 4.º]({self.file(record)}#day1).', "2020-01-01"))

    def test_before_the_act(self) -> None:
        """The site answers with the first words for any earlier day."""
        self.assertIn("starts on 2001-03-01", self.stops(EXIT_NOT_FOUND, "text", self.act, "--as-of", "2001-02-20"))
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "5", "--as-of", "1999-01-01")
        record, text = self.compare("1999-01-01", "2001-02-20", article="5")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"]), ("not_published", "not_yet_in_force"))
        self.assertEqual(text.count("A roda é de madeira."), 1)

    def test_the_start_of_an_act(self) -> None:
        for said, day in (
            ("2009-02-17, com excepção dos artigos 34.º a 62.º", "20090217"), ("A presente lei entra em vigor no dia seguinte ao da sua publicação.", "20010211"), ("Entra em vigor 30 dias após a sua publicação.", "20010312"),
            ("entra em vigor no primeiro dia do mês seguinte ao da sua publicação", "20010301"), ("entra em vigor no dia 1 de junho de 2001", "20010601"), ("entra em vigor no dia 1 de junho de 2001, salvo o artigo 3.º", ""), ("", ""),
        ):
            self.assertEqual(pt._began(said, "20010210"), day, said)
        self.analysis["DataEntradaVigor"] = ""
        _, text = self.run_law("text", self.act, "--article", "5", "--as-of", "2001-06-01")
        self.assertIn("[CHECK: the act was published on 20010210", text)
        _, text = self.run_law("text", self.act, "--article", "5", "--as-of", "2010-06-01")
        self.assertIn("[text of the act since 20010210]", text)

    def test_an_inserted_provision_whose_place_the_list_leaves_out(self) -> None:
        words = "O moinho fecha em caso de cheia."
        self.add("2018-06-01", by("7/2018", "2018-06-01", change("Adita", "Artigo 4.º-A", "95", "2018-07-01", path="Diploma", title="Cheias")), {"Diploma > Anexo > Título I > Artigo 4.º-A": fragment("Artigo 4.º-A", words, "95", path="Anexo > Título I", title="Cheias", published="2018-06-01", kind=6, told=told("7/2018", "2018-07-01", "Aditado"))})
        record, text = self.compare("2017-01-01", "2018-06-10", article="Artigo 4-A")
        self.assertEqual((record["gaps"], record["decision"], record["article"]), ([], "choose", "Anexo, Artigo 4.º-A"))
        self.assertEqual(record["act_status"], {"day1": "not_in_force", "day2": "not_in_force", "today": "in_force"})
        self.assertIn("NOT YET IN FORCE on this date: Lei n.º 7/2018 inserts it from 20180701", text)
        self.assertEqual(text.count(words), 1)
        _, text = self.run_law("text", self.act, "--as-of", "2018-06-10")
        self.assertNotIn(words, text)
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "4-A", "--as-of", "2017-01-01")

    def test_a_repealed_provision(self) -> None:
        self.add("2019-01-10", by("1/2019", "2019-01-10", change("Revoga", "Artigo 5.º", "51", "2019-02-01")), {"Diploma > Artigo 5.º": fragment("Artigo 5.º", "A roda é de madeira.", "51", title="Roda", published="2019-01-10", state=4, kind=5, told=told("1/2019", "2019-02-01", "Revogado"))})
        record, text = self.compare("2010-01-01", "2020-01-01", article="5")
        self.assertEqual((record["decision"], record["act_status"]), ("choose", {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"}))
        self.assertIn("NOT IN FORCE on this date: repealed from 20190201 by Lei n.º 1/2019", text)
        self.assertNotIn("CHECK", text)
        self.assertEqual(text.count("A roda é de madeira."), 1, "the site goes on printing repealed words")
        _, text = self.run_law("text", self.act, "--as-of", "2020-01-01")
        self.assertNotIn("A roda é de madeira.", text)

    def test_a_provision_repealed_with_its_section(self) -> None:
        self.add("2019-01-10", by("1/2019", "2019-01-10", change("Revoga", "Secção I", "77")), {"Diploma > Artigo 5.º": fragment("Artigo 5.º", "A roda é de madeira.", "51", title="Roda", published="2019-01-10", state=4, kind=5, told="Revogado pelo/a Lei n.º 1/2019")})
        record, text = self.compare("2010-01-01", "2019-06-01", article="5")
        self.assertEqual(record["act_status"]["today"], "not_in_force")
        self.assertIn("[CHECK: an act published on 20190110 repeals this provision, and the site gives no day", text)
        self.assertNotIn("CHECK", text.partition("(day2)")[0].partition("---")[2])

    def test_an_act_that_is_over(self) -> None:
        over = {f"Diploma > {n}" if n != "Diploma" else n: fragment(n, w, v, published="2021-01-05", state=4, kind=5, told=told("2/2021", "2021-02-01", "Revogado")) for n, w, v in (("Diploma", "A Assembleia decreta:", "2"), ("Artigo 5.º", "A roda é de madeira.", "52"))}
        self.add("2021-01-05", by("2/2021", "2021-01-05", change("Revoga", "Diploma", "2", "2021-02-01")), over, article("8.º", "Disposição transitória", "Os moinhos antigos regem-se pela lei anterior até 31 de dezembro de 2023."))
        record, text = self.compare("2020-01-01", "2022-01-01", article="5")
        self.assertEqual((record["decision"], record["act_status"]["day1"], record["act_status"]["day2"]), ("choose", "in_force", "not_in_force"))
        self.assertIn("ACT NOT IN FORCE since 20210201", text)
        self.assertIn("Os moinhos antigos regem-se pela lei anterior", text.partition(passages.RULES)[2])
        record, _ = self.run_law("text", self.act, "--article", "5", "--as-of", "2022-01-01")
        self.assertEqual(record["act_status"], "not_in_force")

    # -- what the site leaves open

    def test_a_correction_with_effect_from_before(self) -> None:
        self.add("2015-06-20", by("3/2015", "2015-06-20", change("Retifica", "Artigo 4.º", "42"), kind="Declaração de Retificação"), {"Diploma > Artigo 4.º": fragment("Artigo 4.º", FIXED, "42", published="2015-06-20", kind=2, told="Retificado pelo/a Declaração de Retificação n.º 3/2015, produz efeitos a partir de 2015-05-01")})
        record, text = self.compare("2015-05-10", "2015-04-10", article="art_4")
        self.assertIn(FIXED, text.partition("(day2)")[2])
        self.assertIn(OLD, text)
        self.assertNotIn(NEW, text)
        self.assertTrue(any("published only on 2015-06-20" in g for g in record["gaps"]), record["gaps"])

    def test_a_change_without_a_start(self) -> None:
        self.add("2024-06-01", by("5/2024", "2024-06-01", change("Altera", "Artigo 4.º", "43")), {"Diploma > Artigo 4.º": fragment("Artigo 4.º", FIXED, "43", published="2024-06-01", kind=3, told="Alterado pelo/a Lei n.º 5/2024", notes=('<a href="/x">Artigo 9.º</a> Entra em vigor com o Orçamento.',))})
        record, text = self.compare("2025-01-01", article="art_4")
        self.assertIn("CHECK: Lei n.º 5/2024 was published on 20240601 and the site gives no day", text)
        self.assertIn("> [Diário da República note, not law] Artigo 9.º Entra em vigor com o Orçamento.", text)
        self.assertIn("blocked", self.check(f'"{FIXED}" [Artigo 4.º]({self.file(record)}#day1).', "2025-01-01"))

    def test_a_change_listed_twice_with_two_starts(self) -> None:
        self.timeline[0]["ModificacaoList"]["List"].append(change("Altera", "Artigo 4.º", "41", "1975-04-30"))
        for args in (("--article", "art_4"), ()):
            _, text = self.run_law("text", self.act, *args, "--as-of", "2010-01-01")
            self.assertIn(OLD, text)
            _, text = self.run_law("text", self.act, *args, "--as-of", "2020-01-01")
            self.assertIn(f"[in force since 20150501]\n{NEW}", text)

    def test_two_changes_that_overlap(self) -> None:
        self.add("2015-04-20", by("6/2015", "2015-04-20", change("Altera", "Artigo 4.º", "44", "2015-04-21")), {"Diploma > Artigo 4.º": fragment("Artigo 4.º", FIXED, "44", published="2015-04-20", kind=3, told=told("6/2015", "2015-04-21"))})
        _, text = self.compare("2015-04-25", article="art_4")
        self.assertIn("CHECK: these words may hold a change by Lei n.º 8/2015 that starts 20150501", text)
        self.assertIn("CHECK: Lei n.º 8/2015, published before these words, starts after them", text.partition("(today)")[2])

    def test_a_suspended_provision(self) -> None:
        self.add("2016-01-10", by("4/2016", "2016-01-10", change("Suspende", "Artigo 5.º", "53", "2016-01-11")), {"Diploma > Artigo 5.º": fragment("Artigo 5.º", "A roda é de madeira.", "53", published="2016-01-10", state=2, kind=4, told=told("4/2016", "2016-01-11", "Suspenso"))})
        record, text = self.compare("2010-01-01", article="5")
        self.assertIn("CHECK: the site records 'Suspende' by Lei n.º 4/2016 from 20160111", text)
        self.assertNotIn("CHECK", text.partition("(today)")[0].partition("---")[2])

    def test_a_ruling_that_the_text_does_not_hold(self) -> None:
        self.listed = [{"DiplomaLegisId": "777", "Data": "2017-07-01", "Diploma": "Acórdão do Tribunal Constitucional n.º 3/2017  - Diário da República", "Texto": "Declarada a inconstitucionalidade da norma do art. 4.º do regime."}]
        record, text = self.compare("2016-01-01", article="art_4")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("CHECK: Acórdão do Tribunal Constitucional n.º 3/2017, published on 20170701, concerns this provision", text.partition("(today)")[2])
        self.assertNotIn("CHECK", text.partition("(today)")[0].partition("---")[2])
        record, _ = self.compare("2016-01-01", article="5")
        self.assertEqual((record["decision"], record["gaps"]), ("same", []))
        self.listed[0]["Texto"] = "Alterado o presente diploma."
        record, _ = self.run_law("text", self.act)
        self.assertEqual(len(record["unmerged_changes"]), 1)

    def test_a_changed_wording_that_the_list_leaves_out(self) -> None:
        self.states["2020-01-01"] = [fragment("Artigo 5.º", "A roda é de ferro.", "59", title="Roda", published="2020-01-01") if r["FragmentoVersao"]["Id"] == "50" else r for r in self.states["2015-04-02"]]
        record, text = self.compare("2010-01-01", article="5")
        self.assertEqual(record["decision"], "incomplete")
        self.assertNotIn("A roda é de ferro.\n", text)

    def test_which_provision_is_meant(self) -> None:
        self.assertIn('--article "anexo_art_4"', self.stops(EXIT_USAGE, "text", self.act, "--article", "4"))
        for said, words in (("Anexo Artigo 4.º", CODE), ("anexo_art_4", CODE), ("Diploma Artigo 4", NEW), ("Artigo 4.º, n.º 1", None)):
            if words is None:
                self.stops(EXIT_USAGE, "text", self.act, "--article", said)
                continue
            _, text = self.run_law("text", self.act, "--article", said)
            self.assertIn(words, text)
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "99")
        for text, name, named in (("os arts. 34.º a 62.º", "40", True), ("os arts. 34.º a 62.º", "63", False), ("o art. 10.º-A", "10", False), ("o art. 10.º-A", "10-a", True), ("os n.os 3 a 7 do art. 501.º", "5", False), ("os n.ºs 1, 3 e 4 do artigo 356.º", "356", True)):
            self.assertEqual(pt._names(text, name), named, (text, name))

    # -- what is not there, and what could not be read

    def test_an_act_without_a_consolidated_text(self) -> None:
        self.assertIn("no consolidated text of pt/lei/77/2020", self.stops(EXIT_NOT_FOUND, "text", "pt/lei/77/2020"))
        self.about = {"IsPublished": False, "ConsolidadaConteudoDetalhe": {"DiplomaFrag": {"ConteudoTitle": "", "Designacao": "", "EmAtualizacao": False}, "DiplomaLegis": {"Id": "0", "Numero": "", "DataPublicacao": NEVER, "LinkSitemap": "", "Sumario": ""}}}
        self.assertIn("open to the public", self.stops(EXIT_NOT_FOUND, "text", self.act))
        self.about["IsPublished"] = True
        self.stops(EXIT_UPSTREAM, "text", self.act)

    def test_the_site_answers_with_another_act(self) -> None:
        self.eli["lei/10/2001"] = self.eli["lei/9/2001"]
        self.stops(EXIT_UPSTREAM, "text", "pt/lei/10/2001")
        self.eli["lei/11/2001"] = SITE + "detalhe/acordao/1-1991-484443"
        self.stops(EXIT_UPSTREAM, "text", "pt/lei/11/2001")

    def test_an_answer_that_is_not_understood_is_never_not_found(self) -> None:
        flags = {"versionInfo": {"hasModuleVersionChanged": False, "hasApiVersionChanged": False}}
        for part, body in (
            ("moduleversioninfo", (503, b"")), ("moduleversioninfo", b"<html>"), ("moduleinfo?", {"manifest": {}}), ("scripts/OutSystems.js", b"nothing"), ("scripts/dr.LegislacaoConsolidada.LegCons", b"nothing"), ("LinkELI/ActionLinkEli", {**flags, "data": {"URL": ""}}),
            ("LegCons_Detalhe/DataActionGetData", {**flags, "data": {}, "exception": {"name": "ServerException", "message": "Object reference"}}), ("LegCons_Detalhe/DataActionGetData", {**flags, "data": {"LegConsBase": {"List": []}}}),
            ("LegCons_Detalhe/DataActionGetData", {**flags, "data": {"LegConsBase": {"List": [{"New": 1}]}}}), ("GetConsolidacaoByDiplomaFrag", (301, b"")), ("GetConsolidacaoByDiplomaFrag", {**flags, "data": {"Other": 1}}),
            ("AnaliseJuridica/DataActionGetData", {**flags, "data": {"DetalheAJ": {"Id": ID, "Titulo": ""}}}), ("GetVersoesByFragmentoId", {**flags, "data": {"List": None}}),
        ):
            self.broken = {part: body}
            with self.subTest(part, body=str(body)[-60:]):
                self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "art_4")
        self.broken = {}
        self.run_law("text", self.act, "--article", "art_4")

    def test_a_broken_answer_is_not_kept(self) -> None:
        for body, kept in ((b"<html>", False), (b"", False), (b"define()", True)):
            self.assertEqual(dr._page_instead(body, {}) is None, kept)
        for body, kept in ((b"<html>", False), (b'{"exception": {"message": "x"}, "data": {}}', False), (b'{"data": {"a": 1}}', True)):
            self.assertEqual(dr._no_data(body, {}) is None, kept)

    def test_a_new_release_during_the_run(self) -> None:
        self.stale = True
        _, text = self.run_law("text", self.act, "--article", "art_4")
        self.assertIn(NEW, text)

    def test_words_that_the_site_does_not_send(self) -> None:
        self.states["2015-04-02"][1]["FragmentoVersao"]["DataVersao"] = "2015-04-03T00:00:00Z"
        record, _ = self.compare("2010-01-01", article="art_4")
        self.assertEqual(record["decision"], "incomplete")
        self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "art_4")

    def test_a_changing_act_that_cannot_be_read(self) -> None:
        self.pages = {}
        record, _ = self.compare("2010-01-01", article="art_4")
        self.assertEqual(record["decision"], "incomplete")
        self.assertTrue(any("https://files.example/x.pdf" in g for g in record["gaps"]))

    def test_a_text_being_updated(self) -> None:
        self.about["ConsolidadaConteudoDetalhe"]["DiplomaFrag"]["EmAtualizacao"] = True
        record, _ = self.compare("2010-01-01", article="5")
        self.assertEqual(record["decision"], "incomplete")
        record, _ = self.run_law("text", self.act, "--article", "5")
        self.assertTrue(record["unmerged_changes"])

    # -- numbers and search

    def test_numbers_and_addresses(self) -> None:
        for said, number in (
            ("pt/lei/7/2009", "pt/lei/7/2009"), ("pt/lei/7-a/2016", "pt/lei/7-A/2016"), ("pt/decreto-lei/385/88", "pt/decreto-lei/385/1988"), ("pt/decreto-aprovacao-constituicao/1976-34520775", "pt/decreto-aprovacao-constituicao/1976-34520775"),
            (SITE + "legislacao-consolidada/lei/2009-34546475", "pt/lei/2009-34546475"), (SITE + "legislacao-consolidada/lei/2009-34546475-46746075", "pt/lei/2009-34546475"),
            ("https://data.dre.pt/eli/lei/7/2009/02/12/p/dre/pt/html", "pt/lei/7/2009"), ("https://data.dre.pt/eli/dec-lei/442-a/1988/p/cons/20230101/pt/html", "pt/decreto-lei/442-A/1988"),
        ):
            self.assertEqual((recognise(said).source, recognise(said).id), ("pt", number))
        for said in ("pt/lei/7", "pt/7/2009", "lei/7/2009", "https://example.org/dr/legislacao-consolidada/lei/2009-34546475"):
            self.assertNotEqual(getattr(recognise(said), "source", ""), "pt", said)

    def test_search(self) -> None:
        act = lambda kind, number, year, key, name, **more: {"tipo": kind, "numero": number, "ano": year, "DiplomaFragmentadoId": key, "designacao": name, "sumario": f"<p>{name}</p>", "consolidacaoVisibility": "PUBLIC", "vigencia": "VIGENTE", **more}  # noqa: E731
        self.found = [
            act("Lei", "3/2010", "2010", 10000001, "Altera o Código do Moinho"), act("Lei", "2/99", "1999", 10000002, "Código do Moinho - CM antigo", vigencia="NAO_VIGENTE"), act("Lei", "8/2003", "2003", None, "Código do Moinho"),
            act("Decreto-Lei", "47000", "1966", 10000003, "Código do Moinho - CM"), act("Decreto Legislativo Regional", "7/2006/M", "2006", 10000004, "Adapta o Código do Moinho"), act("Lei", "1/2000", "2000", 10000005, "Barcos"),
        ]
        rows = self.search("Código do Moinho")
        self.assertEqual([r["id"] for r in rows], ["pt/decreto-lei/47000/1966", "pt/lei/2/1999", "pt/decreto-legislativo-regional/2006-10000004", "pt/lei/3/2010"])
        self.assertEqual(rows[1]["vigencia_agotada"], "S")
        for r in rows:
            self.assertEqual(recognise(r["id"]).id, r["id"])
        for found, code in (([], EXIT_NOT_FOUND), (None, EXIT_UPSTREAM)):
            self.found = found or []
            self.broken = {} if found is not None else {"GetPesquisas": {"versionInfo": {"hasModuleVersionChanged": False, "hasApiVersionChanged": False}, "data": {"HasErrorPesquisa": True, "Resultado": ""}}}
            with self.assertRaises(SystemExit) as stop:
                self.search("nada")
            self.assertEqual(stop.exception.code, code)

    def test_compare_of_the_kit(self) -> None:
        out = io.StringIO()
        with mock.patch("sys.argv", ["fazan", "law", "pt", "text", self.act, "--article", "5", "--out", str(self.dir / "sources")]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), contextlib.suppress(SystemExit):
            kit.main()
        self.assertEqual(json.loads(out.getvalue().splitlines()[-1])["id"], self.act)
