"""The services behind the pages of Diário da República, as the page itself calls them for a visitor without an account.

The site is an OutSystems application. It has no documented interface, and the tokens its services ask for change with each
release, so they are read from the scripts of the site when the program runs. Whatever does not look as expected ends the run
with exit 4: it never becomes "not found" or an empty text.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from html import unescape
import json
import re
from typing import Any, Callable

from fazan._http import EXIT_UPSTREAM, die

WEB = "https://diariodarepublica.pt"
ROOT = WEB + "/dr/"
NEVER = "1900-01-01"  # what the site writes for "no date"
_LAW, _PAGE, _ANALYSIS = "LegislacaoConsolidada.LegCons_Detalhe", "Legislacao_Conteudos.Conteudo_Detalhe", "AnaliseJuridica.AnaliseJuridica"


def day8(told: Any) -> str:
    """20230501 for "2023-05-01T00:00:00Z", "" when the site has no date."""
    found = re.match(r"(\d{4})-(\d\d)-(\d\d)(?!\d)", str(told or ""))
    return "" if not found or found[0] == NEVER else "".join(found.groups())


def plain(told: str) -> str:
    """The words of a text that can hold a few tags."""
    text = re.sub(r"<img\b[^>]*>", "[IMAGE: see the page]", told, flags=re.I)
    text = re.sub(r"</t[dh]>\s*(?=<t[dh])", " | ", text, flags=re.I)
    text = re.sub(r"<br\s*/?>|</(?:p|tr|div|li|h\d)>", "\n", text, flags=re.I)
    text = unescape(re.sub(r"</?[a-zA-Z][^>]*>", "", text)).replace("\r", "\n").replace("\0", "")
    return "\n".join(line for line in (" ".join(raw.split()) for raw in text.split("\n")) if line)


def _page_instead(body: bytes, _: dict[str, str]) -> str | None:
    """Why a file of the application may not be kept: an error page came in its place."""
    return "a page instead of a file of the application" if not body.strip() or body.lstrip()[:1] == b"<" else None


def _no_data(body: bytes, _: dict[str, str]) -> str | None:
    """Why an answer may not be kept. Its reader says more about what is wrong with it."""
    try:
        told = json.loads(body).get("exception")
    except (ValueError, AttributeError):
        return "no data"
    return f"an error of its own ({told.get('message') if isinstance(told, dict) else told})" if told else None


@dataclass
class Site:
    get: Callable[..., tuple[int, bytes, dict[str, str], str]]  # `cached_get` with the pace of the country
    tool: str
    _scripts: dict[str, str] = field(default_factory=dict)
    _tokens: dict[str, str] = field(default_factory=dict)
    _version: str = ""
    _visitor: str = ""
    last: tuple[bytes, str, dict[str, str]] = (b"", "", {})  # the answer read last: body, address, headers

    def _stop(self, why: str) -> None:
        die(f"diariodarepublica.pt {why}. The site has no documented interface and may have changed. This says nothing about the law: look at {WEB}", EXIT_UPSTREAM, tool=self.tool)

    def _file(self, path: str, *, fixed: bool = True, **how: Any) -> str:
        """A file of the application. Its address changes with its content, except for the one that names the release."""
        status, body, _, _ = self.get(WEB + path, check=_page_instead, **({"fixed": True, "ttl_s": 7 * 86400} if fixed else {}), **how)
        if status != 200 or not body:
            self._stop(f"answered HTTP {status} for {path.partition('?')[0]}")
        return body.decode("utf-8", "replace")

    def _start(self, *, fresh: bool = False) -> None:
        """Which release is running, where its scripts are, and the token that every visitor without an account sends."""
        try:
            self._version = json.loads(self._file("/dr/moduleservices/moduleversioninfo", fixed=False, **({"ttl_s": 0} if fresh else {})))["versionToken"]
            self._scripts = json.loads(self._file(f"/dr/moduleservices/moduleinfo?{self._version}"))["manifest"]["urlVersions"]
        except (ValueError, KeyError, TypeError):
            self._stop("does not name its release in the way known here")
        self._tokens = {}
        named = re.search(r'AnonymousCSRFToken\s*=\s*"([^"]+)"', self._script("OutSystems"))
        if not named:
            self._stop("does not show how a visitor without an account asks")
        self._visitor = named[1]

    def _script(self, name: str) -> str:
        path = f"/dr/scripts/{name}.js"
        if path not in self._scripts:
            self._stop(f"has no script {name} any more")
        return self._file(path + self._scripts[path])

    def _token(self, block: str, service: str) -> str:
        if service not in self._tokens:
            self._tokens |= dict(re.findall(r'"screenservices/dr/([\w/]+)", "([^"]+)"', self._script(f"dr.{block}.mvc")))
        if service not in self._tokens:
            self._stop(f"has no service {service.rpartition('/')[2]} any more")
        return self._tokens[service]

    def ask(self, block: str, action: str, *, screen: str = "", variables: dict[str, Any] | None = None, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
        """The data of one answer. `block` holds the service, `screen` is the page it stands on when that is another one."""
        if not self._version:
            self._start()
        service = f"{block.replace('.', '/')}/{action}"
        for attempt in range(2):
            question = {"versionInfo": {"moduleVersion": self._version, "apiVersion": self._token(block, service)}, "viewName": screen or block}
            question |= {"inputParameters": inputs} if inputs is not None else {}
            question |= {"screenData": {"variables": variables}, "clientVariables": {}} if variables is not None else {}
            status, body, headers, url = self.get(f"{ROOT}screenservices/dr/{service}", json_body=question, headers={"X-CSRFToken": self._visitor}, follow_redirects=False, check=_no_data)
            try:
                answer = json.loads(body)
                changed = any(answer["versionInfo"][k] for k in ("hasModuleVersionChanged", "hasApiVersionChanged"))
            except (ValueError, KeyError, TypeError):
                self._stop(f"answered {action} with HTTP {status} and no data")
            if changed and not attempt:  # a new release since we read the scripts
                self._start(fresh=True)
                continue
            break
        told = answer.get("exception")
        if status != 200 or changed or told or not isinstance(answer.get("data"), dict) or not answer["data"]:
            why = (told or {}).get("message") if isinstance(told, dict) else ""
            self._stop(f"could not answer {action}: {why or f'HTTP {status}, no data'}")
        self.last = (body, url, headers)
        return answer["data"]

    def _rows(self, data: dict[str, Any], *path: str) -> list[dict[str, Any]]:
        found: Any = data
        for step in (*path, "List"):
            found = found.get(step) if isinstance(found, dict) else None
        if not isinstance(found, list):
            self._stop(f"left out {path[-1]} in its answer")
        return found

    # -- the questions

    def address(self, eli: str) -> str:
        """Where a lasting address leads: the page of a consolidated text, or the front page when there is none."""
        data = self.ask("Legislacao_Conteudos.LinkELI", "ActionLinkEli", inputs={"ELI": eli})
        if not str(data.get("URL") or "").startswith(WEB):
            self._stop(f"did not say where {eli} leads")
        return data["URL"]

    def _law_variables(self, kind: str, key: str, day: str) -> dict[str, Any]:
        year, number = key.split("-")
        return {"Tipo": kind, "Key": key, "DiplomaFragId": number, "Ano": int(year), "DataSelecionada": day, "DataAux": day}

    def about(self, kind: str, key: str) -> dict[str, Any]:
        """What the site knows about a consolidated act. Its fields are empty when no such text is open to the public."""
        return self.ask(_LAW, "DataActionGetDiplomaFragByIdAndApplicationSetting", variables=self._law_variables(kind, key, NEVER))

    def provisions(self, kind: str, key: str, day: str, about: dict[str, Any]) -> list[dict[str, Any]]:
        """The whole act as it was *published* by a day (YYYY-MM-DD): a change that starts later is in it already."""
        law = about["ConsolidadaConteudoDetalhe"]["DiplomaLegis"]["Id"]
        variables = {**self._law_variables(kind, key, day), "DiplomaLegisId": law, "GetDiplomaFragByIdAndApplicationSetting": {**about, "DataFetchStatus": 1}}
        rows = self._rows(self.ask(_LAW, "DataActionGetData", variables=variables), "LegConsBase")
        if not rows:
            self._stop("sent a consolidated text without any provision")
        return rows

    def changes(self, key: str, law: str, day: str) -> list[dict[str, Any]]:
        """Every act that changed the law, with the provisions it changed and when each change starts."""
        variables = {"DiplomaLegisId": law, "DiplomaFragId": key.split("-")[1], "Data": day, "DataAux": day}
        return self._rows(self.ask("LegislacaoConsolidada.AlteracoesTimelineByDiplomaLegisId", "DataActionGetConsolidacaoByDiplomaFrag", screen=_LAW, variables=variables), "ModificacoesList")

    def wordings(self, key: str, law: str, version: str, day: str) -> list[dict[str, Any]]:
        """Every changed wording of the provision that one of them, `version`, belongs to. The first wording is not among them."""
        variables = {"DiplomaFragId": key.split("-")[1], "FragmentoVersaoId": version, "DiplomaLegisId": law, "DataSelecionada": day, "ShowRevogados": True}
        block = "LegislacaoConsolidada.DiplomaByFragmentoVersaoId"
        data = self.ask(block, "ScreenDataSetGetVersoesByFragmentoId", screen=_LAW, variables=variables, inputs={"StartIndex": 0, "MaxRecords": 200})
        return self._rows(data, "List")

    def analysis(self, kind: str, page: str, law: str) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
        """(what the editors say about the act, the acts that they list as changing it, whether that list is whole)."""
        variables = {"Associacao": "modificacoes", "Tipo": kind, "Key": page, "DiplomaLegisId": law, "ConteudoId": law}
        relation = self.ask(_ANALYSIS, "DataActionGetElementTypeAndApplicationSettings", variables=variables).get("TipoAssociacaoIdOut")
        about = self.ask(_ANALYSIS, "DataActionGetData", variables=variables).get("DetalheAJ")
        if not isinstance(about, dict) or str(about.get("Id")) != law or not about.get("Titulo"):
            self._stop("sent an empty analysis of the act")
        listed = self.ask(
            "AnaliseJuridica.WB_AnaliseJuridica_Associacoes", "DataActionFetchAssociacoes", screen=_ANALYSIS,
            variables={"TipoAssociacaoId": relation, "ConteudoId": law, "IsFrom": "AJ", "Tipo": "modificacoes", "Key": page},
        )
        rows = self._rows(listed, "InversasList")
        return about, rows, str(listed.get("CountInversas")) == str(len(rows))

    def published(self, kind: str, page: str) -> dict[str, Any]:
        """An act as it was published: "Titulo", "TextoFormatado", ..."""
        found = self.ask(_PAGE, "DataActionGetAllConteudoDetalheData", variables={"Tipo": kind, "Key": page, "ParteId": "0"}).get("DetalheConteudo")
        if not isinstance(found, dict) or str(found.get("Id")) != page.rpartition("-")[2]:
            self._stop(f"did not send the act {kind}/{page}")
        return found

    def search(self, words: str) -> list[dict[str, Any]]:
        """Acts with a consolidated text that hold the words, best first."""
        never = {k: NEVER for k in ("dataPublicacaoDe", "dataPublicacaoAte", "DataAssinaturaDe", "DataAssinaturaAte", "DataDistribuicaoDe", "DataDistribuicaoAte")}
        variables = {
            "FiltrosDePesquisa": {**never, "IsLegConsolidadaSelected": True}, "IsPesquisaSimples": True, "Texto": words, "PesquisaSimplesFiltro": words,
            "StartIndex": 0, "ResultadosPorPaginaId": 100, "MaxRecordsPerPage": 100, "ComRevogados": True, "ComRevogadosAux": True,
        }
        data = self.ask("Pesquisas.PesquisaResultado", "DataActionGetPesquisas", variables=variables)
        try:
            if data.get("HasErrorPesquisa"):
                raise ValueError
            found = json.loads(data["Resultado"])
            if found.get("timed_out"):
                raise ValueError
            return [hit["_source"] for hit in found["hits"]["hits"]]
        except (ValueError, KeyError, TypeError):
            self._stop("could not search")
            raise
