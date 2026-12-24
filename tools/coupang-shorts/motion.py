"""모션그래픽 버전(HyperFrames): make_short.py와 같은 JSON → 30초 안팎의 MP4.

  npm install              (처음 한 번, 이 폴더에서)
  python motion.py products.json --out output/ep1_motion [--music bgm.mp3 --music-license "출처·조건"]

대가성 고지: 기본은 모든 화면. JSON에 "disclosure_mode": "end"를 넣으면 마지막 화면에만 표시하며,
이때는 공정위 심사지침에 따라 업로드 제목이 [광고]로 시작해야 합니다(title 키).
"""
import argparse
import html
import json
import os
import shutil
import subprocess
from pathlib import Path

import make_short as m

HERE = Path(__file__).resolve().parent
NODE = HERE / "node_modules"

CSS = """
@font-face{font-family:'NotoKR';src:url('font.ttf');font-weight:100 900}
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1920px;overflow:hidden;background:#FFF7E8}
#root{position:relative;width:1080px;height:1920px;font-family:'NotoKR';color:#263B55;word-break:keep-all}
.scene{position:absolute;inset:0;overflow:hidden}
.blob{position:absolute;border-radius:50%}
.disc{position:absolute;left:50px;top:118px;width:910px;z-index:9;background:#fff;border:4px solid #263B55;border-radius:24px;padding:14px 22px;font-size:31px;font-weight:600;line-height:1.4;text-align:center}
.brand{position:absolute;left:70px;top:276px;z-index:9;display:flex;gap:14px;align-items:center;font-size:46px;font-weight:900}
.brand i{font-style:normal;width:62px;height:62px;border-radius:50%;background:#263B55;color:#FFD95A;text-align:center;line-height:60px;font-size:42px}
.bar{position:absolute;left:70px;top:356px;width:870px;height:10px;border-radius:5px;background:rgba(38,59,85,.15);z-index:9}
.bar b{display:block;height:100%;width:100%;border-radius:5px;background:#263B55;transform-origin:left center}
.abs{position:absolute;left:70px;width:870px}
.tag{display:inline-block;background:#263B55;color:#FFF7E8;border-radius:40px;padding:8px 34px;font-size:44px;font-weight:800}
.big{font-size:112px;font-weight:900;line-height:1.24;letter-spacing:-2px}
.big span{display:inline-block;margin-right:24px}
.card{background:#fff;border-radius:40px;box-shadow:0 14px 0 rgba(38,59,85,.12)}
.name{font-size:50px;font-weight:800;line-height:1.32}
.price{display:flex;align-items:baseline;gap:18px;font-weight:900;font-size:78px;line-height:1.2}
.price small{font-size:30px;font-weight:600}
.row{display:flex;gap:22px;align-items:flex-start;padding:13px 24px;margin-top:11px;font-size:37px;font-weight:500;line-height:1.36}
.row em{flex:none;min-width:128px;text-align:center;font-style:normal;font-weight:800;font-size:32px;border-radius:30px;padding:3px 14px;background:#75DCC3}
.warn{background:#FFE1D6}
.warn em{background:#263B55;color:#FFD95A}
.check{display:flex;gap:26px;align-items:center;padding:24px 30px;margin-top:22px;font-size:42px;font-weight:700;line-height:1.35}
.check i{flex:none;width:66px;height:66px;border-radius:18px;background:#75DCC3;font-style:normal;text-align:center;line-height:64px;font-size:44px;font-weight:900}
"""

ROW_LABELS = ("막는 자리", "방식", "자취방", "규격")


def esc(text):
    return html.escape(str(text))


def split_row(text, i):
    """'규격(1×20m) — 약 895원/㎡' → ('규격', '1×20m · 약 895원/㎡'). 형식이 다르면 '장점'."""
    head, sep, tail = text.partition(" — ")
    for label in ROW_LABELS:
        if sep and head.startswith(label):
            extra = head[len(label):].strip("() ")
            return label, f"{extra} · {tail}" if extra else tail
    return "장점", text


