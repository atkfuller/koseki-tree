"""Score a run's predictions against the translator's ground truth.

    python -m koseki.score runs/<run_id>            # writes score.json + report.md in the run dir

Fields per ground-truth person (decision 2026-11-10: "per-field, all four"):
  name         romanised name (given + family), lenient: norm() equality, else the grader's verdict
  birth        ISO birth date, exact
  rel_order    birth order + sex ("3rd Daughter"), exact
  rel_parents  every parent given name the translator wrote appears among the predicted parents
  event:*      one per dated life-story event: same type and same ISO date

Accuracy = correct fields / (ground-truth fields + spurious predicted people).
Ground truth is scored as typed, errors included (decision 2026-11-10).

Name leniency: a mismatch that norm() can't resolve is looked up in eval/name_judgments.json,
keyed by "<predicted Japanese>|<normalised truth>". Unjudged pairs count as wrong and are
written to <run>/pending_judgments.json for the grader agent; re-score after grading.
"""
from __future__ import annotations

import difflib
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

from koseki.names import norm, split_name
from koseki.truth import DATA, ROOT, TruthPerson, truth_people

JUDGMENTS = DATA / "eval" / "name_judgments.json"
# Ground-truth fields an adjudicator confirmed wrong against the scan. They stay in the official
# accuracy (scored as typed); they are only left out of the diagnostic `accuracy_excl_label_errors`.
LABEL_ERRORS = DATA / "eval" / "label_errors.json"


def load_label_errors() -> set[tuple[str, int, str]]:
    if not LABEL_ERRORS.exists():
        return set()
    return {(e["page_id"], int(e["row"]), e["field"]) for e in json.loads(LABEL_ERRORS.read_text())
            if e.get("verdict") == "label_wrong"}
MATCH_THRESHOLD = 0.75


def load_judgments() -> dict:
    return json.loads(JUDGMENTS.read_text()) if JUDGMENTS.exists() else {}


class NameJudge:
    def __init__(self):
        self.cache = load_judgments()
        self.pending: dict[str, dict] = {}

    def ok(self, pred_en: str | None, pred_ja: str | None, truth_en: str, given_only: bool = False) -> bool:
        if given_only:
            p = split_name(pred_en)[0] if pred_en and len(norm(pred_en).split()) > 1 else norm(pred_en)
            t = norm(truth_en)
        else:
            p, t = norm(pred_en), norm(truth_en)
            # Single-token truth (a given name only) matches the predicted given name.
            if len(t.split()) == 1 and p:
                p = split_name(pred_en)[0]
        if p and p == t:
            return True
        if not pred_ja:
            return False
        key = f"{pred_ja}|{t}"
        if key in self.cache:
            return bool(self.cache[key]["valid"])
        self.pending[key] = {"name_ja": pred_ja, "truth_en": truth_en, "pred_en": pred_en}
        return False


def person_similarity(t: TruthPerson, p: dict) -> float:
    tn, pn = norm(t.name), norm(p.get("name_en"))
    sim = difflib.SequenceMatcher(None, tn, pn).ratio() if tn and pn else 0.0
    tg, pg = split_name(t.name)[0], split_name(p.get("name_en"))[0]
    if tg and tg == pg:
        sim = max(sim, 0.8)
    if t.birth_iso and t.birth_iso == p.get("birth_iso"):
        sim += 1.0
    return sim


def truth_fields(t: TruthPerson) -> list[str]:
    f = ["name"]
    if t.birth_iso:
        f.append("birth")
    if t.relationship:
        f += ["rel_order", "rel_parents"]
    f += [f"event:{e.type}" for e in t.events]
    return f


