"""「隠れ優良企業」探し：有価証券報告書から中小・中堅企業の働く環境のデータを集め、就活・転職向けにまとめる。

■ データ: EDINET の有価証券報告書（書類種別 120）の CSV。利用条件は edinet.py の冒頭を参照（PDL1.0・出典の記載が必要）。
■ 取り出す項目（提出会社＝単体の値。有報の「第1 企業の概況 › 5 従業員の状況」）
    従業員数・平均年齢・平均勤続年数・平均年間給与
    女性管理職比率・男性の育児休業取得率（2023年3月期以降の有報に記載。無い会社もある）
  あわせて「主要な経営指標等の推移」から ROE・自己資本比率・従業員数の推移、「事業の内容」の文章を使う。
■ 有報に載っていない採用情報（年間休日・大型休暇・初任給とその推移・賞与・職種・選考の流れ）は、
  各社の採用ページなどで確認して data/employer_notes.toml に書く（load_recruit_notes）。出典と確認日も残す。
■ 要素名はタクソノミの名前で探し、見つからなければ CSV の「項目名」（日本語）で探す。
  会社ごとに独自の要素名を使っていることがあるため、項目名での一致を予備にしている。

■ 注意（発信するとき）
  - 平均年間給与は「提出会社の正社員の平均」で、賞与・基準外賃金を含む。持株会社は少人数の本社だけの数字になる
  - 働きやすさを保証するものではない。数字は公開前に元の資料で確認する
  - 特定の株を勧めるものではない（就職・転職先の候補として紹介する）
"""
from __future__ import annotations

import csv
import io
import re
import tomllib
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
    # 男性の賃金を100としたときの女性の賃金（全労働者）。0.75 = 75%
    "wage_gap": (["WagesBetweenMaleAndFemaleWorkersAllWorkers"],
                 ["男女の賃金の差異（全労働者）", "男女の賃金の差異"]),
}

# 「主要な経営指標等の推移」の売上・利益。要素名 → 項目名の順に探す（項目名は「率」「1株」を含むものを除く）
TREND_ITEMS = {
    "sales": (["NetSalesSummaryOfBusinessResults", "RevenueIFRSSummaryOfBusinessResults",
               "RevenuesUSGAAPSummaryOfBusinessResults", "OperatingRevenue1SummaryOfBusinessResults"],
              ["売上高", "売上収益", "営業収益", "経常収益", "営業総収入"]),
    "profit": (["ProfitLossAttributableToOwnersOfParentSummaryOfBusinessResults",
                "ProfitLossAttributableToOwnersOfParentIFRSSummaryOfBusinessResults",
                "NetIncomeLossAttributableToOwnersOfParentUSGAAPSummaryOfBusinessResults",
                "NetIncomeLossSummaryOfBusinessResults"],
               ["親会社株主に帰属する当期純利益", "親会社の所有者に帰属する当期利益", "当期純利益", "当期利益"]),
}
# 有報の従業員の状況は「提出会社」の値。当期末か提出日時点のコンテキストに入る
CURRENT = re.compile(r"^(CurrentYear(Instant|Duration)|FilingDateInstant)")


@dataclass
class Row:
    element: str
    label: str
    context: str
    value: float | None
    text: str = ""          # 値の元の文字列（文章ブロック用）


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
                out.append(Row(r[i_el].split(":")[-1], r[i_lb], r[i_ctx], _value(r[i_val]), r[i_val]))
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


def trend(rows: list[Row], key: str) -> dict[int, float]:
    """{何期前: 値}。連結を優先し、無ければ提出会社（単体）。"""
    elements, labels = TREND_ITEMS[key]

    def collect(match):
        for want_consol in (True, False):
            out = {}
            for r in rows:
                if r.value is None or not match(r):
                    continue
                m = CTX.match(r.context)
                if m and bool(m.group(4)) != want_consol:
                    out.setdefault(int(m.group(2) or 0), r.value)
            if out:
                return out
        return {}

    for el in elements:
        out = collect(lambda r, el=el: r.element == el)
        if out:
            return out
    for lb in labels:
        out = collect(lambda r, lb=lb: r.element.endswith("SummaryOfBusinessResults") and lb in r.label
                      and "率" not in r.label and "1株" not in r.label and "包括" not in r.label)
        if out:
            return out
    return {}


