"""'사도될까?' 비교·랭킹 쇼츠 생성기: 상품 JSON → 1080x1920 MP4 + 설명란 + 고정댓글.

  python make_short.py products.json --out 결과폴더 [--layout ranking|compare|checklist|place] [--music bgm.mp3]
"""
import argparse
import array
import hashlib
import json
import math
import shutil
import subprocess
import sys
import urllib.request
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent
FONT_PATH = HERE / "fonts" / "NotoSansKR.ttf"
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/notosanskr/NotoSansKR%5Bwght%5D.ttf"

DISCLOSURE = "이 게시물은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
AI_PERSON = "[가상인물 포함]"
# 직접 써보지 않은 상품의 체험담·과장으로 읽히는 표현
BANNED = ("최저가", "무조건", "100%", "써봤", "써 봤", "써보니", "써 보니", "사용해봤", "사용해 봤", "실사용", "내돈내산")
EXCLUDED = ("건강기능", "영양제", "의료기기", "치료", "유아", "어린이")

W, H, FPS = 1080, 1920, 30
# 쇼츠 화면 버튼·설명에 가려지지 않는 영역
LEFT, RIGHT, BOTTOM = 70, 940, 1520
NAVY, IVORY, ACCENT, INK, MUTED, WHITE = "#16283f", "#f6f1e4", "#d98e2b", "#1d2430", "#6b7280", "#ffffff"
AUTO_LAYOUTS = ("ranking", "compare", "checklist")
LAYOUTS = AUTO_LAYOUTS + ("place",)  # place: 막는 자리·용도별 처방(순위 없음)
SPOTS = ("gap", "all", "glass")
MAX_SECONDS = 60


def font(size, weight="Regular"):
    f = ImageFont.truetype(str(FONT_PATH), size)
    f.set_variation_by_name(weight)
    return f


def ensure_font():
    if FONT_PATH.exists():
        return
    print("한글 폰트(Noto Sans KR, OFL)를 내려받습니다...")
    FONT_PATH.parent.mkdir(exist_ok=True)
    tmp = FONT_PATH.with_suffix(".part")
    urllib.request.urlretrieve(FONT_URL, tmp)
    tmp.replace(FONT_PATH)


def wrap(draw, text, f, width):
    """어절 단위 줄바꿈. 한 어절이 폭보다 길면 글자 단위로 자른다."""
    lines, cur = [], ""
    for word in str(text).split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=f) <= width:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in word:
            if draw.textlength(cur + ch, font=f) > width:
                lines.append(cur)
                cur = ""
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def text_block(draw, x, y, text, size, width, fill=INK, weight="Regular", max_lines=3, center=False):
    """max_lines 안에 다 들어갈 때까지 글자를 줄인다. 잘라내지 않는다."""
    while True:
        f = font(size, weight)
        lines = wrap(draw, text, f, width)
        if len(lines) <= max_lines:
            break
        if size <= 30:
            raise ValueError(f"문장이 너무 깁니다({max_lines}줄 초과): {text}")
        size -= 2
    for line in lines:
        dx = (width - draw.textlength(line, font=f)) / 2 if center else 0
        draw.text((x + dx, y), line, font=f, fill=fill)
        y += int(size * 1.42)
    return y


def validate(data):
    errors = []
    for key in ("hook", "checked_date", "products", "verdict"):
        if not data.get(key):
            errors.append(f"'{key}' 값이 필요합니다")
    products = data.get("products") or []
    if not 2 <= len(products) <= 3:
        errors.append("상품은 2~3개여야 합니다")
    for i, p in enumerate(products, 1):
        for key in ("name", "price", "pros", "cons", "link"):
            if not p.get(key):
                errors.append(f"상품 {i}: '{key}' 값이 필요합니다")
        if len(p.get("pros", [])) > 3 or len(p.get("cons", [])) > 2:
            errors.append(f"상품 {i}: 장점은 3개, 단점은 2개까지입니다")
    blob = json.dumps(data, ensure_ascii=False)
    errors += [f"금지 표현: '{w}'" for w in BANNED if w in blob]
    errors += [f"제외 카테고리 표현: '{w}'" for w in EXCLUDED if w in blob]
    if data.get("layout") and data["layout"] not in LAYOUTS:
        errors.append(f"layout은 {', '.join(LAYOUTS)} 중 하나입니다")
    return errors


def pick_layout(data):
    """지정이 없으면 내용에 따라 고정 배정 → 영상마다 구성이 달라진다."""
    if data.get("layout"):
        return data["layout"]
    seed = data["hook"] + "".join(p["name"] for p in data["products"])
    return AUTO_LAYOUTS[hashlib.sha256(seed.encode()).digest()[0] % len(AUTO_LAYOUTS)]


