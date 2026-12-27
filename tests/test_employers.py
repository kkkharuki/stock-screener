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
    ("jpcrp_cor:NetSalesSummaryOfBusinessResults", "売上高", "CurrentYearDuration", "25,100,000,000"),
    ("jpcrp_cor:NetSalesSummaryOfBusinessResults", "売上高", "Prior1YearDuration", "22,400,000,000"),
    ("jpcrp_cor:NetSalesSummaryOfBusinessResults", "売上高", "CurrentYearDuration_NonConsolidatedMember", "1"),
    ("jpcrp030000-asr_E99999-000:OriginalProfitSummaryOfBusinessResults", "親会社株主に帰属する当期純利益",
     "CurrentYearDuration", "2,630,000,000"),
    ("jpcrp030000-asr_E99999-000:OriginalRatioSummaryOfBusinessResults", "売上高経常利益率",
     "CurrentYearDuration", "0.12"),
    ("jpcrp_cor:WagesBetweenMaleAndFemaleWorkersAllWorkersMetricsOfReportingCompany",
     "労働者の男女の賃金の差異（全労働者）", "FilingDateInstant", "78.0"),
    ("jpcrp_cor:DescriptionOfBusinessTextBlock", "事業の内容 [テキストブロック]", "FilingDateInstant",
     "３【事業の内容】 当社グループは、当社及び子会社3社で構成され、産業用ロボットの開発・製造・販売を主な事業としています。"
     "製品は自動車・電子部品メーカーの生産ラインで使われています。" + "あ" * 300),
]
DOC = {"docID": "S100TEST", "periodEnd": "2026-03-31", "filerName": "テスト工業株式会社"}
INFO = {"name": "テスト工業株式会社", "industry": "機械", "capital": "1200", "location": "長野県松本市中央1-1"}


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
    assert len(e.business_long) <= 320
    # 業績の推移は連結を優先し、「率」の項目は拾わない。年度に直す
    assert e.sales == {2025: 22.4e9, 2026: 25.1e9}
    assert e.profit == {2026: 2.63e9}
    assert e.employee_history == {2024: 400, 2026: 480}
    assert abs(e.wage_gap - 0.78) < 1e-9 and e.location == "長野県松本市中央1-1"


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
    assert employers.missing_recruit(e) == ["大型休暇", "賞与", "転勤", "職種", "注目の福利厚生"]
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
    p1, p2, p3 = card["pages"]
    assert ("年間休日", "125日") in p3["stats"] and ("初任給", "265,000円") in p3["stats"]
    assert "夏季・年末年始 各9連休" in p3["chips"]
    assert p3["selection"] == ["ES", "適性検査", "面接", "内定"]
    assert p3["jobs"] == [["職種", "機械設計、技術営業"]]
    assert [x[0] for x in p2["salary_trend"]] == ["2024", "2025", "2026"]
    assert p2["business"] == "精密測定機器を作っています。"
    assert p1["highlights"][0] == ("平均年収", "782万円") and card["logo"] == ""

    other = mk("B", 6_000_000, 10)
    employers.write_markdown([e, other], tmp_path / "list.md", "出典テスト")
    md = (tmp_path / "list.md").read_text(encoding="utf-8")
    assert "6/8 項目" in md and "0/8 項目" in md and "点数" in md  # 「点数は付けていません」の説明
    assert "未調査：年間休日、大型休暇、初任給、賞与、転勤、職種、注目の福利厚生、選考の流れ" in md
    employers.write_research_sheet([e, other], tmp_path / "research.md")
    rs = (tmp_path / "research.md").read_text(encoding="utf-8")
    assert "会社B" in rs and "## 会社A（A）\n- 未調査：転勤、注目の福利厚生\n" in rs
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


def test_company_details_and_helpers():
    e = mk("A", 7_820_000, 17.5, location="東京都千代田区丸の内1-1", equity_ratio=0.72,
           sales={2025: 224e8, 2026: 251e8}, profit={2026: -3.2e8}, employee_history={2025: 400, 2026: 420},
           recruit={"founded": "1968年", "strength": "国内シェア上位", "overtime": "月12時間"})
    lines = employers.company_lines(e)
    assert "本社 東京都千代田区丸の内1-1" in lines and "設立 1968年" in lines
    assert "売上高 2025年 224億円 → 2026年 251億円" in lines and "純利益 2026年 -3.2億円" in lines
    assert "従業員数 2025年 400人 → 2026年 420人" in lines
    text = employers.post_text(e)
    assert "▼会社の基本情報" in text and "・平均残業：月12時間" in text
    p1 = employers.card_data(e, 1)["pages"][1]
    assert ("本社", "東京都千代田区") in p1["facts"] and ("設立", "1968年") in p1["facts"]
    assert p1["strength"] == "国内シェア上位" and p1["sales"][-1][2] == "251億円"
    assert employers.oku(8.5e7) == "8,500万円" and employers.oku(1.5e10) == "150億円"
    assert employers.short_location("前橋市古市町一丁目") == "前橋市"
    # 任意の項目は「未調査」に数えない
    assert "設立" not in employers.missing_recruit(e)