def business_summary(rows: list[Row], max_chars: int = 200) -> str:
    """「事業の内容」の文章の冒頭。見出しや空白を詰め、文の切れ目で max_chars 以内に切る。"""
    texts = [r.text for r in rows if r.element.startswith("DescriptionOfBusiness") and r.text.strip()]
    if not texts:
        texts = [r.text for r in rows if "事業の内容" in r.label and len(r.text.strip()) > 20]
    if not texts:
        return ""
    t = re.sub(r"<[^>]+>", " ", texts[0])          # HTML のタグが残っている場合に備える
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^\d*\s*[【\[]?事業の内容[】\]]?\s*", "", t)
    if len(t) <= max_chars:
        return t
    cut = t[:max_chars]
    end = cut.rfind("。")
    return cut[: end + 1] if end >= 40 else cut + "…"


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
    wage_gap: float | None = None           # 男女の賃金の差異（全労働者。男性=100% に対する女性の割合）
    location: str = ""                      # 本店所在地（EDINET コードリスト）
    business: str = ""                      # 事業の内容（有報の文章の冒頭・短い）
    business_long: str = ""                 # 事業の内容（長め。画像の1枚目用）
    sales: dict = field(default_factory=dict)            # {年度: 売上高（円）} 直近5期
    profit: dict = field(default_factory=dict)           # {年度: 当期純利益（円）}
    employee_history: dict = field(default_factory=dict)  # {年度: 提出会社の従業員数}
    notes: list[str] = field(default_factory=list)
    recruit: dict = field(default_factory=dict)  # 採用情報（data/employer_notes.toml から）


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
    e.wage_gap = _ratio(e.wage_gap)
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

    e.business = business_summary(rows)
    e.business_long = business_summary(rows, 320)
    e.location = info.get("location", "")
    fy = int(e.fy_end[:4]) if e.fy_end[:4].isdigit() else None
    if fy:
        e.sales = {fy - n: v for n, v in sorted(trend(rows, "sales").items(), reverse=True)}
        e.profit = {fy - n: v for n, v in sorted(trend(rows, "profit").items(), reverse=True)}
        e.employee_history = {fy - n: int(v) for n, v in sorted(hist.items(), reverse=True)}
    if e.employees is not None and e.employees_consol and e.employees < e.employees_consol * 0.1:
        e.notes.append("持株会社の可能性（提出会社の人数が連結の1割未満。平均年収は本社の少人数の値）")
    return e


# ------------------------------------------------------------ 絞り込み
DEFAULTS = {
    "max_employees": 1000,     # 提出会社の従業員数がこれ以下を「中小・中堅」とみなす
    "min_employees": 20,       # 少なすぎる会社（持株会社など）は除く
    "min_salary": 5_000_000,   # 平均年間給与の下限（円）
    "exclude_holding": True,
}


def select(emps: list[Employer], cfg: dict | None = None) -> list[Employer]:
    """条件に合う会社を、平均年収の高い順に返す（点数は付けない）。"""
    c = {**DEFAULTS, **(cfg or {})}
    pool = []
    for e in emps:
        if e.salary is None or e.employees is None:
            continue
        if not (c["min_employees"] <= e.employees <= c["max_employees"]):
            continue
        if e.salary < c["min_salary"]:
            continue
        if c["exclude_holding"] and any("持株会社" in n for n in e.notes):
            continue
        pool.append(e)
    return sorted(pool, key=lambda e: -e.salary)


