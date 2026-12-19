import tempfile
import unittest
from pathlib import Path

from book.glossary import import_csv, missing_terms, parse, render


class GlossaryTests(unittest.TestCase):
    def test_sort_and_preserve_notes(self):
        rows = [("map", "地图", "说明<br>备注"), ("arena", "战斗场地", "")]
        text = render(rows)
        self.assertEqual(parse(text), rows[::-1])
        self.assertEqual(render(parse(text)), text)
        misplaced = text.replace("## A", "## B")
        with self.assertRaises(ValueError):
            parse(misplaced)
        self.assertEqual(render(parse(misplaced, strict=False)), text)

    def test_reject_duplicates_and_bad_columns(self):
        with self.assertRaises(ValueError):
            render([("POI（Point Of Interest）", "待译", ""),
                    ("poi (Point of interest)", "兴趣点", "")])
        text = render([("map", "地图", "")])
        with self.assertRaises(ValueError):
            parse(text.replace("地图", "地图 | 隐藏列"), strict=False)
        with self.assertRaises(ValueError):
            parse(text.replace("地图", ""))

    def test_csv_explicit_columns(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d)/"example.csv"
            f.write_text('原文,译文,含义,其他\nmap,地图,"a|b\nc",private\n', encoding="utf-8-sig")
            rows = import_csv(f, ["原文", "译文", "含义"], [])
            self.assertEqual(rows, [("map", "地图", "a&#124;b<br>c")])
            self.assertEqual(import_csv(f, ["原文", "译文", "含义"], rows), rows)
            with self.assertRaises(ValueError):
                import_csv(f, ["原文", "译文"], [("MAP", "冲突", "")])

    def test_manual_check(self):
        rows = [("circulation", "交通", "迭代译名：空间流线"),
                ("layout", "关卡草图／关卡布局", ""), ("map", "地图", ""),
                ("art pass", "待译", "")]
        en = "Circulation, layout, mapping, art pass. https://example.org/map"
        self.assertEqual(list(missing_terms(rows, en, "空间流线和关卡布局")), [])
        self.assertEqual(list(missing_terms(rows, "MAP", "")), [("map", "地图")])