def window_svg(spot, i):
    """창문 그림 + 다루는 자리(애니메이션 대상 class=hl)."""
    w, h = (600, 330) if i == "h" else (520, 286)
    out = [f'<svg viewBox="0 0 600 330" width="{w}" height="{h}">',
           '<rect x="80" y="30" width="440" height="270" rx="8" fill="#DCEEFC" stroke="#263B55" stroke-width="18"/>',
           '<path d="M300 30V300" stroke="#263B55" stroke-width="14"/>']
    if spot == "gap":
        out += [f'<path class="hl draw w{i}" d="{d}" pathLength="100" stroke="#FF9F1C" stroke-width="18" stroke-linecap="round" fill="none" stroke-dasharray="100"/>'
                for d in ("M80 30H520V300H80Z", "M300 30V300")]
    elif spot == "all":
        out.append(f'<g class="hl sheet w{i}"><rect x="52" y="8" width="496" height="314" rx="12" fill="#75DCC3" fill-opacity=".45" stroke="#FF9F1C" stroke-width="14"/>'
                   + "".join(f'<path d="M{x} 310L{x + 90} 20" stroke="#fff" stroke-width="10"/>' for x in (80, 190, 300, 410)) + "</g>")
    else:
        out += [f'<circle class="hl dot w{i}" cx="{x}" cy="{y}" r="17" fill="#fff" stroke="#FF9F1C" stroke-width="7"/>'
                for y in (80, 140, 200, 260) for x in (125, 185, 245, 355, 415, 475)]
    return "".join(out) + "</svg>"


def scene(i, start, dur, bg, body):
    return (f'<section id="s{i}" class="scene clip" data-start="{start}" data-duration="{dur}" data-track-index="0">'
            f'<div class="wipe" style="position:absolute;inset:0;background:{bg}">{body}</div></section>')


MASCOT = {"hook": "01-thinking", "product": "02-compare", "caution": "03-caution", "verdict": "04-ok"}


def mascot_files(data, base_dir):
    """JSON의 "mascot": "폴더" → 화면 종류별 PNG 경로. 키가 없으면 빈 dict."""
    if not data.get("mascot"):
        return {}
    folder = Path(base_dir) / data["mascot"]
    return {kind: folder / f"check-cat-{name}-rgba.png" for kind, name in MASCOT.items()}


def check_disclosure(data):
    mode = data.get("disclosure_mode", "all")
    if mode not in ("all", "end"):
        return ["disclosure_mode는 all 또는 end입니다"]
    if mode == "end" and not str(data.get("title", "")).startswith("[광고]"):
        return ["마지막 화면에만 고지하려면 'title'이 [광고]로 시작해야 합니다"]
    return []


