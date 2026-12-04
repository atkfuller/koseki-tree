"""One command for the whole pipeline: scans -> translations -> family tree.

    python -m koseki.pipeline run <name> [--pages <spec>] [--config pipeline/configs/pipeline.json]
                                         [--parallel 6] [--model <model>] [--dry-run]
    python -m koseki.pipeline update <name>     # read registers added since last time, rebuild tree/
    python -m koseki.pipeline cost <name>
    python -m koseki.pipeline init-library runs/<translations> [--mentions runs/<m>] [--judge runs/<j>]

Stages, each prepared by the existing code, run as Claude Code agents (`claude -p`, several at
a time), then applied:

  read      readers (+ synthesis, + optional check pass) per page        koseki.run
  bundle    cross-page reconciliation per register                       koseki.run (bundle)
  tree      family tree with the rules                                    koseki.tree
  mentions  people named only in the text, per register                  koseki.mentions
  checks    age / date checks; re-read impossible readings                koseki.checks / koseki.reread
  judge     AI judge for "same person?" questions; final tree             koseki.judge

Runs are named runs/<name>_<stage>. The tree goes to tree/ for a run on all pages, else to
runs/<name>_tree/. A task whose agent finished is not run again, so an
interrupted run resumes where it stopped. Every agent's reply, token use and cost are kept in
runs/<name>_<stage>/logs/ (`cost` adds them up). Agents may only read and write files and run
the project's own tools (.venv/bin/python).
"""
from __future__ import annotations

import json
import threading
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from koseki.preprocess import DATA, ROOT

RUNS = DATA / "runs"
DEFAULT_CONFIG = ROOT / "pipeline" / "configs" / "pipeline.json"
# KOSEKI_BUDGET_USD: stop starting new agents once this run has spent that much (agents already
# running finish, so a run can end a few dollars over). Rerunning the same command continues.
BUDGET = float(os.environ.get("KOSEKI_BUDGET_USD") or "inf")
_spent = [0.0]
_spent_lock = threading.Lock()
ALLOWED = ["Read", "Write", "Edit", "Glob", "Grep", "Bash(.venv/bin/python:*)", "Bash(ls:*)"]


# ---------------------------------------------------------------- running agents
def run_tasks(run_dir: Path, tasks: list[str], parallel: int = 6, model: str | None = None, dry: bool = False) -> list[dict]:
    """Run each task file as one headless Claude Code agent. Skips tasks already done."""
    logs = run_dir / "logs"
    logs.mkdir(exist_ok=True)

    def one(task: str) -> dict:
        log = logs / f"{Path(task).stem}.json"
        if log.exists() and json.loads(log.read_text()).get("ok"):
            return json.loads(log.read_text())
        with _spent_lock:
            if _spent[0] >= BUDGET:
                return {"task": task, "ok": False, "budget": True}
        prompt = (f"Read the task file {task} and carry it out exactly. It lists the only files you may open. "
                  f"Reply with the one-line summary it asks for.")
        cmd = ["claude", "-p", prompt, "--output-format", "json", "--allowedTools", *ALLOWED]
        if model:
            cmd += ["--model", model]
        if dry:
            return {"task": task, "ok": True, "dry_run": True, "cmd": cmd}
        t0 = time.time()
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=3 * 3600)
        try:
            out = json.loads(p.stdout)
        except json.JSONDecodeError:
            out = {"result": p.stdout[-2000:], "is_error": True}
        rec = {"task": task, "ok": p.returncode == 0 and not out.get("is_error"), "seconds": round(time.time() - t0),
               "reply": out.get("result"), "cost_usd": out.get("total_cost_usd"), "usage": out.get("usage"),
               "stderr": p.stderr[-2000:] if p.returncode else ""}
        log.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
        with _spent_lock:
            _spent[0] += rec["cost_usd"] or 0
        print(f"  {'done' if rec['ok'] else 'FAILED'} {Path(task).name} ({rec['seconds']}s): {str(rec['reply'])[:100]}", flush=True)
        return rec

    with ThreadPoolExecutor(max_workers=parallel) as ex:
        results = list(ex.map(one, tasks))
    if any(r.get("budget") for r in results):
        raise SystemExit(f"Spending cap reached (${_spent[0]:.2f} of ${BUDGET:.2f}): stopped before "
                         f"{sum(bool(r.get('budget')) for r in results)} task(s). Raise the cap and rerun to continue.")
    failed = [r["task"] for r in results if not r["ok"]]
    if failed:
        raise SystemExit(f"{len(failed)} task(s) failed in {run_dir.name}; rerun the same command to retry: {failed[:3]}")
    return results


