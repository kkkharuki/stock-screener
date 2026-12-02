"""EDINET の CSV 形式（タブ区切り・UTF-16LE）を模したデータでのテスト。"""
import io
import zipfile

from screener.edinet import build_stock, detect_events, parse_codelist, parse_csv_zip, split_factors

HEADER = ["要素ID", "項目名", "コンテキストID", "相対年度", "連結・個別", "期間・時点", "ユニットID", "単位", "値"]


def make_zip(rows, name="XBRL_TO_CSV/jpcrp030000-asr-001_E99999-000_2026-03-31_01_2026-06-20.csv"):
    lines = ["\t".join(f'"{c}"' for c in HEADER)]
    for el, ctx, val in rows:
        lines.append("\t".join(f'"{c}"' for c in [el, "", ctx, "", "その他", "", "", "", val]))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, "\r\n".join(lines).encode("utf-16"))
        z.writestr("XBRL_TO_CSV/jpaud-aai-cc-001_E99999-000.csv", "\r\n".join(lines[:1]).encode("utf-16"))
    return buf.getvalue()


def jp(el):
    return f"jpcrp_cor:{el}SummaryOfBusinessResults"


# 日本基準。2期前→1期前で 1:2 の株式分割（株数が倍）
JGAAP_ROWS = [
    (jp("BasicEarningsLossPerShare"), "CurrentYearDuration", "250.5"),
    (jp("BasicEarningsLossPerShare"), "Prior1YearDuration", "230"),
    (jp("BasicEarningsLossPerShare"), "CurrentYearDuration_NonConsolidatedMember", "100"),  # 単体は使わない
    (jp("NetAssetsPerShare"), "CurrentYearInstant", "2,600"),
    (jp("RateOfReturnOnEquity"), "CurrentYearDuration", "0.098"),
    (jp("EquityToAssetRatio"), "CurrentYearInstant", "0.44"),
    # 配当・配当性向・株数は「提出会社」の欄（単体コンテキスト）にしか無いのが普通
    (jp("DividendPaidPerShare"), "CurrentYearDuration_NonConsolidatedMember", "100"),
    (jp("DividendPaidPerShare"), "Prior1YearDuration_NonConsolidatedMember", "90"),
    (jp("DividendPaidPerShare"), "Prior2YearDuration_NonConsolidatedMember", "160"),
    (jp("DividendPaidPerShare"), "Prior3YearDuration_NonConsolidatedMember", "150"),
    (jp("PayoutRatio"), "CurrentYearDuration_NonConsolidatedMember", "0.42"),
    (jp("TotalNumberOfIssuedShares"), "CurrentYearInstant_NonConsolidatedMember", "2000000"),
    (jp("TotalNumberOfIssuedShares"), "Prior1YearInstant_NonConsolidatedMember", "2000000"),
    (jp("TotalNumberOfIssuedShares"), "Prior2YearInstant_NonConsolidatedMember", "1000000"),
    (jp("TotalNumberOfIssuedShares"), "Prior3YearInstant_NonConsolidatedMember", "1000000"),
]
DOC = {"docID": "S100TEST", "periodEnd": "2026-03-31", "submitDateTime": "2026-06-20 15:00",
       "filerName": "テスト商事株式会社"}


def test_parse_and_build_jgaap():
    facts = parse_csv_zip(make_zip(JGAAP_ROWS))
    s = build_stock("9999.T", DOC, facts, {"name": "テスト商事株式会社", "industry": "卸売業"})
    assert s.source == "edinet" and s.doc_id == "S100TEST"
    assert s.eps == 250.5 and s.bps == 2600        # 連結を優先、カンマ付きも読める
    assert s.roe == 0.098 and s.equity_ratio == 0.44
    assert s.dividend_per_share == 100 and s.payout_ratio == 0.42
    assert abs(s.earnings_growth - (250.5 / 230 - 1)) < 1e-9
    # 分割前（2期前以前）の配当は半分に補正 → 分割を減配と誤判定しない
    assert s.dividend_history == {2023: 75, 2024: 80, 2025: 90, 2026: 100}


def test_ifrs_elements():
    rows = [
        (jp("BasicEarningsLossPerShareIFRS"), "CurrentYearDuration", "300"),
        (jp("EquityToAssetRatioIFRS"), "CurrentYearInstant", "3000"),          # IFRS の BPS
        (jp("RatioOfOwnersEquityToGrossAssetsIFRS"), "CurrentYearInstant", "0.35"),
        (jp("RateOfReturnOnEquityIFRS"), "CurrentYearDuration", "0.11"),
        # IFRS 企業も単体（日本基準）の BPS を載せているが、連結の IFRS 値を優先する
        (jp("NetAssetsPerShare"), "CurrentYearInstant_NonConsolidatedMember", "999"),
        (jp("DividendPaidPerShare"), "CurrentYearDuration_NonConsolidatedMember", "-"),  # 「-」は0
    ]
    s = build_stock("8888.T", DOC, parse_csv_zip(make_zip(rows)), None)
    assert s.eps == 300 and s.bps == 3000 and s.equity_ratio == 0.35 and s.roe == 0.11
    assert s.dividend_per_share == 0.0
    assert s.name == "テスト商事"


def test_split_factors():
    assert split_factors({0: 300, 1: 100, 2: 100}) == {0: 1.0, 1: 1 / 3, 2: 1 / 3}
    assert split_factors({0: 105, 1: 100}) == {0: 1.0, 1: 1.0}   # 増資程度の増加は分割扱いしない