def build_html(data, base_dir, work, audio_name="bgm.wav"):
    """(HTML, 전체 초, 확인용 시점 목록)."""
    scenes, js, starts = [], [], []
    t = 0.0
    cats = mascot_files(data, base_dir)
    for kind, src in cats.items():
        shutil.copyfile(src, work / f"cat-{kind}.png")

    def cat(kind, style):
        """정지형 마스코트(움직임 없음)."""
        return f'<img class="cat" src="cat-{kind}.png" style="{style}">' if cats else ""

    def add(dur, bg, body, anim):
        nonlocal t
        i = len(scenes)
        scenes.append(scene(i, t, dur, bg, body))
        starts.append((t, dur))
        if i:
            js.append(f'tl.fromTo("#s{i} .wipe",{{clipPath:"circle(0% at 50% 62%)"}},{{clipPath:"circle(120% at 50% 62%)",duration:.45,ease:"power2.inOut"}},{t});')
        js.extend(anim(i, t))
        t = round(t + dur, 3)

    # 1) 후크: 단어가 하나씩. 창문·찬바람은 창문 자리(spot)를 다루는 편에만
    window = any(p.get("spot") in m.SPOTS for p in data["products"])
    tag = data.get("tag") or ("새는 자리별 비교" if window else "")
    words = "".join(f"<span>{esc(w)}</span>" for w in data["hook"].split())
    wind = "".join(f'<div class="wind" style="position:absolute;left:-360px;top:{y}px;width:{w}px;height:16px;border-radius:8px;background:#77BDF2"></div>'
                   for y, w in ((1150, 300), (1245, 210), (1340, 340), (1435, 250))) if window else ""
    head = f'<div class="abs" style="top:440px"><span class="tag">{esc(tag)}</span></div>' if tag else ""
    art = (f'<div class="abs hookwin" style="top:1120px;text-align:{"left" if cats else "center"};'
           f'transform-origin:{"left" if cats else "center"} top">{window_svg("gap", "h")}</div>') if window else ""
    hook_cat = cat("hook", f"position:absolute;left:{600 if window else 290}px;top:{1060 if window else 1140}px;width:{380 if window else 370}px")
    blob = '<div class="blob" style="right:-180px;top:380px;width:520px;height:520px;background:#FFF7E8;opacity:.55"></div>'
    add(3.0, "#FFD95A",
        f'{blob}{wind}{head}<div class="abs big" style="top:560px">{words}</div>{art}{hook_cat}',
        lambda i, s: [
            f'tl.fromTo("#s{i} .tag",{{scale:0}},{{scale:1,duration:.3,ease:"back.out(2)"}},{s});',
            f'tl.fromTo("#s{i} .big span",{{y:70,opacity:0}},{{y:0,opacity:1,duration:.35,ease:"back.out(1.8)",stagger:.11}},{s + .05});',
            f'tl.fromTo("#s{i} .hookwin",{{scale:.7,opacity:0}},{{scale:1,opacity:1,duration:.5,ease:"back.out(1.6)"}},{s + .5});',
            f'tl.fromTo("#s{i} .draw",{{strokeDashoffset:100}},{{strokeDashoffset:0,duration:1.0,ease:"power1.inOut"}},{s + .9});',
            f'tl.fromTo("#s{i} .wind",{{x:0}},{{x:1600,duration:1.6,ease:"power1.in",stagger:.18}},{s + .6});',
        ])

    # 2) 상품별
    colors = ("#FFF7E8", "#D5F5ED", "#FFF0B8")
    for n, p in enumerate(data["products"]):
        if p.get("image"):
            src = Path(base_dir) / p["image"]
            name = f"product{n}{src.suffix.lower()}"
            shutil.copyfile(src, work / name)
            art = f'<img class="art" src="{name}" style="max-width:600px;max-height:286px;margin:0 auto">'
        elif p.get("spot") in m.SPOTS:
            art = f'<div class="art">{window_svg(p["spot"], n)}</div>'
        else:
            art = ""
        price = f"{p['price']:,}원" if isinstance(p["price"], int) else p["price"]
        rows = "".join(f'<div class="card row"><em>{label}</em><div>{esc(value)}</div></div>'
                       for label, value in (split_row(x, k) for k, x in enumerate(p["pros"])))
        warns = "<br>".join(esc(c) for c in p["cons"])
        body = (f'<div class="abs" style="top:396px"><span class="tag">{esc(p.get("badge") or f"후보 {n + 1}")}</span></div>'
                f'<div class="abs card" style="top:484px;height:312px;padding-top:13px;text-align:center;{"display:flex;justify-content:center;gap:30px" if cats else ""}">{art}{cat("product", "width:286px;height:286px")}</div>'
                f'<div class="abs" style="top:818px"><div class="name">{esc(p["name"])}</div>'
                f'<div class="price"><span>{esc(price)}</span><small>{esc(data["checked_date"])} 확인, 변동 가능</small></div>'
                f'{rows}<div class="card row warn"><em>주의</em><div>{warns}</div></div></div>')
        anim = lambda i, s: [
            f'tl.fromTo("#s{i} .tag",{{x:-500}},{{x:0,duration:.35,ease:"back.out(1.6)"}},{s + .15});',
            f'tl.fromTo("#s{i} .card:not(.row)",{{scale:.85,opacity:0}},{{scale:1,opacity:1,duration:.4,ease:"back.out(1.7)"}},{s + .2});',
            f'tl.fromTo("#s{i} .name",{{y:40,opacity:0}},{{y:0,opacity:1,duration:.3}},{s + .35});',
            f'tl.fromTo("#s{i} .price",{{scale:.6,opacity:0,transformOrigin:"left center"}},{{scale:1,opacity:1,duration:.35,ease:"back.out(2)"}},{s + .55});',
            f'tl.fromTo("#s{i} .row",{{x:900,opacity:0}},{{x:0,opacity:1,duration:.4,ease:"power3.out",stagger:.28}},{s + .8});',
        ] + ([f'tl.fromTo("#s{i} .draw",{{strokeDashoffset:100}},{{strokeDashoffset:0,duration:.9,ease:"power1.inOut"}},{s + .6});'] if p.get("spot") == "gap" and not p.get("image") else []) \
          + ([f'tl.fromTo("#s{i} .sheet",{{y:-360}},{{y:0,duration:.8,ease:"bounce.out"}},{s + .6});'] if p.get("spot") == "all" and not p.get("image") else []) \
          + ([f'tl.fromTo("#s{i} .dot",{{scale:0,transformOrigin:"50% 50%"}},{{scale:1,duration:.3,ease:"back.out(3)",stagger:.03}},{s + .6});'] if p.get("spot") == "glass" and not p.get("image") else [])
        add(6.0, colors[n % 3], body, anim)

    # 3) 주의점
    if data.get("cautions"):
        items = "".join(f'<div class="card check"><i>✓</i><div>{esc(c)}</div></div>' for c in data["cautions"][:4])
        add(5.0, "#75DCC3",
            f'<div class="abs big" style="top:440px;font-size:86px">{esc(data.get("cautions_title", "주의할 점"))}</div>'
            f'<div class="abs" style="top:575px">{items}</div>' + cat("caution", "position:absolute;left:560px;top:1090px;width:380px"),
            lambda i, s: [
                f'tl.fromTo("#s{i} .big",{{y:-60,opacity:0}},{{y:0,opacity:1,duration:.35}},{s + .15});',
                f'tl.fromTo("#s{i} .check",{{x:-960}},{{x:0,duration:.4,ease:"back.out(1.3)",stagger:.45}},{s + .4});',
                f'tl.fromTo("#s{i} .check i",{{scale:0,rotate:-90}},{{scale:1,rotate:0,duration:.3,ease:"back.out(3)",stagger:.45}},{s + .7});',
            ])

    # 4) 결론
    words = "".join(f"<span>{esc(w)}</span>" for w in data["verdict"].split())
    add(4.0, "#FFD95A",
        f'<div class="abs" style="top:450px"><span class="tag">이런 분께 추천</span></div>'
        f'<div class="abs big" style="top:575px;font-size:72px;line-height:1.45">{words}</div>'
        f'<div class="abs card cta" style="top:1250px;padding:30px;text-align:center;font-size:42px;font-weight:800">상품명은 고정 댓글에서 확인하세요</div>' + cat("verdict", "position:absolute;left:720px;top:372px;width:200px"),
        lambda i, s: [
            f'tl.fromTo("#s{i} .big span",{{y:40,opacity:0}},{{y:0,opacity:1,duration:.25,stagger:.07}},{s + .3});',
            f'tl.fromTo("#s{i} .cta",{{y:200,opacity:0}},{{y:0,opacity:1,duration:.45,ease:"back.out(1.6)"}},{s + 1.5});',
        ])

    total = t
    disc = m.DISCLOSURE + (f" {m.AI_PERSON}" if data.get("ai_person") else "")
    disc_start = starts[-1][0] if data.get("disclosure_mode") == "end" else 0
    disc_box = (f'<div class="disc clip" data-start="{disc_start}" data-duration="{round(total - disc_start, 3)}" '
                f'data-track-index="1">{esc(disc)}</div>')
    page = f"""<!doctype html>
<html lang="ko"><head><meta charset="UTF-8"><meta name="viewport" content="width=1080, height=1920">
<script src="gsap.min.js"></script><style>{CSS}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total}" data-width="1080" data-height="1920">
{"".join(scenes)}
{disc_box}
<div class="brand"><i>?</i>사도될까?</div>
<div class="bar"><b id="prog"></b></div>
<audio id="bgm" src="{audio_name}" data-start="0" data-duration="{total}" data-track-index="2" data-volume="1"></audio>
</div>
<script>
const tl = gsap.timeline({{paused:true}});
tl.fromTo("#prog",{{scaleX:0}},{{scaleX:1,duration:{total},ease:"none"}},0);
{chr(10).join(js)}
window.__timelines = window.__timelines || {{}};
window.__timelines["main"] = tl;
</script></body></html>"""
    return page, total, [round(s + d - 0.4, 2) for s, d in starts]


