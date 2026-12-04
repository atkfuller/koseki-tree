"""Re-read the readings an age / date check found impossible, and correct them in a new run.

    python -m koseki.reread prepare <run_id> [--from runs/<translation_run>]   # needs tree/ built from it
    python -m koseki.reread apply <run_id>

`prepare` runs koseki.checks on tree/tree.json, groups the problems (a few per agent) and writes
runs/<run_id>/: problems/<unit>.json, tasks/<unit>.reread.md (pipeline/prompts/reread_v1.md),
base/ (the translations) and units.json. Each agent writes answers/<unit>.json. `apply` copies
the translations to pred/ and makes every change the agents found, re-deriving ISO dates,
order / sex and the English relationship (koseki.apply_verify); each changed page records the
changes in "date_checks". Build the tree from runs/<run_id> afterwards: problems still left are
flagged on the people involved.
"""
from __future__ import annotations

import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

from koseki.apply_verify import apply as apply_verdicts
from koseki.checks import check, issue_key
from koseki.preprocess import DATA, ROOT
from koseki.tree import DEFAULT_RUN, OUT as TREE_OUT
from koseki.views import VIEWS

PROMPT = ROOT / "pipeline" / "prompts" / "reread_v1.md"
PER_AGENT = 3


def prepare(run_id: str, translations: Path = DEFAULT_RUN, tree_dir: Path = TREE_OUT,
            skip: set[str] | None = None) -> Path:
    """`skip`: problems (koseki.checks.issue_key) already re-read in an earlier run."""
    run = DATA / "runs" / run_id
    if run.exists():
        raise SystemExit(f"{run} exists; pick a new run id")
    tree = json.loads((tree_dir / "tree.json").read_text())
    if tree.get("run") != translations.name:
        raise SystemExit(f"tree/ was built from {tree.get('run')}, not {translations.name}: build it first")
    records = {r["record_id"]: r for r in json.loads((tree_dir / "records.json").read_text())["records"]}
    issues = [i for i in check(tree, records) if issue_key(i) not in (skip or set())]
    for d in ("problems", "tasks", "answers", "base", "pred"):
        (run / d).mkdir(parents=True)
    for f in sorted((translations / "pred").glob("*.json")):
        shutil.copy(f, run / "base" / f.name)
    # problems that share a page go to the same agent, a few per agent
    units, cur = [], []
    for it in sorted(issues, key=lambda i: i["pages"]):
        if cur and (len(cur) >= PER_AGENT or not set(it["pages"]) & {p for c in cur for p in c["pages"]}) and len(cur) >= 1:
            units.append(cur)
            cur = []
        cur.append(it)
    if cur:
        units.append(cur)
    tpl = PROMPT.read_text()
    names = []
    for k, u in enumerate(units, 1):
        name = f"group{k:02d}"
        names.append(name)
        (run / "problems" / f"{name}.json").write_text(json.dumps(u, ensure_ascii=False, indent=1))
        task = (tpl.replace("{{UNIT}}", name).replace("{{ROOT}}", str(ROOT))
                .replace("{{PROBLEMS}}", str(run / "problems" / f"{name}.json"))
                .replace("{{BASE_DIR}}", str(run / "base")).replace("{{VIEWS_ROOT}}", str(VIEWS))
                .replace("{{OUT}}", str(run / "answers" / f"{name}.json")))
        assert "{{" not in task
        (run / "tasks" / f"{name}.reread.md").write_text(task)
    (run / "units.json").write_text(json.dumps(names))
    (run / "config.json").write_text(json.dumps({"reread": "reread_v1", "translations": str(translations)}))
    print(json.dumps({"run_dir": str(run), "problems": len(issues), "units": names}))
    return run


def apply(run_id: str) -> dict:
    run = DATA / "runs" / run_id
    by_page = defaultdict(list)
    n_changes = n_resolved = n_problems = 0
    for f in sorted((run / "answers").glob("*.json")):
        try:
            ans = json.loads(f.read_text())
        except json.JSONDecodeError:
            continue
        for pr in ans.get("problems", []):
            n_problems += 1
            n_resolved += bool(pr.get("resolved"))
            for c in pr.get("changes", []):
                page, cell = c["record"].split("#")
                choice = c["after_ja"] if c["key"] == "relationship_ja" else {"ja": c.get("after_ja"), "iso": c.get("after_iso")}
                by_page[page].append({"person_index": int(cell) - 1, "key": c["key"], "choice": choice,
                                      "confidence": c.get("confidence"), "evidence": c.get("evidence"),
                                      "problem": pr.get("id"), "explanation": pr.get("explanation")})
    for f in sorted((run / "base").glob("*.json")):
        pred = json.loads(f.read_text())
        if by_page.get(f.stem):
            history = pred.get("verification")
            pred, log = apply_verdicts(pred, by_page[f.stem])
            pred["date_checks"] = log
            n_changes += len(log)
            if history is None:
                pred.pop("verification", None)
            else:
                pred["verification"] = history  # keep the earlier stage's log
        (run / "pred" / f.name).write_text(json.dumps(pred, ensure_ascii=False, indent=1))
    out = {"problems": n_problems, "resolved": n_resolved, "readings_changed": n_changes, "pred": str(run / "pred")}
    print(json.dumps(out))
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["prepare"] and len(a) >= 2:
        prepare(a[1], Path(a[a.index("--from") + 1]) if "--from" in a else DEFAULT_RUN)
    elif a[:1] == ["apply"] and len(a) == 2:
        apply(a[1])
    else:
        print(__doc__)
        sys.exit(2)
