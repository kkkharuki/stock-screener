"""J-Quants の応答形式を模したデータでのテスト（ネット接続不要）。"""
from screener.jquants import SplitAdjuster, build_stock, detect_events, to_jq_code, to_ticker

MASTER = {"Code": "99990", "CoName": "テスト商事", "S33Nm": "卸売業"}

# 2024-04-01 に 1:2 の株式分割（AdjFactor=0.5）
BARS = [
    {"Date": "2024-03-29", "C": "4000", "AdjFactor": "1"},
    {"Date": "2024-04-01", "C": "2010", "AdjFactor": "0.5"},
    {"Date": "2026-11-28", "C": "2500", "AdjFactor": "1"},
]

SUMMARIES = [
    # 2023年3月期 通期（分割前の株数ベース）
    {"DiscDate": "2023-05-10", "DiscTime": "15:00", "DocType": "FYFinancialStatements_Consolidated_JP",
     "CurPerType": "FY", "CurFYEn": "2023-03-31", "NxFYEn": "2024-03-31",
     "EPS": "400", "BPS": "4000", "NP": "1000", "DivAnn": "120", "NxFDivAnn": "130", "NxFEPS": "420",
     "NxFNp": "1050", "EqAR": "0.40"},
    # 2024年3月期 通期（期末後の分割のため EPS/BPS は分割後ベースで開示、配当実績は分割前ベース）
    {"DiscDate": "2024-05-10", "DiscTime": "15:00", "DocType": "FYFinancialStatements_Consolidated_JP",
     "CurPerType": "FY", "CurFYEn": "2024-03-31", "NxFYEn": "2025-03-31",
     "EPS": "220", "BPS": "2200", "NP": "1100", "DivAnn": "140", "NxFDivAnn": "75",
     "NxFEPS": "230", "NxFNp": "1150", "EqAR": "0.41"},
    # 2025年3月期 通期（分割後）
    {"DiscDate": "2025-05-10", "DiscTime": "15:00", "DocType": "FYFinancialStatements_Consolidated_JP",
     "CurPerType": "FY", "CurFYEn": "2025-03-31", "NxFYEn": "2026-03-31",
     "EPS": "240", "BPS": "2400", "NP": "1200", "DivAnn": "75", "NxFDivAnn": "80", "NxFEPS": "250",
     "NxFNp": "1250", "EqAR": "0.42"},
    # 2026年3月期 通期 → 来期(2027/3)は 90円予想
    {"DiscDate": "2026-05-10", "DiscTime": "15:00", "DocType": "FYFinancialStatements_Consolidated_JP",
     "CurPerType": "FY", "CurFYEn": "2026-03-31", "NxFYEn": "2027-03-31",
     "EPS": "250", "BPS": "2500", "NP": "1250", "DivAnn": "80", "NxFDivAnn": "90", "NxFEPS": "260",
     "NxFNp": "1300", "EqAR": "0.43"},
    # 2Q決算で 90円 → 100円へ増配修正、EPSも上方修正
    {"DiscDate": "2026-11-05", "DiscTime": "15:00", "DocType": "2QFinancialStatements_Consolidated_JP",
     "CurPerType": "2Q", "CurFYEn": "2027-03-31", "FDivAnn": "100", "FEPS": "290", "FNP": "1450",
     "BPS": "2600", "EqAR": "0.44"},
]


def test_code_conversion():
    assert to_jq_code("7203.T") == "72030"
    assert to_ticker("72030") == "7203.T"
    assert to_ticker("130A0") == "130A.T"


def test_split_adjuster():
    adj = SplitAdjuster(BARS)
    assert adj.adjust(100, "2024-03-01") == 50     # 分割前の値は半分に
    assert adj.adjust(100, "2024-05-01") == 100    # 分割後はそのまま


def test_build_stock():
    s = build_stock("9999.T", MASTER, BARS, SUMMARIES)
    assert s.name == "テスト商事"
    assert s.price == 2500 and s.as_of == "2026-11-28"
    assert s.eps == 250 and s.bps == 2600
    assert s.forward_eps == 290 and s.dividend_per_share == 100
    assert abs(s.dividend_yield - 0.04) < 1e-9
    assert abs(s.payout_ratio - 100 / 290) < 1e-9
    assert abs(s.equity_ratio - 0.44) < 1e-9
    # 分割補正: 2023年120円→60円、2024年140円→70円（分割で「減配」に見えないこと）
    assert s.dividend_history == {2023: 60, 2024: 70, 2025: 75, 2026: 80}


def test_detect_events():
    ev = detect_events("9999.T", "テスト商事", SUMMARIES, BARS, since="2026-10-01")
    kinds = {e.kind: e for e in ev}
    assert "増配" in kinds and "90円 → 100円" in kinds["増配"].detail
    assert "上方修正" in kinds
    assert "決算発表" in kinds


def test_detect_events_fy_dividend_forecast():
    ev = detect_events("9999.T", "テスト商事", SUMMARIES, BARS, since="2026-05-01")
    assert any(e.kind == "増配予想" and "80円 → 90円" in e.detail for e in ev)


def test_no_false_cut_across_split():
    # 分割直後の決算（2025-05）で、分割前の予想と比較しても「減配」と出ないこと
    ev = detect_events("9999.T", "テスト商事", SUMMARIES, BARS, since="2025-05-01")
    assert not any(e.kind in ("減配", "減配予想") for e in ev)