def staged_tasks(run_dir: Path) -> list[list[str]]:
    """Task files grouped by stage, in order (stages.json from koseki.run, else every task)."""
    tasks = run_dir / "tasks"
    # a run's tasks are per unit: pages for reading, registers for the bundle stage (which also keeps
    # a pages.json, so units.json wins when both exist)
    names = {f.name for f in tasks.glob("*.md")}
    cands = [json.loads((run_dir / n).read_text()) for n in ("units.json", "pages.json") if (run_dir / n).exists()]
    units = next((u for u in cands if any(n.startswith(f"{x}.") or n == f"{x}.md" for x in u for n in names)),
                 cands[0] if cands else [])
    if (run_dir / "stages.json").exists():
        groups = json.loads((run_dir / "stages.json").read_text())
        groups = [g if isinstance(g, list) else [g] for g in groups]
        out = []
        for g in groups:
            files = [str(tasks / f"{u}{s}.md") for s in g for u in units if (tasks / f"{u}{s}.md").exists()]
            if files:
                out.append(files)
        if names and not out:  # never skip a stage silently
            raise SystemExit(f"{run_dir.name}: {len(names)} task file(s) but none matched its units; nothing would run")
        return out
    return [sorted(str(f) for f in tasks.glob("*.md"))]


# ---------------------------------------------------------------- the pipeline
def run(name: str, pages: str = "all", config: Path = DEFAULT_CONFIG, parallel: int = 6,
        model: str | None = None, dry: bool = False) -> None:
    from koseki import judge, mentions, reread
    from koseki import run as runmod
    from koseki import tree as treemod
    from koseki.preprocess import pages as all_pages
    cfg = json.loads(Path(config).read_text())
    ids = [r["page_id"] for r in all_pages() if r.get("kind", "koseki") == "koseki"] if pages == "all" else runmod.page_ids(pages)
    spec = ",".join(ids)
    cfg_dir = RUNS / f"{name}_configs"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    # the whole collection builds the real tree/; a run on some pages gets its own folder
    out = DATA / "tree" if pages == "all" else RUNS / f"{name}_tree"

    def stage(label, run_id, prepare):
        run_dir = RUNS / run_id
        print(f"[{label}] {run_id}", flush=True)
        if not run_dir.exists():
            prepare()
        for group in staged_tasks(run_dir):
            run_tasks(run_dir, group, parallel, model, dry)
        return run_dir

    # 1. read every page
    read_cfg = cfg_dir / "read.json"
    read_cfg.write_text(json.dumps({k: cfg[k] for k in ("readers", "synth", "verify", "hints", "views", "exemplars", "reference")
                                    if k in cfg}))
    stage("read", f"{name}_read", lambda: runmod.prepare(f"{name}_read", str(read_cfg), spec))
    if "bundle" not in cfg:
        print(f"read-only config: stopping after the read stage (score it with python -m koseki.score runs/{name}_read)")
        return
    # 2. cross-page reconciliation per register
    bundle_cfg = cfg_dir / "bundle.json"
    bundle_cfg.write_text(json.dumps({"bundle": cfg["bundle"], "base": f"{name}_read"}))
    translations = stage("bundle", f"{name}_bundle", lambda: runmod.prepare(f"{name}_bundle", str(bundle_cfg), spec))
    if dry:
        print("dry run: stopping after the first stages (later stages need the earlier results)")
        return
    # 3-4. tree with the rules, then the people named only in the text
    treemod.build(translations, out=out)
    ment = stage("mentions", f"{name}_mentions", lambda: mentions.prepare(f"{name}_mentions", translations, out))
    treemod.build(translations, ment, out=out)
    # 5. age / date checks; re-read what cannot be right
    checked = RUNS / f"{name}_checked"
    stage("checks", f"{name}_checked", lambda: reread.prepare(f"{name}_checked", translations, out))
    if not any((checked / "pred").glob("*.json")):
        reread.apply(f"{name}_checked")
    treemod.build(checked, ment, out=out)
    # 6. AI judge for "same person?", then the final tree
    jr = stage("judge", f"{name}_judge", lambda: judge.prepare(f"{name}_judge", out))
    treemod.build(checked, ment, judge=jr, out=out)
    print(f"tree: {out}/index.html")
    cost(name)


