"""Find and download official laws, court decisions, treaties, open data, and trademark records.

Full texts are saved to --out (default: ./sources), and the last line printed for each file is its receipt: path, state, date, and whatever is not as usual (--json: the full record).
`text ... --article 5,7` also prints the words of these provisions, with their notes, and names the transitional and final ones.
Not sure which command to use? Run `fazan sources find "<country, court, or law number>"`.
"""
from __future__ import annotations

import argparse
from functools import cache, partial
import importlib
from pathlib import Path
import sys
import textwrap

from lxml import etree

from fazan import article, at_courts, boe, boe_applicable, const_courts, courts, de_courts, eba_qa, efta_court, es_sources, eu, eu_applicable, eu_extra, eu_links, fr_courts, fr_judicial, hudoc, icj, lei, nl_courts, open_data, run_cli, ted, trademark, treaty_status, uk_tribunals, un_law, us_cases, us_courts, us_data, us_docs, us_states
from fazan._http import EXIT_UPSTREAM, EXIT_USAGE, Call, call_command, die
from fazan.args import Parser
from fazan.act import COUNTRIES, REGIONS

_COURTS = ("hudoc", "icj", "efta-court", "courts", "const-courts", "at-courts", "de-courts", "fr-courts", "nl-courts", "uk-tribunals", "us-courts", "us-cases")
_REGIONS = ("at-states", "au-states", "ca-provinces", "ch-cantons", "ch-ge", "de-laender", "de-by")


def _grouped_help(ap: argparse.ArgumentParser, top: argparse._SubParsersAction) -> str:
    by_name = {c.dest: (c.help or "") for c in top._choices_actions}
    countries = [n for n in ("boe", "eu", *sorted(COUNTRIES)) if n in by_name]
    us_state = [n for n in ("us-states",) if n in by_name]
    regions = [n for n in _REGIONS if n in by_name]
    courts_list = [n for n in _COURTS if n in by_name]
    shown = set(countries) | set(us_state) | set(regions) | set(courts_list)
    other = [n for n in by_name if n not in shown]

    def section(title: str, names: list[str]) -> list[str]:
        out = [title]
        for name in names:
            help_ = by_name[name]
            out += textwrap.wrap(f"{name:<14}  {help_}" if help_ else name, 100, initial_indent="  ", subsequent_indent=" " * 18, break_on_hyphens=False)
        return out

    lines = [
        ap.format_usage().rstrip(),
        "",
        (ap.description or "").strip(),
        "",
        "options:",
        "  -h, --help      show this help message and exit",
        "",
        *section(f"Laws by country ({len(countries)}):", countries),
        "",
        *section("US states:", us_state),
        "",
        *section("Regions:", regions),
        "",
        *section("Courts and tribunals:", courts_list),
        "",
        *section("Other sources:", other),
        "",
    ]
    return "\n".join(lines)