def base(data, dark=False):
    """모든 화면 공통: 배경, 상단 대가성 고지, 채널명."""
    im = Image.new("RGB", (W, H), NAVY if dark else IVORY)
    d = ImageDraw.Draw(im)
    label = DISCLOSURE + (f" {AI_PERSON}" if data.get("ai_person") else "")
    d.rounded_rectangle((LEFT - 20, 120, RIGHT + 20, 250), 22, fill=WHITE, outline=ACCENT, width=4)
    text_block(d, LEFT, 138, label, 32, RIGHT - LEFT, INK, "Medium", 2, center=True)
    d.text((LEFT, 290), "사도될까?", font=font(46, "Black"), fill=ACCENT)
    return im, d


def paste_image(im, path, box):
    """상품 이미지는 자르거나 색을 바꾸지 않고 비율대로 넣는다."""
    d = ImageDraw.Draw(im)
    d.rounded_rectangle(box, 30, fill=WHITE)
    x0, y0, x1, y1 = box
    if not path:
        f = font(40, "Medium")
        d.text(((x0 + x1 - d.textlength("이미지 없음", font=f)) / 2, (y0 + y1) / 2 - 28), "이미지 없음", font=f, fill=MUTED)
        return
    pic = ImageOps.exif_transpose(Image.open(path)).convert("RGBA")
    pic = ImageOps.contain(pic, (x1 - x0 - 40, y1 - y0 - 40))
    im.paste(pic, ((x0 + x1 - pic.width) // 2, (y0 + y1 - pic.height) // 2), pic)


def price_line(data, p):
    price = f"{p['price']:,}원" if isinstance(p["price"], int) else p["price"]
    return f"{price} · {data['checked_date']} 확인, 변동 가능"


def window_graphic(im, box, spot):
    """상품 이미지가 없을 때 쓰는 자체 그래픽: 창문에서 어느 자리를 다루는지."""
    d = ImageDraw.Draw(im)
    d.rounded_rectangle(box, 30, fill=WHITE)
    x0, y0, x1, y1 = box
    cx, top, bottom = (x0 + x1) // 2, y0 + 45, y1 - 45
    left, right = cx - 220, cx + 220
    d.rectangle((left, top, right, bottom), fill="#dcebf5", outline=NAVY, width=18)
    d.line((cx, top, cx, bottom), fill=NAVY, width=14)
    if spot == "gap":
        for line in ((left, top, right, top), (left, bottom, right, bottom), (left, top, left, bottom),
                     (right, top, right, bottom), (cx, top, cx, bottom)):
            d.line(line, fill=ACCENT, width=16)
    elif spot == "all":
        d.rectangle((left - 26, top - 22, right + 26, bottom + 22), outline=ACCENT, width=16)
        for x in range(left - 10, right - 40, 70):
            d.line((x, bottom + 10, x + 90, top - 10), fill=ACCENT, width=4)
    else:
        for x in range(left + 40, right - 20, 52):
            for y in range(top + 44, bottom - 20, 52):
                if abs(x - cx) > 24:
                    d.ellipse((x - 14, y - 14, x + 14, y + 14), outline=ACCENT, width=5)


def hook_slide(data, layout):
    im, d = base(data, dark=True)
    tag = {"ranking": f"TOP {len(data['products'])} 비교", "compare": "한눈 비교표", "checklist": "사기 전 체크", "place": "새는 자리별 비교"}[layout]
    d.text((LEFT, 560), tag, font=font(58, "Bold"), fill=ACCENT)
    text_block(d, LEFT, 660, data["hook"], 110, RIGHT - LEFT, IVORY, "Black", 4)
    text_block(d, LEFT, 1300, "사기 전에, 한 번 더 비교", 48, RIGHT - LEFT, IVORY, "Medium", 1)
    return im


def product_slide(data, p, base_dir, badge):
    """장단점이 화면에 다 들어갈 때까지 글자를 줄인다."""
    for size in range(40, 29, -2):
        im, d = base(data)
        bf = font(44, "Bold")
        d.rounded_rectangle((LEFT, 362, LEFT + d.textlength(badge, font=bf) + 60, 438), 20, fill=NAVY)
        d.text((LEFT + 30, 370), badge, font=bf, fill=IVORY)
        box = (LEFT, 458, RIGHT, 818)
        if p.get("image"):
            paste_image(im, base_dir / p["image"], box)
        elif p.get("spot") in SPOTS:
            window_graphic(im, box, p["spot"])
        y = 842 if p.get("image") or p.get("spot") in SPOTS else 470
        y = text_block(d, LEFT, y, p["name"], 50, RIGHT - LEFT, INK, "Bold", 2)
        y = text_block(d, LEFT, y + 4, price_line(data, p), 36, RIGHT - LEFT, ACCENT, "Medium", 1) + 14
        for mark, items, color in (("장점", p["pros"], "#1f7a5c"), ("단점", p["cons"], "#b4432f")):
            for item in items:
                d.text((LEFT, y), mark, font=font(size, "Bold"), fill=color)
                y = text_block(d, LEFT + 96, y, item, size, RIGHT - LEFT - 96, INK, "Regular", 2) + 4
        if y <= BOTTOM:
            return im
    raise ValueError(f"'{p['name']}' 설명이 화면을 넘칩니다. 장단점을 줄여 주세요.")


def table_slide(data):
    im, d = base(data)
    y = text_block(d, LEFT, 390, "가격·핵심 비교", 68, RIGHT - LEFT, INK, "Black", 1) + 30
    for n, p in enumerate(data["products"], 1):
        d.rounded_rectangle((LEFT, y, RIGHT, y + 290), 26, fill=WHITE)
        text_block(d, LEFT + 34, y + 20, f"{n}. {p['name']}", 44, RIGHT - LEFT - 68, INK, "Bold", 1)
        d.text((LEFT + 34, y + 90), price_line(data, p), font=font(36, "Medium"), fill=ACCENT)
        text_block(d, LEFT + 34, y + 150, f"좋음: {p['pros'][0]}", 34, RIGHT - LEFT - 68, "#1f7a5c", "Regular", 1)
        text_block(d, LEFT + 34, y + 208, f"주의: {p['cons'][0]}", 34, RIGHT - LEFT - 68, "#b4432f", "Regular", 1)
        y += 320
    return im


def checklist_slide(data, items, title="사기 전에 확인할 것"):
    im, d = base(data)
    y = text_block(d, LEFT, 420, title, 72, RIGHT - LEFT, INK, "Black", 2) + 50
    for item in items[:4]:
        d.rounded_rectangle((LEFT, y + 8, LEFT + 52, y + 60), 12, outline=NAVY, width=6)
        y = text_block(d, LEFT + 86, y, item, 48, RIGHT - LEFT - 86, INK, "Medium", 3) + 44
    return im


def verdict_slide(data):
    im, d = base(data, dark=True)
    d.text((LEFT, 520), "이런 분께 추천", font=font(64, "Bold"), fill=ACCENT)
    y = text_block(d, LEFT, 640, data["verdict"], 72, RIGHT - LEFT, IVORY, "Bold", 6)
    text_block(d, LEFT, max(y + 80, 1300), "상품명은 고정 댓글에서 확인하세요", 42, RIGHT - LEFT, IVORY, "Medium", 2)
    return im


def build_slides(data, layout, base_dir):
    """(이미지, 초) 목록."""
    products = data["products"]
    slides = [(hook_slide(data, layout), 3.0)]
    if layout == "checklist" and data.get("checklist"):
        slides.append((checklist_slide(data, data["checklist"]), 5.0))
    if layout == "compare":
        slides.append((table_slide(data), 6.0))
    ordered = list(enumerate(products, 1))
    if layout == "ranking":  # 순위 = JSON 순서, 영상은 낮은 순위부터
        ordered.reverse()
    for n, p in ordered:
        badge = f"{n}위" if layout == "ranking" else f"후보 {n}"
        if layout == "place":
            badge = p.get("badge") or badge
        slides.append((product_slide(data, p, base_dir, badge), 6.0 if layout == "place" else 5.5))
    if data.get("cautions"):
        slides.append((checklist_slide(data, data["cautions"], data.get("cautions_title", "주의할 점")), 5.0))
    slides.append((verdict_slide(data), 4.0 if layout == "place" else 4.5))
    return slides


def make_bgm(path, seconds, seed=0):
    """코드로 합성한 배경음. 외부 음원을 쓰지 않아 저작권 대상 샘플이 없다."""
    rate = 44100
    chords = ((261.6, 329.6, 392.0), (220.0, 261.6, 329.6), (174.6, 220.0, 261.6), (196.0, 246.9, 293.7))
    chords = chords[seed % 4:] + chords[:seed % 4]
    total, bar = int(seconds * rate), int(rate * 2.4)
    out = array.array("h")
    for i in range(total):
        chord = chords[(i // bar) % 4]
        t = (i % bar) / rate
        pad = sum(math.sin(2 * math.pi * f * t) for f in chord) / 3
        pad *= min(1.0, t / 0.25) * min(1.0, (bar / rate - t) / 0.25)
        beat = t % 0.6
        pluck = math.sin(2 * math.pi * chord[int(t / 0.6) % 3] * 2 * beat) * math.exp(-beat * 9)
        fade = min(1.0, i / rate, (total - i) / rate)
        out.append(int(32767 * 0.16 * fade * (pad * 0.7 + pluck * 0.5)))
    if sys.byteorder == "big":
        out.byteswap()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(out.tobytes())


def render_video(slides, audio, out_path, work):
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg가 필요합니다. 설치 후 다시 실행해 주세요.")
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    filters = []
    for i, (im, sec) in enumerate(slides):
        png = work / f"slide{i:02d}.png"
        im.save(png)
        cmd += ["-loop", "1", "-framerate", str(FPS), "-t", str(sec), "-i", str(png)]
        fade = "" if i == 0 else "fade=t=in:st=0:d=0.25,"  # 첫 화면은 고지가 바로 보여야 한다
        filters.append(f"[{i}:v]{fade}format=yuv420p,setsar=1[v{i}]")
    total = sum(sec for _, sec in slides)
    cmd += ["-stream_loop", "-1", "-i", str(audio)]
    filters.append("".join(f"[v{i}]" for i in range(len(slides))) + f"concat=n={len(slides)}:v=1:a=0[v]")
    cmd += ["-filter_complex", ";".join(filters), "-map", "[v]", "-map", f"{len(slides)}:a",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "160k", "-t", str(total), "-movflags", "+faststart", str(out_path)]
    subprocess.run(cmd, check=True)


def post_texts(data):
    """(설명란, 고정댓글). 1줄은 대가성 고지('더보기' 없이 보임), 설명란 2줄은 검색 키워드."""
    head = DISCLOSURE + (f" {AI_PERSON}" if data.get("ai_person") else "")
    links = [f"{n}. {p['name']}\n{p['link']}" + (f"\n※ {p['option_note']}" if p.get("option_note") else "")
             for n, p in enumerate(data["products"], 1)]
    foot = f"가격은 {data['checked_date']} 확인 기준이며 변동될 수 있습니다."
    keywords = " · ".join(data.get("keywords") or [])
    first = f"{head}\n{keywords}" if keywords else head
    description = "\n\n".join([first, data["hook"], *links, foot, "#사도될까 #자취템 #생활용품비교"])
    comment = "\n\n".join([head, *links, foot])
    return description + "\n", comment + "\n"


def run(json_path, out, layout=None, music=None, music_license=None):
    json_path, out = Path(json_path), Path(out)
    data = json.loads(json_path.read_text(encoding="utf-8-sig"))
    if layout:
        data["layout"] = layout
    errors = validate(data)
    if music and not music_license:
        errors.append("--music을 쓰려면 --music-license에 출처·라이선스를 적어야 합니다")
    if errors:
        raise SystemExit("입력 오류:\n- " + "\n- ".join(errors))
    ensure_font()
    layout = pick_layout(data)
    try:
        slides = build_slides(data, layout, json_path.parent)
    except (ValueError, FileNotFoundError) as e:
        raise SystemExit(f"입력 오류: {e}")
    total = sum(sec for _, sec in slides)
    if total > MAX_SECONDS:
        raise SystemExit(f"영상 길이 {total}초가 {MAX_SECONDS}초를 넘습니다")
    work = out / "slides"
    work.mkdir(parents=True, exist_ok=True)
    for old in work.glob("slide*.png"):
        old.unlink()
    audio = Path(music) if music else work / "bgm.wav"
    if not music:
        make_bgm(audio, total, seed=len(data["hook"]))
    render_video(slides, audio, out / "short.mp4", work)
    description, comment = post_texts(data)
    (out / "description.txt").write_text(description, encoding="utf-8")
    (out / "pinned_comment.txt").write_text(comment, encoding="utf-8")
    note = f"외부 음원: {Path(music).name} / {music_license}" if music else "자체 합성음(외부 샘플 없음)"
    (out / "audio_license.txt").write_text(note + "\n", encoding="utf-8")
    sheet = Image.new("RGB", (270 * len(slides), 480), "#888888")
    for i, (im, _) in enumerate(slides):
        sheet.paste(im.resize((266, 473)), (270 * i + 2, 3))
    sheet.save(out / "preview.png")
    print(f"완료: {out / 'short.mp4'} ({total}초, 레이아웃 {layout})")
    print("업로드 때 직접: '유료 프로모션 포함' 체크, 고정 댓글 붙여넣기·고정")
    return layout


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("json_path")
    ap.add_argument("--out", default="output")
    ap.add_argument("--layout", choices=LAYOUTS)
    ap.add_argument("--music")
    ap.add_argument("--music-license")
    a = ap.parse_args(argv)
    run(a.json_path, a.out, a.layout, a.music, a.music_license)


if __name__ == "__main__":
    main()