# ------------------------------------------------------------ 採用情報（手で調べて書くもの）
RECRUIT_FIELDS = {
    "annual_holidays": "年間休日",
    "long_holidays": "大型休暇",
    "starting_salary": "初任給",
    "bonus": "賞与",
    "transfer": "転勤",
    "jobs": "職種",
    "welfare_highlight": "注目の福利厚生",
    "selection": "選考の流れ",
}


# 任意の項目（書いてあれば表示する。未調査の一覧には出さない）
COMPANY_FIELDS = {"founded": "設立", "strength": "強み・特徴"}          # 会社紹介
WORK_FIELDS = {"overtime": "平均残業", "paid_leave": "有給取得", "remote": "働き方", "welfare": "福利厚生"}  # 働く環境


def job_list(r: dict) -> list[tuple[str, str]]:
    """職種と仕事内容。jobs は ["機械設計", ...] か [{name = "機械設計", detail = "…"}, ...]。"""
    out = []
    for j in r.get("jobs") or []:
        if isinstance(j, dict):
            out.append((str(j.get("name", "")), str(j.get("detail", ""))))
        else:
            out.append((str(j), ""))
    return [(n, d) for n, d in out if n]


def recommend(r: dict) -> dict:
    """こんな人におすすめ。
    majors   … 対象の学部・学科（募集要項に書いてある事実）
    licenses … 資格。licenses_basis = "募集要項" なら会社の指定・歓迎、それ以外は作成者の見立て
    people   … どんな人に合いそうか（作成者の見立て）"""
    rec = r.get("recommend") or {}
    as_list = lambda v: [str(x) for x in v] if isinstance(v, list) else ([str(v)] if v else [])
    basis = str(rec.get("licenses_basis", "見立て"))
    return {
        "majors": as_list(rec.get("majors")),
        "majors_note": str(rec.get("majors_note", "")),
        "licenses": as_list(rec.get("licenses")),
        "licenses_label": "歓迎・必要な資格（募集要項）" if basis == "募集要項" else "あると役立ちそうな資格（編集部の見立て）",
        "people": str(rec.get("people", "")),
    }


def recommend_lines(r: dict) -> list[str]:
    rc = recommend(r)
    out = []
    if rc["majors"]:
        out.append("対象の学部・学科（募集要項）：" + "、".join(rc["majors"]) + (f"（{rc['majors_note']}）" if rc["majors_note"] else ""))
    if rc["licenses"]:
        out.append(f"{rc['licenses_label']}：" + "、".join(rc["licenses"]))
    if rc["people"]:
        out.append(f"こんな人に合いそう（編集部の見立て）：{rc['people']}")
    return out


def welfare_highlight(r: dict) -> tuple[str, str]:
    """(名前, 説明)。welfare_highlight は文字列か {name = "…", detail = "…"}。"""
    v = r.get("welfare_highlight")
    if isinstance(v, dict):
        return str(v.get("name", "")), str(v.get("detail", ""))
    return (str(v), "") if v else ("", "")


def optional_items(e: Employer, spec: dict[str, str]) -> list[tuple[str, str]]:
    out = []
    for key, label in spec.items():
        v = e.recruit.get(key)
        if isinstance(v, list):
            v = "、".join(map(str, v))
        if v not in (None, ""):
            out.append((label, str(v)))
    return out


def load_recruit_notes(path: Path) -> dict[str, dict]:
    """data/employer_notes.toml を読む。{4桁コード: {...}}。"""
    import tomllib

    if not Path(path).exists():
        return {}
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    return {str(k): v for k, v in data.items() if isinstance(v, dict)}


def apply_recruit_notes(emps: list[Employer], notes: dict[str, dict]) -> None:
    for e in emps:
        if e.ticker in notes:
            e.recruit = notes[e.ticker]


def _yen(v) -> str:
    return f"{v:,.0f}円" if isinstance(v, (int, float)) else str(v)


