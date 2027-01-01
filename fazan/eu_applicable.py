"""`fazan law eu applicable`: the wordings of an EU act, of the rules on its start and of its corrigenda, for `applicable`."""
from __future__ import annotations

import argparse
import contextlib
from concurrent.futures import ThreadPoolExecutor
import re
from typing import Any, Callable, Iterable

from fazan import _law, applicable, eu, eu_articles
from fazan._http import EXIT_USAGE, call_apart, die, with_ctx
from fazan.applicable import Comparison
from fazan.passages import FULL_TEXT, RULES, SECTION

MAX_PRINTED = 15000  # characters: a longer corrigendum is not printed, and a longer article comes after the others


def _eu_changing_acts(celex: str, first: str) -> list[dict[str, str]]:
    """Acts that repeal this one, and those that amend it from the first event on. An amendment of the three years
    before is marked `earlier`: it was in force, but may say that it applies later."""
    q = eu._SPARQL_PREFIXES + f"""SELECT DISTINCT ?c ?p ?entry WHERE {{
  ?w cdm:resource_legal_id_celex {eu._celex_literal(celex)} .
  VALUES ?p {{ cdm:resource_legal_repeals_resource_legal cdm:resource_legal_implicitly_repeals_resource_legal cdm:resource_legal_amends_resource_legal }}
  ?o ?p ?w ; cdm:resource_legal_id_celex ?c .
  OPTIONAL {{ ?o cdm:resource_legal_date_entry-into-force ?entry }}
}} LIMIT 500"""
    latest: dict[str, dict[str, str]] = {}
    for r in eu._cellar_sparql(q, ttl_s=_law.FRESH_S)[1]:
        if "R(" in r["c"]:
            continue
        old = latest.get(r["c"])
        if not old or r.get("entry", "") > old.get("entry", ""):
            latest[r["c"]] = r
    kept = []
    for _, r in sorted(latest.items()):
        entry = r.get("entry", "").replace("-", "")[:8]
        if "repeals" in r["p"] or not entry or entry > first:
            kept.append(r)
        elif int(entry) > int(first) - applicable.RECENT:
            kept.append({**r, "earlier": "yes"})
    return kept


def _rules_in(text: str, version: str, base: str, dated: str, lang: str, changing: bool) -> tuple[dict[str, str], list[str], list[str] | None]:
    """(the articles of `eu_articles.rule_articles`, numbers of those that only the English text has, those in English: None when that could not be read).

    The patterns know English best and articles have the same numbers in every language, so what is a rule there is one
    here."""
    found = eu_articles.rule_articles(text, changing=changing)
    english = eu._eu_text(version, base, dated, "ENG") if lang != "ENG" else None
    if english is None and lang != "ENG" and version != base and eu._eu_amended(base, dated) is False:
        english = eu._eu_text(base, base, "", "ENG")  # not amended by then: consolidated only for a corrigendum to other languages
    if not english:
        return found, [], [] if lang == "ENG" else None
    there = eu_articles.rule_articles(english, changing=changing)
    articles = eu_articles.own_articles(text) if changing else eu_articles.articles(text)
    named = eu_articles.in_english(articles, eu_articles.own_articles(english) if changing else eu_articles.articles(english))
    wanted = {*found, *(named[n] for n in there if n in named)}
    return {n: article for n, article in articles.items() if n in wanted}, [n for n in there if n not in named], list(there.values())


def _printed(version: str, number: str, article: str, when: str = "") -> str:
    """A rule as it is saved, always in full: what looks like an amendment can hold the sentence that decides."""
    mark = [when] if when else []
    if len(article) > MAX_PRINTED:
        mark.append(f"{len(article)} characters: search it for dates")
    return f"### {version} Article {number}{f' [{"; ".join(mark)}]' if mark else ''}\n{article}"


