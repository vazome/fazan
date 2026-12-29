"""Programmatic scorer for evals/discovery_cases.md (zero human graders).

Checks per question:
  1. Every requested field matches the official ground truth (after strict format normalization).
  2. Official primary document ID matches.
  3. Quoted sentence appears verbatim (word-bounded) in the official primary text AND states the decisive fact.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fazan import quotes  # noqa: E402
from evals.score import official_text, quoted  # noqa: E402

KEY = json.loads((Path(os.getenv("FAZAN_EVAL_QUESTIONS") or ROOT / "evals") / "discovery_cases.json").read_text(encoding="utf-8"))
SET = hashlib.sha256(json.dumps([[k["q"], k["doc_ids"]] for k in KEY]).encode()).hexdigest()[:10]  # saved beside the scores: results of other questions are never taken for results of these


def key_of(saved_set: str | None, folder: str = "") -> list[dict]:
    """The key that the saved answers of a folder belong to. Those without a mark were given before questions of this set were replaced."""
    if saved_set == SET:
        return KEY
    old = json.loads((ROOT / "evals/question_base.json").read_text(encoding="utf-8"))["replaced"]["find"]
    old = {int(q): row["key"] for q, row in old.items() if row.get("only", folder) == folder}
    return [old.get(k["q"], k) for k in KEY]


def norm_val(name: str, val: object) -> str:
    s = " ".join(str(val or "").strip().split())
    if name in ("violation", "admissible"):
        return {"true": "yes", "false": "no"}.get(s.lower(), s.lower())
    if name == "vote":
        m = re.search(r"(\d+)\s*(?:to|[-–/:]|votes to)\s*(\d+)", s, re.I)
        return f"{m[1]}-{m[2]}" if m else s
    if name == "art7_annulled_subsections":
        return ",".join(sorted(re.findall(r"\d+", s), key=int))
    if name == "other_articles":
        nums = re.findall(r"\d+\s*\(\d+\)", s)
        return ",".join(sorted(re.sub(r"\s+", "", n) for n in nums)) if nums else re.sub(r"\s+", "", s)
    if name in ("proposal", "impact_assessment", "report_doc", "response_doc"):
        return re.sub(r"\s+", "", s).upper().removesuffix("FINAL")
    if name == "court_case":
        return re.sub(r"\s+", "", s).upper().replace("‑", "-").removeprefix("CASE")
    if name == "fine_eur":  # 300.000, 300,000 and 300 000 are one amount
        m = re.search(r"\d+", re.sub(r"(?<=\d)[.,\s](?=\d{3}(?!\d))", "", s))
        return m[0] if m else s
    if name in ("ep_id", "corrigendum_id"):
        u = re.sub(r"\s+", "", s).upper().replace("-FNL-COR", "-COR")  # Parliament's name for the file of the same corrigendum
        m = re.fullmatch(r"P(\d+)_TA\((\d{4})\)(\d{4})(?:[-/(]?COR(\d+)\)?)?", u)
        if m:
            return f"TA-{m[1]}-{m[2]}-{m[3]}" + (f"-COR{int(m[4]):02d}" if m[4] else "")
        return u
    if name == "neutral_citation":
        return re.sub(r"[\s\[\]()]", "", s).upper()
    if name == "appeal_number":
        m = re.search(r"(\d+)\s*/\s*(?:20)?(\d\d)\b", s)
        return f"{int(m[1])}/{m[2]}" if m else s
    if name == "resolution_id":
        m = re.search(r"([A-Z]{2,4})[-/](\d+)[-/](\d{4})", s, re.I)
        return f"{m[1].upper()}-{int(m[2]):05d}-{m[3]}" if m else s.upper()
    if name == "sanction_article":
        return re.sub(r"[^0-9a-z.]", "", s.lower()).strip(".")
    if name in ("meeting_number", "dogc_issue", "gdpr_article", "ecoi_id", "hours", "case_number"):
        m = re.search(r"\d+", s)
        return m[0] if m else s
    if name == "doc_ref":
        u = re.sub(r"\s+", "", s).upper()
        return re.sub(r"^(DH-DD\(\d{4}\)\d+)[EF]$", r"\1", u)
    if name in ("ngo_name", "ecli", "un_symbol", "expediente", "notice_number", "boe_id"):
        return re.sub(r"\s+", "", s).upper()
    return s.lower()


def norm_doc_id(val: object) -> str:
    return re.sub(r"\s+", " ", str(val or "").strip()).upper()


def doc_matches(got: object, allowed: list[str]) -> bool:
    u = norm_doc_id(got)
    if not u:
        return False
    compact = re.sub(r"\s+", "", u)
    for want in allowed:
        wc = re.sub(r"\s+", "", want.upper())
        if wc in compact or want.upper() in u:
            return True
    return False


def score(key: dict, answer: dict, texts: dict[tuple[str, ...], str]) -> dict:
    fields = answer.get("fields") if isinstance(answer.get("fields"), dict) else {}
    field_ok = all(norm_val(n, fields.get(n)) == norm_val(n, v) for n, v in key["fields"].items())
    bad_fields = {n: {"got": fields.get(n), "want": v} for n, v in key["fields"].items() if norm_val(n, fields.get(n)) != norm_val(n, v)}
    doc_ok = doc_matches(answer.get("doc_id"), key["doc_ids"])
    quote_ok = any(quoted(texts[tuple(cmd)], answer.get("quote"), key["must_say"]) for cmd in key["texts"]) or quoted(quotes.flat(key.get("pdf_says", "")), answer.get("quote"), key["must_say"])  # pdf_says: a sentence whose lines our text of the PDF puts in another order
    return {"q": key["q"], "fields": field_ok, "doc_id": doc_ok, "quote": quote_ok, "bad_fields": bad_fields}


def main() -> None:
    commands = sorted({tuple(c) for k in KEY for c in k["texts"]})
    with ThreadPoolExecutor(4) as pool:
        texts = dict(zip(commands, pool.map(official_text, commands)))
    for name in sys.argv[1:]:
        answers = {a["q"]: a for a in json.loads(Path(name).read_text(encoding="utf-8"))}
        rows = [score(k, answers.get(k["q"], {}), texts) for k in KEY]
        for row in rows:
            print(name, json.dumps(row, ensure_ascii=False))
        print(
            name,
            ", ".join(f"{part} {sum(r[part] for r in rows)}/{len(rows)}" for part in ("fields", "doc_id", "quote")),
            f"| all three {sum(r['fields'] and r['doc_id'] and r['quote'] for r in rows)}/{len(rows)}",
        )


if __name__ == "__main__":
    main()
