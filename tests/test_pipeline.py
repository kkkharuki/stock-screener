"""J-Quants / YouTube の応答を偽物に差し替えて、取得→分析→ネタ帳まで通しで確認する。"""
import tomllib
from pathlib import Path

from screener import analysis, content, jquants
from screener.trends import YouTubeTrends
from tests.test_jquants import BARS, MASTER, SUMMARIES

ROOT = Path(__file__).parent.parent
CFG = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))


class FakeJQ:
    def master(self):
        return [MASTER]

    def daily_bars(self, code, from_):
        return BARS if code == "99990" else []

    def fin_summary(self, code):
        return SUMMARIES if code == "99990" else []

    def earnings_dates(self, d):
        return [{"Code": "99990", "CoName": "テスト商事", "SchDate": "2026-12-10", "FQName": "第3四半期"}]


class FakeYT(YouTubeTrends):
    def __init__(self):
        pass

    def _get(self, path, **params):
        if path == "search":
            return {"items": [{"id": {"videoId": "abc"}}]}
        views = 50000
        return {"items": [{"id": "abc", "statistics": {"viewCount": str(views)},
                           "snippet": {"title": "テスト動画"}}]}


def test_full_pipeline(tmp_path):
    stocks, events = jquants.fetch_all(FakeJQ(), ["9999.T", "1111.T"], event_days=60, verbose=False)
    assert [s.ticker for s in stocks] == ["9999.T"]          # データの無い銘柄はスキップ
    calendar = jquants.fetch_calendar(FakeJQ(), days=1, verbose=False)
    results = analysis.analyze(stocks, CFG)

    trends = FakeYT().measure(content.trend_keywords(results, CFG)[:2], verbose=False)
    ideas = content.build_ideas(results, events, calendar, trends, CFG)
    titles = [i.title for i in ideas]
    assert any("増配" in t for t in titles)
    assert ideas[0].priority >= ideas[-1].priority

    out = tmp_path / "plan.md"
    content.write_plan(out, ideas, events, calendar, trends, results)
    text = out.read_text(encoding="utf-8")
    assert "データ時点: 2026-11-28" in text
    assert "公開前チェックリスト" in text
    assert "テスト商事" in text
