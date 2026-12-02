import tomllib
from pathlib import Path

from screener import analysis, sns
from screener.analysis import _dividend_stats
from screener.data import StockData, load_csv

ROOT = Path(__file__).parent.parent
CFG = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))


def test_dividend_stats_counts_suspension_as_cut():
    cuts, cagr, years = _dividend_stats({2019: 10, 2020: 0, 2021: 12})
    assert cuts == 1 and years == 3


def test_dividend_stats_ignores_leading_zero_years():
    cuts, _, years = _dividend_stats({2019: 0, 2020: 10, 2021: 11})
    assert cuts == 0 and years == 2


def test_cheap_quality_stock_is_undervalued():
    s = StockData("X.T", price=1000, eps=150, forward_eps=150, bps=1500, roe=0.12)
    r = analysis.analyze([s], CFG)[0]
    assert r.is_undervalued and r.margin_of_safety > 0.2


def test_loss_making_stock_is_not_undervalued():
    s = StockData("X.T", price=500, eps=-10, bps=1500, roe=-0.01)
    r = analysis.analyze([s], CFG)[0]
    assert not r.is_undervalued and "赤字" in r.warnings


def test_high_yield_is_penalized():
    base = dict(price=1000, eps=100, bps=1000, roe=0.10, payout_ratio=0.5,
                dividend_history={2020: 40, 2021: 42, 2022: 44, 2023: 46, 2024: 48, 2025: 50})
    normal = analysis.analyze([StockData("A.T", dividend_per_share=45, **base)], CFG)[0]
    risky = analysis.analyze([StockData("B.T", dividend_per_share=90, **base)], CFG)[0]
    assert normal.nisa_score > risky.nisa_score


def test_posts_fit_x_limit():
    results = analysis.analyze(load_csv(ROOT / "data/sample.csv"), CFG)
    for thread in sns.build_posts(results, "all", with_details=True):
        for text in thread:
            assert sns.x_weight(text) <= sns.X_LIMIT


def test_x_weight():
    assert sns.x_weight("abc") == 3
    assert sns.x_weight("あいう") == 6


def test_price_input_is_tolerant(tmp_path):
    from screener.data import load_prices

    p = tmp_path / "prices.csv"
    p.write_text("ticker,price,date,source\n7203.T,3409. 0,2026-12-02,x\n8058.T,\"3,100\",2026-12-02,x\n"
                 "9432.T,１６７．８,2026-12-02,x\n", encoding="utf-8")
    pr = load_prices(p)
    assert pr["7203.T"]["price"] == 3409.0 and pr["8058.T"]["price"] == 3100 and pr["9432.T"]["price"] == 167.8


def test_sanity_warnings():
    from screener.data import sanity_warnings

    ok = StockData("A.T", name="正常", price=5000, eps=280, bps=4200)
    bad = StockData("8766.T", name="桁違い", price=597.8, eps=279.35, bps=4235.02)
    w = sanity_warnings([ok, bad])
    assert len(w) == 1 and "8766.T" in w[0] and "PER 2.1倍" in w[0]


def test_split_after_report():
    from screener.data import apply_overrides

    s = StockData("8766.T", price=600, eps=280, bps=4200, dividend_per_share=210,
                  dividend_history={2025: 180, 2026: 210}, source="edinet")
    apply_overrides([s], {}, {"8766": {"split_after_report": 5}}, {})
    assert s.eps == 56 and s.bps == 840 and s.dividend_per_share == 42
    assert s.dividend_history == {2025: 36, 2026: 42}
    assert abs(s.per - 600 / 56) < 1e-9
