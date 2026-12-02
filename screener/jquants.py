"""J-Quants API V2（日本取引所グループ公式）からのデータ取得。

認証: ダッシュボードで発行した API キーを環境変数 JQUANTS_API_KEY に設定する。
仕様: https://jpx-jquants.com/ （項目名は公式 Python クライアント jquants-api-client-python に準拠）

使うエンドポイント
  /equities/master      銘柄一覧（社名・業種）
  /equities/bars/daily  日足株価（株価・株式分割の調整係数）
  /fins/summary         決算短信サマリー（EPS・BPS・配当・業績予想 など）
  /fins/earnings-date   決算発表予定日

【重要】J-Quants の個人向けプランは「個人の投資判断」専用です。取得データの表示、分析結果の
継続的な配信、生成AIに入力した結果の公開はできません。動画・SNS用には使わないでください
（main.py は J-Quants 由来のデータで --plan / --sns を実行するとエラーにします）。
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import date, timedelta

from .data import StockData, _num

BASE_URL = "https://api.jquants.com/v2"


class JQuantsError(RuntimeError):
    pass


class JQuantsClient:
    def __init__(self, api_key: str | None = None, sleep: float = 0.3):
        import requests

        self.api_key = api_key or os.environ.get("JQUANTS_API_KEY")
        if not self.api_key:
            raise JQuantsError("環境変数 JQUANTS_API_KEY が未設定です（J-Quants ダッシュボードで発行）")
        self.session = requests.Session()
        self.session.headers["x-api-key"] = self.api_key
        self.sleep = sleep

    def get(self, path: str, **params) -> list[dict]:
        """ページ送り（pagination_key）を自動で処理して全件返す。"""
        params = {k: v for k, v in params.items() if v is not None}
        rows: list[dict] = []
        for attempt in range(100):
            for retry in range(4):
                res = self.session.get(f"{BASE_URL}{path}", params=params, timeout=30)
                if res.status_code == 429 or res.status_code >= 500:  # 回数制限・一時エラーは待って再試行
                    time.sleep(2 ** retry * 2)
                    continue
                break
            if res.status_code != 200:
                try:
                    msg = res.json().get("message", res.text)
                except ValueError:
                    msg = res.text
                raise JQuantsError(f"{path} {res.status_code}: {msg}")
            body = res.json()
            rows.extend(body.get("data", []))
            key = body.get("pagination_key")
            time.sleep(self.sleep)
            if not key:
                return rows
            params["pagination_key"] = key
        return rows

    # --- 個別エンドポイント ---
    def master(self) -> list[dict]:
        return self.get("/equities/master")

    def daily_bars(self, code: str, from_: date) -> list[dict]:
        return self.get("/equities/bars/daily", code=code, **{"from": from_.isoformat()})

    def fin_summary(self, code: str) -> list[dict]:
        return self.get("/fins/summary", code=code)

    def earnings_dates(self, scheduled: date) -> list[dict]:
        return self.get("/fins/earnings-date", scheduled_date=scheduled.isoformat())


# ------------------------------------------------------------ コード変換
def to_jq_code(ticker: str) -> str:
    """'7203.T' → '72030'（J-Quants は5桁。末尾は通常0）"""
    c = ticker.split(".")[0]
    return c + "0" if len(c) == 4 else c


def to_ticker(jq_code: str) -> str:
    c = jq_code[:4] if len(jq_code) == 5 and jq_code.endswith("0") else jq_code
    return f"{c}.T"


# ------------------------------------------------------------ 株式分割の補正
class SplitAdjuster:
    """日足の AdjFactor（分割日に 0.5 などが入る）から、過去の1株あたり数値を今の株数ベースに直す。
    例: 1:2 分割の前に発表された1株配当100円 → 50円として扱う。"""

    def __init__(self, bars: list[dict]):
        self.events = sorted(
            (b["Date"], f) for b in bars
            if (f := _num(b.get("AdjFactor"))) is not None and f > 0 and abs(f - 1) > 1e-9
        )

    def factor_after(self, d: str) -> float:
        f = 1.0
        for split_date, factor in self.events:
            if split_date > d:
                f *= factor
        return f

    def adjust(self, value: float | None, as_of: str) -> float | None:
        return None if value is None else value * self.factor_after(as_of)


# ------------------------------------------------------------ 決算短信の読み取り
def _sorted(summaries: list[dict]) -> list[dict]:
    return sorted(summaries, key=lambda r: (r.get("DiscDate", ""), r.get("DiscTime", "")))


def _forecast(row: dict) -> tuple[str, float | None, float | None, float | None]:
    """その開示が示す「今期（次に来る決算期）」の予想 (対象期末, 1株配当, EPS, 純利益)。
    通期決算の短信では来期予想(NxF*)、それ以外は今期予想(F*)が該当する。"""
    if row.get("CurPerType") == "FY":
        return (row.get("NxFYEn", ""), _num(row.get("NxFDivAnn")),
                _num(row.get("NxFEPS")), _num(row.get("NxFNp")))
    return (row.get("CurFYEn", ""), _num(row.get("FDivAnn")),
            _num(row.get("FEPS")), _num(row.get("FNP")))


def _last(rows: list[dict], key: str) -> tuple[float | None, dict | None]:
    for r in reversed(rows):
        v = _num(r.get(key))
        if v is not None:
            return v, r
    return None, None


def _actual_dividend(row: dict, adj: SplitAdjuster) -> float | None:
    """配当実績は期末時点の株数ベースなので「期末日」を基準に分割補正する。
    （EPS・BPS・予想値は会計基準上、発表時点の株数ベースなので発表日を基準にする）"""
    return adj.adjust(_num(row.get("DivAnn")), row.get("CurFYEn") or row["DiscDate"])


def build_stock(ticker: str, master: dict | None, bars: list[dict], summaries: list[dict]) -> StockData:
    """J-Quants の生データ → StockData（純粋関数なのでテストしやすい）。"""
    adj = SplitAdjuster(bars)
    rows = _sorted(summaries)
    fy_rows = [r for r in rows if r.get("CurPerType") == "FY" and _num(r.get("EPS")) is not None]

    s = StockData(ticker=ticker, source="jquants")
    if master:
        s.name = master.get("CoName", "")
        s.sector = master.get("S33Nm", "")

    priced = [b for b in bars if _num(b.get("C")) is not None]
    if priced:
        last_bar = max(priced, key=lambda b: b["Date"])
        s.price = _num(last_bar["C"])
        s.as_of = last_bar["Date"]

    if fy_rows:
        fy = fy_rows[-1]
        s.eps = adj.adjust(_num(fy.get("EPS")), fy["DiscDate"])
        fy_np = _num(fy.get("NP"))
    else:
        fy_np = None

    bps, bps_row = _last(rows, "BPS")
    if bps is not None:
        s.bps = adj.adjust(bps, bps_row["DiscDate"])
    if s.eps is not None and s.bps:
        s.roe = s.eps / s.bps

    ear, _ = _last(rows, "EqAR")
    if ear is not None:
        s.equity_ratio = ear / 100 if ear > 1 else ear  # % 表記で来た場合に備える

    # 予想（最新の開示から。値が空なら1つ前へ）
    for r in reversed(rows):
        _, f_dps, f_eps, f_np = _forecast(r)
        if f_dps is not None or f_eps is not None:
            s.dividend_per_share = adj.adjust(f_dps, r["DiscDate"])
            s.forward_eps = adj.adjust(f_eps, r["DiscDate"])
            if f_np is not None and fy_np and fy_np > 0:
                s.earnings_growth = f_np / fy_np - 1
            break
    if s.dividend_per_share is None and fy_rows:  # 予想が無ければ前期実績
        s.dividend_per_share = _actual_dividend(fy_rows[-1], adj)

    eps_for_payout = s.forward_eps if s.forward_eps and s.forward_eps > 0 else s.eps
    if s.dividend_per_share is not None and eps_for_payout:
        s.payout_ratio = s.dividend_per_share / eps_for_payout

    # 年ごとの配当実績（分割補正済み）
    for r in fy_rows:
        d = _actual_dividend(r, adj)
        fy_end = r.get("CurFYEn", "")
        if d is not None and fy_end[:4].isdigit():
            s.dividend_history[int(fy_end[:4])] = round(d, 4)
    return s


# ------------------------------------------------------------ イベント検出
@dataclass
class Event:
    date: str
    ticker: str
    name: str
    kind: str        # 増配 / 減配 / 上方修正 / 下方修正 / 決算発表
    detail: str
    priority: int    # 大きいほど動画ネタとして強い


def detect_events(ticker: str, name: str, summaries: list[dict], bars: list[dict],
                  since: str) -> list[Event]:
    """since(YYYY-MM-DD) 以降の開示から、配当・業績予想の変化を拾う。"""
    adj = SplitAdjuster(bars)
    rows = _sorted(summaries)
    events: list[Event] = []
    for i, r in enumerate(rows):
        d = r.get("DiscDate", "")
        if d < since:
            continue
        target, dps, eps, _ = _forecast(r)
        dps = adj.adjust(dps, d)
        eps = adj.adjust(eps, d)

        # 同じ決算期を対象にした1つ前の予想と比べる（= 予想の修正）
        prev_dps = prev_eps = None
        for p in reversed(rows[:i]):
            pt, pd_, pe, _ = _forecast(p)
            if pt == target:
                prev_dps = prev_dps if prev_dps is not None else adj.adjust(pd_, p["DiscDate"])
                prev_eps = prev_eps if prev_eps is not None else adj.adjust(pe, p["DiscDate"])
            if prev_dps is not None and prev_eps is not None:
                break

        # 通期決算では「来期予想 vs 今期実績」を比べる（＝来期の増配/減配予想）
        if r.get("CurPerType") == "FY" and prev_dps is None:
            prev_dps = _actual_dividend(r, adj)
            label_up, label_down = "増配予想", "減配予想"
        else:
            label_up, label_down = "増配", "減配"

        if dps is not None and prev_dps is not None and abs(dps - prev_dps) > 0.01:
            up = dps > prev_dps
            events.append(Event(d, ticker, name, label_up if up else label_down,
                                f"年間配当 {prev_dps:g}円 → {dps:g}円", 9 if up else 8))
        if eps is not None and prev_eps and prev_eps > 0 and abs(eps / prev_eps - 1) >= 0.05:
            up = eps > prev_eps
            events.append(Event(d, ticker, name, "上方修正" if up else "下方修正",
                                f"予想EPS {prev_eps:,.1f} → {eps:,.1f}（{eps / prev_eps - 1:+.0%}）", 7))
        if "FinancialStatements" in r.get("DocType", ""):
            events.append(Event(d, ticker, name, "決算発表", r.get("DocType", ""), 3))
    return events


# ------------------------------------------------------------ まとめて取得
def fetch_all(client: JQuantsClient, tickers: list[str], event_days: int = 30,
              years: int = 10, verbose: bool = True) -> tuple[list[StockData], list[Event]]:
    masters = {m["Code"]: m for m in client.master()}
    start = date.today() - timedelta(days=365 * years)
    stocks, events = [], []
    for i, tk in enumerate(tickers, 1):
        code = to_jq_code(tk)
        try:
            bars = client.daily_bars(code, start)
            summaries = client.fin_summary(code)
            s = build_stock(tk, masters.get(code), bars, summaries)
            if s.price is None:
                raise JQuantsError("株価データがありません")
            stocks.append(s)
            # 無料プランの遅延を考慮し「データの最新日」から遡って判定
            since = (date.fromisoformat(s.as_of[:10]) - timedelta(days=event_days)).isoformat()
            events += detect_events(tk, s.name, summaries, bars, since)
            if verbose:
                print(f"[{i}/{len(tickers)}] {tk} {s.name} OK（{s.as_of} 時点）")
        except Exception as e:  # 1銘柄の失敗で全体を止めない
            if verbose:
                print(f"[{i}/{len(tickers)}] {tk} 取得失敗: {e}")
    return stocks, events


def fetch_calendar(client: JQuantsClient, days: int = 14, verbose: bool = True) -> list[dict]:
    """今日から days 日先までの決算発表予定。"""
    out = []
    for n in range(days):
        d = date.today() + timedelta(days=n)
        try:
            out += client.earnings_dates(d)
        except JQuantsError as e:
            if verbose:
                print(f"決算予定の取得に失敗（{d}）: {e}")
            break
    return out
