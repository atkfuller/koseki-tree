"""People named only in a register's running text: an agent stage that lists them for the tree.

    python -m koseki.mentions prepare <run_id> [--from runs/<translation_run>]

Writes runs/<run_id>/: known/<register>.json (the people already in tree/tree.json for that
register, with ids and relations, so the agent only adds new ones), tasks/<register>.mentions.md
(pipeline/prompts/mentions_v1.md) and units.json. Each agent writes pred/<register>.json, which
`python -m koseki.tree build --mentions runs/<run_id>` adds to the tree.
Uses predictions only; never ground truth.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from koseki.preprocess import DATA, ROOT, pages
from koseki.tree import DEFAULT_RUN, OUT as TREE_OUT

PROMPT = ROOT / "pipeline" / "prompts" / "mentions_v1.md"


def known_for(tree: dict, page_ids: set[str]) -> list[dict]:
    P = {x["id"]: x for x in tree["people"]}
    nm = lambda i: f"{i} {P[i].get('name_ja') or ''} {P[i].get('name_en') or ''}".strip()  # noqa: E731
    core = {x["id"] for x in tree["people"]
            if {s["page"] for s in x.get("sources", [])} & page_ids
            or {m.split("#")[0] for m in x.get("mentioned_in", [])} & page_ids}
    near = set(core)
    for i in core:
        x = P[i]
        near |= set(filter(None, [x.get("father"), x.get("mother")])) | set(x["spouses"]) | set(x["children"])
    out = []
    for i in sorted(near):
        x = P[i]
        out.append({"id": i, "anchor": x.get("anchor"), "kind": x.get("kind"), "name_ja": x.get("name_ja"), "name_en": x.get("name_en"),
                    "sex": x.get("sex"), "born": (x.get("birth") or {}).get("iso"),
                    "father": nm(x["father"]) if x.get("father") else None,
                    "mother": nm(x["mother"]) if x.get("mother") else None,
                    "spouses": [nm(s) for s in x["spouses"]], "children": [nm(c) for c in x["children"]],
                    "relationship_en": x.get("relationship_en")})
    return out


def prepare(run_id: str, translations: Path = DEFAULT_RUN, tree_dir: Path = TREE_OUT,
            only: set[str] | None = None) -> Path:
    """One agent per register (`only`: just these registers)."""
    run = DATA / "runs" / run_id
    if run.exists():
        raise SystemExit(f"{run} exists; pick a new run id")
    for d in ("known", "tasks", "pred"):
        (run / d).mkdir(parents=True)
    tree = json.loads((tree_dir / "tree.json").read_text())
    regs: dict[str, list[str]] = {}
    for r in pages():
        if (translations / "pred" / f"{r['page_id']}.json").exists():
            if only is None or r["register_id"] in only:
                regs.setdefault(r["register_id"], []).append(r["page_id"])
    tpl = PROMPT.read_text()
    for reg, pids in sorted(regs.items()):
        known = run / "known" / f"{reg}.json"
        known.write_text(json.dumps(known_for(tree, set(pids)), ensure_ascii=False, indent=1))
        task = (tpl.replace("{{REGISTER}}", reg).replace("{{ROOT}}", str(ROOT)).replace("{{KNOWN}}", str(known))
                .replace("{{PAGE_FILES}}", ", ".join(f"`{translations / 'pred' / f'{p}.json'}`" for p in pids))
                .replace("{{OUT}}", str(run / "pred" / f"{reg}.json")))
        assert "{{" not in task
        (run / "tasks" / f"{reg}.mentions.md").write_text(task)
    (run / "units.json").write_text(json.dumps(sorted(regs)))
    # the id -> anchor map of this build, so the agents' ids can be read after the tree changes
    ids = {x["id"]: x["anchor"] for x in tree["people"] if x.get("anchor")}
    (run / "ids").mkdir()
    for reg in regs:
        (run / "ids" / f"{reg}.json").write_text(json.dumps(ids, ensure_ascii=False))
    (run / "config.json").write_text(json.dumps({"mentions": "mentions_v1", "translations": str(translations)}))
    print(json.dumps({"run_dir": str(run), "units": sorted(regs)}))
    return run


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "prepare":
        print(__doc__)
        sys.exit(2)
    src = Path(sys.argv[sys.argv.index("--from") + 1]) if "--from" in sys.argv else DEFAULT_RUN
    prepare(sys.argv[2], src)
