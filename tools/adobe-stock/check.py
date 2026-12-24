"""어도비 스톡 SVG 벡터 제출 전 검수 (표준 라이브러리만 사용).

  python check.py 원본폴더 [--meta meta.csv] [--out 결과폴더] [--resize] [--no-preview]

원본은 수정하지 않는다. 결과폴더에 report.txt, upload.csv(통과 파일만), preview/*.png를 만든다.
--resize는 15MP 미달 파일의 크기만 키운 사본을 결과폴더/svg/에 만들고 그 사본을 검수한다.
meta.csv 열: Filename, Title, Keywords, Category (Keywords는 쉼표 구분)

규격 근거 (helpx.adobe.com/stock/contributor, 2026-06-11 갱신):
  벡터 15~65MP, 45MB 이하, RGB, 아트보드 시작점 (0,0)
  CSV 파일명 30자, 제목 70자(쉼표 없음), 키워드 50개
유사 콘텐츠·그림 품질·IP는 자동 판정하지 못한다. 사람이 따로 확인해야 한다.
"""
from __future__ import annotations

import argparse
import csv
import math
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

MIN_MP, MAX_MP, TARGET_MP, MAX_BYTES = 15.0, 65.0, 16.1, 45_000_000
MAX_NAME, MAX_TITLE, MAX_KEYWORDS = 30, 70, 50
MIN_SIDE, MAX_SIDE = 1000, 4800  # 디자인 지침의 권장 픽셀 범위(경고만)
COLUMNS = ["Filename", "Title", "Keywords", "Category"]
# 상표·실존 인물·캐릭터 예시 목록. --banned 파일(한 줄에 하나)로 추가한다.
BANNED = ["disney", "marvel", "pokemon", "pikachu", "nintendo", "sanrio", "hello kitty",
          "bts", "blackpink", "samsung", "apple", "google", "seoul mascot", "official"]
NUMBER = re.compile(r"^\s*([0-9]*\.?[0-9]+)\s*(px)?\s*$")


def local(name: str) -> str:
    return name.rsplit("}", 1)[-1]


def pixels(value: str | None) -> float | None:
    m = NUMBER.match(value or "")
    return float(m.group(1)) if m else None


def style_of(el: ET.Element) -> dict[str, str]:
    pairs = (p.split(":", 1) for p in el.get("style", "").split(";") if ":" in p)
    return {k.strip().lower(): v.strip().lower() for k, v in pairs}


def check_svg(path: Path) -> tuple[list[str], list[str]]:
    """(오류, 확인 필요) 목록. 오류가 하나라도 있으면 upload.csv에서 뺀다."""
    errors: list[str] = []
    warns: list[str] = []
    size = path.stat().st_size
    if size > MAX_BYTES:
        errors.append(f"파일 {size / 1e6:.1f}MB: 45MB 초과")
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        return errors + ["DOCTYPE/ENTITY 선언이 있음: 제거 후 다시 검수"], warns
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as e:
        return errors + [f"XML 오류: {e}"], warns
    if local(root.tag) != "svg":
        return errors + ["XML 최상위가 svg가 아님"], warns

    w, h = pixels(root.get("width")), pixels(root.get("height"))
    if not w or not h:
        errors.append("width/height가 없거나 px 숫자가 아님: 아트보드 크기를 알 수 없음")
    else:
        mp = w * h / 1e6
        if not MIN_MP <= mp <= MAX_MP:
            errors.append(f"아트보드 {w:g}x{h:g} = {mp:.2f}MP: 15~65MP 밖")
        if max(w, h) > MAX_SIDE or min(w, h) < MIN_SIDE:
            warns.append(f"변 길이 {w:g}x{h:g}: 디자인 권장 {MIN_SIDE}~{MAX_SIDE}px 밖")
    view = root.get("viewBox", "").replace(",", " ").split()
    if view and (len(view) != 4 or float_or_none(view[0]) != 0 or float_or_none(view[1]) != 0):
        errors.append("viewBox 시작점이 (0,0)이 아님")
    if any(pixels(root.get(a)) != 0 for a in ("x", "y") if root.get(a) is not None):
        errors.append("svg의 x/y가 (0,0)이 아님")

    found: set[str] = set()
    strokes = hidden = masks = 0
    for el in root.iter():
        tag, style = local(el.tag), style_of(el)
        if tag == "image":
            found.add("내장/연결 래스터 이미지(<image>)")
        elif tag in ("text", "tspan", "textPath", "font", "font-face"):
            found.add("윤곽선 처리 안 한 텍스트")
        elif tag == "filter":
            found.add("필터 효과")
        elif tag in ("script", "foreignObject"):
            found.add(f"허용되지 않는 <{tag}>")
        elif tag in ("mask", "clipPath", "pattern"):
            masks += 1
        css = (el.text or "") if tag == "style" else ""
        values = list(el.attrib.values()) + [css]
        joined = " ".join(values).lower()
        if el.get("filter", "none") != "none" or style.get("filter", "none") != "none" \
                or re.search(r"(?<![-\w])filter\s*:\s*(?!none)", css):
            found.add("필터 효과")
        if "device-cmyk" in joined or "icc-color" in joined:
            found.add("CMYK/ICC 색상(RGB만 가능)")
        if "@font-face" in css or "@import" in css:
            found.add("외부 글꼴/스타일 참조(텍스트 관련)")
        if re.search(r"url\(\s*['\"]?(https?:|//|file:)", joined) or any(
                local(k) == "href" and re.match(r"\s*(https?:|//|file:)", v)
                for k, v in el.attrib.items()):
            found.add("외부 파일 링크")
        stroke = style.get("stroke", el.get("stroke", "none"))
        strokes += stroke != "none"
        hidden += (style.get("display", el.get("display")) == "none"
                   or style.get("visibility", el.get("visibility")) == "hidden"
                   or float_or_none(style.get("opacity", el.get("opacity"))) == 0)
    errors += sorted(found)
    if not any(local(el.tag) == "g" and el.get("id") for el in root.iter()):
        warns.append("이름 있는 레이어/그룹(<g id>)이 없음")
    if strokes:
        warns.append(f"선(stroke) {strokes}곳: 면으로 변환 권장")
    if hidden:
        warns.append(f"숨은 오브젝트 {hidden}개")
    if masks:
        warns.append(f"마스크/클리핑/패턴 {masks}개: 다른 편집기에서 렌더링 확인")
    return errors, warns


