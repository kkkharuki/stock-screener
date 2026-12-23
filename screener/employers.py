"""「隠れ優良企業」探し：有価証券報告書の【従業員の状況】から、働く場所として良さそうな中小・中堅企業を選ぶ。

■ データ: EDINET の有価証券報告書（書類種別 120）の CSV。利用条件は edinet.py の冒頭を参照（PDL1.0・出典の記載が必要）。
■ 取り出す項目（提出会社＝単体の値。有報の「第1 企業の概況 › 5 従業員の状況」）
    従業員数・平均年齢・平均勤続年数・平均年間給与
    女性管理職比率・男性の育児休業取得率（2023年3月期以降の有報に記載。無い会社もある）
  あわせて「主要な経営指標等の推移」から ROE・自己資本比率・従業員数の推移を使う。
■ 要素名はタクソノミの名前で探し、見つからなければ CSV の「項目名」（日本語）で探す。
  会社ごとに独自の要素名を使っていることがあるため、項目名での一致を予備にしている。

■ 注意（発信するとき）
  - 平均年間給与は「提出会社の正社員の平均」で、賞与・基準外賃金を含む。持株会社は少人数の本社だけの数字になる
  - 「優良」はこのツールの採点基準による評価であり、働きやすさを保証するものではない
  - 特定の株を勧めるものではない（就職・転職先の候補として紹介する）
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field, fields
from pathlib import Path

from .edinet import ELEMENTS, CTX, Fact, _ratio, _value


# (要素名に含まれる文字列, 項目名に含まれる文字列)。上から順に試す
EMPLOYEE_ITEMS = {
    "salary": (["AverageAnnualSalaryInformationAboutReportingCompanyInformationAboutEmployees",
                "AverageAnnualSalary"], ["平均年間給与"]),
    "age": (["AverageAgeYearsInformationAboutReportingCompanyInformationAboutEmployees",
             "AverageAgeYears"], ["平均年齢"]),
    "tenure": (["AverageLengthOfServiceYearsInformationAboutReportingCompanyInformationAboutEmployees",
                "AverageLengthOfServiceYears"], ["平均勤続年数"]),
    "female_managers": (["RatioOfFemaleEmployeesInManagerialPositions"],
                        ["管理職に占める女性労働者の割合", "女性管理職比率"]),
    "male_leave": (["RateOfMaleWorkersTakingChildcareLeave", "MaleWorkersTakingChildcareLeave"],
                   ["男性労働者の育児休業取得率"]),
}
# 有報の従業員の状況は「提出会社」の値。当期末か提出日時点のコンテキストに入る
CURRENT = re.compile(r"^(CurrentYear(Instant|Duration)|FilingDateInstant)")


@dataclass
class Row:
    element: str
    label: str
    context: str
    value: float | None


def parse_rows(zip_bytes: bytes) -> list[Row]:
    """edinet.parse_csv_zip と同じ CSV を、項目名（日本語）も残して読む。"""
    z = zipfile.ZipFile(io.BytesIO(zip_bytes))
    out = []
    for name in z.namelist():
        base = name.rsplit("/", 1)[-1]
        if not (base.startswith("jpcrp") and base.endswith(".csv")):
            continue
        rows = csv.reader(io.StringIO(z.read(name).decode("utf-16")), delimiter="\t")
        header = next(rows)
        i_el, i_lb = header.index("要素ID"), header.index("項目名")
        i_ctx, i_val = header.index("コンテキストID"), header.index("値")
        for r in rows:
            if len(r) > i_val:
                out.append(Row(r[i_el].split(":")[-1], r[i_lb], r[i_ctx], _value(r[i_val])))
    return out


def _pick(rows: list[Row], elements: list[str], labels: list[str]) -> float | None:
    """当期の値を1つ選ぶ。単体（提出会社）を優先。要素名 → 項目名の順で探す。"""
    def candidates(match):
        hit = [r for r in rows if match(r) and r.value is not None and CURRENT.match(r.context)]
        # セグメント別などの内訳（"…Member" が2つ以上）を除き、単体 → 連結の順に並べる
        hit = [r for r in hit if r.context.count("Member") <= 1]
        hit.sort(key=lambda r: (not r.context.endswith("_NonConsolidatedMember"), len(r.context)))
        return hit

    for el in elements:
        hit = candidates(lambda r, el=el: el in r.element)
        if hit:
            return hit[0].value
    for lb in labels:
        hit = candidates(lambda r, lb=lb: lb in r.label)
        if hit:
            return hit[0].value
    return None


def _employees(rows: list[Row]) -> tuple[int | None, int | None, dict[int, float]]:
    """(提出会社の従業員数, 連結の従業員数, {何期前: 提出会社の従業員数})。"""
    nonconsol: dict[int, float] = {}
    consol: dict[int, float] = {}
    for r in rows:
        if r.value is None or not r.element.startswith("NumberOfEmployees"):
            continue
        m = CTX.match(r.context)
        if not m:
            continue
        target = nonconsol if m.group(4) else consol
        target.setdefault(int(m.group(2) or 0), r.value)
    nc, c = nonconsol.get(0), consol.get(0)
    return (int(nc) if nc is not None else None), (int(c) if c is not None else None), nonconsol


@dataclass
class Employer:
    ticker: str
    name: str
    industry: str = ""
    fy_end: str = ""
    doc_id: str = ""
    capital_mil: float | None = None       # 資本金（百万円）
    employees: int | None = None            # 提出会社の従業員数
    employees_consol: int | None = None     # 連結の従業員数
    salary: float | None = None             # 平均年間給与（円）
    age: float | None = None                # 平均年齢（歳）
    tenure: float | None = None             # 平均勤続年数（年）
    female_managers: float | None = None    # 女性管理職比率（0〜1）
    male_leave: float | None = None         # 男性育休取得率（0〜1。100%超もありうる）
    roe: float | None = None
    equity_ratio: float | None = None
    employee_growth: float | None = None    # 提出会社の従業員数の伸び（直近3期）
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def build_employer(ticker: str, doc: dict, rows: list[Row], code_info: dict | None) -> Employer:
    info = code_info or {}
    e = Employer(ticker=ticker,
                 name=(info.get("name") or doc.get("filerName", "")).replace("株式会社", "").strip(),
                 industry=info.get("industry", ""), fy_end=doc.get("periodEnd") or "",
                 doc_id=doc.get("docID", ""))
    cap = str(info.get("capital", "")).strip()
    e.capital_mil = float(cap) if cap.replace(".", "", 1).isdigit() else None

    for key, (els, lbs) in EMPLOYEE_ITEMS.items():
        setattr(e, key, _pick(rows, els, lbs))
    # 比率は XBRL では小数（0.15）。% 表記で入っていても読めるようにする
    e.female_managers = _ratio(e.female_managers)
    if e.male_leave is not None and e.male_leave > 3:   # 育休取得率は 100% を超えることがある（1.2 = 120%）
        e.male_leave /= 100
    if e.salary is not None and e.salary < 100_000:  # 千円単位で書かれている場合
        e.salary *= 1000
    if e.age == 0:
        e.age = None
    if e.tenure == 0:
        e.tenure = None
    if e.salary == 0:
        e.salary = None

    e.employees, e.employees_consol, hist = _employees(rows)
    if hist.get(0) and hist.get(2):
        e.employee_growth = hist[0] / hist[2] - 1

    facts = [Fact(r.element, r.context, r.value) for r in rows]
    from .edinet import series
    roe = {k: v for k, v in series(facts, "roe").items() if v != 0}
    e.roe = _ratio(roe.get(0))
    e.equity_ratio = _ratio(series(facts, "equity_ratio").get(0))

    if e.employees is not None and e.employees_consol and e.employees < e.employees_consol * 0.1:
        e.notes.append("持株会社の可能性（提出会社の人数が連結の1割未満。平均年収は本社の少人数の値）")
    return e


# ------------------------------------------------------------ 採点
DEFAULTS = {
    "max_employees": 1000,     # 提出会社の従業員数がこれ以下を「中小・中堅」とみなす
    "min_employees": 20,       # 少なすぎる会社（持株会社など）は除く
    "min_salary": 5_000_000,   # 平均年間給与の下限（円）
    "exclude_holding": True,
}


def _pct_rank(values: list[float], v: float) -> float:
    """values の中で v 以下の割合（0〜1）。"""
    if not values:
        return 0.0
    return sum(1 for x in values if x <= v) / len(values)


def score_all(emps: list[Employer], cfg: dict | None = None) -> list[Employer]:
    """条件で絞り込んで 0〜100 点で採点し、点数順に返す。
    配点: 平均年収 35（候補内の順位）・平均勤続 25・自己資本比率 15・ROE 15・女性管理職/男性育休 10
    年収と勤続は、同じ業種が5社以上あれば「業種の中での順位」も半分加味する（業種による水準差をならすため）。"""
    c = {**DEFAULTS, **(cfg or {})}
    pool = []
    for e in emps:
        if e.salary is None or e.tenure is None or e.employees is None:
            continue
        if not (c["min_employees"] <= e.employees <= c["max_employees"]):
            continue
        if e.salary < c["min_salary"]:
            continue
        if c["exclude_holding"] and any("持株会社" in n for n in e.notes):
            continue
        pool.append(e)

    sal = [e.salary for e in pool]
    ten = [e.tenure for e in pool]
    by_ind: dict[str, list[Employer]] = {}
    for e in pool:
        by_ind.setdefault(e.industry, []).append(e)

    for e in pool:
        peers = by_ind[e.industry]
        s_rank, t_rank = _pct_rank(sal, e.salary), _pct_rank(ten, e.tenure)
        if len(peers) >= 5:  # 同業種が少ないと順位が当てにならないので、全体の順位だけを使う
            s_rank = (s_rank + _pct_rank([p.salary for p in peers], e.salary)) / 2
            t_rank = (t_rank + _pct_rank([p.tenure for p in peers], e.tenure)) / 2
        eq = min(max(((e.equity_ratio or 0) - 0.2) / 0.4, 0), 1)       # 20%→0点, 60%以上→満点
        roe = min(max(((e.roe or 0) - 0.0) / 0.12, 0), 1)              # 0%→0点, 12%以上→満点
        div = 0.0
        if e.female_managers is not None:
            div += min(e.female_managers / 0.2, 1) * 0.5                # 20%以上で満点
        if e.male_leave is not None:
            div += min(e.male_leave / 0.8, 1) * 0.5                     # 80%以上で満点
        e.score = round(35 * s_rank + 25 * t_rank + 15 * eq + 15 * roe + 10 * div, 1)

        e.reasons = []
        if s_rank >= 0.8:
            e.reasons.append(f"平均年収 {e.salary / 10_000:,.0f}万円（候補の中で上位）")
        if t_rank >= 0.8:
            e.reasons.append(f"平均勤続 {e.tenure:g}年（長く働く人が多い）")
        if (e.equity_ratio or 0) >= 0.6:
            e.reasons.append(f"自己資本比率 {e.equity_ratio:.0%}（財務が安定）")
        if (e.roe or 0) >= 0.10:
            e.reasons.append(f"ROE {e.roe:.1%}（稼ぐ力が高い）")
        if e.female_managers is not None and e.female_managers >= 0.2:
            e.reasons.append(f"女性管理職 {e.female_managers:.0%}")
        if e.male_leave is not None and e.male_leave >= 0.8:
            e.reasons.append(f"男性育休 {e.male_leave:.0%}")
    return sorted(pool, key=lambda e: -e.score)


# ------------------------------------------------------------ 取得
def fetch_employers(client, code_list: dict[str, dict], scan_days: int = 400,
                    max_capital_mil: float | None = None, limit: int | None = None,
                    verbose: bool = True) -> list[Employer]:
    """直近 scan_days 日に提出された全上場企業の有報から従業員データを集める。
    max_capital_mil（資本金・百万円）で事前に絞り、ダウンロード数を減らせる。
    初回は書類1件につき1秒の間隔を空けるため時間がかかる（2回目以降はキャッシュ）。"""
    from .edinet import find_annual_reports

    targets = {sec for sec, info in code_list.items()
               if max_capital_mil is None or _capital(info) is None or _capital(info) <= max_capital_mil}
    docs = find_annual_reports(client, targets, scan_days, verbose)
    items = sorted(docs.items())
    if limit:
        items = items[:limit]
    out = []
    for i, (sec, doc) in enumerate(items, 1):
        try:
            rows = parse_rows(client.csv_zip(doc["docID"]))
            out.append(build_employer(sec[:4], doc, rows, code_list.get(sec)))
        except Exception as ex:  # 認証エラーは止める。それ以外は飛ばして続ける
            if ex.__class__.__name__ == "EdinetAuthError":
                raise
            if verbose:
                print(f"[{i}/{len(items)}] {sec[:4]} 取得失敗: {ex}")
            continue
        if verbose and (i % 100 == 0 or i == len(items)):
            print(f"  有報を読み込み中… {i}/{len(items)}")
    return out


def _capital(info: dict) -> float | None:
    v = str(info.get("capital", "")).strip()
    return float(v) if v.replace(".", "", 1).isdigit() else None


# ------------------------------------------------------------ 出力
def save_csv(emps: list[Employer], path: Path) -> None:
    cols = [f.name for f in fields(Employer)]
    with open(path, "w", newline="", encoding="utf-8-sig") as fp:
        w = csv.writer(fp)
        w.writerow(cols)
        for e in emps:
            w.writerow([" / ".join(v) if isinstance(v, list) else ("" if v is None else v)
                        for v in (getattr(e, c) for c in cols)])


def fy_label(fy_end: str) -> str:
    return f"{fy_end[:4]}年{int(fy_end[5:7])}月期" if len(fy_end) >= 7 and fy_end[5:7].isdigit() else ""


def write_markdown(ranked: list[Employer], path: Path, credit: str, top_n: int = 30) -> None:
    lines = ["# 隠れ優良企業ランキング（上場・中小中堅）", "",
             "有価証券報告書の【従業員の状況】と財務データから、このツールの基準で採点しました。",
             "※ 働きやすさを保証するものではありません。株式の売買を勧めるものでもありません。", "",
             "| 順位 | 会社 | 業種 | 従業員 | 平均年収 | 平均勤続 | 平均年齢 | 点数 | 理由 |",
             "|---|---|---|---|---|---|---|---|---|"]
    for i, e in enumerate(ranked[:top_n], 1):
        lines.append(f"| {i} | {e.name}（{e.ticker}） | {e.industry} | {e.employees:,}人 | "
                     f"{e.salary / 10_000:,.0f}万円 | {e.tenure:g}年 | {e.age or '-'}歳 | {e.score} | "
                     f"{'・'.join(e.reasons) or '-'} |")
    lines += ["", "## 採点のしかた", "",
              "- 対象：提出会社の従業員が一定範囲（既定 20〜1,000人）・平均年収が下限以上・持株会社を除く",
              "- 平均年収 35点・平均勤続 25点（候補全体と同業種の中での順位）、自己資本比率 15点、ROE 15点、"
              "女性管理職比率・男性育休取得率 10点",
              "- 平均年収・勤続は提出会社（単体）の正社員の平均。決算期は会社ごとに異なります", "",
              credit, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def post_text(e: Employer, credit_short: str = "出典:EDINET(金融庁)をもとに作成") -> str:
    """X / Instagram 向けの紹介文（1社分）。"""
    lines = [f"【従業員{e.employees:,}人で、平均年収{e.salary / 10_000:,.0f}万円】",
             f"{e.name}（{e.industry}・従業員{e.employees:,}人）", ""]
    lines.append(f"・平均年収 {e.salary / 10_000:,.0f}万円")
    lines.append(f"・平均勤続 {e.tenure:g}年")
    if e.age:
        lines.append(f"・平均年齢 {e.age:g}歳")
    if e.female_managers is not None:
        lines.append(f"・女性管理職 {e.female_managers:.0%}")
    if e.male_leave is not None:
        lines.append(f"・男性育休 {e.male_leave:.0%}")
    lines += ["", f"{fy_label(e.fy_end)} 有価証券報告書より。{credit_short}",
              "※就職・転職先の候補としての紹介です。株式の売買を勧めるものではありません",
              "#隠れ優良企業 #就活 #28卒 #転職"]
    return "\n".join(lines)


def card_data(e: Employer, rank: int) -> dict:
    """画像カード（make_cards.js）用のデータ。"""
    stats = [("平均年収", f"{e.salary / 10_000:,.0f}万円"), ("平均勤続", f"{e.tenure:g}年")]
    if e.age:
        stats.append(("平均年齢", f"{e.age:g}歳"))
    stats.append(("従業員", f"{e.employees:,}人"))
    extra = []
    if e.female_managers is not None:
        extra.append(f"女性管理職 {e.female_managers:.0%}")
    if e.male_leave is not None:
        extra.append(f"男性育休 {e.male_leave:.0%}")
    if e.equity_ratio is not None:
        extra.append(f"自己資本比率 {e.equity_ratio:.0%}")
    return {"rank": rank, "name": e.name, "industry": e.industry, "stats": stats, "extra": extra,
            "period": fy_label(e.fy_end)}
