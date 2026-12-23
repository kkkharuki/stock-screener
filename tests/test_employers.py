"""隠れ優良企業探し（screener/employers.py）のテスト。EDINET の CSV 形式を模したデータを使う。"""
import io
import zipfile

from screener import employers

HEADER = ["要素ID", "項目名", "コンテキストID", "相対年度", "連結・個別", "期間・時点", "ユニットID", "単位", "値"]
NC = "_NonConsolidatedMember"


def make_zip(rows):
    lines = ["\t".join(f'"{c}"' for c in HEADER)]
    for el, label, ctx, val in rows:
        lines.append("\t".join(f'"{c}"' for c in [el, label, ctx, "", "", "", "", "", val]))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("XBRL_TO_CSV/jpcrp030000-asr-001_E99999-000_2026-03-31_01_2026-06-20.csv",
                   "\r\n".join(lines).encode("utf-16"))
    return buf.getvalue()


def emp(el):
    return f"jpcrp_cor:{el}InformationAboutReportingCompanyInformationAboutEmployees"


BASE_ROWS = [
    (emp("AverageAnnualSalary"), "平均年間給与（円）", "CurrentYearInstant" + NC, "7,450,000"),
    (emp("AverageAgeYears"), "平均年齢（歳）", "CurrentYearInstant" + NC, "40.3"),
    (emp("AverageLengthOfServiceYears"), "平均勤続年数（年）", "CurrentYearInstant" + NC, "15.2"),
    ("jpcrp_cor:NumberOfEmployees", "従業員数", "CurrentYearInstant" + NC, "480"),
    ("jpcrp_cor:NumberOfEmployees", "従業員数", "CurrentYearInstant", "1200"),
    ("jpcrp_cor:NumberOfEmployees", "従業員数", "Prior2YearInstant" + NC, "400"),
    # セグメント別の従業員数（内訳）は使わない
    ("jpcrp_cor:NumberOfEmployees", "従業員数", "CurrentYearInstant_MachineryReportableSegmentMember", "300"),
    ("jpcrp_cor:RateOfReturnOnEquitySummaryOfBusinessResults", "自己資本利益率", "CurrentYearDuration", "0.11"),
    ("jpcrp_cor:EquityToAssetRatioSummaryOfBusinessResults", "自己資本比率", "CurrentYearInstant", "0.62"),
    ("jpcrp_cor:RatioOfFemaleEmployeesInManagerialPositionsMetricsOfReportingCompany",
     "管理職に占める女性労働者の割合", "FilingDateInstant", "0.083"),
    ("jpcrp_cor:DescriptionOfBusinessTextBlock", "事業の内容 [テキストブロック]", "FilingDateInstant",
     "３【事業の内容】 当社グループは、当社及び子会社3社で構成され、産業用ロボットの開発・製造・販売を主な事業としています。"
     "製品は自動車・電子部品メーカーの生産ラインで使われています。" + "あ" * 300),
]
DOC = {"docID": "S100TEST", "periodEnd": "2026-03-31", "filerName": "テスト工業株式会社"}
INFO = {"name": "テスト工業株式会社", "industry": "機械", "capital": "1200"}


def test_build_employer_reads_employee_section():
    e = employers.build_employer("9999", DOC, employers.parse_rows(make_zip(BASE_ROWS)), INFO)
    assert e.name == "テスト工業" and e.industry == "機械" and e.capital_mil == 1200
    assert e.salary == 7_450_000 and e.age == 40.3 and e.tenure == 15.2
    assert e.employees == 480 and e.employees_consol == 1200
    assert abs(e.employee_growth - 0.2) < 1e-9
    assert e.roe == 0.11 and e.equity_ratio == 0.62
    assert e.female_managers == 0.083 and e.male_leave is None
    assert e.notes == []
    # 事業の内容：見出しを除き、文の切れ目で切る
    assert e.business.startswith("当社グループは、当社及び子会社3社で構成され")
    assert e.business.endswith("使われています。") and len(e.business) <= 200


def test_label_fallback_and_units():
    # 会社独自の要素名でも、項目名（日本語）で拾う。千円単位・% 表記も直す
    rows = [
        ("jpcrp030000-asr_E99999-000:AnnualPayOriginal", "平均年間給与（千円）", "CurrentYearInstant" + NC, "6800"),
        ("jpcrp030000-asr_E99999-000:TenureOriginal", "平均勤続年数", "CurrentYearInstant" + NC, "9.5"),
        ("jpcrp030000-asr_E99999-000:MaleLeaveOriginal", "男性労働者の育児休業取得率", "FilingDateInstant", "120.0"),
        ("jpcrp030000-asr_E99999-000:FemaleOriginal", "管理職に占める女性労働者の割合", "FilingDateInstant", "15.0"),
    ]
    e = employers.build_employer("9999", DOC, employers.parse_rows(make_zip(rows)), INFO)
    assert e.salary == 6_800_000 and e.tenure == 9.5
    assert abs(e.male_leave - 1.2) < 1e-9 and abs(e.female_managers - 0.15) < 1e-9


def test_holding_company_is_flagged_and_excluded():
    rows = [r for r in BASE_ROWS if r[0] != "jpcrp_cor:NumberOfEmployees"] + [
        ("jpcrp_cor:NumberOfEmployees", "従業員数", "CurrentYearInstant" + NC, "35"),
        ("jpcrp_cor:NumberOfEmployees", "従業員数", "CurrentYearInstant", "2000"),
    ]
    e = employers.build_employer("9999", DOC, employers.parse_rows(make_zip(rows)), INFO)
    assert any("持株会社" in n for n in e.notes)
    assert employers.select([e]) == []


