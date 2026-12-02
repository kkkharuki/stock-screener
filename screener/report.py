"""結果を CSV / Markdown レポートに出力。"""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from .analysis import Result


def _pct(x, digits=1):
    return "-" if x is None else f"{x * 100:.{digits}f}%"


def _f(x, digits=1):
    return "-" if x is None else f"{x:,.{digits}f}"


def code(ticker: str) -> str:
    return ticker.split(".")[0]


def rank_value(results: list[Result], top_n: int) -> list[Result]:
    picks = [r for r in results if r.is_undervalued]
    return sorted(picks, key=lambda r: r.value_score, reverse=True)[:top_n]


def rank_nisa(results: list[Result], top_n: int) -> list[Result]:
    picks = [r for r in results if r.is_nisa_pick]
    return sorted(picks, key=lambda r: r.nisa_score, reverse=True)[:top_n]


def write_csv(results: list[Result], path: Path) -> None:
    cols = ["ticker", "name", "price", "fair_value", "margin_of_safety", "value_score",
            "per", "pbr", "roe", "dividend_yield", "payout_ratio", "dividend_cuts",
            "dividend_cagr", "nisa_score", "undervalued", "nisa_pick", "warnings", "nisa_notes"]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:  # Excelで文字化けしないようBOM付き
        w = csv.writer(f)
        w.writerow(cols)
        for r in sorted(results, key=lambda r: r.value_score, reverse=True):
            s = r.stock
            w.writerow([
                s.ticker, s.name, s.price, _f(r.fair_value, 0), _f(r.margin_of_safety and r.margin_of_safety * 100),
                r.value_score, _f(s.per), _f(s.pbr, 2), _f(s.roe and s.roe * 100),
                _f(s.dividend_yield and s.dividend_yield * 100, 2), _f(s.payout_ratio and s.payout_ratio * 100, 0),
                r.dividend_cuts, _f(r.dividend_cagr and r.dividend_cagr * 100), r.nisa_score,
                r.is_undervalued, r.is_nisa_pick, " / ".join(r.warnings), " / ".join(r.nisa_notes),
            ])


def write_markdown(results: list[Result], cfg: dict, path: Path, credit_lines: list[str] | None = None) -> None:
    top = cfg["output"]["top_n"]
    lines = [f"# 株式スクリーニング結果 ({date.today():%Y-%m-%d})", "",
             f"対象 {len(results)} 銘柄", "",
             "## 割安株（理論株価 > 株価）", "",
             "| 銘柄 | 株価 | 理論株価 | 安全域 | PER | PBR | ROE | スコア | 注意 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for r in rank_value(results, top):
        s = r.stock
        lines.append(f"| {s.name}({code(s.ticker)}) | {_f(s.price, 0)} | {_f(r.fair_value, 0)} | "
                     f"{_pct(r.margin_of_safety, 0)} | {_f(s.per)} | {_f(s.pbr, 2)} | {_pct(s.roe)} | "
                     f"{r.value_score} | {' '.join(r.warnings)} |")
    lines += ["", "## NISA向け高配当株", "",
              "| 銘柄 | 利回り | 配当性向 | 減配回数 | 増配率(年) | スコア | メモ |",
              "|---|---:|---:|---:|---:|---:|---|"]
    for r in rank_nisa(results, top):
        s = r.stock
        lines.append(f"| {s.name}({code(s.ticker)}) | {_pct(s.dividend_yield, 2)} | {_pct(s.payout_ratio, 0)} | "
                     f"{'-' if r.dividend_cuts is None else r.dividend_cuts} | {_pct(r.dividend_cagr)} | "
                     f"{r.nisa_score} | {' / '.join(r.nisa_notes)} |")
    lines += ["", "---",
              "理論株価 = (残余利益モデル: BPS×ROE÷資本コスト) と (グレアム数: √(22.5×EPS×BPS)) の平均。",
              "本レポートは機械的なスクリーニング結果であり、投資判断はご自身の責任で行ってください。",
              *(credit_lines or [])]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
