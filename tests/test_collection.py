"""Adding registers from plain scans (koseki.collection) into a temporary collection."""
import shutil

import pytest
from PIL import Image

from koseki import collection, preprocess


@pytest.fixture
def coll(tmp_path, monkeypatch):
    monkeypatch.setattr(preprocess, "COLLECTION", tmp_path / "collection")
    monkeypatch.setattr(collection, "SCANS", tmp_path / "collection" / "scans")
    monkeypatch.setattr(collection, "REGISTERS", tmp_path / "collection" / "registers.json")
    return tmp_path


def _img(path, w=300, h=200, shade=200):
    Image.new("RGB", (w, h), (shade, shade, shade)).save(path)
    return path


def test_add_images_become_pages(coll):
    a, b = _img(coll / "a.png"), _img(coll / "b.jpg", shade=230)
    ids = collection.add("yamada_taichi_1", [str(a), str(b)], prepare_inputs=False)
    assert ids == ["yamada_taichi_1-1", "yamada_taichi_1-2"]
    rows = [r for r in preprocess.pages() if r["register_id"] == "yamada_taichi_1"]
    assert [r["page_id"] for r in rows] == ids
    assert rows[0]["family"] == "yamada" and rows[0]["split"] == "collection"
    assert preprocess.workbook_image("yamada_taichi_1-2").suffix == ".jpg"
    assert preprocess.source_image("yamada_taichi_1-1").exists()


def test_add_pdf_page_range(coll):
    if not shutil.which("pdfimages"):
        pytest.skip("poppler not installed")
    imgs = [Image.new("RGB", (240, 160), (k * 60, k * 60, k * 60)) for k in range(4)]
    pdf = coll / "family.pdf"
    imgs[0].save(pdf, save_all=True, append_images=imgs[1:])
    ids = collection.add("mori_kanbei_1", [str(pdf)], page_range="2-3", family="mori", prepare_inputs=False)
    assert ids == ["mori_kanbei_1-1", "mori_kanbei_1-2"]
    got = Image.open(preprocess.workbook_image("mori_kanbei_1-1")).convert("L")
    assert abs(got.getpixel((10, 10)) - 60) < 8  # PDF page 2, not page 1


def test_bad_names_and_duplicates(coll):
    a = _img(coll / "a.png")
    with pytest.raises(SystemExit):
        collection.add("Yamada Taichi", [str(a)], prepare_inputs=False)
    collection.add("yamada_taichi_1", [str(a)], prepare_inputs=False)
    with pytest.raises(SystemExit):
        collection.add("yamada_taichi_1", [str(a)], prepare_inputs=False)


def test_remove(coll):
    a = _img(coll / "a.png")
    collection.add("yamada_taichi_1", [str(a)], prepare_inputs=False)
    scan = preprocess.workbook_image("yamada_taichi_1-1")
    collection.remove("yamada_taichi_1")
    assert not scan.exists()
    assert not [r for r in preprocess.pages() if r["register_id"] == "yamada_taichi_1"]


def test_crop_to_register_frame(coll):
    from PIL import ImageDraw
    im = Image.new("RGB", (2000, 1400), (225, 245, 250))     # pale security paper
    d = ImageDraw.Draw(im)
    d.rectangle((400, 200, 1800, 1250), outline=(20, 20, 20), width=4)
    for x in range(400, 1800, 70):                            # column rulings
        d.line((x, 200, x, 900), fill=(20, 20, 20), width=3)
    d.line((400, 900, 1800, 900), fill=(20, 20, 20), width=3)
    d.line((90, 100, 90, 1300), fill=(30, 30, 30), width=3)  # a lone edge line past an empty margin
    src = coll / "page.jpg"
    im.save(src, quality=95)
    box = collection.frame_box(src)
    assert box and 360 <= box[0] <= 400 and box[2] >= 1800 and 140 <= box[1] <= 200 and box[3] >= 1250
    ids = collection.add("mori_kanbei_1", [str(src)], prepare_inputs=False)
    work = preprocess.workbook_image(ids[0])
    assert work.suffix == ".png" and Image.open(work).size == (box[2] - box[0], box[3] - box[1])