# ---------------------------------------------------------------- adding registers over time
LIBRARY = DATA / "library"  # everything finished so far; private (real names)
#   pred/<page_id>.json       final translation of every page read
#   mentions/{known,pred}/    people named in the text, per register (ids anchored per register)
#   judge/verdicts/*.json     the AI judge's answers to "same person?" questions
#   checked.json              age / date problems already re-read (not asked again)


def _lib_json(name: str, default):
    f = LIBRARY / name
    return json.loads(f.read_text()) if f.exists() else default


def update(name: str, config: Path = DEFAULT_CONFIG, parallel: int = 6, model: str | None = None) -> None:
    """Read the registers not read yet, add them to the library, and rebuild tree/ from everything.
    Only new work runs: pages already translated, registers already searched for mentions,
    problems already re-read and questions already judged are kept from earlier updates."""
    import shutil
    from koseki import judge, mentions, reread
    from koseki import run as runmod
    from koseki import tree as treemod
    from koseki.checks import check, issue_key
    from koseki.preprocess import pages as all_pages
    cfg = json.loads(Path(config).read_text())
    out = DATA / "tree"
    for d in ("pred", "mentions/known", "mentions/pred", "judge/verdicts"):
        (LIBRARY / d).mkdir(parents=True, exist_ok=True)
    done = {f.stem for f in (LIBRARY / "pred").glob("*.json")}
    new = [r["page_id"] for r in all_pages() if r["page_id"] not in done]
    regs_new = sorted({r["register_id"] for r in all_pages() if r["page_id"] in set(new)})
    print(f"{len(done)} pages in the library; {len(new)} new page(s) in {len(regs_new)} register(s)", flush=True)

    def stage(label, run_id, prepare):
        run_dir = RUNS / run_id
        print(f"[{label}] {run_id}", flush=True)
        if not run_dir.exists():
            prepare()
        for group in staged_tasks(run_dir):
            run_tasks(run_dir, group, parallel, model)
        return run_dir

    if new:
        spec = ",".join(new)
        cfg_dir = RUNS / f"{name}_configs"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        (cfg_dir / "read.json").write_text(json.dumps({k: cfg[k] for k in ("readers", "synth", "verify", "hints", "views", "exemplars") if k in cfg}))
        stage("read", f"{name}_read", lambda: runmod.prepare(f"{name}_read", str(cfg_dir / "read.json"), spec))
        (cfg_dir / "bundle.json").write_text(json.dumps({"bundle": cfg["bundle"], "base": f"{name}_read"}))
        b = stage("bundle", f"{name}_bundle", lambda: runmod.prepare(f"{name}_bundle", str(cfg_dir / "bundle.json"), spec))
        for f in (b / "pred").glob("*.json"):
            shutil.copy(f, LIBRARY / "pred" / f.name)
    ment = LIBRARY / "mentions"
    treemod.build(LIBRARY, ment, out=out)
    # people named in the text: registers not searched yet
    todo = {r["register_id"] for r in all_pages() if (LIBRARY / "pred" / f"{r['page_id']}.json").exists()} - \
        {f.stem for f in (ment / "pred").glob("*.json")}
    if todo:
        m = stage("mentions", f"{name}_mentions", lambda: mentions.prepare(f"{name}_mentions", LIBRARY, out, only=todo))
        for sub in ("known", "pred", "ids"):
            (ment / sub).mkdir(exist_ok=True)
            for f in (m / sub).glob("*.json"):
                shutil.copy(f, ment / sub / f.name)
        treemod.build(LIBRARY, ment, out=out)
    # age / date checks: problems not re-read yet
    seen = set(_lib_json("checked.json", []))
    tree = json.loads((out / "tree.json").read_text())
    recs = {r["record_id"]: r for r in json.loads((out / "records.json").read_text())["records"]}
    fresh = [i for i in check(tree, recs) if issue_key(i) not in seen]
    if fresh:
        c = stage("checks", f"{name}_checked", lambda: reread.prepare(f"{name}_checked", LIBRARY, out, skip=seen))
        if not any((c / "pred").glob("*.json")):
            reread.apply(f"{name}_checked")
        for f in (c / "pred").glob("*.json"):
            if json.loads(f.read_text()).get("date_checks"):
                shutil.copy(f, LIBRARY / "pred" / f.name)
        (LIBRARY / "checked.json").write_text(json.dumps(sorted(seen | {issue_key(i) for i in fresh}), indent=1))
        treemod.build(LIBRARY, ment, out=out)
    # "same person?" questions not judged yet
    judged = set(treemod.load_verdicts(LIBRARY / "judge"))
    questions = json.loads((out / "identity_questions.json").read_text())["questions"]
    if any(q["key"] not in judged for q in questions):
        j = stage("judge", f"{name}_judge", lambda: judge.prepare(f"{name}_judge", out, skip=judged))
        for f in (j / "verdicts").glob("*.json"):
            shutil.copy(f, LIBRARY / "judge" / "verdicts" / f"{name}_{f.name}")
    treemod.build(LIBRARY, ment, judge=LIBRARY / "judge", out=out)
    print(f"tree: {out}/index.html")
    cost(name)


