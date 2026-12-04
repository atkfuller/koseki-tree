"""Local web app: upload a family's koseki scans, read them, and open the family tree.

    .venv/bin/python -m koseki.web            # then open http://127.0.0.1:8765

Runs on this computer only (127.0.0.1). Each family is a workspace (koseki.workspaces); the
project's own registers are the read-only demo. Reading runs Claude Code agents on this computer's
Claude account and asks for confirmation, with a spending cap, before it starts.
"""
from __future__ import annotations

import datetime as dt
import mimetypes
import re
from pathlib import Path

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.utils import secure_filename

from koseki import workspaces as ws

HERE = Path(__file__).resolve().parent
ALLOWED = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff"}
# what may be served from a family's folder: the built tree and the page images it shows
SERVED = ("tree/", "cache/views_hires/", "cache/views/", "collection/scans/")


def create_app() -> Flask:
    app = Flask(__name__, template_folder=str(HERE / "templates"), static_folder=str(HERE / "static"))
    app.secret_key = "koseki-local"           # only signs flash messages; the app is local-only
    app.config["MAX_CONTENT_LENGTH"] = 400 * 1024 * 1024

    def fam(fid):
        try:
            return ws.info(fid)
        except KeyError:
            abort(404)

    @app.get("/")
    def index():
        return render_template("index.html", families=ws.families())

    @app.post("/families")
    def new_family():
        try:
            fid = ws.create(request.form.get("name", ""))
        except ValueError as e:
            flash(str(e))
            return redirect(url_for("index"))
        return redirect(url_for("family", fid=fid))

    @app.get("/f/<fid>")
    def family(fid):
        f = fam(fid)
        thumbs = {pg: ws.thumb(fid, pg) for r in f["registers"] for pg in r["pages"]}
        return render_template("family.html", f=f, est=ws.estimate(fid), cost_per_page=ws.COST_PER_PAGE, thumbs=thumbs)

    @app.post("/f/<fid>/upload")
    def upload(fid):
        f = fam(fid)
        if f.get("demo"):
            abort(403)
        files = [x for x in request.files.getlist("scans") if x and x.filename]
        if not files:
            flash("Choose the scanned pages first (a PDF or photos of each page).")
            return redirect(url_for("family", fid=fid))
        bad = [x.filename for x in files if Path(x.filename).suffix.lower() not in ALLOWED]
        if bad:
            flash(f"Not a PDF or image: {', '.join(bad)}")
            return redirect(url_for("family", fid=fid))
        page_range = (request.form.get("pages") or "").strip() or None
        if page_range and not re.fullmatch(r"\d+(-\d+)?", page_range):
            flash("Pages should look like 3-10 (or leave it empty for every page).")
            return redirect(url_for("family", fid=fid))
        reg = ws.register_name(fid, request.form.get("family_name", ""), request.form.get("head_name", ""))
        up = Path(f["home"]) / "uploads" / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        up.mkdir(parents=True, exist_ok=True)
        paths = []
        for k, x in enumerate(files, 1):
            name = secure_filename(x.filename) or f"page{k}{Path(x.filename).suffix.lower()}"
            p = up / f"{k:02d}_{name}"
            x.save(p)
            paths.append(p)
        try:
            ws.add_register(fid, reg, paths, page_range, crop=not request.form.get("no_crop"))
        except (RuntimeError, PermissionError) as e:
            flash(str(e))
        return redirect(url_for("family", fid=fid))

    @app.post("/f/<fid>/read")
    def read(fid):
        fam(fid)
        if not request.form.get("agree"):
            flash("Tick the box to confirm the cost before starting.")
            return redirect(url_for("family", fid=fid))
        try:
            cap = float(request.form.get("cap") or 0)
            if cap <= 0:
                raise ValueError("Set a spending cap above $0.")
            ws.start_update(fid, cap)
        except (ValueError, RuntimeError, PermissionError) as e:
            flash(str(e))
        return redirect(url_for("family", fid=fid))

    @app.post("/f/<fid>/stop")
    def stop(fid):
        fam(fid)
        ws.stop(fid)
        flash("Stopped. Work already finished is kept; start again to continue.")
        return redirect(url_for("family", fid=fid))

    @app.get("/f/<fid>/status")
    def status(fid):
        f = fam(fid)
        return jsonify({"job": f["job"], "new_pages": len(f["new_pages"]), "has_tree": f["has_tree"],
                        "people": f["people"], "registers": len(f["registers"])})

    @app.get("/f/<fid>/tree")
    def tree(fid):
        fam(fid)
        return redirect(url_for("files", fid=fid, sub="tree/index.html"))

    @app.get("/f/<fid>/files/<path:sub>")
    def files(fid, sub):
        root = Path(fam(fid)["home"]).resolve()
        p = (root / sub).resolve()
        # judge the resolved path, so "tree/../workspace.json" cannot slip past the prefix check
        rel = p.relative_to(root).as_posix() if p.is_relative_to(root) else None
        if not rel or not any(rel.startswith(s) for s in SERVED) or not p.is_file():
            abort(404)
        download = sub.endswith(".ged")
        return send_file(p, mimetype=mimetypes.guess_type(p.name)[0] or "application/octet-stream",
                         as_attachment=download, download_name=f"{fid}-family-tree.ged" if download else None)

    @app.template_filter("money")
    def money(v):
        return f"${v:,.2f}"

    return app


def main() -> None:
    import sys
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8765
    print(f"Koseki family tree: open http://127.0.0.1:{port}  (this computer only; Ctrl+C to stop)")
    create_app().run(host="127.0.0.1", port=port, debug=False, threaded=True)
