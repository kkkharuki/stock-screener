"""顧客リストCSVの整理ツール（デモ）

フォルダ内の複数CSV（Shift_JIS / UTF-8 混在可）を1つにまとめ、
表記ゆれを直し、重複を消して、Excelで文字化けしない形で書き出します。

使い方:
    python clean_csv.py sample_input output
    → output/cleaned.csv, output/cleaned.xlsx（openpyxl があれば）, output/report.txt
"""

from __future__ import annotations

import csv
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

# 見出しの言い換え → 統一後の名前
HEADER_ALIASES = {
    "氏名": "氏名", "名前": "氏名", "お名前": "氏名", "顧客名": "氏名",
    "メール": "メール", "メールアドレス": "メール", "email": "メール", "e-mail": "メール",
    "電話": "電話番号", "電話番号": "電話番号", "tel": "電話番号", "携帯": "電話番号",
    "登録日": "登録日", "申込日": "登録日", "日付": "登録日",
    "住所": "住所", "所在地": "住所",
}
COLUMNS = ["氏名", "メール", "電話番号", "住所", "登録日"]
ENCODINGS = ("utf-8-sig", "cp932")


def read_csv(path: Path) -> tuple[list[dict[str, str]], str]:
    """文字コードを自動で判別して読み込み、見出しを統一する。"""
    raw = path.read_bytes()
    for enc in ENCODINGS:
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError(f"{path.name}: 文字コードを判別できません")

    reader = csv.reader(text.splitlines())
    try:
        header = next(reader)
    except StopIteration:
        return [], enc
    keys = [HEADER_ALIASES.get(normalize_text(h).lower()) for h in header]
    rows = []
    for line_no, values in enumerate(reader, start=2):
        if not any(v.strip() for v in values):
            continue
        row = {c: "" for c in COLUMNS}
        row["_line"] = str(line_no)
        for k, v in zip(keys, values):
            if k:
                row[k] = v
        rows.append(row)
    return rows, enc


def normalize_text(s: str) -> str:
    """全角英数・記号を半角に、連続する空白を1つに、前後の空白を削る。"""
    s = unicodedata.normalize("NFKC", s or "")
    return re.sub(r"\s+", " ", s).strip()


def normalize_name(s: str) -> str:
    # 姓と名の間の空白は全角スペース1つに統一
    return normalize_text(s).replace(" ", "\u3000")


def normalize_email(s: str) -> str:
    s = normalize_text(s).lower().replace(" ", "")
    return s if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", s) else ""


def normalize_phone(s: str) -> str:
    digits = re.sub(r"\D", "", normalize_text(s))
    if digits.startswith("81") and len(digits) in (11, 12):  # +81 表記
        digits = "0" + digits[2:]
    if len(digits) == 11 and digits[:3] in ("070", "080", "090", "050"):
        return f"{digits[:3]}-{digits[3:7]}-{digits[7:]}"
    if len(digits) == 10 and digits.startswith(("03", "06")):
        return f"{digits[:2]}-{digits[2:6]}-{digits[6:]}"
    if len(digits) == 10 and digits.startswith("0"):
        return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"
    return ""


def normalize_date(s: str) -> str:
    s = normalize_text(s)
    s = re.sub(r"[年月.\-]", "/", s).replace("日", "")
    m = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", s)
    if not m:
        return ""
    try:
        return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
    except ValueError:
        return ""


def clean_row(row: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """1行を整え、直せなかった項目の名前を返す。"""
    out = {
        "氏名": normalize_name(row["氏名"]),
        "メール": normalize_email(row["メール"]),
        "電話番号": normalize_phone(row["電話番号"]),
        "住所": normalize_text(row["住所"]),
        "登録日": normalize_date(row["登録日"]),
    }
    problems = [c for c in ("メール", "電話番号", "登録日") if row[c].strip() and not out[c]]
    return out, problems


def dedupe(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], int]:
    """メールか電話番号のどちらかが同じ行を同一人物として1つにまとめる。
    空欄は後の行の値で埋め、登録日は古い方を残す。"""
    groups: list[dict[str, str]] = []
    by_email: dict[str, int] = {}
    by_phone: dict[str, int] = {}
    for r in rows:
        hit = by_email.get(r["メール"]) if r["メール"] else None
        if hit is None and r["電話番号"]:
            hit = by_phone.get(r["電話番号"])
        if hit is None:
            groups.append(dict(r))
            hit = len(groups) - 1
        else:
            base = groups[hit]
            for c in COLUMNS:
                if not base[c] and r[c]:
                    base[c] = r[c]
            if r["登録日"] and base["登録日"] and r["登録日"] < base["登録日"]:
                base["登録日"] = r["登録日"]
        g = groups[hit]
        if g["メール"]:
            by_email.setdefault(g["メール"], hit)
        if g["電話番号"]:
            by_phone.setdefault(g["電話番号"], hit)
    return groups, len(rows) - len(groups)


def run(src_dir: Path, out_dir: Path) -> str:
    files = sorted(src_dir.glob("*.csv"))
    if not files:
        raise SystemExit(f"{src_dir} にCSVがありません")
    out_dir.mkdir(parents=True, exist_ok=True)

    report = ["# 整理レポート", ""]
    cleaned, problem_lines = [], []
    total = 0
    for f in files:
        rows, enc = read_csv(f)
        total += len(rows)
        report.append(f"- {f.name}: {len(rows)}行（文字コード {enc}）")
        for r in rows:
            c, problems = clean_row(r)
            cleaned.append(c)
            if problems:
                problem_lines.append(f"  {f.name} {r['_line']}行目 {c['氏名'] or '(氏名なし)'}: {'・'.join(problems)}を読めず空欄にしました")

    result, removed = dedupe(cleaned)
    result.sort(key=lambda r: (r["登録日"] or "9999", r["氏名"]))

    with open(out_dir / "cleaned.csv", "w", newline="", encoding="utf-8-sig") as fp:
        w = csv.DictWriter(fp, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(result)

    xlsx = write_xlsx(result, out_dir / "cleaned.xlsx")

    report += ["", f"読み込み: {total}行 → 重複 {removed}行をまとめて → 出力: {len(result)}行", ""]
    report.append("## 確認が必要な行" if problem_lines else "## 確認が必要な行: なし")
    report += problem_lines
    report += ["", "出力: cleaned.csv（Excelでそのまま開けます）" + ("、cleaned.xlsx" if xlsx else "")]
    text = "\n".join(report) + "\n"
    (out_dir / "report.txt").write_text(text, encoding="utf-8")
    return text


def write_xlsx(rows: list[dict[str, str]], path: Path) -> bool:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
    except ImportError:
        return False
    wb = Workbook()
    ws = wb.active
    ws.title = "顧客リスト"
    ws.append(COLUMNS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E8EEF7")
    for r in rows:
        ws.append([r[c] for c in COLUMNS])
    for col, width in zip("ABCDE", (16, 30, 16, 36, 12)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)
    return True


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("使い方: python clean_csv.py 入力フォルダ 出力フォルダ")
    print(run(Path(sys.argv[1]), Path(sys.argv[2])))
