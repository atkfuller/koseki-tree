"""AI judge for the "same person?" questions the tree builder asks.

    python -m koseki.judge prepare <run_id>      # from tree/identity_questions.json (build the tree first)
    python -m koseki.judge score <run_id>        # agreement with a person's past answers

Each agent answers a batch of questions (pipeline/prompts/judge_v1.md). It sees both sides laid
out (names, dates, parents, spouses, children, pages, life story), can zoom into the register
scans, and gets a casebook of a family historian's past answers and notes
(labels/identity_labels.jsonl) as worked examples. An agent never sees the answer to a question
in its own batch, so `score` is an honest test of how often it agrees with that person.
Verdicts go to runs/<run_id>/verdicts/; `python -m koseki.tree build ... --judge runs/<run_id>`
follows them (a person's own answers, if given, still win), and puts the judge's reasoning on
everyone in a medium- or low-confidence verdict.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from koseki.preprocess import DATA, ROOT
from koseki.tree import OUT as TREE_OUT
from koseki.views import VIEWS

PROMPT = ROOT / "pipeline" / "prompts" / "judge_v1.md"
LABELS = DATA / "labels" / "identity_labels.jsonl"
PER_AGENT = 5


def load_labels() -> dict:
    if not LABELS.exists():
        return {}
    out = {}
    for line in LABELS.read_text().splitlines():
        if line.strip():
            l = json.loads(line)
            if l.get("decision") in ("same", "different"):
                out[l["key"]] = l
    return out


def _blind(q: dict) -> dict:
    """What the judge may see: the question and both sides, not any earlier decision."""
    return {k: q[k] for k in ("key", "kind", "question", "why", "a", "b")}


def prepare(run_id: str, tree_dir: Path = TREE_OUT, skip: set[str] | None = None) -> Path:
    """`skip`: question keys already judged in an earlier run."""
    run = DATA / "runs" / run_id
    if run.exists():
        raise SystemExit(f"{run} exists; pick a new run id")
    for d in ("questions", "casebook", "tasks", "verdicts"):
        (run / d).mkdir(parents=True)
    data = json.loads((tree_dir / "identity_questions.json").read_text())
    questions = [q for q in data["questions"] if q["key"] not in (skip or set())]
    by_key = {q["key"]: q for q in data["questions"]}
    labels = load_labels()
    tpl = PROMPT.read_text()
    units = []
    for k in range(0, len(questions), PER_AGENT):
        batch = questions[k:k + PER_AGENT]
        name = f"batch{k // PER_AGENT + 1:02d}"
        units.append(name)
        mine = {q["key"] for q in batch}
        casebook = [{"question": l.get("question") or by_key.get(key, {}).get("question"), "answer": l["decision"],
                     "note": l.get("note") or "", **({"a": by_key[key]["a"], "b": by_key[key]["b"]} if key in by_key else {})}
                    for key, l in labels.items() if key not in mine]
        (run / "questions" / f"{name}.json").write_text(json.dumps([_blind(q) for q in batch], ensure_ascii=False, indent=1))
        (run / "casebook" / f"{name}.json").write_text(json.dumps(casebook, ensure_ascii=False, indent=1))
        task = (tpl.replace("{{UNIT}}", name).replace("{{ROOT}}", str(ROOT))
                .replace("{{QUESTIONS}}", str(run / "questions" / f"{name}.json"))
                .replace("{{CASEBOOK}}", str(run / "casebook" / f"{name}.json"))
                .replace("{{VIEWS_ROOT}}", str(VIEWS)).replace("{{OUT}}", str(run / "verdicts" / f"{name}.json")))
        assert "{{" not in task
        (run / "tasks" / f"{name}.judge.md").write_text(task)
    (run / "units.json").write_text(json.dumps(units))
    (run / "config.json").write_text(json.dumps({"judge": "judge_v1", "tree_run": data.get("run"),
                                                 "questions": len(questions), "casebook": len(labels)}))
    print(json.dumps({"run_dir": str(run), "questions": len(questions), "units": units, "casebook": len(labels)}))
    return run


def score(run_id: str) -> dict:
    from koseki.tree import load_verdicts
    verdicts = load_verdicts(DATA / "runs" / run_id)
    labels = load_labels()
    both = [k for k in verdicts if k in labels]
    agree = [k for k in both if verdicts[k]["decision"] == labels[k]["decision"]]
    by_conf = Counter((verdicts[k].get("confidence"), verdicts[k]["decision"] == labels[k]["decision"]) for k in both)
    out = {"verdicts": len(verdicts), "with_your_answer": len(both), "agrees_with_you": len(agree),
           "by_confidence": {f"{c}/{'agree' if a else 'disagree'}": n for (c, a), n in sorted(by_conf.items())},
           "disagreements": [{"question": verdicts[k].get("question"), "you": labels[k]["decision"],
                              "judge": verdicts[k]["decision"], "confidence": verdicts[k].get("confidence"),
                              "reasoning": verdicts[k].get("reasoning")} for k in both if k not in agree]}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["prepare"] and len(a) == 2:
        prepare(a[1])
    elif a[:1] == ["score"] and len(a) == 2:
        score(a[1])
    else:
        print(__doc__)
        sys.exit(2)
