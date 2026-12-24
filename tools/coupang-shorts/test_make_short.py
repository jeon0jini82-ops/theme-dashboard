import copy
import json
import shutil
import subprocess
from pathlib import Path

import pytest

import make_short as m

SAMPLE = json.loads((Path(__file__).parent / "sample.json").read_text(encoding="utf-8"))


def test_sample_is_valid():
    assert m.validate(SAMPLE) == []


@pytest.mark.parametrize("word", ["최저가", "써봤는데", "영양제"])
def test_banned_words_rejected(word):
    data = copy.deepcopy(SAMPLE)
    data["verdict"] = word
    assert m.validate(data)


def test_missing_link_rejected():
    data = copy.deepcopy(SAMPLE)
    del data["products"][0]["link"]
    assert any("link" in e for e in m.validate(data))


def test_disclosure_is_first_line_of_both_texts():
    for text in m.post_texts(SAMPLE):
        assert text.splitlines()[0] == m.DISCLOSURE
    data = dict(SAMPLE, ai_person=True)
    assert m.AI_PERSON in m.post_texts(data)[0].splitlines()[0]


def test_keywords_on_second_line_and_option_note():
    data = copy.deepcopy(SAMPLE)
    data["keywords"] = ["문풍지", "방풍비닐"]
    data["products"][0]["option_note"] = "1×20m 옵션 선택"
    description, comment = m.post_texts(data)
    assert description.splitlines()[:2] == [m.DISCLOSURE, "문풍지 · 방풍비닐"]
    assert "1×20m 옵션 선택" in description and "1×20m 옵션 선택" in comment


def test_price_shows_checked_date_and_may_change():
    assert m.price_line(SAMPLE, SAMPLE["products"][0]) == "12,900원 · 2026-12-23 확인, 변동 가능"


def test_music_without_license_rejected(tmp_path):
    src = tmp_path / "p.json"
    src.write_text(json.dumps(SAMPLE, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(SystemExit):
        m.run(src, tmp_path / "out", music="x.mp3")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 없음")
@pytest.mark.parametrize("layout", m.LAYOUTS)
def test_render(tmp_path, layout):
    src = tmp_path / "p.json"
    src.write_text(json.dumps(SAMPLE, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "out"
    m.run(src, out, layout=layout)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height:format=duration",
         "-of", "json", str(out / "short.mp4")], capture_output=True, text=True, check=True)
    info = json.loads(probe.stdout)
    assert {s["codec_name"] for s in info["streams"]} == {"h264", "aac"}
    assert (info["streams"][0]["width"], info["streams"][0]["height"]) == (1080, 1920)
    assert 15 < float(info["format"]["duration"]) <= 60


def test_motion_page_has_disclosure_and_timing(tmp_path):
    import motion
    data = dict(SAMPLE, cautions=["환기 확인"])
    assert motion.split_row("규격(1×20m) — 약 895원/㎡", 0) == ("규격", "1×20m · 약 895원/㎡")
    page, total, marks = motion.build_html(data, tmp_path, tmp_path)
    assert m.DISCLOSURE in page and 'data-composition-id="main"' in page
    assert total == 3 + 6 * 3 + 5 + 4 and len(marks) == 6


def test_end_only_disclosure_needs_ad_title(tmp_path):
    import motion
    assert motion.check_disclosure(dict(SAMPLE, disclosure_mode="end"))
    data = dict(SAMPLE, disclosure_mode="end", title="[광고] 제목")
    assert motion.check_disclosure(data) == []
    page, total, _ = motion.build_html(data, tmp_path, tmp_path)
    assert f'class="disc clip" data-start="{total - 4}"' in page


def test_mascot_is_optional(tmp_path):
    import motion
    page, *_ = motion.build_html(SAMPLE, tmp_path, tmp_path)
    assert 'class="cat"' not in page
    (tmp_path / "cats").mkdir()
    data = dict(SAMPLE, mascot="cats")
    for f in motion.mascot_files(data, tmp_path).values():
        f.write_bytes(b"png")
    page, *_ = motion.build_html(data, tmp_path, tmp_path)
    assert 'src="cat-hook.png"' in page and 'src="cat-verdict.png"' in page


def test_hook_window_only_for_window_topics(tmp_path):
    import motion
    plain = dict(SAMPLE, products=[dict(p, spot=None, pros=["방식(가열식) — 끓임"]) for p in SAMPLE["products"]])
    page, *_ = motion.build_html(plain, tmp_path, tmp_path)
    assert 'class="abs hookwin"' not in page and "새는 자리별 비교" not in page
    assert "<em>방식</em>" in page
