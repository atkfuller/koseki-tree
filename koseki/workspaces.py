"""Families for the web app: each is a workspace folder (workspaces/<id>/) with its own scans,
readings, library and tree, run through the same pipeline with KOSEKI_HOME pointing at it.
The project's own data (the folder this code lives in) is the read-only demo, id "demo".

Long work (adding scans with OCR, reading and building the tree) runs as a background job: a
`python -m koseki...` process whose output goes to <workspace>/jobs/<job>.log. One job at a time
per family. Nothing here calls Claude itself; the pipeline's agents do, within a spending cap.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

from koseki.preprocess import ROOT, WORKSPACES

COST_PER_PAGE = 4.0       # budget estimate per page (measured $2.30-4.30, busier pages cost more)
CAP_PER_PAGE = 6.0        # default spending cap per new page
MINUTES_PER_PAGE = 2.5    # rough wall time per page with 6 agents at a time
DEMO = "demo"
STAGES = [("read", "Reading each page (two readers, then a combining step)"),
          ("bundle", "Checking each register's pages against each other"),
          ("mentions", "Finding people named only in the text"),
          ("checked", "Re-reading dates that cannot be right"),
          ("judge", "Deciding which records are the same person")]


# ---------------------------------------------------------------- families
def home(fid: str) -> Path:
    if fid == DEMO:
        return ROOT
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", fid or ""):
        raise KeyError(fid)
    d = WORKSPACES / fid
    if not (d / "workspace.json").exists():
        raise KeyError(fid)
    return d


def info(fid: str) -> dict:
    d = home(fid)
    meta = {"id": DEMO, "name": "Demo: the registers already read", "demo": True} if fid == DEMO else \
        json.loads((d / "workspace.json").read_text())
    tree = d / "tree" / "tree.json"
    t = json.loads(tree.read_text()) if tree.exists() else None
    return {**meta, "home": str(d), "registers": registers(fid), "new_pages": new_pages(fid),
            "people": len(t["people"]) if t else 0, "households": len(t.get("households", [])) if t else 0,
            "has_tree": tree.exists(), "job": current_job(fid)}


def families() -> list[dict]:
    out = [info(DEMO)] if (ROOT / "tree" / "tree.json").exists() else []
    if WORKSPACES.exists():
        for d in sorted(WORKSPACES.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if (d / "workspace.json").exists():
                out.append(info(d.name))
    return out


def create(name: str) -> str:
    name = " ".join((name or "").split())[:80]
    if not name:
        raise ValueError("Give the family a name, for example 'Yamada family'.")
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "family"
    fid, k = base, 2
    while (WORKSPACES / fid).exists() or fid == DEMO:
        fid, k = f"{base}-{k}", k + 1
    d = WORKSPACES / fid
    for sub in ("collection", "jobs", "uploads"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    (d / "workspace.json").write_text(json.dumps({"id": fid, "name": name, "demo": False,
                                                  "created": dt.datetime.now().isoformat(timespec="seconds")}, indent=1))
    return fid


# ---------------------------------------------------------------- registers and pages
def registers(fid: str) -> list[dict]:
    d = home(fid)
    f = d / "collection" / "registers.json"
    regs = json.loads(f.read_text()) if f.exists() else {}
    out = [{"id": k, "pages": v.get("pages", []), "family": v.get("family"), "source": v.get("source")}
           for k, v in sorted(regs.items())]
    if fid == DEMO and not out:  # the demo's own pages came from the dataset, not the collection
        lib = sorted(p.stem for p in (d / "library" / "pred").glob("*.json"))
        by = {}
        for pg in lib:
            by.setdefault(re.sub(r"-\d+$", "", pg), []).append(pg)
        out = [{"id": k, "pages": v, "family": k.split("_")[0], "source": "dataset"} for k, v in sorted(by.items())]
    return out


def thumb(fid: str, page: str) -> str | None:
    """Path (inside the family's folder) of a picture of the page, for thumbnails."""
    d = home(fid)
    for sub in (f"cache/views_hires/{page}/color.jpg", f"cache/views/{page}/color.jpg", f"collection/scans/{page}.png"):
        if (d / sub).exists():
            return sub
    return None


def new_pages(fid: str) -> list[str]:
    d = home(fid)
    done = {p.stem for p in (d / "library" / "pred").glob("*.json")}
    return [pg for r in registers(fid) for pg in r["pages"] if pg not in done]


def register_name(fid: str, family: str, head: str) -> str:
    """A register id from what the person typed: <family>_<head>_<n>, lower-case ASCII."""
    slug = lambda s: re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")  # noqa: E731
    stem = "_".join(x for x in (slug(family) or "family", slug(head)) if x)
    taken = {r["id"] for r in registers(fid)}
    k = 1
    while f"{stem}_{k}" in taken:
        k += 1
    return f"{stem}_{k}"


def estimate(fid: str) -> dict:
    n = len(new_pages(fid))
    return {"pages": n, "cost": round(n * COST_PER_PAGE, 2), "cap": round(max(1, n) * CAP_PER_PAGE, 2),
            "minutes": max(5, round(n * MINUTES_PER_PAGE))}


# ---------------------------------------------------------------- jobs
def _jobs(fid: str) -> Path:
    return home(fid) / "jobs"


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:  # a finished child that was never waited for is a zombie: not running
        return os.waitpid(pid, os.WNOHANG) == (0, 0)
    except ChildProcessError:
        return True


def current_job(fid: str) -> dict | None:
    jd = _jobs(fid)
    if not jd.exists():
        return None
    jobs = sorted(jd.glob("*.json"))
    return job(fid, jobs[-1].stem) if jobs else None


def job(fid: str, jid: str) -> dict:
    jd = _jobs(fid)
    j = json.loads((jd / f"{jid}.json").read_text())
    log = jd / f"{jid}.log"
    text = log.read_text(errors="replace") if log.exists() else ""
    if j["status"] == "running" and not _alive(j["pid"]):
        done = (jd / f"{jid}.exit").read_text().strip() if (jd / f"{jid}.exit").exists() else ""
        j["status"] = "done" if done == "0" else "failed"
        j["ended"] = dt.datetime.now().isoformat(timespec="seconds")
        (jd / f"{jid}.json").write_text(json.dumps(j, indent=1))
    j["log_tail"] = text.splitlines()[-25:]
    if j["kind"] == "update":
        j["stages"], j["spent"] = progress(fid, j["run"])
        if "Spending cap reached" in text:
            j["capped"] = True
    return j


def progress(fid: str, run: str) -> tuple[list[dict], float]:
    runs = home(fid) / "runs"
    stages, spent = [], 0.0
    for key, label in STAGES:
        d = runs / f"{run}_{key}"
        if not d.exists():
            stages.append({"key": key, "label": label, "total": 0, "done": 0, "started": False})
            continue
        tasks = list((d / "tasks").glob("*.md"))
        logs = [json.loads(f.read_text()) for f in (d / "logs").glob("*.json")] if (d / "logs").exists() else []
        spent += sum(x.get("cost_usd") or 0 for x in logs)
        stages.append({"key": key, "label": label, "total": len(tasks), "started": True,
                       "done": sum(1 for x in logs if x.get("ok"))})
    return stages, round(spent, 2)


def _start(fid: str, kind: str, cmd: list[str], env_extra: dict, meta: dict) -> str:
    j = current_job(fid)
    if j and j["status"] == "running":
        raise RuntimeError("This family already has work running. Wait for it to finish.")
    jd = _jobs(fid)
    jd.mkdir(parents=True, exist_ok=True)
    jid = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    log = open(jd / f"{jid}.log", "w")
    env = {**os.environ, **env_extra, "PYTHONUNBUFFERED": "1"}
    if fid != DEMO:
        env["KOSEKI_HOME"] = str(home(fid))
    # the shell writes the exit code when the work ends, so the app can tell success from failure
    shell = " ".join(_q(c) for c in cmd) + f"; echo $? > {_q(str(jd / f'{jid}.exit'))}"
    p = subprocess.Popen(["/bin/sh", "-c", shell], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
                         start_new_session=True)
    (jd / f"{jid}.json").write_text(json.dumps({"id": jid, "kind": kind, "pid": p.pid, "status": "running",
                                                "started": dt.datetime.now().isoformat(timespec="seconds"), **meta}, indent=1))
    return jid


def _q(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"


def add_register(fid: str, register: str, files: list[Path], page_range: str | None = None, crop: bool = True) -> str:
    if fid == DEMO:
        raise PermissionError("The demo is read-only.")
    cmd = [sys.executable, "-m", "koseki.collection", "add", register, *map(str, files)]
    if page_range:
        cmd += ["--pages", page_range]
    if not crop:
        cmd += ["--no-crop"]
    return _start(fid, "add", cmd, {}, {"register": register, "files": [f.name for f in files]})


def start_update(fid: str, cap: float) -> str:
    if fid == DEMO:
        raise PermissionError("The demo is read-only.")
    if not new_pages(fid):
        raise ValueError("There are no new pages to read.")
    # continue an unfinished run on the same pages, so finished work (and money) is not spent again
    run = None
    jd = _jobs(fid)
    for f in sorted(jd.glob("*.json"), reverse=True) if jd.exists() else []:
        j = json.loads(f.read_text())
        if j.get("kind") == "update":
            read = home(fid) / "runs" / f"{j['run']}_read" / "pages.json"
            if read.exists() and set(new_pages(fid)) <= set(json.loads(read.read_text())):
                run = j["run"]
            break
    run = run or "web_" + dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    cmd = [sys.executable, "-m", "koseki.pipeline", "update", run]
    return _start(fid, "update", cmd, {"KOSEKI_BUDGET_USD": f"{float(cap):.2f}"},
                  {"run": run, "cap": float(cap), "pages": len(new_pages(fid))})


def stop(fid: str) -> None:
    j = current_job(fid)
    if j and j["status"] == "running":
        try:
            os.killpg(os.getpgid(j["pid"]), signal.SIGTERM)
        except OSError:
            pass
        time.sleep(0.5)
