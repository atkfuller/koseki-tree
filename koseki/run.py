"""Prepare an LLM-stage run: render one task file per page from a prompt template + config.

    python -m koseki.run prepare <run_id> <config.json> <pages>

<pages> is "dev", "train", "test", or a comma-separated list of page ids.
Creates runs/<run_id>/ with config.json, tasks/<page_id>.md, exemplars/, pred/.
The reader agents (Claude Code subagents, decision 2026-11-10) each follow one task file and
write pred/<page_id>.json; `python -m koseki.score runs/<run_id>` scores the run.

Config keys (pipeline/configs/*.json):
  prompt       template name in pipeline/prompts/ (e.g. "reader_v1")
  hints        list of OCR hint sets, e.g. ["yomitoku-decolor_x2", "paddle-decolor_x2"]; [] = none
  views        which images to list: any of "full", "color", "quadrants"
  reference    optional handwriting reference sheet (e.g. "pipeline/reference/dates.md"): period
               handwriting with checked readings, listed for the readers and the synthesis agent
  exemplars    number of worked examples from other registers (0-3), or "invented" for the one
               invented example page (pipeline/examples/), which needs no translated pages
  repair       optional repair-stage template (e.g. "repair_v1"): the reader then writes
               draft/<page_id>.json and a repair agent writes pred/<page_id>.json
  synth        synthesis-only run (e.g. "synth_v1") over existing runs' predictions:
  drafts_from  ["it01_reader_v1", ...]: their pred/<page_id>.json are copied to
               drafts/<run>/<page_id>.json and one synthesis agent per page writes pred/.
               No reader stage runs ("prompt" is ignored).

The workflow runs, per page, the task files tasks/<page_id><suffix>.md for each suffix in
stages.json, in order (["" ] reader only; ["", ".repair"]; [".synth"]).
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from koseki.preprocess import DATA, ROOT, pages
from koseki.truth import load_page, truth_people

RUNS = DATA / "runs"
PROMPTS = ROOT / "pipeline" / "prompts"
HINTS = DATA / "cache" / "hints"
from koseki.views import VIEWS  # noqa: E402  (source-dependent: views_hires by default)

# Hill-climbing set: train pages only, every family, handwritten old and new, one typed page.
DEV_PAGES = [
    "kaneko_riichi_1-1", "kaneko_riichi_1-5", "takagi-maternal_kunigoro_1", "takagi-paternal_kiyota_1-1",
    "takagi-paternal_kiyota_3-1", "takagi-paternal_koichi_1-2", "yano_heiichi_1-1", "yano_heiichi_1-4",
]
# Worked-example pool (train). For each target page, the first ones from a different register are used.
INVENTED_EXAMPLE = ROOT / "pipeline" / "examples" / "invented_page.json"
EXEMPLAR_POOL = ["yano_heiichi_1-2", "takagi-paternal_koichi_1-1", "kaneko_riichi_1-3",
                 "takagi-maternal_kiyota_1", "takagi-paternal_kiyota_2-1"]


def page_ids(spec: str) -> list[str]:
    if spec == "dev":
        return list(DEV_PAGES)
    if spec in ("train", "test"):
        return [r["page_id"] for r in pages(spec)]
    return [p.strip() for p in spec.split(",") if p.strip()]


def register_of(page_id: str) -> str:
    return next(r["register_id"] for r in pages() if r["page_id"] == page_id)


def exemplar_answer(page_id: str) -> dict:
    """The translator's answer for a training page, in the output schema's English fields."""
    rec = load_page(page_id)
    people = []
    for t in truth_people(page_id):
        r = t.relationship
        people.append({
            "name_en": t.name, "birth_iso": t.birth_iso,
            "order": r.order if r else None, "sex": r.sex if r else None,
            "father_en": (r.parents[0] if r and r.parents else None),
            "mother_en": (r.parents[1] if r and len(r.parents) > 1 else None),
            "relationship_en": t.relationship_text,
            "events": [{"type": e.type, "date_iso": e.date, "spouse_en": e.spouse} for e in t.events],
            "life_story_en": t.life_story,
        })
    return {"page_id": page_id, "head_of_household_en": rec.get("head_of_household"),
            "address_en": rec.get("address"), "people": people}


def exemplar_mode(cfg: dict):
    """Worked examples come from translated pages when this project has them (the workbook
    dataset); without any (a new user's scans only) the invented example page is used."""
    from koseki.preprocess import DATASET
    if cfg.get("exemplars") != "invented" and not (DATASET / "manifest.csv").exists():
        return "invented"
    return cfg.get("exemplars", 0)


def render_task(template: str, page_id: str, cfg: dict, run_dir: Path) -> str:
    v = VIEWS / page_id
    view_lines = []
    if "full" in cfg["views"]:
        view_lines.append(f"- `{v / 'full.png'}`: the whole page, decoloured (security-paper background removed).")
    if "color" in cfg["views"]:
        view_lines.append(f"- `{v / 'color.jpg'}`: the original colour scan (stamps and X marks are clearer).")
    if "quadrants" in cfg["views"]:
        view_lines.append(
            f"- `{v / 'q_tr.png'}`, `{v / 'q_tl.png'}`, `{v / 'q_br.png'}`, `{v / 'q_bl.png'}`: the top-right, "
            "top-left, bottom-right and bottom-left quadrants, decoloured (12% overlap), larger than the "
            "full view. Use them and the zoom tool for the body text.")
    view_lines += _reference_lines(cfg)
    hint_lines = []
    for h in cfg["hints"]:
        f = HINTS / h / f"{page_id}.txt"
        if f.exists():
            hint_lines.append(f"- `{f}`")
    hints = "\n".join(hint_lines) if hint_lines else "- (none for this run)"

    ex_lines = []
    reg = register_of(page_id)
    if exemplar_mode(cfg) == "invented":
        # no translated pages needed: one invented page (no image) shows the conventions
        ex_lines.append(f"- `{INVENTED_EXAMPLE}`: an invented page (not a real register; no image), written the "
                        "way the reference translator writes.")
    chosen = [] if exemplar_mode(cfg) == "invented" else \
        [e for e in EXEMPLAR_POOL if register_of(e) != reg and e != page_id][: cfg["exemplars"]]
    for e in chosen:
        ans = run_dir / "exemplars" / f"{e}.json"
        ex_lines.append(f"- Page image `{VIEWS / e / 'full.png'}` (zoomed quadrants `{VIEWS / e}/q_*.png`); "
                        f"the reference translator's answer `{ans}`.")
    exemplars = "\n".join(ex_lines) if ex_lines else "- (none for this run)"
    return (template.replace("{{PAGE_ID}}", page_id).replace("{{VIEWS}}", "\n".join(view_lines))
            .replace("{{HINTS}}", hints).replace("{{EXEMPLARS}}", exemplars)
            .replace("{{OUTPUT}}", str(run_dir / "pred" / f"{page_id}.json"))
            .replace("{{GRID}}", str(VIEWS / page_id / "full_grid.png"))
            .replace("{{ROOT}}", str(ROOT)))


def _reference_lines(cfg: dict, indent: str = "") -> list[str]:
    ref = cfg.get("reference")
    if not ref:
        return []
    sheets = ", ".join(f"`{p}`" for p in sorted((ROOT / ref).parent.glob("sheet_*.png")))
    return [f"{indent}- `{ROOT / ref}` and its images {sheets}: a handwriting reference (date lines from other "
            "documents of the same period, not this register) with the correct reading of each sample. Read "
            "them before you settle any numeral you are unsure of, and compare the glyph on this page with "
            "the samples."]


def _hints_block(cfg: dict, page_id: str) -> str:
    lines = [f"  - `{HINTS / h / f'{page_id}.txt'}`" for h in cfg["hints"] if (HINTS / h / f"{page_id}.txt").exists()]
    return "\n".join(lines + _reference_lines(cfg, "  ")) or "  - (none)"


def render_synth(run_dir: Path, cfg: dict, page_id: str) -> str:
    """Synthesis task over earlier runs' predictions and/or this run's own draft ("@self")."""
    paths = []
    for src in cfg["drafts_from"]:
        if src == "@self":  # this run's reader stage writes draft/<page>.json first
            paths.append(run_dir / "draft" / f"{page_id}.json")
            continue
        f = RUNS / src / "pred" / f"{page_id}.json"
        if not f.exists():
            raise SystemExit(f"missing draft {f}")
        dst = run_dir / "drafts" / src / f"{page_id}.json"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(f.read_bytes())
        paths.append(dst)
    tpl = (PROMPTS / f"{cfg['synth']}.md").read_text()
    return (tpl.replace("{{PAGE_ID}}", page_id).replace("{{ROOT}}", str(ROOT))
            .replace("{{DRAFTS}}", ", ".join(f"`{p}` (D{k + 1})" for k, p in enumerate(paths)))
            .replace("{{DRAFT_ARGS}}", " ".join(str(p) for p in paths))
            .replace("{{OUTPUT}}", str(run_dir / "pred" / f"{page_id}.json"))
            .replace("{{VIEWS_DIR}}", str(VIEWS / page_id)).replace("{{HINTS}}", _hints_block(cfg, page_id)))


def render_repair(run_dir: Path, cfg: dict, page_id: str) -> str:
    tpl = (PROMPTS / f"{cfg['repair']}.md").read_text()
    return (tpl.replace("{{PAGE_ID}}", page_id).replace("{{ROOT}}", str(ROOT))
            .replace("{{DRAFT}}", str(run_dir / "draft" / f"{page_id}.json"))
            .replace("{{OUTPUT}}", str(run_dir / "pred" / f"{page_id}.json"))
            .replace("{{VIEWS_DIR}}", str(VIEWS / page_id)).replace("{{HINTS}}", _hints_block(cfg, page_id)))


def prepare_verify(run_dir: Path, cfg: dict, ids: list[str]) -> list[str]:
    """Blind forced-choice verification of a base run's predictions (koseki.candidates)."""
    from koseki.candidates import build
    tpl = (PROMPTS / f"{cfg['verify']}.md").read_text()
    for d in ("base", "checks", "verdicts"):
        (run_dir / d).mkdir()
    for i in ids:
        base = RUNS / cfg["base"] / "pred" / f"{i}.json"
        (run_dir / "base" / f"{i}.json").write_bytes(base.read_bytes())
        drafts = []
        for src in cfg.get("drafts_from", []):
            f = RUNS / src
            if f.is_file() or not f.exists():
                continue
            for cand in (f / "pred" / f"{i}.json", f / "draft" / f"{i}.json"):
                if cand.exists():
                    drafts.append(json.loads(cand.read_text()))
        checks = build(json.loads(base.read_text()), drafts)
        (run_dir / "checks" / f"{i}.json").write_text(json.dumps(checks, ensure_ascii=False, indent=1))
        task = (tpl.replace("{{PAGE_ID}}", i).replace("{{ROOT}}", str(ROOT))
                .replace("{{CHECKS}}", str(run_dir / "checks" / f"{i}.json"))
                .replace("{{VIEWS_DIR}}", str(VIEWS / i))
                .replace("{{BASE}}", str(run_dir / "base" / f"{i}.json"))
                .replace("{{OUTPUT_VERDICTS}}", str(run_dir / "verdicts" / f"{i}.json"))
                .replace("{{OUTPUT}}", str(run_dir / "pred" / f"{i}.json")))
        (run_dir / "tasks" / f"{i}.verify.md").write_text(task)
    return [".verify"]


def prepare_full(run_dir: Path, cfg: dict, ids: list[str]) -> list:
    """Full per-page pipeline: N independent readers (in parallel) -> synthesis [-> blind verification].
    Stage groups: [[".r1", ".r2", ...], [".synth"], [".verify"]]. With "verify": null the check pass
    is skipped and the synthesis writes pred/ directly (on the 42 pages it did not help: docs/hillclimb.md)."""
    (run_dir / "exemplars").mkdir()
    if exemplar_mode(cfg) != "invented":
        for e in EXEMPLAR_POOL:
            (run_dir / "exemplars" / f"{e}.json").write_text(json.dumps(exemplar_answer(e), ensure_ascii=False, indent=1))
    for d in ("synth", "checks", "verdicts"):
        (run_dir / d).mkdir()
    readers = cfg["readers"]
    for k in range(len(readers)):
        (run_dir / "draft" / f"r{k + 1}").mkdir(parents=True)
    synth_tpl = (PROMPTS / f"{cfg['synth']}.md").read_text()
    verify_tpl = (PROMPTS / f"{cfg['verify']}.md").read_text() if cfg.get("verify") else None
    for i in ids:
        drafts = [run_dir / "draft" / f"r{k + 1}" / f"{i}.json" for k in range(len(readers))]
        for k, prompt in enumerate(readers):
            task = render_task((PROMPTS / f"{prompt}.md").read_text(), i, cfg, run_dir)
            task = task.replace(str(run_dir / "pred" / f"{i}.json"), str(drafts[k]))
            (run_dir / "tasks" / f"{i}.r{k + 1}.md").write_text(task)
        synth = (synth_tpl.replace("{{PAGE_ID}}", i).replace("{{ROOT}}", str(ROOT))
                 .replace("{{DRAFTS}}", ", ".join(f"`{p}` (D{k + 1})" for k, p in enumerate(drafts)))
                 .replace("{{DRAFT_ARGS}}", " ".join(str(p) for p in drafts))
                 .replace("{{OUTPUT}}", str(run_dir / ("synth" if verify_tpl else "pred") / f"{i}.json"))
                 .replace("{{VIEWS_DIR}}", str(VIEWS / i)).replace("{{HINTS}}", _hints_block(cfg, i)))
        (run_dir / "tasks" / f"{i}.synth.md").write_text(synth)
        if not verify_tpl:
            continue
        verify = (verify_tpl.replace("{{PAGE_ID}}", i).replace("{{ROOT}}", str(ROOT))
                  .replace("{{BASE}}", str(run_dir / "synth" / f"{i}.json"))
                  .replace("{{DRAFT_ARGS}}", " ".join(str(p) for p in drafts))
                  .replace("{{CHECKS}}", str(run_dir / "checks" / f"{i}.json"))
                  .replace("{{VIEWS_DIR}}", str(VIEWS / i))
                  .replace("{{OUTPUT_VERDICTS}}", str(run_dir / "verdicts" / f"{i}.json"))
                  .replace("{{OUTPUT}}", str(run_dir / "pred" / f"{i}.json")))
        (run_dir / "tasks" / f"{i}.verify.md").write_text(verify)
    return [[f".r{k + 1}" for k in range(len(readers))], [".synth"]] + ([[".verify"]] if verify_tpl else [])


def family_of(page_id: str) -> str:
    return page_id.split("_")[0]


def prepare_bundle(run_dir: Path, cfg: dict, ids: list[str]) -> list:
    """Cross-page reconciliation of a finished run (koseki.bundle). One agent per register; every
    page of the base run is context, the agent writes only its register's pages.
    Stage "units" are registers: tasks/<register>.bundle.md."""
    from koseki.bundle import report
    tpl = (PROMPTS / f"{cfg['bundle']}.md").read_text()
    base = run_dir / "base"
    base.mkdir()
    (run_dir / "reports").mkdir()
    for src in sorted((RUNS / cfg["base"] / "pred").glob("*.json")):
        (base / src.name).write_bytes(src.read_bytes())
    regs: dict[str, list[str]] = {}
    for i in ids:
        regs.setdefault(register_of(i), []).append(i)
    for reg, pids in regs.items():
        rep = run_dir / "reports" / f"{reg}.md"
        rep.write_text(report(base, pids))
        task = (tpl.replace("{{REGISTER}}", reg).replace("{{ROOT}}", str(ROOT))
                .replace("{{FOCUS_FILES}}", ", ".join(f"`{base / f'{p}.json'}`" for p in pids))
                .replace("{{BASE_DIR}}", str(base))
                .replace("{{REPORT}}", str(rep)).replace("{{VIEWS_ROOT}}", str(VIEWS))
                .replace("{{OUT_DIR}}", str(run_dir / "pred")))
        assert "{{" not in task, task[task.index("{{"):][:40]
        (run_dir / "tasks" / f"{reg}.bundle.md").write_text(task)
    (run_dir / "units.json").write_text(json.dumps(sorted(regs)))
    return [[".bundle"]]


def prepare(run_id: str, cfg_path: str, spec: str) -> Path:
    """Stages per page, in order: reader (if cfg has "prompt" and the run needs one), then
    repair or synth. A reader followed by a later stage writes draft/ instead of pred/."""
    cfg = json.loads(Path(cfg_path).read_text())
    run_dir = RUNS / run_id
    if run_dir.exists():
        raise SystemExit(f"{run_dir} exists; pick a new run id")
    ids = page_ids(spec)
    if any(i not in {r['page_id'] for r in pages()} for i in ids):
        raise SystemExit(f"unknown page id in {ids}")
    if cfg.get("bundle"):
        (run_dir / "tasks").mkdir(parents=True)
        (run_dir / "pred").mkdir()
        stages = prepare_bundle(run_dir, cfg, ids)
        shutil.copy(cfg_path, run_dir / "config.json")
        (run_dir / "pages.json").write_text(json.dumps(ids))
        (run_dir / "stages.json").write_text(json.dumps(stages))
        units = json.loads((run_dir / "units.json").read_text())
        print(json.dumps({"run_dir": str(run_dir), "units": units, "stages": stages}))
        return run_dir
    if cfg.get("readers"):
        (run_dir / "tasks").mkdir(parents=True)
        (run_dir / "pred").mkdir()
        stages = prepare_full(run_dir, cfg, ids)
        shutil.copy(cfg_path, run_dir / "config.json")
        (run_dir / "pages.json").write_text(json.dumps(ids))
        (run_dir / "stages.json").write_text(json.dumps(stages))
        print(json.dumps({"run_dir": str(run_dir), "pages": ids, "stages": stages}))
        return run_dir
    if cfg.get("verify"):
        (run_dir / "tasks").mkdir(parents=True)
        (run_dir / "pred").mkdir()
        stages = prepare_verify(run_dir, cfg, ids)
        shutil.copy(cfg_path, run_dir / "config.json")
        (run_dir / "pages.json").write_text(json.dumps(ids))
        (run_dir / "stages.json").write_text(json.dumps(stages))
        print(json.dumps({"run_dir": str(run_dir), "pages": ids, "stages": stages}))
        return run_dir
    synth, repair = cfg.get("synth"), cfg.get("repair")
    has_reader = not synth or "@self" in cfg.get("drafts_from", [])
    later = ".synth" if synth else (".repair" if repair else None)
    (run_dir / "tasks").mkdir(parents=True)
    (run_dir / "pred").mkdir()
    if has_reader:
        (run_dir / "exemplars").mkdir()
        for e in EXEMPLAR_POOL:
            (run_dir / "exemplars" / f"{e}.json").write_text(
                json.dumps(exemplar_answer(e), ensure_ascii=False, indent=1))
        if later:
            (run_dir / "draft").mkdir()
        template = (PROMPTS / f"{cfg['prompt']}.md").read_text()
    for i in ids:
        if has_reader:
            task = render_task(template, i, cfg, run_dir)
            if later:
                task = task.replace(str(run_dir / "pred" / f"{i}.json"), str(run_dir / "draft" / f"{i}.json"))
            (run_dir / "tasks" / f"{i}.md").write_text(task)
        if synth:
            (run_dir / "tasks" / f"{i}.synth.md").write_text(render_synth(run_dir, cfg, i))
        elif repair:
            (run_dir / "tasks" / f"{i}.repair.md").write_text(render_repair(run_dir, cfg, i))
    stages = ([""] if has_reader else []) + ([later] if later else [])
    shutil.copy(cfg_path, run_dir / "config.json")
    (run_dir / "pages.json").write_text(json.dumps(ids))
    (run_dir / "stages.json").write_text(json.dumps(stages))
    print(json.dumps({"run_dir": str(run_dir), "pages": ids, "stages": stages}))
    return run_dir


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "prepare":
        print(__doc__)
        sys.exit(2)
    prepare(sys.argv[2], sys.argv[3], sys.argv[4])
