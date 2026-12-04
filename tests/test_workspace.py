"""A family's workspace (KOSEKI_HOME) is sealed off from the project's own data, and the spending
cap stops new agents."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PROBE = """
import json
from koseki import preprocess, pipeline, views, tree, run, zoom, judge, score
from koseki.run import exemplar_mode
print(json.dumps({
    "data": str(preprocess.DATA), "collection": str(preprocess.COLLECTION), "library": str(pipeline.LIBRARY),
    "runs": str(pipeline.RUNS), "views": str(views.VIEWS), "hints": str(run.HINTS), "tree": str(tree.OUT),
    "zoom": str(zoom.ZOOM_DIR), "labels": str(judge.LABELS), "eval": str(score.JUDGMENTS),
    "pages": [p["page_id"] for p in preprocess.pages()],
    "exemplars": exemplar_mode({"exemplars": 1}),
}))
"""


def probe(home: Path) -> dict:
    env = {**os.environ, "KOSEKI_HOME": str(home)}
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_workspace_paths_stay_inside_it(tmp_path):
    d = probe(tmp_path)
    for k in ("data", "collection", "library", "runs", "views", "hints", "tree", "zoom", "labels", "eval"):
        assert Path(d[k]).resolve().is_relative_to(tmp_path.resolve()), (k, d[k])
    assert d["pages"] == []                 # none of the project's own pages
    assert d["exemplars"] == "invented"     # no translated pages from the project's family as examples


def test_spending_cap_stops_new_agents(tmp_path, monkeypatch):
    monkeypatch.setenv("KOSEKI_BUDGET_USD", "0")
    monkeypatch.setenv("KOSEKI_HOME", str(tmp_path))
    code = ("import sys; from pathlib import Path; from koseki.pipeline import run_tasks\n"
            "try:\n    run_tasks(Path(sys.argv[1]), ['t1.md', 't2.md'], parallel=1)\n"
            "except SystemExit as e:\n    print(e)\n")
    out = subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=ROOT, capture_output=True, text=True,
                         env={**os.environ}, check=True).stdout
    assert "Spending cap reached" in out and "2 task(s)" in out


def test_bundle_stage_tasks_are_found_by_register(tmp_path):
    # a bundle run keeps pages.json (pages) and units.json (registers); its tasks are per register
    from koseki.pipeline import staged_tasks
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / "yamada_taichi_1.bundle.md").write_text("task")
    (tmp_path / "pages.json").write_text(json.dumps(["yamada_taichi_1-1", "yamada_taichi_1-2"]))
    (tmp_path / "units.json").write_text(json.dumps(["yamada_taichi_1"]))
    (tmp_path / "stages.json").write_text(json.dumps([[".bundle"]]))
    assert [[Path(t).name for t in g] for g in staged_tasks(tmp_path)] == [["yamada_taichi_1.bundle.md"]]
