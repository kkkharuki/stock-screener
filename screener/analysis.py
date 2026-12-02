"""割安度とNISA向き度の評価ロジック。

■ 割安度（value_score, 0-100）
  理論株価を2通りで推定し、現在の株価との差（安全域）を中心に採点する。
  1. 残余利益モデル（簡易版）: 理論株価 = BPS × ROE ÷ 株主資本コスト
     → 「稼ぐ力(ROE)の割に PBR が低い」銘柄を見つける
  2. グレアム数: √(22.5 × EPS × BPS)
     → PER15倍 × PBR1.5倍 を上限とする古典的な割安基準
  さらに PER / PBR の水準と「割安の罠（バリュートラップ）」チェックを加味する。

■ NISA向き度（nisa_score, 0-100）
  長期保有・非課税の恩恵を最大化するため、
  配当利回り・配当性向・減配の有無・増配率・財務健全性・稼ぐ力 を採点する。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .data import StockData


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _linear(x: float, good: float, bad: float) -> float:
    """good で 1.0、bad で 0.0 になる線形スコア（good < bad でも > でも可）。"""
    if good == bad:
        return 1.0
    return _clamp((x - bad) / (good - bad))


@dataclass
class Result:
    stock: StockData
    fair_value_ri: float | None = None
    fair_value_graham: float | None = None
    fair_value: float | None = None
    margin_of_safety: float | None = None   # +0.30 = 理論株価が30%上
    value_score: float = 0.0
    nisa_score: float = 0.0
    dividend_cuts: int | None = None
    dividend_cagr: float | None = None
    dividend_years: int = 0
    warnings: list[str] = field(default_factory=list)
    nisa_notes: list[str] = field(default_factory=list)
    is_undervalued: bool = False
    is_nisa_pick: bool = False


# ------------------------------------------------------------ 割安度
def evaluate_value(s: StockData, cfg: dict, r: Result) -> None:
    v = cfg["valuation"]
    trap = cfg["value_trap"]
    coe = v["cost_of_equity"]

    # 1) 残余利益モデル（成長ゼロの保守的な仮定）
    if s.bps and s.bps > 0 and s.roe is not None and s.roe > 0:
        roe = min(s.roe, v["roe_cap"])
        # 予想EPSが落ち込むなら、予想ベースのROEで保守的に見積もる
        if s.forward_eps is not None:
            roe = min(roe, max(s.forward_eps, 0) / s.bps)
        r.fair_value_ri = s.bps * roe / coe

    # 2) グレアム数（予想EPSがあれば実績との低い方を使い保守的に）
    eps_candidates = [e for e in (s.eps, s.forward_eps) if e and e > 0]
    if eps_candidates and s.bps and s.bps > 0:
        r.fair_value_graham = math.sqrt(22.5 * min(eps_candidates) * s.bps)

    estimates = [x for x in (r.fair_value_ri, r.fair_value_graham) if x]
    if estimates and s.price:
        r.fair_value = sum(estimates) / len(estimates)
        r.margin_of_safety = r.fair_value / s.price - 1

    # 採点
    mos_score = _linear(r.margin_of_safety, 0.6, -0.2) if r.margin_of_safety is not None else 0
    per_score = _linear(s.per, v["per_low"], v["per_high"]) if s.per else 0
    pbr_score = _linear(s.pbr, v["pbr_low"], v["pbr_high"]) if s.pbr else 0
    roe_score = _linear(s.roe, 0.15, 0.03) if s.roe is not None else 0.3
    score = 45 * mos_score + 20 * per_score + 15 * pbr_score + 20 * roe_score

    # 割安の罠チェック
    if s.eps is not None and s.eps <= 0:
        r.warnings.append("赤字")
        score *= 0.5
    if s.roe is not None and s.roe < trap["min_roe"]:
        r.warnings.append(f"低ROE({s.roe:.1%})")
        score *= 0.8
    if not s.is_financial:  # 銀行・保険は負債が大きいのが通常なので対象外
        if s.equity_ratio is not None and s.equity_ratio < trap["min_equity_ratio"]:
            r.warnings.append(f"低自己資本比率({s.equity_ratio:.0%})")
            score *= 0.85
        elif s.debt_to_equity is not None and s.debt_to_equity > trap["max_debt_to_equity"]:
            r.warnings.append(f"高負債(D/E {s.debt_to_equity:.0f}%)")
            score *= 0.85
    if s.earnings_growth is not None and s.earnings_growth < trap["min_earnings_growth"]:
        r.warnings.append(f"減益({s.earnings_growth:+.0%})")
        score *= 0.85

    r.value_score = round(score, 1)
    r.is_undervalued = (
        r.margin_of_safety is not None
        and r.margin_of_safety >= v["min_margin_of_safety"]
        and "赤字" not in r.warnings
    )


# ------------------------------------------------------------ 配当・NISA
def _dividend_stats(hist: dict[int, float]) -> tuple[int | None, float | None, int]:
    """(減配回数, 年平均増配率, 配当年数) を返す。直近最大10年で判定。
    無配への転落も減配として数える。"""
    years = sorted(hist)[-11:]
    vals = [hist[y] for y in years]
    while vals and vals[0] <= 0:  # 配当開始前の無配期間は対象外
        vals.pop(0)
    if len(vals) < 2:
        return None, None, len(vals)
    cuts = sum(1 for a, b in zip(vals, vals[1:]) if b < a * 0.97)  # 3%超の減少を減配とみなす
    cagr = (vals[-1] / vals[0]) ** (1 / (len(vals) - 1)) - 1 if vals[-1] > 0 else -1.0
    return cuts, cagr, len(vals)


def evaluate_nisa(s: StockData, cfg: dict, r: Result) -> None:
    n = cfg["nisa"]
    y = s.dividend_yield
    p = s.payout_ratio

    # 配当利回り（30点）: スイートスポットで満点、高すぎは減配リスクで減点
    if s.data_notes:
        r.nisa_notes.append(s.data_notes)
    if y is None or y <= 0:
        y_score = 0
        if s.dividend_per_share == 0:
            r.nisa_notes.append("無配")
        elif not s.data_notes and s.price:
            r.nisa_notes.append("配当データなし")
    elif y < n["yield_sweet_low"]:
        y_score = _linear(y, n["yield_sweet_low"], 0.01)
    elif y <= n["yield_sweet_high"]:
        y_score = 1
    elif y <= n["yield_danger"]:
        y_score = _linear(y, n["yield_sweet_high"], n["yield_danger"]) * 0.4 + 0.6
    else:
        y_score = 0.4
        r.nisa_notes.append(f"利回り{y:.1%}は高すぎ（株価急落/減配リスク）")

    # 配当性向（20点）: 余力があるほど減配しにくい
    if p is None:
        p_score = 0.4
    elif p <= 0:
        p_score = 0
    elif p < n["payout_sweet_low"]:
        p_score = 0.7  # 余力は大きいが株主還元は控えめ
    elif p <= n["payout_sweet_high"]:
        p_score = 1
    elif p <= n["payout_danger"]:
        p_score = _linear(p, n["payout_sweet_high"], n["payout_danger"]) * 0.6 + 0.2
    else:
        p_score = 0
        r.nisa_notes.append(f"配当性向{p:.0%}（利益以上に配当）")

    # 配当の安定性（25点）: 減配回数と増配率
    cuts, cagr, years = _dividend_stats(s.dividend_history)
    r.dividend_cuts, r.dividend_cagr, r.dividend_years = cuts, cagr, years
    if cuts is None:
        stab_score = 0.3
    else:
        stab_score = 0.6 * _linear(cuts, 0, 3) + 0.4 * _linear(cagr, 0.08, -0.02)
        if cuts == 0 and years >= 8:
            r.nisa_notes.append(f"{years}年間減配なし")
        if cagr is not None and cagr >= 0.05 and cuts <= 1:
            r.nisa_notes.append(f"増配率 年{cagr:.1%}")

    # 財務健全性（10点）
    if s.is_financial:
        fin_score = 0.6
    elif s.equity_ratio is not None:
        fin_score = _linear(s.equity_ratio, 0.50, 0.15)
    elif s.debt_to_equity is not None:
        fin_score = _linear(s.debt_to_equity, 30, 250)
    else:
        fin_score = 0.6

    # 稼ぐ力（15点）
    roe_score = _linear(s.roe, 0.12, 0.04) if s.roe is not None else 0.3

    score = 30 * y_score + 20 * p_score + 25 * stab_score + 10 * fin_score + 15 * roe_score

    # IRで「累進配当」「減配しない」等を明言している会社は加点（data/ir_notes.toml）
    if s.ir_policy:
        r.nisa_notes.insert(0, s.ir_policy)
        if any(k in s.ir_policy for k in ("累進配当", "減配しない", "非減配")):
            score = min(100, score + 5)
    if s.eps is not None and s.eps <= 0:
        score *= 0.5
    r.nisa_score = round(score, 1)
    r.is_nisa_pick = r.nisa_score >= n["min_score"] and (y or 0) >= 0.025


def analyze(stocks: list[StockData], cfg: dict) -> list[Result]:
    results = []
    for s in stocks:
        r = Result(stock=s)
        evaluate_value(s, cfg, r)
        evaluate_nisa(s, cfg, r)
        results.append(r)
    return results
