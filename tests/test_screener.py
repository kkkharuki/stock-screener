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