def init_library(translations: Path, mentions_run: Path | None = None, judge_run: Path | None = None) -> None:
    """Start the library from runs already done (the first time only)."""
    import shutil
    from koseki import tree as treemod
    from koseki.checks import check, issue_key
    if (LIBRARY / "pred").exists() and any((LIBRARY / "pred").glob("*.json")):
        raise SystemExit(f"{LIBRARY} already has pages")
    for d in ("pred", "mentions/known", "mentions/pred", "judge/verdicts"):
        (LIBRARY / d).mkdir(parents=True, exist_ok=True)
    for f in (translations / "pred").glob("*.json"):
        shutil.copy(f, LIBRARY / "pred" / f.name)
    if mentions_run:
        # pin the ids each register's agent saw to anchors, as they were in that build
        recs = treemod.export_records(translations)
        shown = {x["id"]: x["anchor"] for x in treemod.resolve(recs)["people"] if x.get("anchor")}
        (LIBRARY / "mentions" / "ids").mkdir(exist_ok=True)
        for kf in (mentions_run / "known").glob("*.json"):
            known = json.loads(kf.read_text())
            for k in known:
                if not k.get("anchor") and shown.get(k["id"]):
                    k["anchor"] = shown[k["id"]]
            (LIBRARY / "mentions" / "known" / kf.name).write_text(json.dumps(known, ensure_ascii=False, indent=1))
            (LIBRARY / "mentions" / "ids" / kf.name).write_text(json.dumps(shown, ensure_ascii=False))
        for f in (mentions_run / "pred").glob("*.json"):
            shutil.copy(f, LIBRARY / "mentions" / "pred" / f.name)
    if judge_run:
        for f in (judge_run / "verdicts").glob("*.json"):
            shutil.copy(f, LIBRARY / "judge" / "verdicts" / f"{judge_run.name}_{f.name}")
    treemod.build(LIBRARY, LIBRARY / "mentions", judge=LIBRARY / "judge")
    if translations.name.endswith("_checked") or (translations / "answers").exists():
        tree = json.loads((treemod.OUT / "tree.json").read_text())
        recs = {r["record_id"]: r for r in json.loads((treemod.OUT / "records.json").read_text())["records"]}
        (LIBRARY / "checked.json").write_text(json.dumps(sorted(issue_key(i) for i in check(tree, recs)), indent=1))
    print(json.dumps({"library": str(LIBRARY), "pages": len(list((LIBRARY / "pred").glob("*.json")))}))


def cost(name: str) -> dict:
    out = {}
    for d in sorted(RUNS.glob(f"{name}_*")):
        recs = [json.loads(f.read_text()) for f in (d / "logs").glob("*.json")] if (d / "logs").exists() else []
        if recs:
            out[d.name] = {"agents": len(recs), "cost_usd": round(sum(r.get("cost_usd") or 0 for r in recs), 2),
                           "minutes": round(sum(r.get("seconds") or 0 for r in recs) / 60, 1)}
    print(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    opt = lambda flag, default=None: a[a.index(flag) + 1] if flag in a else default  # noqa: E731
    if a[:1] == ["run"] and len(a) >= 2:
        run(a[1], opt("--pages", "all"), Path(opt("--config", DEFAULT_CONFIG)), int(opt("--parallel", 6)),
            opt("--model"), "--dry-run" in a)
    elif a[:1] == ["update"] and len(a) >= 2:
        update(a[1], Path(opt("--config", DEFAULT_CONFIG)), int(opt("--parallel", 6)), opt("--model"))
    elif a[:1] == ["init-library"] and len(a) >= 2:
        init_library(ROOT / a[1], ROOT / opt("--mentions") if opt("--mentions") else None,
                     ROOT / opt("--judge") if opt("--judge") else None)
    elif a[:1] == ["cost"] and len(a) == 2:
        cost(a[1])
    else:
        print(__doc__)
        sys.exit(2)