def starting_salary_lines(r: dict) -> tuple[str, str]:
    """(今年の初任給, 推移の文字列)。starting_salary は数値か {"2025" = 250000, ...}。"""
    v = r.get("starting_salary")
    if isinstance(v, dict) and v:
        years = sorted(v, key=str)
        latest = f"{_yen(v[years[-1]])}（{years[-1]}年度）"
        trend = " → ".join(f"{y}年度 {_yen(v[y])}" for y in years) if len(years) >= 2 else ""
        return latest, trend
    return (_yen(v) if v not in (None, "") else ""), ""


def recruit_items(e: Employer) -> list[tuple[str, str]]:
    """[(項目名, 内容)]。未記入の項目は除く。"""
    r = e.recruit
    out = []
    for key, label in RECRUIT_FIELDS.items():
        if key == "starting_salary":
            latest, trend = starting_salary_lines(r)
            if latest:
                out.append((label, latest))
            if trend:
                out.append(("初任給の推移", trend))
            continue
        if key == "jobs":
            jobs = job_list(r)
            if jobs:
                out.append((label, "、".join(n for n, _ in jobs)))
                out += [(f"仕事内容（{n}）", d) for n, d in jobs if d]
            continue
        if key == "welfare_highlight":
            name, detail = welfare_highlight(r)
            if name:
                out.append((label, f"{name}（{detail}）" if detail else name))
            continue
        v = r.get(key)
        if isinstance(v, int) and key == "annual_holidays":
            v = f"{v}日"
        if isinstance(v, list):
            v = " → ".join(map(str, v)) if key == "selection" else "、".join(map(str, v))
        if v not in (None, ""):
            out.append((label, str(v)))
    return out


def missing_recruit(e: Employer) -> list[str]:
    return [label for key, label in RECRUIT_FIELDS.items() if e.recruit.get(key) in (None, "", [], {})]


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
    cols = [f.name for f in fields(Employer) if f.name != "recruit"] + list(RECRUIT_FIELDS) + ["source", "checked"]
    with open(path, "w", newline="", encoding="utf-8-sig") as fp:
        w = csv.writer(fp)
        w.writerow(cols)
        for e in emps:
            vals = [getattr(e, c) if hasattr(e, c) else e.recruit.get(c) for c in cols]
            w.writerow(["" if v is None else " / ".join(map(str, v)) if isinstance(v, list) else v for v in vals])


def fy_label(fy_end: str) -> str:
    return f"{fy_end[:4]}年{int(fy_end[5:7])}月期" if len(fy_end) >= 7 and fy_end[5:7].isdigit() else ""


def _man(yen: float) -> str:
    return f"{yen / 10_000:,.0f}万円"


def oku(yen: float) -> str:
    """金額を「123億円」「8,500万円」の形に。"""
    if abs(yen) >= 1e8:
        v = yen / 1e8
        return f"{v:,.0f}億円" if abs(v) >= 100 else f"{v:,.1f}億円"
    return f"{yen / 1e4:,.0f}万円"


def trend_line(d: dict, fmt) -> str:
    return " → ".join(f"{y}年 {fmt(v)}" for y, v in sorted(d.items()))


def company_lines(e: Employer) -> list[str]:
    """会社の基本情報（一覧・投稿文用）。"""
    out = []
    if e.location:
        out.append(f"本社 {e.location}")
    for label, v in optional_items(e, COMPANY_FIELDS):
        out.append(f"{label} {v}")
    if e.sales:
        out.append(f"売上高 {trend_line(e.sales, oku)}")
    if e.profit:
        out.append(f"純利益 {trend_line(e.profit, oku)}")
    if len(e.employee_history) >= 2:
        out.append(f"従業員数 {trend_line(e.employee_history, lambda v: f'{v:,}人')}")
    if e.equity_ratio is not None:
        out.append(f"自己資本比率 {e.equity_ratio:.0%}")
    return out