def hyperframes(*args):
    cli = NODE / ".bin" / ("hyperframes.cmd" if os.name == "nt" else "hyperframes")
    if not cli.exists():
        raise SystemExit("먼저 이 폴더에서 'npm install'을 실행해 주세요.")
    env = dict(os.environ, DO_NOT_TRACK="1", HYPERFRAMES_NO_TELEMETRY="1")
    subprocess.run([str(cli), *args], check=True, env=env)


def build_project(json_path, out, music=None, music_license=None):
    json_path, out = Path(json_path), Path(out).resolve()
    data = json.loads(json_path.read_text(encoding="utf-8-sig"))
    errors = m.validate(data) + check_disclosure(data)
    errors += [f"마스코트 파일 없음: {f}" for f in mascot_files(data, json_path.parent).values() if not f.exists()]
    if music and not music_license:
        errors.append("--music을 쓰려면 --music-license에 출처·라이선스를 적어야 합니다")
    if errors:
        raise SystemExit("입력 오류:\n- " + "\n- ".join(errors))
    m.ensure_font()
    work = out / "project"
    work.mkdir(parents=True, exist_ok=True)
    audio_name = f"bgm{Path(music).suffix.lower()}" if music else "bgm.wav"
    page, total, marks = build_html(data, json_path.parent, work, audio_name)
    (work / "index.html").write_text(page, encoding="utf-8")
    shutil.copyfile(m.FONT_PATH, work / "font.ttf")
    gsap = NODE / "gsap" / "dist" / "gsap.min.js"
    if not gsap.exists():
        raise SystemExit("먼저 이 폴더에서 'npm install'을 실행해 주세요.")
    shutil.copyfile(gsap, work / "gsap.min.js")
    if music:
        shutil.copyfile(music, work / audio_name)
    else:
        m.make_bgm(work / audio_name, total, seed=len(data["hook"]))
    note = f"외부 음원: {Path(music).name} / {music_license}" if music else "자체 합성음(외부 샘플 없음)"
    (out / "audio_license.txt").write_text(note + "\n", encoding="utf-8")
    if data.get("title"):
        (out / "title.txt").write_text(data["title"] + "\n", encoding="utf-8")
    description, comment = m.post_texts(data)
    (out / "description.txt").write_text(description, encoding="utf-8")
    (out / "pinned_comment.txt").write_text(comment, encoding="utf-8")
    return work, total, marks


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("json_path")
    ap.add_argument("--out", default="output/motion")
    ap.add_argument("--music")
    ap.add_argument("--music-license")
    a = ap.parse_args(argv)
    work, total, _ = build_project(a.json_path, a.out, a.music, a.music_license)
    video = work.parent / "short.mp4"
    hyperframes("render", str(work), "-o", str(video), "-q", "delivery")
    print(f"완료: {video} ({total}초)")


if __name__ == "__main__":
    main()