def _eu_rules(celex: str, lang: str, *, days: Iterable[str] = (), changing: bool = False) -> tuple[list[str], dict[str, bool], list[str]]:
    """(passages, gaps, the same rules in English): final provisions as they stand today, any different wording of them on each of the days, and corrigenda.

    A gap is True when a text could not be read, which leaves the comparison incomplete."""
    gaps: dict[str, bool] = {}
    versions = eu._eu_wordings(celex, lang)

    def read(iso: str) -> tuple[str | None, str, str]:
        """(text, number, date) of the version of that day, or of the nearest older one that can be read."""
        for version in eu._eu_versions_until(versions, iso):
            text = eu._eu_text(version["cons_celex"], celex, version["date"][:10], lang)
            if text is not None:
                return text, version["cons_celex"], version["date"][:10]
        return eu._eu_text(celex, celex, "", lang), celex, ""

    # CELLAR can list a first consolidation that only repeats the act: without amendments, the act itself says the same.
    today = _law._iso_date(_law._today8())
    wanted = (eu._eu_versions_until(versions, today) or [None])[0]
    text, shown, consolidated_on = read(today)
    if text is not None and shown != (wanted["cons_celex"] if wanted else "") and (consolidated_on or eu._eu_amended(celex, wanted["date"][:10] if wanted else "") is not False):
        gaps[
            f"the rules of {celex} are printed as {f'they stood in {shown}' if consolidated_on else 'first published'}; later amendments to them may be missing"
            + (f", because {wanted['cons_celex']} could not be read in {lang}" if wanted else "")
        ] = bool(wanted)
    if text is None:
        return [], {f"no readable {lang} text of {celex}; read its final provisions by hand": True}, []
    in_english: list[str] = []
    printed: dict[str, dict[str, str]] = {}

    def rules(words: str, version: str, dated: str) -> None:
        printed[version], lost, english = _rules_in(words, version, celex, dated, lang, changing)
        in_english.extend(english or [])
        if english is None:
            gaps[f"the English text of {version} could not be read: a rule that its {lang} words do not give away may be missing, look through its final articles"] = False
        if lost:
            gaps[f"Article {', '.join(lost)} of {version} says when it applies, but only its English text could be read: compare with --lang ENG"] = True

    rules(text, shown, consolidated_on)
    keep = [_printed(shown, number, article) for number, article in printed[shown].items()]
    # A later consolidation can have changed or removed the rule that governed on the day of an event.
    asked = {(wanted or {}).get("cons_celex", celex)}
    for iso in sorted({_law._iso_date(d) for d in days if d}):
        target = (eu._eu_versions_until(versions, iso) or [None])[0]
        name = target["cons_celex"] if target else celex
        if name in asked or not target and not consolidated_on:
            continue
        asked.add(name)
        old, old_shown, old_date = read(iso)
        if old is None:
            gaps[f"the rules of {celex} as they stood on {iso} ({name}) could not be read in {lang}"] = True
            continue
        older = old_shown != name and (old_date or eu._eu_amended(celex, target["date"][:10] if target else "") is not False)
        if older:
            gaps[
                f"historical transitional wording for {celex} as of {iso} ({name}) could not be read in {lang}; "
                f"showing older fallback {old_shown} ({old_date or 'as first published'}) instead"
            ] = True
        if old_shown in printed:
            continue
        label = "as first published" if target is None else f"earlier wording as of {iso}" if not older else f"older fallback wording ({old_date or old_shown}, NOT {iso})"
        rules(old, old_shown, old_date)
        for number, article in printed[old_shown].items():
            if not any(number in other and applicable.plain(article) == applicable.plain(other[number]) for v, other in printed.items() if v != old_shown):
                keep.append(_printed(old_shown, number, article, label))
    if not keep:
        gaps[f"no transitional or application article recognised in {celex}; read its final provisions by hand"] = False
    corrigenda = eu._eu_corrigenda(celex, consolidated_on, text)
    if corrigenda is None:
        gaps[f"the search for corrigenda to {celex} failed"] = False
    for c in corrigenda or []:
        if c["listed_in_text"] or (c["langs"] and lang not in c["langs"]):
            continue
        fixed = eu._eu_text(c["celex"], c["celex"], c["date"] or "", lang)
        if fixed is None:
            gaps[f"corrigendum {c['celex']} exists but its {lang} text could not be read"] = True
        elif len(fixed) > MAX_PRINTED:
            gaps[f"corrigendum {c['celex']} is long and not printed here: law eu text \"{c['celex']}\""] = False
        else:
            keep.append(eu.corrigendum_block(c, fixed))
    return sorted(keep, key=lambda text: len(text) > MAX_PRINTED), gaps, in_english


