import csv
import tempfile
import unittest
from pathlib import Path

import check

NS = 'xmlns="http://www.w3.org/2000/svg"'


def svg(body='<g id="a"><path d="M0 0h10v10z" fill="#123456"/></g>',
        w="4000", h="4000", vb="0 0 1000 1000", extra=""):
    return f'<svg {NS} width="{w}" height="{h}" viewBox="{vb}" {extra}>{body}</svg>'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text, name="a.svg"):
        p = self.dir / name
        p.write_text(text, encoding="utf-8")
        return p

    def errors(self, text):
        return " | ".join(check.check_svg(self.write(text))[0])


class SvgTest(Base):
    def test_clean_file_passes(self):
        errors, warns = check.check_svg(self.write(svg()))
        self.assertEqual(errors, [])
        self.assertEqual(warns, [])

    def test_artboard_range(self):
        self.assertIn("11.74MP", self.errors(svg(w="2867", h="4096")))
        self.assertIn("MP", self.errors(svg(w="9000", h="9000")))
        self.assertIn("width/height", self.errors(svg(w="100%", h="100%")))

    def test_origin(self):
        self.assertIn("(0,0)", self.errors(svg(vb="10 0 1000 1000")))
        self.assertIn("(0,0)", self.errors(svg(extra='x="5"')))

    def test_forbidden_content(self):
        cases = {
            "래스터": '<image href="data:image/png;base64,AA=="/>',
            "텍스트": '<text>hi</text>',
            "필터": '<filter id="f"/>',
            "script": '<script/>',
            "foreignObject": '<foreignObject/>',
            "CMYK": '<path d="M0 0" fill="device-cmyk(0 0 0 1)"/>',
            "외부": '<use href="http://example.com/x.svg#a"/>',
        }
        for word, body in cases.items():
            with self.subTest(word):
                self.assertIn(word, self.errors(svg(f'<g id="a">{body}</g>')))

    def test_filter_in_style(self):
        body = '<g id="a"><path d="M0 0" style="filter:blur(2px)"/></g>'
        self.assertIn("필터", self.errors(svg(body)))

    def test_broken_xml_and_entities(self):
        self.assertIn("XML", self.errors("<svg"))
        self.assertIn("DOCTYPE", self.errors('<!DOCTYPE svg [<!ENTITY a "b">]>' + svg()))

    def test_file_size(self):
        self.assertIn("45MB", self.errors(svg(f'<g id="a"><!--{"x" * 45_000_001}--></g>')))

    def test_warnings(self):
        body = '<path d="M0 0" stroke="#000"/><path d="M0 0" display="none"/>'
        joined = " | ".join(check.check_svg(self.write(svg(body)))[1])
        for word in ("레이어", "선(stroke)", "숨은"):
            self.assertIn(word, joined)


class MetaTest(unittest.TestCase):
    def row(self, **kw):
        base = {"Filename": "a.svg", "Title": "Korean hahoe mask front view",
                "Keywords": "hahoe mask, korea", "Category": "8"}
        return {**base, **kw}

    def errors(self, row):
        return " | ".join(check.check_meta(row, check.BANNED))

    def test_ok(self):
        self.assertEqual(self.errors(self.row()), "")

    def test_limits(self):
        self.assertIn("30자", self.errors(self.row(Filename="x" * 27 + ".svg")))
        self.assertIn("70자", self.errors(self.row(Title="a" * 71)))
        self.assertIn("쉼표", self.errors(self.row(Title="mask, korea")))
        self.assertIn("50개", self.errors(self.row(Keywords=",".join(f"k{i}" for i in range(51)))))
        self.assertIn("중복", self.errors(self.row(Keywords="Mask, mask")))
        self.assertIn("비어", self.errors(self.row(Keywords=" ")))

    def test_banned_is_whole_word(self):
        self.assertIn("금지어", self.errors(self.row(Keywords="Disney, mask")))
        self.assertIn("금지어", self.errors(self.row(Title="BTS light stick")))
        self.assertEqual(self.errors(self.row(Keywords="doubts, pineapple")), "")


class ResizeTest(Base):
    def test_resize_reaches_range_and_keeps_body(self):
        src = svg(w="2867", h="4096", vb="0 0 700 1000")
        out = check.resize_svg(src)
        self.assertIn('viewBox="0 0 700 1000"', out)
        self.assertEqual(check.check_svg(self.write(out))[0], [])
        self.assertEqual(out.split(">", 1)[1], src.split(">", 1)[1])

    def test_resize_adds_viewbox(self):
        out = check.resize_svg(f'<svg {NS} width="1000" height="1000"><g id="a"/></svg>')
        self.assertIn('viewBox="0 0 1000 1000"', out)

    def test_resize_leaves_passing_file(self):
        self.assertEqual(check.resize_svg(svg()), svg())


class MainTest(Base):
    def test_end_to_end(self):
        self.write(svg(), "good.svg")
        self.write(svg('<g id="a"><text>x</text></g>'), "bad.svg")
        with open(self.dir / "meta.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Filename", "Title", "Keywords", "Category"])
            w.writerow(["good.svg", "Good mask", "mask", "8"])
            w.writerow(["bad.svg", "Bad mask", "mask", "8"])
        out = self.dir / "out"
        code = check.main([str(self.dir), "--meta", str(self.dir / "meta.csv"),
                           "--out", str(out), "--no-preview"])
        self.assertEqual(code, 1)
        upload = (out / "upload.csv").read_text(encoding="utf-8")
        self.assertIn("good.svg", upload)
        self.assertNotIn("bad.svg", upload)
        self.assertIn("bad.svg", (out / "report.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
