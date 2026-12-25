"""legalize - Find a law of another country by words of its title or by its number, in the open project legalize.

https://github.com/legalize-dev has one repository for each country, one file for each law and one commit for each change. The message of a
commit names the law, its number, a date and the official address. This module asks GitHub's search for these messages and never opens the
text of a law there. What it finds is a lead: `sources find` hands over the official address, and nothing is saved.
"""
from __future__ import annotations

import json
import re
from typing import Any

from fazan._http import EXIT_UPSTREAM, cached_get, die, info

TOOL = "sources"
SEARCH = "https://api.github.com/search/commits"
MAX_LAWS = 10
MAX_DAYS = 20
_FIELD = re.compile(r"^(Norm-Id|Source-Id|Source-Date|Fuente|Source): *(\S.*?) *$", re.M)


def _ask(country: str, query: str, **how: Any) -> tuple[list[dict[str, str]], int]:
    """(type, title and fields of each commit message that GitHub finds, how many there are)."""
    status, body, _, _ = cached_get(
        SEARCH,
        params={"q": f"repo:legalize-dev/legalize-{country} {query}", **how},
        headers={"Accept": "application/vnd.github+json"},
        ttl_s=86400,
        min_interval_s=6.0,  # GitHub allows ten searches a minute without sign-in
        tool=TOOL,
    )
    if status == 403:
        die("GitHub allows ten searches a minute without sign-in: wait a minute and ask again", EXIT_UPSTREAM, tool=TOOL)
    if status != 200:
        die(f"GitHub's search answered HTTP {status}", EXIT_UPSTREAM, tool=TOOL)
    answer = json.loads(body)
    if answer["incomplete_results"]:
        info("WARNING: GitHub stopped the search early: a law may be missing", tool=TOOL)
    found = []
    for item in answer["items"]:
        message = item["commit"]["message"]
        first = re.match(r"\[([\w-]+)\] *(.*)", message)
        if first:
            title = re.sub(r" +(?:— +(?:versión original|original version)(?: \d{4})?$|\(NOTE ?:.*)", "", first[2])  # Belgian titles carry long notes
            found.append({"type": first[1], "title": title, **dict(_FIELD.findall(message))})
    return found, answer["total_count"]


def _words(text: str) -> str:
    """Only the words. A colon or a leading hyphen, or AND, OR and NOT in capitals, are commands of GitHub's search."""
    return " ".join(re.findall(r"\w[\w./'’-]*", text)).lower()


def search(country: str, text: str) -> tuple[list[dict[str, Any]], int]:
    """(laws with their title, number and official address, how many there are). The one that was named also gets the changes the dataset lists."""
    asked = _words(text)
    if not asked:
        return [], 0
    # Each law has one [bootstrap] commit, its first, so a law with a hundred changes does not hide the others.
    found, total = _ask(country, f"bootstrap {asked}", per_page=50)
    laws = [
        {"title": m["title"], "number": m["Norm-Id"], "address": m.get("Fuente") or m.get("Source") or ""}
        for m in found
        if m["type"] == "bootstrap" and "Norm-Id" in m
    ]
    named = [law for law in laws if asked in (law["number"].lower(), _words(law["title"]))] or laws
    if len(named) == 1:
        number = named[0]["number"]
        found, _ = _ask(country, f'"Norm-Id: {number}"', sort="author-date", order="desc", per_page=50)
        days: dict[str, list[str]] = {}
        for m in found:
            if m["type"] != "bootstrap" and m.get("Norm-Id") == number and "Source-Date" in m:
                act = m.get("Source-Id", "no act named")
                days.setdefault(m["Source-Date"], []).append("an update of the dataset" if "-DAILY-" in act else act)
        # The Dutch data repeats all earlier acts on the day of each wording, so a day shows only a few.
        named[0]["changes"] = [f"{day} ({', '.join(by[:3])}{f' and {len(by) - 3} more' if len(by) > 3 else ''})" for day, by in sorted(days.items(), reverse=True)[:MAX_DAYS]]
    laws.sort(key=lambda law: ("changes" not in law, len(law["title"])))  # the words of a short title name the law itself, not one about it
    return laws[:MAX_LAWS], total
