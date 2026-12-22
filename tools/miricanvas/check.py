"""미리캔버스 디자인허브 PNG 요소 검수·크롭·CSV 생성.

  python check.py 원본폴더 --meta meta.csv [--sample 디자인허브샘플.csv] [--out 결과폴더]

원본은 수정하지 않는다. 결과폴더에 크롭본(png/), report.txt, preview.png, upload.csv를 만든다.
meta.csv 열: fileName, elementName, keywords (keywords는 쉼표 구분)
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

MIN_PX, MAX_PX, MAX_BYTES, DPI = 700, 9800, 50 * 1024 * 1024, 120
BBOX_ALPHA = 8      # 이 이하 알파는 여백으로 보고 잘라낸다
FAINT_ALPHA = 40    # 이 이하 반투명은 그림자·테두리 잔여물 후보
PADDING = 4
FAINT_RATIO = 0.03  # 보이는 픽셀 중 흐린 픽셀 비율이 넘으면 확인 요청
COLUMNS = ["fileName", "uniqueId", "elementName", "keywords", "tier", "contentType"]
ALLOWED = re.compile(r"^[0-9A-Za-z가-힣ㄱ-ㅎㅏ-ㅣ \-]+$")


def count_parts(alpha: Image.Image) -> int:
    """256px로 줄인 마스크에서 떨어진 조각 수(8방향 연결)."""
    small = alpha.point(lambda a: 255 if a > BBOX_ALPHA else 0)
    small.thumbnail((256, 256), Image.NEAREST)
    w, h = small.size
    data = small.tobytes()
    seen = bytearray(w * h)
    parts = 0
    for start in range(w * h):
        if not data[start] or seen[start]:
            continue
        parts += 1
        seen[start] = 1
        stack = [start]
        while stack:
            y, x = divmod(stack.pop(), w)
            for ny in range(max(0, y - 1), min(h, y + 2)):
                for nx in range(max(0, x - 1), min(w, x + 2)):
                    i = ny * w + nx
                    if data[i] and not seen[i]:
                        seen[i] = 1
                        stack.append(i)
    return parts


def process_image(src: Path, dst: Path) -> tuple[list[str], list[str]]:
    """(실패 사유, 눈으로 확인할 항목). 실패가 없을 때만 크롭본을 저장한다."""
    errors: list[str] = []
    checks: list[str] = []
    with Image.open(src) as opened:
        if opened.format != "PNG":
            return ["PNG 파일이 아님"], []
        img = opened.convert("RGBA")
    alpha = img.getchannel("A")
    if alpha.getextrema()[0] == 255:
        return ["투명 배경이 아님"], []
    bbox = alpha.point(lambda a: 255 if a > BBOX_ALPHA else 0).getbbox()
    if bbox is None:
        return ["보이는 그림이 없음"], []
    if bbox[0] == 0 or bbox[1] == 0 or bbox[2] == img.width or bbox[3] == img.height:
        checks.append("그림이 원본 가장자리에 닿음(잘림 여부 확인)")
    cropped = img.crop((max(0, bbox[0] - PADDING), max(0, bbox[1] - PADDING),
                        min(img.width, bbox[2] + PADDING), min(img.height, bbox[3] + PADDING)))
    w, h = cropped.size
    if min(w, h) < MIN_PX:
        errors.append(f"크롭 후 {w}x{h} — 짧은 변이 {MIN_PX}px 미만(확대하지 말고 재생성)")
    if max(w, h) > MAX_PX:
        errors.append(f"크롭 후 {w}x{h} — {MAX_PX}px 초과")
    hist = cropped.getchannel("A").histogram()
    visible = sum(hist[1:])
    faint = sum(hist[1:FAINT_ALPHA + 1])
    if visible and faint / visible > FAINT_RATIO:
        checks.append(f"흐린 반투명 픽셀 {faint / visible:.0%}(그림자·테두리 잔여물 확인)")
    parts = count_parts(cropped.getchannel("A"))
    if parts > 1:
        checks.append(f"떨어진 조각 {parts}개(의도한 구성인지 확인)")
    if errors:
        return errors, checks
    dst.parent.mkdir(parents=True, exist_ok=True)
    cropped.save(dst, "PNG", dpi=(DPI, DPI), optimize=True)
    if dst.stat().st_size > MAX_BYTES:
        dst.unlink()
        errors.append("50MB 초과")
    return errors, checks


def split_keywords(text: str) -> list[str]:
    return [k.strip() for k in (text or "").split(",") if k.strip()]


def check_meta(name: str, row: dict | None) -> tuple[list[str], list[str]]:
    if row is None:
        return ["meta.csv에 행이 없음"], []
    errors, warns = [], []
    if len(name) >= 240:
        errors.append("파일명이 240자 이상")
    title = (row.get("elementName") or "").strip()
    if not title or len(title) > 100 or not ALLOWED.match(title):
        errors.append("elementName: 1~100자, 한글·영문·숫자·공백·하이픈만")
    words = split_keywords(row.get("keywords", ""))
    if not 1 <= len(words) <= 25:
        errors.append(f"keywords {len(words)}개(1~25개)")
    elif not 12 <= len(words) <= 15:
        warns.append(f"keywords {len(words)}개(팀 기준 12~15개)")
    bad = [k for k in words if len(k) > 50 or not ALLOWED.match(k)]
    if bad:
        errors.append(f"keywords 형식 위반: {', '.join(bad)}")
    return errors, warns


def read_rows(path: Path) -> dict[str, dict]:
    """엑셀이 저장한 CP949 CSV도 읽는다."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949")
    rows: dict[str, dict] = {}
    for row in csv.DictReader(text.splitlines()):
        name = (row.get("fileName") or "").strip()
        if name in rows:
            sys.exit(f"{path.name}에 fileName 중복: {name}")
        if name:
            rows[name] = row
    return rows