def score_person(t: TruthPerson, p: dict, judge: NameJudge) -> list[dict]:
    res = []

    def add(field, ok, truth, pred):
        res.append({"field": field, "ok": bool(ok), "truth": truth, "pred": pred})

    add("name", judge.ok(p.get("name_en"), p.get("name_ja"), t.name), t.name,
        f"{p.get('name_en')} ({p.get('name_ja')})")
    if t.birth_iso:
        add("birth", p.get("birth_iso") == t.birth_iso, t.birth_iso, p.get("birth_iso"))
    if t.relationship:
        r = t.relationship
        order_ok = (r.sex == p.get("sex")) and (r.order is None or r.order == p.get("order"))
        add("rel_order", order_ok, f"{r.order} {r.sex}", f"{p.get('order')} {p.get('sex')}")
        preds = [(p.get("father_en"), p.get("father_ja")), (p.get("mother_en"), p.get("mother_ja"))]
        parents_ok = all(any(judge.ok(en, ja, g, given_only=True) for en, ja in preds if en) for g in r.parents)
        add("rel_parents", parents_ok, " & ".join(r.parents), f"{p.get('father_en')} & {p.get('mother_en')}")
    pred_events = {(e.get("type"), e.get("date_iso")) for e in p.get("events") or []}
    for e in t.events:
        add(f"event:{e.type}", (e.type, e.date) in pred_events, f"{e.type} {e.date}",
            sorted((d for ty, d in pred_events if ty == e.type), key=lambda d: d or "") or None)
    return res


def score_page(page_id: str, pred: dict, judge: NameJudge, label_errors: set | None = None) -> dict:
    truth = truth_people(page_id)
    preds = [p for p in pred.get("people", []) if isinstance(p, dict)]
    pairs = []
    if truth and preds:
        sim = np.array([[person_similarity(t, p) for p in preds] for t in truth])
        rows, cols = linear_sum_assignment(-sim)
        pairs = [(r, c) for r, c in zip(rows, cols) if sim[r, c] >= MATCH_THRESHOLD]
    matched_t = {r: c for r, c in pairs}
    matched_p = set(matched_t.values())
    people = []
    for i, t in enumerate(truth):
        if i in matched_t:
            fields = score_person(t, preds[matched_t[i]], judge)
        else:
            fields = [{"field": f, "ok": False, "truth": t.name, "pred": None} for f in truth_fields(t)]
        for f in fields:
            if label_errors and (page_id, t.row, f["field"]) in label_errors:
                f["label_error"] = True
        people.append({"truth_name": t.name, "row": t.row, "matched": i in matched_t,
                       "pred_index": int(matched_t[i]) if i in matched_t else None, "fields": fields})
    spurious = [p.get("name_en") for j, p in enumerate(preds) if j not in matched_p]
    correct = sum(f["ok"] for pp in people for f in pp["fields"])
    total = sum(len(pp["fields"]) for pp in people)
    flagged = [f for pp in people for f in pp["fields"] if f.get("label_error")]
    return {"page_id": page_id, "correct": correct, "fields": total, "spurious": spurious,
            "label_error_fields": len(flagged), "label_error_correct": sum(f["ok"] for f in flagged),
            "accuracy": correct / (total + len(spurious)) if total + len(spurious) else 0.0, "people": people}


