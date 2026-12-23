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
    assert employers.score_all([e]) == []


def mk(tk, salary, tenure, employees=300, industry="機械", **kw):
    return employers.Employer(tk, f"会社{tk}", industry, "2026-03-31", employees=employees,
                              salary=salary, tenure=tenure, **kw)


def test_score_filters_and_orders():
    emps = [
        mk("A", 8_000_000, 18, roe=0.12, equity_ratio=0.7, female_managers=0.2, male_leave=0.8),
        mk("B", 6_000_000, 10, roe=0.05, equity_ratio=0.4),
        mk("C", 4_000_000, 20),                       # 年収が下限未満 → 対象外
        mk("D", 9_000_000, 20, employees=5000),        # 大企業 → 対象外
        mk("E", 7_000_000, None),                      # 勤続が不明 → 対象外
    ]
    ranked = employers.score_all(emps)
    assert [e.ticker for e in ranked] == ["A", "B"]
    assert ranked[0].score == 100.0
    assert any("平均年収 800万円" in r for r in ranked[0].reasons)
    assert "D" in [e.ticker for e in employers.score_all(emps, {"max_employees": 10000})]


def test_post_text_has_source_and_disclaimer():
    e = mk("A", 7_820_000, 17.5, age=41.2, male_leave=0.85)
    text = employers.post_text(e)
    assert "平均年収782万円" in text and "平均勤続 17.5年" in text and "男性育休 85%" in text
    assert "EDINET" in text and "売買を勧めるものではありません" in text and "2026年3月期" in text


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