def test_transfer_jobs_detail_welfare_and_first_page(tmp_path):
    r = {"transfer": "原則なし（本社と松本工場のみ）", "annual_holidays": 125,
         "starting_salary": {"2024": 235000, "2026": 265000},
         "welfare_highlight": {"name": "住宅手当 月3万円", "detail": "入社から10年間"},
         "jobs": [{"name": "機械設計", "detail": "装置を3D CADで設計"}, "技術営業"],
         "catch": "転勤なしの測定機器メーカー"}
    e = mk("A", 7_820_000, 17.5, recruit=r, equity_ratio=0.75)
    items = dict(employers.recruit_items(e))
    assert items["転勤"] == "原則なし（本社と松本工場のみ）"
    assert items["職種"] == "機械設計、技術営業"
    assert items["仕事内容（機械設計）"] == "装置を3D CADで設計"
    assert items["注目の福利厚生"] == "住宅手当 月3万円（入社から10年間）"

    hs = employers.highlights(e, 4)
    assert hs[0] == ("平均年収", "782万円") and ("転勤", "原則なし") in hs and len(hs) == 4
    p1, _, p3 = employers.card_data(e, 1)["pages"]
    assert p1["catch"] == "転勤なしの測定機器メーカー" and p1["welfare"] == "住宅手当 月3万円"
    assert ("転勤", "原則なし") in p3["stats"] and "転勤：本社と松本工場のみ" in p3["chips"]
    assert p3["jobs"] == [["機械設計", "装置を3D CADで設計"], ["ほかの職種", "技術営業"]]
    assert ("転勤", "原則なし") in p3["stats"]
    assert employers.recruit_source({"source": "マイナビ2027", "checked": "2026-12-23"}) == \
        "採用情報など：2026-12-23時点のマイナビ2027より"
    # catch が無ければデータから見出しを作る
    e.recruit = {k: v for k, v in r.items() if k != "catch"}
    assert employers.catch_copy(e).startswith("平均年収782万円")

    # ロゴ：data/logos/<証券コード>.png を探す。無ければ ""
    logos = tmp_path / "data" / "logos"
    logos.mkdir(parents=True)
    assert employers.find_logo(e, logos) == ""
    (logos / "A.png").write_bytes(b"x")
    assert employers.find_logo(e, logos).endswith("A.png")


def test_recommend_separates_posting_facts_from_own_view():
    r = {"recommend": {"majors": ["機械", "電気電子"], "majors_note": "理系全般応募可",
                       "licenses": ["TOEIC"], "people": "海外とつながりたい人"}}
    e = mk("A", 7_000_000, 15, recruit=r)
    lines = employers.recommend_lines(e.recruit)
    assert lines[0] == "対象の学部・学科（募集要項）：機械、電気電子（理系全般応募可）"
    assert lines[1] == "あると役立ちそうな資格（編集部の見立て）：TOEIC"
    assert lines[2] == "こんな人に合いそう（編集部の見立て）：海外とつながりたい人"
    assert "▼こんな人におすすめ" in employers.post_text(e)
    p1 = employers.card_data(e, 1)["pages"][0]
    assert p1["recommend"]["majors"] == ["機械", "電気電子"] and len(p1["highlights"]) <= 3
    # 会社が指定している資格なら「募集要項」と表示する
    r["recommend"]["licenses_basis"] = "募集要項"
    assert employers.recommend_lines(r)[1].startswith("歓迎・必要な資格（募集要項）")
    assert employers.recommend_lines({}) == []


def test_transfer_note_in_brackets_is_not_no_transfer():
    # 「あり（海外への転勤はなし）」を「転勤なし」と読まない
    e = mk("A", 7_850_000, 14.8, recruit={"transfer": "あり（全国。海外への転勤はなし）"})
    assert all(k != "転勤" for k, _ in employers.highlights(e, 4))
    p3 = employers.card_data(e, 1)["pages"][2]
    assert ("転勤", "あり") in p3["stats"]
