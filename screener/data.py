"""株価・財務データの取得。

- fetch_yfinance(): Yahoo Finance から取得（要インターネット接続）
- load_csv():       CSV から読み込み（オフライン検証・他データソースからの取り込み用）

どちらも同じ形の StockData を返すので、評価ロジックはデータ元を気にしなくてよい。
"""
from __future__ import annotations

import csv
import math
import re
import unicodedata
import time
from dataclasses import dataclass, field, fields
from datetime import date
from pathlib import Path


@dataclass
class StockData:
    ticker: str
    name: str = ""
    sector: str = ""
    price: float | None = None
    market_cap: float | None = None
    eps: float | None = None              # 1株利益（実績）
    forward_eps: float | None = None      # 1株利益（予想）
    bps: float | None = None              # 1株純資産
    roe: float | None = None              # 0.10 = 10%
    operating_margin: float | None = None
    earnings_growth: float | None = None
    debt_to_equity: float | None = None   # % 表記（100 = 負債と自己資本が同額）
    dividend_per_share: float | None = None
    payout_ratio: float | None = None     # 0.40 = 40%
    ev_to_ebitda: float | None = None
    equity_ratio: float | None = None     # 自己資本比率 0.45 = 45%（J-Quants で取得）
    ir_policy: str = ""                   # IRの配当方針メモ（data/ir_notes.toml から）
    as_of: str = ""                       # データの日付（株価の日付）
    source: str = ""                      # データの取得元（jquants / yfinance / edinet など）
    price_source: str = ""                # 株価の出典（手入力の場合）
    doc_id: str = ""                      # EDINET の書類管理番号（出典表記用）
    fy_end: str = ""                      # 財務データの決算期末
    data_notes: str = ""                  # データ上の注意（配当合計が不明 など）
    # 年ごとの1株配当 {年: 配当}（減配チェック・増配率計算用）
    dividend_history: dict[int, float] = field(default_factory=dict)

    # ---- 派生指標 ----
    @property
    def is_financial(self) -> bool:
        """銀行・保険・証券など（負債が大きいのが通常の業種）。"""
        return "Financial" in self.sector or any(
            k in self.sector for k in ("銀行", "保険", "証券", "その他金融"))

    @property
    def per(self) -> float | None:
        if self.price and self.eps and self.eps > 0:
            return self.price / self.eps
        return None

    @property
    def pbr(self) -> float | None:
        if self.price and self.bps and self.bps > 0:
            return self.price / self.bps
        return None

    @property
    def dividend_yield(self) -> float | None:
        if self.price and self.dividend_per_share is not None:
            return self.dividend_per_share / self.price
        return None


