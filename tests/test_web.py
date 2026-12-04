"""The web app, end to end without spending: create a family, upload a scan, add it as a register
(no OCR), then start reading with a $0 cap, which must stop before any agent runs."""
import io
import time

import pytest
from PIL import Image, ImageDraw

pytest.importorskip("flask")
from koseki import workspaces as ws  # noqa: E402
from koseki.web import create_app  # noqa: E402


def wait(fid, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = ws.current_job(fid)
        if j and j["status"] != "running":
            return j
        time.sleep(0.5)
    raise AssertionError("job did not finish")


def page_png() -> bytes:
    """A blank register page: a ruled frame with a few columns, like a koseki."""
    im = Image.new("RGB", (1600, 1100), (236, 238, 230))
    d = ImageDraw.Draw(im)
    d.rectangle([80, 60, 1520, 1040], outline=(20, 20, 20), width=6)
    for x in range(200, 1520, 120):
        d.line([(x, 60), (x, 1040)], fill=(30, 30, 30), width=3)
    d.line([(80, 300), (1520, 300)], fill=(30, 30, 30), width=3)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(ws, "WORKSPACES", tmp_path / "workspaces")
    monkeypatch.setenv("KOSEKI_NO_OCR", "1")
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_family_upload_and_capped_read(client):
    assert client.get("/").status_code == 200
    r = client.post("/families", data={"name": "Test Yamada family"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/f/test-yamada-family")
    fid = "test-yamada-family"
    assert b"Add a register" in client.get(f"/f/{fid}").data

    r = client.post(f"/f/{fid}/upload", data={"family_name": "Yamada", "head_name": "Taichi",
                                              "scans": (io.BytesIO(page_png()), "page1.png")},
                    content_type="multipart/form-data")
    assert r.status_code == 302
    j = wait(fid)
    assert j["status"] == "done", j["log_tail"]
    f = ws.info(fid)
    assert [r["id"] for r in f["registers"]] == ["yamada_taichi_1"] and f["new_pages"] == ["yamada_taichi_1-1"]
    page = client.get(f"/f/{fid}").data
    assert b"Read 1 new page" in page and b"$4.00" in page

    # without the box ticked nothing starts
    client.post(f"/f/{fid}/read", data={"cap": "5"})
    assert ws.current_job(fid)["kind"] == "add"
    # a $0.01 cap: the run prepares its tasks and stops before any agent runs
    ws.start_update(fid, 0.0001)
    j = wait(fid, 300)
    assert j["kind"] == "update" and j.get("capped"), j["log_tail"]
    assert j["spent"] == 0
    assert any(s["started"] and s["total"] > 0 and s["done"] == 0 for s in j["stages"])

    # files: the scan is served, anything outside the allowed folders is not
    thumb = ws.thumb(fid, "yamada_taichi_1-1")
    assert client.get(f"/f/{fid}/files/{thumb}").status_code == 200
    assert client.get(f"/f/{fid}/files/workspace.json").status_code == 404
    assert client.get(f"/f/{fid}/files/tree/../workspace.json").status_code == 404
    assert client.get("/f/nope/").status_code == 404


def test_demo_is_read_only(client):
    if not (ws.ROOT / "tree" / "tree.json").exists():
        pytest.skip("no demo tree on this computer")
    assert b"Open the family tree" in client.get("/f/demo").data
    assert client.post("/f/demo/upload", data={}).status_code == 403
    with pytest.raises(PermissionError):
        ws.start_update("demo", 10)