def mk(tk, salary, tenure, employees=300, industry="機械", **kw):
    return employers.Employer(tk, f"会社{tk}", industry, "2026-03-31", employees=employees,
                              salary=salary, tenure=tenure, **kw)


def test_select_filters_and_sorts_by_salary_without_score():
    emps = [
        mk("B", 6_000_000, 10),
        mk("A", 8_000_000, 18),
        mk("C", 4_000_000, 20),                       # 年収が下限未満 → 対象外
        mk("D", 9_000_000, 20, employees=5000),        # 大企業 → 対象外
        mk("E", 7_000_000, None),                      # 勤続が不明でも載せる
    ]
    assert [e.ticker for e in employers.select(emps)] == ["A", "E", "B"]
    assert "D" in [e.ticker for e in employers.select(emps, {"max_employees": 10000})]
    assert not hasattr(emps[0], "score")


RECRUIT = {"annual_holidays": 125, "long_holidays": "夏季・年末年始 各9連休", "bonus": "年2回",
           "starting_salary": {"2025": 250000, "2024": 235000, "2026": 265000},
           "jobs": ["機械設計", "技術営業"], "selection": ["ES", "適性検査", "面接", "内定"],
           "source": "https://example.com/recruit", "checked": "2026-12-23"}


def test_recruit_notes_load_and_items(tmp_path):
    f = tmp_path / "notes.toml"
    f.write_text("""
[1234]
annual_holidays = 125
starting_salary = { "2025" = 250000, "2026" = 265000 }
selection = ["ES", "面接", "内定"]
checked = "2026-12-23"
""", encoding="utf-8")
    notes = employers.load_recruit_notes(f)
    e = mk("1234", 7_000_000, 15)
    employers.apply_recruit_notes([e], notes)
    items = dict(employers.recruit_items(e))
    assert items["年間休日"] == "125日"
    assert items["初任給"] == "265,000円（2026年度）"
    assert items["初任給の推移"] == "2025年度 250,000円 → 2026年度 265,000円"
    assert items["選考の流れ"] == "ES → 面接 → 内定"
    assert employers.missing_recruit(e) == ["大型休暇", "賞与", "職種"]
    assert employers.load_recruit_notes(tmp_path / "none.toml") == {}


def test_starting_salary_single_value_and_sorted_history():
    assert employers.starting_salary_lines({"starting_salary": 230000}) == ("230,000円", "")
    latest, trend = employers.starting_salary_lines(RECRUIT)
    assert latest == "265,000円（2026年度）" and trend.startswith("2024年度 235,000円")


def test_post_text_and_outputs(tmp_path):
    e = mk("A", 7_820_000, 17.5, age=41.2, male_leave=0.85, business="精密測定機器を作っています。",
           recruit=RECRUIT)
    text = employers.post_text(e)
    assert "平均年収782万円" in text and "平均勤続 17.5年" in text and "男性育休 85%" in text
    assert "▼どんな会社？\n精密測定機器を作っています。" in text
    assert "・年間休日：125日" in text and "・職種：機械設計、技術営業" in text
    assert "EDINET" in text and "売買を勧めるものではありません" in text and "2026年3月期" in text
    assert "2026-12-23時点の同社採用ページより" in text

    card = employers.card_data(e, 1)
    assert ("年間休日", "125日") in card["stats"] and ("初任給", "265,000円") in card["stats"]
    assert "夏季・年末年始 各9連休" in card["extra"]

    other = mk("B", 6_000_000, 10)
    employers.write_markdown([e, other], tmp_path / "list.md", "出典テスト")
    md = (tmp_path / "list.md").read_text(encoding="utf-8")
    assert "6/6 項目" in md and "0/6 項目" in md and "点数" in md  # 「点数は付けていません」の説明
    assert "未調査：年間休日、大型休暇、初任給、賞与、職種、選考の流れ" in md
    employers.write_research_sheet([e, other], tmp_path / "research.md")
    rs = (tmp_path / "research.md").read_text(encoding="utf-8")
    assert "会社B" in rs and "会社A" not in rs
    employers.save_csv([e], tmp_path / "list.csv")
    assert "annual_holidays" in (tmp_path / "list.csv").read_text(encoding="utf-8-sig").splitlines()[0]


class FakeEdinet:
    def __init__(self, docs):
        self.docs = docs

    def documents(self, d):
        return self.docs if d.day == 20 else []

    def csv_zip(self, doc_id):
        return make_zip(BASE_ROWS)


def test_fetch_employers_with_capital_filter():
    docs = [
        {"secCode": "99990", "docTypeCode": "120", "withdrawalStatus": "0", "csvFlag": "1",
         "docID": "S1", "periodEnd": "2026-03-31", "filerName": "小さい株式会社"},
        {"secCode": "88880", "docTypeCode": "120", "withdrawalStatus": "0", "csvFlag": "1",
         "docID": "S2", "periodEnd": "2026-03-31", "filerName": "大きい株式会社"},
    ]
    codes = {"99990": {"name": "小さい株式会社", "industry": "機械", "capital": "500"},
             "88880": {"name": "大きい株式会社", "industry": "機械", "capital": "90000"}}
    out = employers.fetch_employers(FakeEdinet(docs), codes, scan_days=40, max_capital_mil=5000, verbose=False)
    assert [e.ticker for e in out] == ["9999"]
    assert out[0].salary == 7_450_000