def _quietly(ask: Callable[[], object]) -> None:
    """Ask ahead of the need. A question that failed is asked again where it is needed, and told there if it fails again."""
    with call_apart(), contextlib.suppress(SystemExit):
        ask()


def _ask_together(celex: str, first: str) -> None:
    """Ask CELLAR's catalogue side by side what a comparison needs of every act. The answers wait in the cache, so one that came is not asked for
    again. On 1 January 2027 single questions took up to 69 seconds, and one after the other they held a comparison for minutes."""
    with ThreadPoolExecutor(4) as pool:
        for ask in (lambda: eu._eu_consolidated_versions(celex), lambda: eu._eu_act_status(celex, ""), lambda: _eu_changing_acts(celex, first), lambda: eu._eu_corrigenda(celex, "", "")):
            pool.submit(with_ctx(_quietly), ask)


def comparison(a: argparse.Namespace, days: dict[str, str]) -> Comparison:
    lang = a.lang.upper()
    celex = a.celex.strip()
    if lang not in eu_articles.LANGS:
        die(f"articles and dates are only recognised in {', '.join(eu_articles.LANGS)}, not in {lang}: compare in one of these, and read the other with `fazan law eu text`", EXIT_USAGE, tool=_law.TOOL)
    if not re.fullmatch(r"[234]\d{4}[A-Z]{1,2}\d{4}(\(\d+\))?", celex):
        die(f"{a.celex!r} is not the CELEX number of a published EU act, such as 32019L0771", EXIT_USAGE, tool=_law.TOOL)
    first = min(days.values())
    _ask_together(celex, first)
    versions = eu._eu_wordings(celex, lang)
    gaps: dict[str, bool] = {}  # True: a text could not be read
    notes: list[str] = []
    body: list[str] = []
    act_start = ""
    seen: dict[str, list[str]] = {}
    statuses: dict[str, str] = {}
    doubts: list[str] = []
    status_by_iso: dict[str, tuple[str, str, str]] = {}
    for name, day in sorted(days.items(), key=lambda kv: kv[1]):
        iso = _law._iso_date(day)
        if iso not in status_by_iso:
            status_by_iso[iso] = eu._eu_act_status(celex, iso)
        status, text, published = status_by_iso[iso]
        if not published:
            gaps[f"CELLAR gives no publication date for {celex}; check the number"] = False
        act_start = published.replace("-", "")
        statuses[name] = "not_published" if published and published > iso else status
        if statuses[name] != "in_force":
            notes.append(f"on {name} ({iso}): " + (f"{celex} was not published yet" if statuses[name] == "not_published" else text))
        until = eu._eu_versions_until(versions, iso)
        seen.setdefault(until[0]["cons_celex"] if until else celex, []).append(f"{day} ({name})")

    wordings: set[str] = set()
    for version, names in seen.items():
        dated = re.search(r"-(\d{8})$", version)
        text = eu._eu_text(version, celex, _law._iso_date(dated[1]) if dated else "", lang)
        if text is None and dated:
            if eu._eu_amended(celex, _law._iso_date(dated[1])) is not False:
                gaps[f"{version} has no readable {lang} text; the act as first published is compared instead, without later amendments"] = True
            version, dated = celex, None
            text = eu._eu_text(celex, celex, "", lang)
        page = eu._eu_page(version, celex, _law._iso_date(dated[1]), lang) if dated else None
        if page is not None and eu._eu_identity(version, celex, _law._iso_date(dated[1]), page) != "confirmed":
            doubts.append(f"the page of {version} does not say clearly that it is this version: look at its title and date")
        if text is None and not a.article:
            gaps[f"{version} has no readable {lang} text; read it by hand"] = True
        place = eu_articles.find_article(text or "", a.article) if a.article else None
        mixed = place is not None and not place.sure
        article = "\n".join((text or "").splitlines()[place.start : place.end]) if place and not mixed else None
        body += [f"{SECTION}{when}" for when in names]
        label = f"### {version}" + (f" Article {a.article}" if a.article else "") + (f" [consolidated {dated[1]}]" if dated else " [as first published]")
        if a.article and article is None:
            why = f"{version} also prints articles of another act, and which words are article {a.article} of this one is not certain" if mixed else f"Article {a.article} of {version} could not be read in {lang}"
            gaps[f"{why}; compare it by hand"] = True
        wordings.add(applicable.plain(article) if article else version)
        body += ["", label, article or f"{FULL_TEXT} \"{version}\" --lang {lang}", ""]

    changing = _eu_changing_acts(celex, first)
    newest = max((v["date"] for v in versions if v.get("date")), default="")
    for r in changing:
        if "amends" in r.get("p", "") and newest < r.get("entry", "")[:10] <= _law._iso_date(_law._today8()):
            gaps[f"{r['c']} amended this act on {r['entry'][:10]} and no consolidated text holds that yet: read it"] = False
    if not versions and (unmerged := eu._eu_amending(celex, _law._iso_date(max(days.values())))):
        gaps[f"CELLAR has no consolidated text of {celex}, so the wording shown is the first one, without what these acts changed: {', '.join(unmerged)}. Quote the act that made the change"] = True
    earlier = {r["c"]: r["entry"][:10].replace("-", "") for r in changing if r.get("earlier")}
    sources, rules = [], []
    starts, in_other_words = {}, {}
    rule_acts = [celex, *(r["c"] for r in changing)]
    if len(rule_acts) > 1:
        _quietly(lambda: eu._eu_ask_for_all(rule_acts[1:]))
        with ThreadPoolExecutor(min(4, len(rule_acts))) as pool:
            fetched_rules = list(pool.map(with_ctx(lambda act: (act, _eu_rules(act, lang, days=days.values(), changing=act != celex))), rule_acts))
    else:
        fetched_rules = [(act, _eu_rules(act, lang, days=days.values(), changing=act != celex)) for act in rule_acts]
    for act, (passages, problems, in_english) in fetched_rules:
        waits = applicable.starts_later(passages + in_english, first, earlier.get(act, act_start), "eu") if act == celex or act in earlier else False
        if act in earlier and not problems and not waits:
            notes.append(f"{act} amended this act on {_law._iso_date(earlier[act])}, before the first event; its own articles were read and none names a later date")
            continue
        gaps |= problems
        starts |= {act: earlier.get(act, act_start)} if act == celex or act in earlier else {}
        in_other_words |= {act: in_english}  # a date that the patterns miss in Spanish or French can stand in the English text
        sources.append({"id": act, "rules": len(passages)})
        rules += [f"## {act}", "", *(p + "\n" for p in passages)]
    return Comparison(
        act=celex,
        article=a.article,
        title=f"{celex}" + (f", Article {a.article}" if a.article else ""),
        body=[*body, RULES, "", *rules],
        act_status=statuses,
        differs=len(wordings) > 1,
        changing_acts=sources,
        gaps=gaps,
        source_url=eu.CELLAR_CELEX + celex,
        citation_url=eu._eurlex_url(celex, lang),
        notes=notes,
        doubts=doubts,
        act_starts=starts,
        unprinted=in_other_words,
        own={"lang": lang},
        # Its open points tell of a search that failed or a rule that was not recognised: "no rule found" would then say too much.
        any_gap_forbids_same=True,
    )


def add_parser(sub: Any) -> None:
    p = applicable.add_parser(sub, "Which EU act or version applied to a case, with repeals, transitional rules and corrigenda", comparison)
    p.add_argument("celex", help="CELEX of the act as published, e.g. 32019L0771")
    p.add_argument("--article", help="Compare this article only")
    p.add_argument("--lang", default="ENG")
