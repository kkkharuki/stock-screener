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
    business: str = ""                      # 事業の内容（有報の文章の冒頭）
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
    "jobs": "職種",
    "selection": "選考の流れ",
}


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
        lines.append(f"**どんな会社か**：{e.business or '（有報から取得できず）'}")
        lines.append("")
        lines.append(f"**働く環境**（{fy_label(e.fy_end)} 有価証券報告書・提出会社）")
        env = [f"従業員 {e.employees:,}人", f"平均年収 {_man(e.salary)}"]
        if e.tenure:
            env.append(f"平均勤続 {e.tenure:g}年")
        if e.age:
            env.append(f"平均年齢 {e.age:g}歳")
        if e.female_managers is not None:
            env.append(f"女性管理職 {e.female_managers:.0%}")
        if e.male_leave is not None:
            env.append(f"男性育休 {e.male_leave:.0%}")
        lines += [f"- {x}" for x in env] + [""]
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
    """X / Instagram 向けの紹介文（1社分）。"""
    lines = [f"【従業員{e.employees:,}人で、平均年収{_man(e.salary)}】",
             f"{e.name}（{e.industry}）", ""]
    if e.business:
        lines += [f"▼どんな会社？\n{e.business}", ""]
    lines.append("▼働く環境")
    lines.append(f"・平均年収 {_man(e.salary)}")
    if e.tenure:
        lines.append(f"・平均勤続 {e.tenure:g}年")
    if e.age:
        lines.append(f"・平均年齢 {e.age:g}歳")
    if e.female_managers is not None:
        lines.append(f"・女性管理職 {e.female_managers:.0%}")
    if e.male_leave is not None:
        lines.append(f"・男性育休 {e.male_leave:.0%}")
    items = recruit_items(e)
    if items:
        lines += ["", "▼採用情報"] + [f"・{k}：{v}" for k, v in items]
    lines += ["", f"{fy_label(e.fy_end)} 有価証券報告書より。{credit_short}"]
    if items:
        lines.append(f"採用情報は{e.recruit.get('checked', '')}時点の同社採用ページより")
    lines += ["※就職・転職先の候補としての紹介です。株式の売買を勧めるものではありません",
              "#隠れ優良企業 #就活 #28卒 #転職"]
    return "\n".join(lines)


def card_data(e: Employer, rank: int) -> dict:
    """画像カード（make_cards.js）用のデータ。"""
    stats = [("平均年収", _man(e.salary))]
    if e.tenure:
        stats.append(("平均勤続", f"{e.tenure:g}年"))
    r = e.recruit
    if r.get("annual_holidays"):
        v = r["annual_holidays"]
        stats.append(("年間休日", f"{v}日" if isinstance(v, int) else str(v)))
    latest, _ = starting_salary_lines(r)
    if latest:
        stats.append(("初任給", latest.split("（")[0]))
    if len(stats) < 4 and e.age:
        stats.append(("平均年齢", f"{e.age:g}歳"))
    if len(stats) < 4:
        stats.append(("従業員", f"{e.employees:,}人"))
    extra = []
    if r.get("long_holidays"):
        extra.append(str(r["long_holidays"]))
    if r.get("bonus"):
        extra.append(f"賞与 {r['bonus']}")
    if e.male_leave is not None:
        extra.append(f"男性育休 {e.male_leave:.0%}")
    if e.female_managers is not None:
        extra.append(f"女性管理職 {e.female_managers:.0%}")
    business = e.business if len(e.business) <= 90 else e.business[:88] + "…"
    return {"rank": rank, "name": e.name, "industry": e.industry, "business": business,
            "stats": stats[:4], "extra": extra[:4], "period": fy_label(e.fy_end),
            "recruit_source": f"採用情報：{r.get('checked', '')}時点の同社採用ページより" if r else ""}
