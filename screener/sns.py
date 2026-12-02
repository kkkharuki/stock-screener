"""SNS 投稿文の生成と投稿。

現状は X (旧Twitter) に対応。投稿文の生成と投稿処理を分けているので、
他のSNSを追加するときは Poster クラスを1つ足すだけでよい。

X の文字数制限: 280「重み」。日本語などの全角は1文字=2、英数字は1。
（つまり日本語のみなら140文字）
"""
from __future__ import annotations

import os
from datetime import date

from .analysis import Result
from .report import code, rank_nisa, rank_value

X_LIMIT = 280
DISCLAIMER = "※機械的なスクリーニング結果です。投資助言ではありません"
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"


def x_weight(text: str) -> int:
    """X の文字数カウント（twitter-text の規則: 下記の範囲は1、それ以外は2）。
    URL は 23 固定だが本ツールの投稿文ではURLを使わない。"""
    light = ((0x0000, 0x10FF), (0x2000, 0x200D), (0x2010, 0x201F), (0x2032, 0x2037))
    return sum(1 if any(lo <= ord(ch) <= hi for lo, hi in light) else 2 for ch in text)


def _short(r: Result) -> str:
    return f"{r.stock.name}({code(r.stock.ticker)})"


def _fit(header: str, rows: list[str], footer: str, limit: int = X_LIMIT) -> str:
    """制限に収まるまで行を減らして1投稿にまとめる。"""
    while rows:
        text = "\n".join([header, *rows, footer])
        if x_weight(text) <= limit:
            return text
        rows = rows[:-1]
    return "\n".join([header, footer])


SOURCE_NOTE = ""  # main から設定（例 "出典:EDINETを加工"）


def _footer(tags: str) -> str:
    return "\n".join(x for x in (tags, SOURCE_NOTE, DISCLAIMER) if x)


def build_value_post(results: list[Result], n: int = 5) -> str | None:
    picks = rank_value(results, n)
    if not picks:
        return None
    rows = [f"{CIRCLED[i]}{_short(r)} 割安度+{r.margin_of_safety:.0%} PER{r.stock.per:.1f} PBR{r.stock.pbr:.2f}"
            if r.stock.per and r.stock.pbr else f"{CIRCLED[i]}{_short(r)} 割安度+{r.margin_of_safety:.0%}"
            for i, r in enumerate(picks)]
    return _fit(f"【割安株スクリーニング {date.today():%m/%d}】\n理論株価より安い銘柄",
                rows, _footer("#日本株 #割安株"))


def build_nisa_post(results: list[Result], n: int = 5) -> str | None:
    picks = rank_nisa(results, n)
    if not picks:
        return None
    rows = []
    for i, r in enumerate(picks):
        s = r.stock
        line = f"{CIRCLED[i]}{_short(r)} 利回り{s.dividend_yield:.1%}"
        if s.payout_ratio:
            line += f" 性向{s.payout_ratio:.0%}"
        if r.dividend_cuts == 0 and r.dividend_years >= 5:
            line += " 減配なし"
        rows.append(line)
    return _fit(f"【NISA向け高配当株 {date.today():%m/%d}】\n利回り・配当性向・減配履歴で採点",
                rows, _footer("#新NISA #高配当株"))


def build_detail_post(r: Result) -> str:
    """1銘柄の詳細（スレッドの返信用）。"""
    s = r.stock
    parts = [f"【{_short(r)}】", f"株価 {s.price:,.0f}円"]
    if r.fair_value:
        parts.append(f"理論株価 {r.fair_value:,.0f}円（{r.margin_of_safety:+.0%}）")
    metrics = []
    if s.per:
        metrics.append(f"PER {s.per:.1f}")
    if s.pbr:
        metrics.append(f"PBR {s.pbr:.2f}")
    if s.roe is not None:
        metrics.append(f"ROE {s.roe:.1%}")
    if metrics:
        parts.append(" / ".join(metrics))
    if s.dividend_yield:
        d = f"配当利回り {s.dividend_yield:.2%}"
        if s.payout_ratio:
            d += f" / 配当性向 {s.payout_ratio:.0%}"
        parts.append(d)
    if r.warnings:
        parts.append("⚠️" + "・".join(r.warnings))
    text = "\n".join(parts)
    return text if x_weight(text) <= X_LIMIT else text[:130] + "…"


def build_posts(results: list[Result], mode: str = "all", with_details: bool = False) -> list[list[str]]:
    """投稿をスレッド単位で返す: [[親投稿, 返信1, 返信2...], ...]"""
    threads = []
    if mode in ("value", "all"):
        p = build_value_post(results)
        if p:
            thread = [p]
            if with_details:
                thread += [build_detail_post(r) for r in rank_value(results, 3)]
            threads.append(thread)
    if mode in ("nisa", "all"):
        p = build_nisa_post(results)
        if p:
            thread = [p]
            if with_details:
                thread += [build_detail_post(r) for r in rank_nisa(results, 3)]
            threads.append(thread)
    return threads


# ------------------------------------------------------------ 投稿
class XPoster:
    """X API v2 で投稿する。認証情報は環境変数から読む（コードに直接書かないこと）。

    必要な環境変数:
      X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET
    """

    def __init__(self):
        import tweepy

        keys = ["X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET"]
        missing = [k for k in keys if not os.environ.get(k)]
        if missing:
            raise RuntimeError(f"環境変数が未設定です: {', '.join(missing)}")
        self.client = tweepy.Client(
            consumer_key=os.environ["X_API_KEY"],
            consumer_secret=os.environ["X_API_SECRET"],
            access_token=os.environ["X_ACCESS_TOKEN"],
            access_token_secret=os.environ["X_ACCESS_TOKEN_SECRET"],
        )

    def post_thread(self, posts: list[str]) -> list[str]:
        ids = []
        reply_to = None
        for text in posts:
            res = self.client.create_tweet(text=text, in_reply_to_tweet_id=reply_to)
            reply_to = res.data["id"]
            ids.append(reply_to)
        return ids
