"""The tree chart never draws crossing or overlapping lines, lines through cards, or touching cards,
for every family and every person as the top of a fully open chart. Runs the viewer in headless
Chrome on the invented-names demo (demo/data.js); set KOSEKI_TREE_DATA=tree/data.js to check the
real tree locally. Skipped when Chrome or the data is missing."""
import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHROME = next((c for c in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                           shutil.which("google-chrome") or "", shutil.which("chromium") or "") if c and Path(c).exists()), None)
DATA = Path(os.environ.get("KOSEKI_TREE_DATA", ROOT / "demo" / "data.js"))
if not DATA.is_absolute():
    DATA = ROOT / DATA


@pytest.mark.skipif(not CHROME or not DATA.exists(), reason="needs Chrome and a tree data.js")
def test_chart_lines_never_cross(tmp_path):
    s = (ROOT / "pipeline" / "tree" / "index.html").read_text()
    s = s.replace("const state = {", "const state = window.__S = {", 1)
    s = s.replace("  function setRoot(r, focus) {", "  window.__setRoot = r => setRoot(r);\n  function setRoot(r, focus) {", 1)
    s = s.replace('<script src="data.js"></script>', f'<script src="{DATA.as_uri()}"></script>')
    s = s.replace("</body>", f'<script src="{(ROOT / "tests" / "viewer_layout_check.js").as_uri()}"></script></body>')
    page = tmp_path / "check.html"
    page.write_text(s)
    out = subprocess.run([CHROME, "--headless", "--disable-gpu", "--allow-file-access-from-files",
                          "--virtual-time-budget=60000", "--dump-dom", page.as_uri()],
                         capture_output=True, text=True, timeout=300).stdout
    m = re.search(r'<pre id="result">(.*?)</pre>', out, re.S)
    assert m, "the checker did not run (a script error in the viewer?)"
    res = json.loads(html.unescape(m.group(1)))
    summary = res[-1]
    bad = [r for r in res[:-1] if r["problems"]]
    assert summary["charts"] > 0 and summary["failing"] == 0 and not bad, bad[:3]
