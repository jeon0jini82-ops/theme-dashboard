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