def _num(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def read_watchlist(path: str | Path) -> dict[str, str]:
    """{銘柄コード: 表示名} を返す。表示名は行末コメント（無ければ空文字）。"""
    tickers: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        code, _, comment = line.partition("#")
        code = code.strip()
        if code:
            tickers[code] = comment.strip()
    return tickers


def load_ir_notes(path: str | Path) -> dict[str, dict]:
    """data/ir_notes.toml を読む。キーは4桁コード（例 "8058"）。"""
    import tomllib

    p = Path(path)
    if not p.exists():
        return {}
    return {str(k): v for k, v in tomllib.loads(p.read_text(encoding="utf-8")).items()}


def load_prices(path: str | Path) -> dict[str, dict]:
    """data/prices.csv（自分で調べた株価）を読む。# で始まる行はコメント。"""
    p = Path(path)
    if not p.exists():
        return {}
    lines = [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip() and not l.lstrip().startswith("#")]
    out = {}
    for row in csv.DictReader(lines):
        # 「3409. 0」「3,409」「３４０９」のような入力ゆれを吸収
        raw = unicodedata.normalize("NFKC", row.get("price") or "")
        price = _num(re.sub(r"[\s,円]", "", raw))
        if row.get("ticker") and price:
            out[row["ticker"].strip()] = {"price": price, "date": (row.get("date") or "").strip(),
                                          "source": (row.get("source") or "").strip()}
    return out


def apply_overrides(stocks: list[StockData], watch: dict[str, str], ir: dict[str, dict],
                    prices: dict[str, dict]) -> list[str]:
    """表示名・IRメモ（方針・会社予想）・手入力株価を反映する。株価が無い銘柄のリストを返す。"""
    missing = []
    for s in stocks:
        if watch.get(s.ticker):
            s.name = watch[s.ticker]
        note = ir.get(s.ticker.split(".")[0]) or {}
        # 有報の提出後に株式分割した場合: 有報の1株あたりの値を今の株数ベースに直す
        split = _num(note.get("split_after_report"))
        if split and split > 0 and s.source == "edinet":
            s.eps = s.eps / split if s.eps is not None else None
            s.bps = s.bps / split if s.bps is not None else None
            if s.dividend_per_share is not None:
                s.dividend_per_share /= split
            s.dividend_history = {y: v / split for y, v in s.dividend_history.items()}
        if note.get("policy"):
            s.ir_policy = note["policy"]
        # 決算短信の会社予想（EDINET の有報には予想が無いため、IR資料を見て手入力）
        if _num(note.get("dividend_forecast")) is not None:
            s.dividend_per_share = _num(note["dividend_forecast"])
            s.data_notes = ""
        if _num(note.get("eps_forecast")) is not None:
            s.forward_eps = _num(note["eps_forecast"])
        if note.get("dividend_forecast") is not None or note.get("eps_forecast") is not None:
            eps = s.forward_eps if s.forward_eps and s.forward_eps > 0 else s.eps
            if s.dividend_per_share is not None and eps and eps > 0:
                s.payout_ratio = s.dividend_per_share / eps
        if s.ticker in prices:
            pr = prices[s.ticker]
            s.price, s.as_of, s.price_source = pr["price"], pr["date"], pr["source"]
        elif s.source == "edinet":
            missing.append(s.ticker)
    return missing


def sanity_warnings(stocks: list[StockData]) -> list[str]:
    """株価の入力ミスや分割の見落としを疑う組み合わせを洗い出す。"""
    out = []
    for s in stocks:
        if not s.price:
            continue
        reasons = []
        if s.per is not None and s.per < 4:
            reasons.append(f"PER {s.per:.1f}倍")
        if s.pbr is not None and s.pbr < 0.3:
            reasons.append(f"PBR {s.pbr:.2f}倍")
        if s.pbr is not None and s.pbr > 15:
            reasons.append(f"PBR {s.pbr:.1f}倍")
        if s.dividend_yield is not None and s.dividend_yield > 0.10:
            reasons.append(f"配当利回り {s.dividend_yield:.1%}")
        if reasons:
            out.append(f"{s.ticker} {s.name}: 株価 {s.price:g}円 → {'・'.join(reasons)}。"
                       "入力ミス（別の銘柄の値・桁違い）か、有報の提出後の株式分割を確認してください"
                       "（分割していたら ir_notes.toml に split_after_report を入力）")
    return out


def credits(stocks: list[StockData], author: str) -> list[str]:
    """公開物に載せる出典表記。"""
    from .edinet import attribution

    lines = []
    if any(s.source == "edinet" for s in stocks):
        lines.append(attribution(author))
    priced = [s for s in stocks if s.price_source]
    if priced:
        srcs = sorted({s.price_source for s in priced})
        dates = sorted({s.as_of for s in priced if s.as_of})
        when = dates[-1] if len(dates) == 1 else f"{dates[0]}〜{dates[-1]}" if dates else "日付不明"
        lines.append(f"株価：{when} 時点（{'、'.join(srcs)} で確認）")
    if any(s.ir_policy for s in stocks):
        lines.append("配当方針・会社予想：各社IR資料より")
    return lines


# ---------------------------------------------------------------- yfinance
def _annual_dividends(divs) -> dict[int, float]:
    """配当の明細を年単位に合計。今年はまだ確定していないので除外する。"""
    if divs is None or len(divs) == 0:
        return {}
    this_year = date.today().year
    out: dict[int, float] = {}
    for ts, amount in divs.items():
        y = ts.year
        if y >= this_year:
            continue
        out[y] = out.get(y, 0.0) + float(amount)
    return dict(sorted(out.items()))


def fetch_one(ticker: str) -> StockData:
    import yfinance as yf

    t = yf.Ticker(ticker)
    info = t.info or {}
    price = _num(info.get("currentPrice")) or _num(info.get("regularMarketPrice"))

    # 配当: yfinance の dividendYield は版によって単位が変わるため、
    # 1株配当 ÷ 株価 で自前計算する
    dps = _num(info.get("dividendRate")) or _num(info.get("trailingAnnualDividendRate"))

    try:
        history = _annual_dividends(t.dividends)
    except Exception:
        history = {}

    return StockData(
        ticker=ticker,
        as_of=date.today().isoformat(),
        source="yfinance",
        name=info.get("longName") or info.get("shortName") or ticker,
        sector=info.get("sector") or "",
        price=price,
        market_cap=_num(info.get("marketCap")),
        eps=_num(info.get("trailingEps")),
        forward_eps=_num(info.get("forwardEps")),
        bps=_num(info.get("bookValue")),
        roe=_num(info.get("returnOnEquity")),
        operating_margin=_num(info.get("operatingMargins")),
        earnings_growth=_num(info.get("earningsGrowth")),
        debt_to_equity=_num(info.get("debtToEquity")),
        dividend_per_share=dps,
        payout_ratio=_num(info.get("payoutRatio")),
        ev_to_ebitda=_num(info.get("enterpriseToEbitda")),
        dividend_history=history,
    )


def fetch_yfinance(tickers: list[str], sleep: float = 0.5, verbose: bool = True) -> list[StockData]:
    results = []
    for i, tk in enumerate(tickers, 1):
        try:
            sd = fetch_one(tk)
            if sd.price is None:
                raise ValueError("株価が取得できませんでした")
            results.append(sd)
            if verbose:
                print(f"[{i}/{len(tickers)}] {tk} {sd.name} OK")
        except Exception as e:  # 1銘柄の失敗で全体を止めない
            if verbose:
                print(f"[{i}/{len(tickers)}] {tk} 取得失敗: {e}")
        time.sleep(sleep)  # アクセス過多でブロックされないように
    return results


# ---------------------------------------------------------------- CSV
# dividend_history 列は "2021:100;2022:110;2023:120" 形式
def load_csv(path: str | Path) -> list[StockData]:
    text_cols = {"ticker", "name", "sector", "ir_policy", "as_of", "source", "price_source", "doc_id", "fy_end", "data_notes"}
    numeric = {f.name for f in fields(StockData)} - text_cols - {"dividend_history"}
    out = []
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            kw = {k: row.get(k) or "" for k in text_cols}
            for k in numeric:
                kw[k] = _num(row.get(k))
            hist = {}
            for part in (row.get("dividend_history") or "").split(";"):
                if ":" in part:
                    y, v = part.split(":")
                    hist[int(y)] = float(v)
            kw["dividend_history"] = hist
            out.append(StockData(**kw))
    return out


def save_csv(stocks: list[StockData], path: str | Path) -> None:
    """取得したデータを保存（毎回APIを叩かずに再分析できる）。"""
    names = [f.name for f in fields(StockData)]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=names)
        w.writeheader()
        for s in stocks:
            row = {n: getattr(s, n) for n in names}
            row["dividend_history"] = ";".join(f"{y}:{v:g}" for y, v in s.dividend_history.items())
            w.writerow(row)