@cache  # takes a tenth of a second, and one comparison can ask many times
def build_parser(kind: type[argparse.ArgumentParser] = Parser) -> argparse.ArgumentParser:
    ap = kind(prog="fazan law", description=__doc__)
    top = ap.add_subparsers(dest="source", required=True, metavar="SOURCE")

    # BOE
    boe_p = top.add_parser("boe", help="Spain BOE consolidated legislation & daily sumario")
    bs = boe_p.add_subparsers(dest="cmd", required=True)

    p = bs.add_parser("search", help="Search BOE consolidated legislation")
    p.add_argument("query")
    p.add_argument("--field", default="titulo", choices=["titulo", "texto"])
    p.add_argument("--raw", action="store_true", help="Pass BOE query_string syntax verbatim")
    p.add_argument("--from", dest="frm", metavar="YYYY-MM-DD", help="Publication date >= YYYY-MM-DD (or YYYYMMDD)")
    p.add_argument("--to", metavar="YYYY-MM-DD", help="Publication date <= YYYY-MM-DD (or YYYYMMDD)")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=boe.cmd_boe_search)

    p = bs.add_parser("text", help="Download BOE consolidated text (supports --as-of, --article, and diario fallback)")
    p.add_argument("id", help="BOE ID, e.g. BOE-A-2007-20555")
    p.add_argument("--as-of", help="Point-in-time date YYYY-MM-DD (or YYYYMMDD; selects version active on that date)")
    p.add_argument("--block", action="append", help="Block IDs (from `fazan law boe index`), comma-separated or with --block for each")
    p.add_argument("--article", help="Print these articles: numbers or exact titles, comma-separated (e.g. '10', '66 ter', '5,7,10')")
    p.add_argument("--all-versions", action="store_true", help="Every historical wording (not with --as-of)")
    p.add_argument("--out", default="./sources", help="Output directory (default: ./sources)")
    p.set_defaults(fn=boe.cmd_boe_text)

    p = bs.add_parser("index", help="List block IDs and update dates for a BOE act")
    p.add_argument("id")
    p.add_argument("--limit", type=int, default=200)
    p.set_defaults(fn=boe.cmd_boe_index)

    p = bs.add_parser("meta", help="Fetch BOE metadata or legal analysis JSON")
    p.add_argument("id")
    p.add_argument("--analysis", action="store_true", help="Fetch /analisis instead of /metadatos")
    p.add_argument("--out", help="Write JSON to directory instead of stdout")
    p.set_defaults(fn=boe.cmd_boe_meta)

    p = bs.add_parser("sumario", help="List items published in the BOE on a date")
    p.add_argument("date", help="Date YYYY-MM-DD (or YYYYMMDD)")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--more", action="store_true", help=f"go on after {boe.MAX_DAYS} different days in one case folder")
    p.set_defaults(fn=boe.cmd_boe_sumario)

    boe_applicable.add_parser(bs)

    # EU CELLAR
    eu_p = top.add_parser("eu", aliases=["cellar", "eurlex"], help="EU legislation, consolidated versions, and CJEU case law via CELLAR")
    es = eu_p.add_subparsers(dest="cmd", required=True)

    p = es.add_parser("search", help="Fast title search in CELLAR (legislation sector 3 or CJEU sector 6), or everything by one EU body")
    p.add_argument("query", nargs="?", default="", help="Words in the title; optional with --author")
    p.add_argument("--author", help="EU body code, e.g. EDPS, EUAA, FRA (find it with `fazan sources find`); searches every kind of document")
    p.add_argument("--lang", default="ENG", help="3-letter EU language code (ENG, SPA, FRA, DEU...)")
    p.add_argument("--sector", default="3", choices=["3", "6", "all"], help="3=legislation, 6=CJEU case law, all")
    p.add_argument("--acts", action="store_true", help="legislation without its corrigenda: acts in force first, and those that only change others last, instead of the newest first")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=eu.cmd_eu_search)

    p = es.add_parser("versions", help="List consolidated versions of a base EU CELEX act")
    p.add_argument("celex", help="Base CELEX, e.g. 32016R0679 or 32019L0771")
    p.add_argument("--as-of", help="Filter consolidated versions <= YYYY-MM-DD (or YYYYMMDD)")
    p.add_argument("--lang", default="ENG")
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(fn=eu.cmd_eu_versions)

    p = es.add_parser("text", help="Download EU act or CJEU ruling via CELLAR (XHTML->Markdown or PDF fallback)")
    p.add_argument("celex", help="CELEX ID (e.g. 32019L0771, 02016R0679-20160504, 62018CJ0311) or ECLI:EU:...")
    p.add_argument("--lang", default="ENG", help="3-letter language code (ENG, SPA, FRA...)")
    p.add_argument("--as-of", help="Resolve latest consolidated version <= YYYY-MM-DD (or YYYYMMDD)")
    p.add_argument("--article", help="Print these articles of the saved text: 5 or 5,17a (texts in ENG, SPA or FRA)")
    p.add_argument("--out", default="./sources")
    p.set_defaults(fn=eu.cmd_eu_text)

    eu_applicable.add_parser(es)
    eu_links.add_parsers(es)
    eu_extra.add_eu_parsers(es)

    # HUDOC
    hud = top.add_parser("hudoc", help="European Court of Human Rights (HUDOC) direct search & text")
    hs = hud.add_subparsers(dest="cmd", required=True)

    p = hs.add_parser("search", help="Search HUDOC judgments and decisions")
    p.add_argument("query", help='words, "a phrase", or the name of a case alone, such as "Big Brother Watch and Others v. the United Kingdom": cases of that name come first')
    p.add_argument("--lang", default="ENG", help="ENG, FRE, SPA, or ALL")
    p.add_argument("--respondent", help="Respondent state ISO3 code (e.g. ESP, FRA) or common country name; not with --site cpt or exec: put the country in the words")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--site", choices=sorted(hudoc.HUDOC_SITES), help="cpt = anti-torture committee; exec = how states carry out judgments; esc = European Social Charter")
    p.set_defaults(fn=hudoc.cmd_hudoc_search)

    p = hs.add_parser("text", help="Download a HUDOC document by itemid")
    p.add_argument("itemid", help="HUDOC itemid, e.g. 001-210077, or ECLI:CE:ECHR:...")
    p.add_argument("--out", default="./sources")
    p.add_argument("--site", choices=sorted(hudoc.HUDOC_SITES), help="Read from one of the side databases")
    p.set_defaults(fn=hudoc.cmd_hudoc_text)

    for code in COUNTRIES:
        importlib.import_module(f"fazan.{code}").add_parser(top)
    us_states.add_parser(top)
    for module in dict.fromkeys(r.module for r in REGIONS.values()):
        importlib.import_module(f"fazan.{module}").add_parser(top)
    es_sources.add_parser(top)
    un_law.add_parser(top)
    uk_tribunals.add_parser(top)
    de_courts.add_parser(top)
    at_courts.add_parser(top)
    fr_courts.add_parser(top)
    fr_judicial.add_parser(top)
    nl_courts.add_parser(top)
    const_courts.add_parser(top)
    courts.add_parser(top)
    efta_court.add_parser(top)
    eba_qa.add_parser(top)
    icj.add_parser(top)
    treaty_status.add_parser(top)
    lei.add_parser(top)
    ted.add_parser(top)
    us_data.add_parser(top)
    open_data.add_parser(top)
    us_docs.add_parser(top)
    us_cases.add_parser(top)
    us_courts.add_parser(top)
    trademark.add_parser(top)
    ap.format_help = lambda: _grouped_help(ap, top)  # type: ignore[method-assign]

    return ap


def _do(a: argparse.Namespace) -> None:
    try:
        a.fn(a)
    except etree.XMLSyntaxError as exc:
        die(f"the site answered with XML that cannot be read: {exc}", EXIT_UPSTREAM, tool="law")


class _Called(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # one more reason for the caller, instead of the usage on the screen
        die(message, EXIT_USAGE, tool="law")


def run(args: list[str], *, out: str | Path | None = None, parser: argparse.ArgumentParser | None = None, **how: bool) -> Call:
    """`fazan law ARGS` for another part of Fazan. The record of a saved file names these arguments, so that `recheck` can ask again, and not the folder."""
    return call_command(["law", *args], lambda: _do((parser or build_parser(_Called)).parse_args([*args, *(["--out", str(out)] if out else [])])), **how)


def _main() -> None:
    a = build_parser().parse_args()
    # Every place that can cut out one provision prints it, in one way. All wordings of --all-versions are only saved.
    if getattr(a, "cmd", "") == "text" and hasattr(a, "article") and not getattr(a, "all_versions", False):
        article.show(sys.argv[1:], a, partial(run, parser=build_parser(_Called)))
    else:
        _do(a)


def main() -> None:
    run_cli(_main)


if __name__ == "__main__":
    main()