def float_or_none(value: str | None) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def check_meta(row: dict[str, str], banned: list[str]) -> list[str]:
    errors = []
    name, title = row.get("Filename", "").strip(), row.get("Title", "").strip()
    keywords = [k.strip().lower() for k in row.get("Keywords", "").split(",") if k.strip()]
    if len(name) > MAX_NAME:
        errors.append(f"파일명 {len(name)}자: 30자 초과")
    if not title:
        errors.append("제목이 비어 있음")
    if len(title) > MAX_TITLE:
        errors.append(f"제목 {len(title)}자: 70자 초과")
    if "," in title:
        errors.append("제목에 쉼표")
    if not keywords:
        errors.append("키워드가 비어 있음")
    if len(keywords) > MAX_KEYWORDS:
        errors.append(f"키워드 {len(keywords)}개: 50개 초과")
    dup = sorted({k for k in keywords if keywords.count(k) > 1})
    if dup:
        errors.append(f"키워드 중복: {', '.join(dup)}")
    target = " | ".join([title.lower(), *keywords])
    hit = [b for b in banned if re.search(rf"(?<![a-z0-9]){re.escape(b.lower())}(?![a-z0-9])", target)]
    if hit:
        errors.append(f"금지어: {', '.join(hit)}")
    return errors


def resize_svg(text: str) -> str:
    """15MP 미만이면 루트의 width/height만 바꾼다. 그 밖의 내용은 그대로 둔다."""
    m = re.search(r"<svg\b[^>]*>", text)
    if not m:
        return text
    tag = m.group(0)
    attr = {k: re.search(rf"\s{k}\s*=\s*([\"'])(.*?)\1", tag) for k in ("width", "height", "viewBox")}
    if not (attr["width"] and attr["height"]):
        return text
    w, h = pixels(attr["width"].group(2)), pixels(attr["height"].group(2))
    if not w or not h or w * h / 1e6 >= MIN_MP:
        return text
    scale = math.sqrt(TARGET_MP * 1e6 / (w * h))
    new_w, new_h = math.ceil(w * scale), math.ceil(h * scale)
    new = tag.replace(attr["width"].group(0), f' width="{new_w}"', 1)
    new = new.replace(attr["height"].group(0), f' height="{new_h}"', 1)
    if not attr["viewBox"]:
        new = new.replace("<svg", f'<svg viewBox="0 0 {w:g} {h:g}"', 1)
    return text[:m.start()] + new + text[m.end():]


