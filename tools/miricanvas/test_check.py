import csv

from PIL import Image, ImageDraw

import check

WORDS = ",".join(f"단어{i}" for i in range(12))


def png(path, size=(1200, 1200), box=(100, 100, 1099, 1099), mode="RGBA"):
    img = Image.new(mode, size, (0, 0, 0, 0) if mode == "RGBA" else "white")
    ImageDraw.Draw(img).rectangle(box, fill="red")
    img.save(path)


def meta(path, names, encoding="utf-8-sig"):
    with open(path, "w", newline="", encoding=encoding) as fh:
        w = csv.writer(fh)
        w.writerow(["fileName", "elementName", "keywords"])
        w.writerows([[n, "빨간 상자", WORDS] for n in names])


def test_crops_sets_dpi_and_writes_csv(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    png(src / "box-1.png")
    meta(tmp_path / "m.csv", ["box-1"], encoding="cp949")
    assert check.run(src, tmp_path / "m.csv", tmp_path / "out") == 0
    with Image.open(tmp_path / "out/png/box-1.png") as img:
        assert img.size == (1008, 1008)
        assert round(img.info["dpi"][0]) == 120
    rows = list(csv.DictReader((tmp_path / "out/upload.csv").open(encoding="utf-8-sig")))
    assert rows[0]["fileName"] == "box-1"
    assert (rows[0]["tier"], rows[0]["contentType"]) == ("Premium", "PNG element")
    with Image.open(src / "box-1.png") as original:
        assert original.size == (1200, 1200)


def test_rejects_small_and_opaque(tmp_path):
    png(tmp_path / "small.png", box=(100, 100, 599, 599))
    png(tmp_path / "opaque.png", mode="RGB")
    assert "700px" in check.process_image(tmp_path / "small.png", tmp_path / "o/a.png")[0][0]
    assert check.process_image(tmp_path / "opaque.png", tmp_path / "o/b.png")[0] == ["투명 배경이 아님"]
    assert not (tmp_path / "o").exists()


def test_flags_faint_shadow_and_loose_part(tmp_path):
    img = Image.new("RGBA", (1200, 1200))
    draw = ImageDraw.Draw(img)
    draw.rectangle((100, 100, 899, 899), fill="red")
    draw.rectangle((100, 950, 899, 1100), fill=(0, 0, 0, 20))
    img.save(tmp_path / "s.png")
    errors, checks = check.process_image(tmp_path / "s.png", tmp_path / "o/s.png")
    assert not errors
    assert any("반투명" in c for c in checks) and any("조각 2개" in c for c in checks)


def test_meta_rules():
    assert check.check_meta("a", None)[0]
    assert check.check_meta("a", {"elementName": "설날!", "keywords": WORDS})[0]
    assert check.check_meta("a", {"elementName": "설날", "keywords": "한 개"}) == ([], ["keywords 1개(팀 기준 12~15개)"])
    too_many = ",".join("k" for _ in range(26))
    assert check.check_meta("a", {"elementName": "설날", "keywords": too_many})[0]