def overlap_warnings(rows: list[dict]) -> list[str]:
    """이번 묶음 안에서 앞 5개 검색어가 4개 이상 같은 쌍(팀 키워드 규칙)."""
    heads = [(r["fileName"], set(split_keywords(r["keywords"])[:5])) for r in rows]
    return [f"{a} ↔ {b}: 앞 5개 중 {len(x & y)}개 같음"
            for i, (a, x) in enumerate(heads) for b, y in heads[i + 1:] if len(x & y) >= 4]


def preview(paths: list[Path], out: Path, cell: int = 320, cols: int = 5) -> None:
    """잔여물이 보이도록 진한 분홍 배경에 모아 붙인다."""
    if not paths:
        return
    rows = (len(paths) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * (cell + 24)), "#C2185B")
    draw = ImageDraw.Draw(sheet)
    for i, path in enumerate(paths):
        with Image.open(path) as opened:
            thumb = opened.convert("RGBA")
        thumb.thumbnail((cell - 16, cell - 16))
        x, y = (i % cols) * cell, (i // cols) * (cell + 24)
        sheet.paste(thumb, (x + (cell - thumb.width) // 2, y + (cell - thumb.height) // 2), thumb)
        draw.text((x + 8, y + cell + 4), str(i + 1), fill="white")
    sheet.save(out)


def run(src: Path, meta: Path, out: Path, sample: Path | None = None) -> int:
    if out.resolve() == src.resolve() or (out / "png").resolve() == src.resolve():
        sys.exit("결과폴더는 원본폴더와 달라야 합니다(원본 보호)")
    files = sorted(p for p in src.iterdir() if p.suffix.lower() == ".png")
    if not files:
        sys.exit(f"PNG가 없습니다: {src}")
    metadata = read_rows(meta)
    ids = read_rows(sample) if sample else {}
    out.mkdir(parents=True, exist_ok=True)
    report, rows, done, failed = [], [], [], 0
    for path in files:
        name = path.stem
        dst = out / "png" / f"{name}.png"
        dst.unlink(missing_ok=True)  # 지난 실행의 결과가 남지 않게
        errors, checks = process_image(path, dst)
        meta_errors, warns = check_meta(name, metadata.get(name))
        errors += meta_errors
        report.append(f"[{'실패' if errors else '통과'}] {path.name}")
        report += [f"  - 실패: {e}" for e in errors] + [f"  - 확인: {c}" for c in checks + warns]
        if errors:
            failed += 1
            dst.unlink(missing_ok=True)
            continue
        done.append(dst)
        row = metadata[name]
        rows.append({"fileName": name, "uniqueId": (ids.get(name) or {}).get("uniqueId", ""),
                     "elementName": row["elementName"].strip(),
                     "keywords": ",".join(split_keywords(row["keywords"])),
                     "tier": "Premium", "contentType": "PNG element"})
    report += [f"[확인] {w}" for w in overlap_warnings(rows)]
    missing = sorted(set(metadata) - {p.stem for p in files})
    report += [f"[확인] meta.csv에만 있음: {m}" for m in missing]
    report.append(f"합계: 통과 {len(rows)} / 실패 {failed}")
    report.append("직접 확인: AI 가짜 문자·형태 왜곡(preview.png), 업로드 화면의 생성형 AI 체크")
    (out / "report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    with open(out / "upload.csv", "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    preview(done, out / "preview.png")
    print("\n".join(report))
    return 1 if failed else 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="미리캔버스 PNG 검수·CSV 생성")
    ap.add_argument("src", type=Path)
    ap.add_argument("--meta", type=Path, required=True)
    ap.add_argument("--sample", type=Path, help="디자인허브에서 받은 CSV(uniqueId를 가져옴)")
    ap.add_argument("--out", type=Path, default=Path("result"))
    args = ap.parse_args()
    return run(args.src, args.meta, args.out, args.sample)


if __name__ == "__main__":
    sys.exit(main())