def find_chrome() -> str | None:
    names = ["chromium", "chromium-browser", "google-chrome", "chrome", "msedge"]
    fixed = [os.environ.get("CHROME"), "/opt/pw-browsers/chromium",
             r"C:\Program Files\Google\Chrome\Application\chrome.exe",
             r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
             "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    for c in fixed + [shutil.which(n) for n in names]:
        if c and Path(c).is_file():
            return c
    return None


def render_preview(chrome: str, svg: Path, png: Path) -> bool:
    """긴 변 1200px 미리보기. 흰 배경 HTML에 <img>로 넣어 SVG 스크립트는 실행되지 않는다."""
    page = png.with_suffix(".html")
    page.write_text('<body style="margin:0;background:#fff"><img style="width:100vw;height:100vh;'
                    f'object-fit:contain" src="{svg.resolve().as_uri()}">', encoding="utf-8")
    cmd = [chrome, "--headless", "--disable-gpu", "--window-size=1200,1200",
           f"--screenshot={png.resolve()}", page.resolve().as_uri()]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        cmd.insert(1, "--no-sandbox")
    png.unlink(missing_ok=True)
    try:
        subprocess.run(cmd, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass
    page.unlink()
    return png.is_file()


def read_meta(path: Path) -> dict[str, dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    missing = {"Filename", "Title", "Keywords"} - set(rows[0] if rows else [])
    if missing:
        raise SystemExit(f"meta.csv에 열이 없음: {', '.join(sorted(missing))}")
    return {r["Filename"].strip(): r for r in rows}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="어도비 스톡 SVG 검수")
    ap.add_argument("src", type=Path)
    ap.add_argument("--meta", type=Path)
    ap.add_argument("--banned", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--resize", action="store_true")
    ap.add_argument("--no-preview", action="store_true")
    a = ap.parse_args(argv)

    files = sorted(p for p in a.src.iterdir() if p.suffix.lower() == ".svg") if a.src.is_dir() else []
    if not files:
        print(f"SVG 파일이 없음: {a.src}")
        return 2
    out = a.out or a.src / "검수결과"
    out.mkdir(parents=True, exist_ok=True)
    if a.resize and (out / "svg").resolve() == a.src.resolve():
        raise SystemExit("--out이 원본을 덮어쓰게 됨: 다른 폴더를 지정")
    meta = read_meta(a.meta) if a.meta else None
    banned = BANNED + ([x.strip() for x in a.banned.read_text(encoding="utf-8-sig").splitlines()
                        if x.strip()] if a.banned else [])
    chrome = None if a.no_preview else find_chrome()

    lines, passed, failed = [], [], 0
    for src in files:
        target = src
        if a.resize:
            (out / "svg").mkdir(exist_ok=True)
            target = out / "svg" / src.name
            target.write_bytes(resize_svg(src.read_bytes().decode("utf-8", "surrogateescape"))
                               .encode("utf-8", "surrogateescape"))
        errors, warns = check_svg(target)
        row = meta.get(src.name) if meta is not None else None
        if meta is not None:
            errors += check_meta(row, banned) if row else ["meta.csv에 이 파일의 행이 없음"]
        lines.append(f"[{'불가' if errors else '통과'}] {src.name}")
        lines += [f"  오류: {e}" for e in errors] + [f"  확인: {x}" for x in warns]
        if row:
            first = [k.strip() for k in row["Keywords"].split(",") if k.strip()][:10]
            lines.append(f"  앞 10개 키워드(순서 직접 확인): {', '.join(first)}")
        if errors:
            failed += 1
        elif row:
            passed.append(row)
        if chrome:
            (out / "preview").mkdir(exist_ok=True)
            if not render_preview(chrome, target, out / "preview" / f"{src.stem}.png"):
                lines.append("  확인: 미리보기 생성 실패")
    if not chrome and not a.no_preview:
        lines.append("미리보기 생략: Chrome/Edge를 찾지 못함 (CHROME 환경변수로 경로 지정)")
    for name in sorted(set(meta or {}) - {p.name for p in files}):
        lines.append(f"확인: meta.csv의 {name} 파일이 폴더에 없음")
    lines.append(f"\n전체 {len(files)}건 / 통과 {len(files) - failed}건 / 불가 {failed}건")
    lines.append("자동 검수 제외: 유사 콘텐츠, 그림 품질, IP, 업로드 화면의 '생성형 AI 사용' 체크")

    if meta is not None:
        with open(out / "upload.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, COLUMNS, extrasaction="ignore", restval="")
            w.writeheader()
            w.writerows(passed)
    report = "\n".join(lines) + "\n"
    (out / "report.txt").write_text(report, encoding="utf-8")
    print(report)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