def work_lines(e: Employer) -> list[str]:
    """働く環境（有報の数字）。"""
    out = [f"従業員 {e.employees:,}人", f"平均年収 {_man(e.salary)}"]
    if e.tenure:
        out.append(f"平均勤続 {_num(e.tenure)}年")
    if e.age:
        out.append(f"平均年齢 {_num(e.age)}歳")
    if e.female_managers is not None:
        out.append(f"女性管理職 {pct(e.female_managers)}")
    if e.male_leave is not None:
        out.append(f"男性育休 {pct(e.male_leave)}")
    if e.wage_gap is not None:
        out.append(f"男女の賃金差（男性=100）女性 {e.wage_gap:.0%}")
    return out


def write_markdown(emps: list[Employer], path: Path, credit: str, top_n: int = 30) -> None:
    """一覧表と、会社ごとの詳細（事業内容・働く環境・採用情報）。"""
    lines = ["# 隠れ優良企業リスト（上場・中小中堅）", "",
             "有価証券報告書の【従業員の状況】をもとに、平均年収の高い順に並べました（点数は付けていません）。",
             "※ 働きやすさを保証するものではありません。株式の売買を勧めるものでもありません。", "",
             "| # | 会社 | 業種 | 従業員 | 平均年収 | 平均勤続 | 平均年齢 | 採用情報 |",
             "|---|---|---|---|---|---|---|---|"]
    for i, e in enumerate(emps[:top_n], 1):
        filled = len(RECRUIT_FIELDS) - len(missing_recruit(e))
        lines.append(f"| {i} | {e.name}（{e.ticker}） | {e.industry} | {e.employees:,}人 | {_man(e.salary)} | "
                     f"{f'{e.tenure:g}年' if e.tenure else '-'} | {f'{e.age:g}歳' if e.age else '-'} | "
                     f"{filled}/{len(RECRUIT_FIELDS)} 項目 |")
    lines.append("")
    for i, e in enumerate(emps[:top_n], 1):
        lines += [f"## {i}. {e.name}（{e.ticker}・{e.industry}）", ""]
        lines.append(f"**どんな会社か**：{e.business_long or e.business or '（有報から取得できず）'}")
        lines.append("")
        lines.append("**会社の基本情報**")
        lines += [f"- {x}" for x in company_lines(e)] + [""]
        lines.append(f"**働く環境**（{fy_label(e.fy_end)} 有価証券報告書・提出会社）")
        lines += [f"- {x}" for x in work_lines(e)]
        lines += [f"- {k}：{v}" for k, v in optional_items(e, WORK_FIELDS)] + [""]
        rec = recommend_lines(e.recruit)
        if rec:
            lines += ["**こんな人におすすめ**"] + [f"- {x}" for x in rec] + [""]
        items = recruit_items(e)
        if items:
            src = e.recruit.get("source", "")
            chk = e.recruit.get("checked", "")
            lines.append(f"**採用情報**（{src or '出典未記入'}・{chk or '確認日未記入'}確認）")
            lines += [f"- {k}：{v}" for k, v in items]
        missing = missing_recruit(e)
        if missing:
            lines.append(f"- 未調査：{'、'.join(missing)}（data/employer_notes.toml に [{e.ticker}] として記入）")
        for n in e.notes:
            lines.append(f"- ⚠ {n}")
        lines.append("")
    lines += ["## データについて", "",
              "- 対象：提出会社の従業員が一定範囲（既定 20〜1,000人）・平均年収が下限以上・持株会社を除く",
              "- 平均年収・勤続・年齢は提出会社（単体）の正社員の平均（平均年収は賞与を含む）。決算期は会社ごとに異なります",
              "- 採用情報は各社の採用ページ等で確認した内容です。年度によって変わるので、応募前に最新の情報を確認してください",
              "", credit, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_research_sheet(emps: list[Employer], path: Path, top_n: int = 30) -> None:
    """採用情報の調べもの一覧（未調査の項目と、検索のヒント）。"""
    lines = ["# 採用情報の調査シート", "",
             "各社の採用ページ（新卒・中途）で確認して、data/employer_notes.toml に書いてください。",
             "就職サイトの文章をそのまま写さず、事実（日数・金額など）だけを書き、確認したページの URL を source に残します。", ""]
    for e in emps[:top_n]:
        missing = missing_recruit(e)
        if not missing:
            continue
        lines += [f"## {e.name}（{e.ticker}）", f"- 未調査：{'、'.join(missing)}",
                  f"- 検索：「{e.name} 採用 新卒 募集要項」「{e.name} 初任給」", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def post_text(e: Employer, credit_short: str = "出典:EDINET(金融庁)をもとに作成") -> str:
    """X / Instagram 向けの紹介文（1社分）。画像2枚に合わせて「会社」「働く環境・採用」の順に書く。"""
    lines = [f"【従業員{e.employees:,}人で、平均年収{_man(e.salary)}】", f"{e.name}（{e.industry}）", ""]
    if e.business:
        lines += [f"▼どんな会社？\n{e.business}", ""]
    comp = company_lines(e)
    if comp:
        lines += ["▼会社の基本情報"] + [f"・{x}" for x in comp] + [""]
    lines += ["▼働く環境"] + [f"・{x}" for x in work_lines(e)]
    lines += [f"・{k}：{v}" for k, v in optional_items(e, WORK_FIELDS)]
    items = recruit_items(e)
    if items:
        lines += ["", "▼採用情報"] + [f"・{k}：{v}" for k, v in items]
    rec = recommend_lines(e.recruit)
    if rec:
        lines += ["", "▼こんな人におすすめ"] + [f"・{x}" for x in rec]
    lines += ["", f"{fy_label(e.fy_end)} 有価証券報告書より。{credit_short}"]
    if e.recruit:
        lines.append(recruit_source(e.recruit))
    lines += ["※就職・転職先の候補としての紹介です。株式の売買を勧めるものではありません",
              "#隠れ優良企業 #就活 #28卒 #転職"]
    return "\n".join(lines)


def short_location(addr: str) -> str:
    """住所を市区町村まで（例：東京都千代田区丸の内… → 東京都千代田区、前橋市古市町… → 前橋市）。"""
    m = re.match(r"^(.{2,3}?[都道府県])?(.+?[市区町村])", addr)
    return (m.group(1) or "") + m.group(2) if m else addr[:12]


def pct(v: float) -> str:
    """0.035 → 3.5%、0.70 → 70%"""
    return f"{v:.1%}" if abs(v) < 0.1 else f"{v:.0%}"


def _num(v: float) -> str:
    """9.78 → 9.8、17.0 → 17"""
    return f"{round(v, 1):g}"


def _clip(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def load_manual(path: Path) -> Employer:
    """有報の数字を手で書いた TOML から1社分を作る（API キーなしで試すとき用）。
    [company] に Employer の項目、[recruit] に採用情報（employer_notes.toml と同じ書き方）。"""
    d = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    c = dict(d.get("company", {}))
    for k in ("sales", "profit", "employee_history"):
        if k in c:
            c[k] = {int(y): v for y, v in c[k].items()}
    for k in ("sales", "profit"):          # 百万円で書く
        if k in c:
            c[k] = {y: v * 1e6 for y, v in c[k].items()}
    e = Employer(**c)
    e.recruit = d.get("recruit", {})
    return e


def find_logo(e: Employer, logo_dir: Path) -> str:
    """ロゴ画像のパス。notes の logo か、data/logos/<証券コード>.png|jpg|svg。無ければ ""（頭文字のマークになる）。"""
    cands = [Path(e.recruit["logo"])] if e.recruit.get("logo") else []
    cands += [logo_dir / f"{e.ticker}.{ext}" for ext in ("png", "jpg", "jpeg", "svg", "webp")]
    for c in cands:
        if not c.is_absolute():
            c = logo_dir.parent.parent / c if c.parts[:1] == ("data",) else c
        if c.exists():
            return str(c.resolve())
    return ""


def job_rows(jobs: list[tuple[str, str]], n: int = 3) -> list[list[str]]:
    """仕事内容が書いてある職種を先に最大 n 行。残りの職種名は「ほかの職種」の1行にまとめる。"""
    described = [(a, d) for a, d in jobs if d]
    shown = described[:n] if len(jobs) <= n or len(described) < n else described[: n - 1]
    rows = [[_clip(a, 14), _clip(d, 58)] for a, d in shown]
    rest = [a for a, _ in jobs if (a, _) not in shown]
    if rest:
        rows.append(["ほかの職種" if rows else "職種", _clip("、".join(rest), 58)])
    return rows


def highlights(e: Employer, n: int = 3) -> list[tuple[str, str]]:
    """1枚目に大きく出す「気になるポイント」。データの強い順に選ぶ。"""
    r = e.recruit
    cands: list[tuple[float, str, str]] = []   # (強さ, 項目, 値)
    if e.salary and e.salary >= 6_000_000:   # 平均年収は一番の関心事なので必ず先頭に
        cands.append((100, "平均年収", _man(e.salary)))
    h = r.get("annual_holidays")
    if isinstance(h, int) and h >= 120:
        cands.append((h / 120, "年間休日", f"{h}日"))
    t = str(r.get("transfer", "")).partition("（")[0]   # かっこ内の補足（「海外転勤はなし」など）は見ない
    if t and ("なし" in t or "無し" in t):
        cands.append((1.15, "転勤", "原則なし" if "原則" in t else "なし"))
    if e.tenure and e.tenure >= 15:
        cands.append((e.tenure / 15, "平均勤続", f"{_num(e.tenure)}年"))
    ss = r.get("starting_salary")
    if isinstance(ss, dict) and len(ss) >= 2:
        ys = sorted(ss, key=str)
        diff = ss[ys[-1]] - ss[ys[0]]
        if diff > 0:
            cands.append((1 + diff / ss[ys[0]] * 3, "初任給",
                          f"{len(ys) - 1}年で+{diff / 10_000:.1f}万円"))
    if e.male_leave is not None and e.male_leave >= 0.8:
        cands.append((e.male_leave * 1.2, "男性育休", f"{e.male_leave:.0%}"))
    if len(e.sales) >= 3:
        ys = sorted(e.sales)
        if e.sales[ys[0]] > 0:
            g = e.sales[ys[-1]] / e.sales[ys[0]] - 1
            if g >= 0.15:
                cands.append((1 + g, "売上", f"{len(ys) - 1}年で+{g:.0%}"))
    if e.equity_ratio is not None and e.equity_ratio >= 0.7:
        cands.append((e.equity_ratio * 1.3, "自己資本比率", f"{e.equity_ratio:.0%}"))
    cands.sort(key=lambda c: -c[0])
    return [(k, v) for _, k, v in cands[:n]]


def catch_copy(e: Employer) -> str:
    """1枚目の見出し。notes の catch があればそれを使い、無ければデータから作る。"""
    if e.recruit.get("catch"):
        return str(e.recruit["catch"])
    hs = highlights(e, 2)
    if not hs:
        return f"知っておきたい{e.industry}の会社"
    return "、".join(f"{k}{v}" for k, v in hs) + "。"


def recruit_source(r: dict) -> str:
    """画像の出典表記。source が URL なら「同社採用ページ」、それ以外（媒体名）はそのまま書く。"""
    if not r:
        return ""
    src = str(r.get("source", ""))
    where = "同社採用ページ" if not src or src.startswith("http") else src
    return f"採用情報など：{r.get('checked', '')}時点の{where}より"


def card_data(e: Employer, rank: int, logo: str = "") -> dict:
    """画像カード（make_cards.js）用のデータ。
    1枚目＝この会社が気になるポイント、2枚目＝どんな会社か、3枚目＝働き方と採用。"""
    r = e.recruit
    # 1枚目：気になるポイント
    wname, wdetail = welfare_highlight(r)
    page1 = {
        "catch": _clip(catch_copy(e), 46),
        "highlights": highlights(e, 4),
        "strength": _clip(str(r.get("strength", "")), 60),
        "teaser": _clip(e.business, 60),
        "welfare": _clip(wname, 24),
        "location": short_location(e.location) if e.location else "",
        "recommend": {**(rc := recommend(r)), "majors": [_clip(x, 12) for x in rc["majors"][:6]],
                      "licenses": [_clip(x, 16) for x in rc["licenses"][:4]], "people": _clip(rc["people"], 44)},
    }
    if rc["majors"] or rc["licenses"] or rc["people"]:
        page1["highlights"] = page1["highlights"][:3]    # おすすめ欄の場所を空ける
    # 2枚目：どんな会社か
    facts = []
    if e.location:
        facts.append(("本社", short_location(e.location)))
    for label, v in optional_items(e, COMPANY_FIELDS):
        if label == "設立":
            facts.append((label, v))
    facts.append(("従業員", f"{e.employees:,}人" + (f"（連結 {e.employees_consol:,}人）" if e.employees_consol else "")))
    if e.equity_ratio is not None:
        facts.append(("自己資本比率", f"{e.equity_ratio:.0%}"))
    ss = r.get("starting_salary")
    page2 = {
        "business": _clip(e.business_long or e.business, 170),
        "strength": _clip(str(r.get("strength", "")), 70),
        "facts": facts[:4],
        "sales": [[str(y), v, oku(v)] for y, v in sorted(e.sales.items())],
        "profit": [[str(y), v, oku(v)] for y, v in sorted(e.profit.items())],
        "salary_trend": ([[str(y), ss[y], f"{ss[y] / 10_000:.1f}万"] for y in sorted(ss, key=str)]
                         if isinstance(ss, dict) and len(ss) >= 2 else []),
    }
    # 3枚目：働き方と採用
    stats = [("平均年収", _man(e.salary))]
    if e.tenure:
        stats.append(("平均勤続", f"{_num(e.tenure)}年"))
    if r.get("annual_holidays"):
        v = r["annual_holidays"]
        stats.append(("年間休日", f"{v}日" if isinstance(v, int) else str(v)))
    latest, _ = starting_salary_lines(r)
    if latest:
        stats.append(("初任給", latest.split("（")[0]))
    transfer_note = ""
    if r.get("transfer"):
        t = str(r["transfer"])
        head, _, rest = t.partition("（")
        short = ("原則なし" if "原則" in head else "なし") if ("なし" in head or "無し" in head) else head
        stats.append(("転勤", _clip(short, 8)))
        if short != head:
            rest = f"{head}。{rest}" if rest else head
        transfer_note = rest.rstrip("）")
    if e.age and len(stats) < 6:
        stats.append(("平均年齢", f"{_num(e.age)}歳"))
    chips = []
    if transfer_note:
        chips.append(f"転勤：{transfer_note}")
    if r.get("long_holidays"):
        chips.append(str(r["long_holidays"]))
    if r.get("bonus"):
        chips.append(f"賞与 {r['bonus']}")
    for label, v in optional_items(e, WORK_FIELDS):
        if label != "福利厚生":
            chips.append(f"{label} {v}")
    if e.male_leave is not None:
        chips.append(f"男性育休 {pct(e.male_leave)}")
    selection = r.get("selection") or []
    page3 = {
        "stats": stats[:6],
        "chips": [_clip(c, 30) for c in chips[:6]],
        "welfare": [_clip(wname, 20), _clip(wdetail, 64)] if wname else [],
        "jobs": job_rows(job_list(r)),
        "selection": [_clip(str(x), 10) for x in (selection if isinstance(selection, list) else [selection])][:6],
    }
    return {"rank": rank, "name": e.name, "industry": e.industry, "period": fy_label(e.fy_end), "logo": logo,
            "recruit_source": recruit_source(r),
            "pages": [page1, page2, page3]}