def test_detect_events():
    s = build_stock("9999.T", DOC, parse_csv_zip(make_zip(JGAAP_ROWS)), None)
    ev = detect_events(s, DOC, since="2026-06-01")
    assert len(ev) == 1 and ev[0].kind == "増配" and "90円 → 100円" in ev[0].detail
    assert detect_events(s, DOC, since="2026-07-01") == []


def test_parse_codelist():
    text = ("ダウンロード実行日,2026年12月02日現在,件数,1件\r\n"
            "ＥＤＩＮＥＴコード,提出者種別,上場区分,連結の有無,資本金,決算日,提出者名,提出者名（英字）,"
            "提出者名（ヨミ）,所在地,提出者業種,証券コード,提出者法人番号\r\n"
            "E99999,内国法人・組合,上場,有,100,3月31日,テスト銀行株式会社,Test Bank,テストギンコウ,東京,銀行業,99990,1\r\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("EdinetcodeDlInfo.csv", text.encode("cp932"))
    info = parse_codelist(buf.getvalue())
    assert info["99990"]["industry"] == "銀行業"


class FakeEdinet:
    def __init__(self):
        self.calls = 0

    def documents(self, d):
        self.calls += 1
        if self.calls == 3:  # 3日前に有報が提出された想定
            return [{**DOC, "secCode": "99990", "docTypeCode": "120", "withdrawalStatus": "0", "csvFlag": "1"},
                    {**DOC, "docID": "S100OTHER", "secCode": "11110", "docTypeCode": "180",
                     "withdrawalStatus": "0", "csvFlag": "1"}]
        return []

    def csv_zip(self, doc_id):
        return make_zip(JGAAP_ROWS)


def test_full_pipeline(tmp_path):
    import tomllib
    from pathlib import Path

    from screener import analysis, content, data, edinet

    root = Path(__file__).parent.parent
    cfg = tomllib.loads((root / "config.toml").read_text(encoding="utf-8"))
    fake = FakeEdinet()
    stocks, events = edinet.fetch_all(fake, ["9999.T", "1111.T"], {}, event_days=100000,
                                      scan_days=10, verbose=False)
    assert [s.ticker for s in stocks] == ["9999.T"]  # 1111 は有報なし（臨時報告書のみ）

    prices = tmp_path / "prices.csv"
    prices.write_text("# コメント\nticker,price,date,source\n9999.T,2500,2026-12-01,テスト証券\n", encoding="utf-8")
    missing = data.apply_overrides(stocks, {"9999.T": "テスト商事"},
                                   {"9999": {"policy": "累進配当", "dividend_forecast": 110, "eps_forecast": 275}},
                                   data.load_prices(prices))
    s = stocks[0]
    assert missing == [] and s.price == 2500 and s.as_of == "2026-12-01"
    assert s.dividend_per_share == 110 and abs(s.payout_ratio - 110 / 275) < 1e-9
    assert abs(s.dividend_yield - 0.044) < 1e-9

    credit = data.credits(stocks, "テストチャンネル")
    assert "EDINET" in credit[0] and "テストチャンネル作成" in credit[0] and "PDL1.0" in credit[0]
    assert "2026-12-01" in credit[1] and "テスト証券" in credit[1]

    results = analysis.analyze(stocks, cfg)
    ideas = content.build_ideas(results, events, [], [], cfg)
    out = tmp_path / "plan.md"
    content.write_plan(out, ideas, events, [], [], results, credit)
    text = out.read_text(encoding="utf-8")
    assert "S100TEST" in text and "出典表記" in text and "テスト商事が増配" in text


def test_missing_price_is_reported():
    from screener import data

    s = build_stock("9999.T", DOC, parse_csv_zip(make_zip(JGAAP_ROWS)), None)
    assert data.apply_overrides([s], {}, {}, {}) == ["9999.T"]


def test_auth_error_stops_scan():
    import pytest

    from screener import edinet

    class BadKey:
        calls = 0

        def documents(self, d):
            BadKey.calls += 1
            edinet._check_auth(401)

    with pytest.raises(edinet.EdinetAuthError):
        edinet.find_annual_reports(BadKey(), {"99990"}, days=400, verbose=False)
    assert BadKey.calls == 1  # 400日分を回り続けない


def test_dash_values_are_not_zero():
    # 日本製鉄のように期中分割で年間配当が「－」、ソニーのように ROE が「－」のケース
    rows = [
        (jp("BasicEarningsLossPerShare"), "CurrentYearDuration", "-54.7"),
        (jp("NetAssetsPerShare"), "CurrentYearInstant", "1374"),
        (jp("RateOfReturnOnEquity"), "CurrentYearDuration", "-"),
        (jp("DividendPaidPerShare"), "CurrentYearDuration_NonConsolidatedMember", "-"),
        (jp("InterimDividendPaidPerShare"), "CurrentYearDuration_NonConsolidatedMember", "60"),
        (jp("DividendPaidPerShare"), "Prior1YearDuration_NonConsolidatedMember", "160"),
    ]
    s = build_stock("5401.T", DOC, parse_csv_zip(make_zip(rows)), None)
    assert s.dividend_per_share is None           # 0円（無配）と誤判定しない
    assert 2026 not in s.dividend_history          # 減配としても数えない
    assert "中間配当 60円" in s.data_notes
    assert abs(s.roe - (-54.7 / 1374)) < 1e-9      # ROE は EPS÷BPS で補う


def test_real_zero_dividend_stays_zero():
    rows = [(jp("DividendPaidPerShare"), "CurrentYearDuration_NonConsolidatedMember", "-")]
    s = build_stock("9999.T", DOC, parse_csv_zip(make_zip(rows)), None)
    assert s.dividend_per_share == 0.0 and s.data_notes == ""
