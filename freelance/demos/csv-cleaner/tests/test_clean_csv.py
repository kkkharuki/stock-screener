import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clean_csv as cc  # noqa: E402


class NormalizeTest(unittest.TestCase):
    def test_phone(self):
        self.assertEqual(cc.normalize_phone("０９０１２３４５６７８"), "090-1234-5678")
        self.assertEqual(cc.normalize_phone("+81 90 1234 5678"), "090-1234-5678")
        self.assertEqual(cc.normalize_phone("0312345678"), "03-1234-5678")
        self.assertEqual(cc.normalize_phone("0521234567"), "052-123-4567")
        self.assertEqual(cc.normalize_phone("電話なし"), "")

    def test_date(self):
        self.assertEqual(cc.normalize_date("2026年1月5日"), "2026-01-05")
        self.assertEqual(cc.normalize_date("２０２６．１２．１０"), "2026-12-10")
        self.assertEqual(cc.normalize_date("2026/02/30"), "")

    def test_email(self):
        self.assertEqual(cc.normalize_email(" Taro@Example.COM "), "taro@example.com")
        self.assertEqual(cc.normalize_email("taro@example"), "")

    def test_name(self):
        self.assertEqual(cc.normalize_name("山田 太郎"), "山田\u3000太郎")
        self.assertEqual(cc.normalize_name("山田　　太郎"), "山田\u3000太郎")


class DedupeTest(unittest.TestCase):
    def row(self, **kw):
        r = {c: "" for c in cc.COLUMNS}
        r.update(kw)
        return r

    def test_email_or_phone_match(self):
        rows = [
            self.row(氏名="A", メール="a@x.jp", 登録日="2026-10-05"),
            self.row(氏名="A", 電話番号="090-1111-2222", 登録日="2026-10-01"),
            self.row(氏名="A", メール="a@x.jp", 電話番号="090-1111-2222"),
        ]
        out, removed = cc.dedupe(rows)
        # 1行目と2行目は直接は結びつかないが、3行目で両方がつながる。
        # 最初の2行は別人扱いのまま（取り違えより安全側）で、3行目は1行目にまとまる。
        self.assertEqual(removed, 1)
        self.assertEqual(out[0]["電話番号"], "090-1111-2222")

    def test_no_key_kept(self):
        out, removed = cc.dedupe([self.row(氏名="X"), self.row(氏名="X")])
        self.assertEqual((len(out), removed), (2, 0))


class EndToEndTest(unittest.TestCase):
    def test_sample(self):
        here = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            report = cc.run(here / "sample_input", Path(tmp))
            self.assertIn("読み込み: 7行", report)
            self.assertIn("出力: 5行", report)
            lines = (Path(tmp) / "cleaned.csv").read_text(encoding="utf-8-sig").splitlines()
            self.assertEqual(len(lines), 6)
            self.assertTrue(lines[1].startswith("佐々木\u3000花子,hanako@example.jp,080-1111-2222"))
            self.assertIn("5行目 高橋", report)


if __name__ == "__main__":
    unittest.main()