def score_run(run_dir: Path) -> dict:
    judge = NameJudge()
    label_errors = load_label_errors()
    pages = []
    for f in sorted((run_dir / "pred").glob("*.json")):
        try:
            pred = json.loads(f.read_text())
        except json.JSONDecodeError:
            pred = {"people": []}
        pages.append(score_page(f.stem, pred, judge, label_errors))
    by_field = defaultdict(lambda: [0, 0])
    by_family = defaultdict(lambda: [0, 0])
    by_split = defaultdict(lambda: [0, 0])
    from koseki.preprocess import pages as manifest_pages
    from koseki.run import DEV_PAGES
    split_of = {r["page_id"]: ("dev" if r["page_id"] in DEV_PAGES else r["split"]) for r in manifest_pages()}
    for pg in pages:
        fam = pg["page_id"].split("_")[0]
        by_family[fam][0] += pg["correct"]
        by_family[fam][1] += pg["fields"] + len(pg["spurious"])
        sp = split_of.get(pg["page_id"], "?")
        by_split[sp][0] += pg["correct"]
        by_split[sp][1] += pg["fields"] + len(pg["spurious"])
        for pp in pg["people"]:
            for f in pp["fields"]:
                key = f["field"].split(":")[0] if not f["field"].startswith("event") else "event"
                by_field[key][0] += f["ok"]
                by_field[key][1] += 1
        by_field["spurious_people"][1] += len(pg["spurious"])
    correct = sum(p["correct"] for p in pages)
    denom = sum(p["fields"] + len(p["spurious"]) for p in pages)
    le_fields = sum(p["label_error_fields"] for p in pages)
    le_correct = sum(p["label_error_correct"] for p in pages)
    adj_denom = denom - le_fields
    summary = {
        "run": run_dir.name, "pages": len(pages), "correct": correct, "denominator": denom,
        "accuracy": round(correct / denom, 4) if denom else 0.0,
        "accuracy_excl_label_errors": round((correct - le_correct) / adj_denom, 4) if adj_denom else 0.0,
        "label_error_fields_excluded": le_fields,
        "by_field": {k: {"correct": v[0], "total": v[1], "acc": round(v[0] / v[1], 4) if v[1] else None}
                     for k, v in by_field.items()},
        "by_family": {k: round(v[0] / v[1], 4) for k, v in by_family.items() if v[1]},
        "by_split": {k: {"correct": v[0], "denominator": v[1], "acc": round(v[0] / v[1], 4)}
                     for k, v in sorted(by_split.items()) if v[1]},
        "by_page": {p["page_id"]: round(p["accuracy"], 4) for p in pages},
        "pending_judgments": len(judge.pending),
    }
    (run_dir / "score.json").write_text(json.dumps({"summary": summary, "pages": pages}, ensure_ascii=False, indent=1))
    (run_dir / "pending_judgments.json").write_text(json.dumps(judge.pending, ensure_ascii=False, indent=1))
    write_report(run_dir, summary, pages)
    return summary


def write_report(run_dir: Path, s: dict, pages: list[dict]) -> None:
    L = [f"# Score: {s['run']}", "", f"**Accuracy {s['accuracy']:.1%}** ({s['correct']}/{s['denominator']}) "
         f"over {s['pages']} pages. Pending name judgments: {s['pending_judgments']}.", "",
         f"Diagnostic, excluding {s['label_error_fields_excluded']} adjudicated label-error fields: "
         f"{s['accuracy_excl_label_errors']:.1%}.", "",
         "By split: " + ", ".join(f"{k} {v['acc']:.1%} ({v['correct']}/{v['denominator']})" for k, v in s["by_split"].items()), "",
         "| field | correct | total | acc |", "|---|---:|---:|---:|"]
    for k, v in sorted(s["by_field"].items()):
        acc = "" if v["acc"] is None else f"{v['acc']:.1%}"
        L.append(f"| {k} | {v['correct']} | {v['total']} | {acc} |")
    L += ["", "| page | acc |", "|---|---:|"] + [f"| {k} | {v:.1%} |" for k, v in s["by_page"].items()]
    L += ["", "## Misses", ""]
    for pg in pages:
        miss = [(pp["truth_name"], f) for pp in pg["people"] for f in pp["fields"] if not f["ok"]]
        if not miss and not pg["spurious"]:
            continue
        L.append(f"### {pg['page_id']}")
        for name, f in miss:
            tag = " **[label error]**" if f.get("label_error") else ""
            L.append(f"- {name} · {f['field']}: truth `{f['truth']}` · pred `{f['pred']}`{tag}")
        for sp in pg["spurious"]:
            L.append(f"- spurious person: `{sp}`")
        L.append("")
    (run_dir / "report.md").write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    s = score_run(Path(sys.argv[1]))
    print(json.dumps({k: s[k] for k in ("run", "pages", "accuracy", "accuracy_excl_label_errors",
                                        "label_error_fields_excluded", "by_split", "by_field", "pending_judgments")},
                     indent=1))
