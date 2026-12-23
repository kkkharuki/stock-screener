"""EDINET（金融庁）の有価証券報告書からのデータ取得。

■ 利用条件（EDINET 利用規約・2025年4月25日改訂版で確認）
  - コンテンツは「公共データ利用規約（第1.0版）」(PDL1.0) に準拠し、営利目的を含め利用できる
  - 出典を記載すること。編集・加工した場合は、加工したこととその主体も記載すること
    （例: 「EDINET閲覧（提出）サイト（URL）をもとに○○作成」）
  - 加工した情報を、国が作成したそのままの情報であるかのように見せてはいけない
  - 機械的な取得は API を使う（スクレイピング禁止）。短時間の大量アクセス禁止
  → 本モジュールは API のみを使い、書類一覧と書類をディスクにキャッシュしてアクセス数を抑える

■ 認証: EDINET の API キー（https://api.edinet-fsa.go.jp/ で登録）を環境変数 EDINET_API_KEY に設定

■ 取得するデータ
  有価証券報告書（書類種別 120）の CSV（XBRL を変換したもの）にある「主要な経営指標等の推移」。
  ここには直近5期分の EPS・BPS・ROE・自己資本比率・1株配当・配当性向・発行済株式数がまとまっている。
  日本基準・IFRS・米国基準・JMIS の各会計基準に対応。

■ 仕様の出典
  EDINET API 仕様書（Version 2）/ 書類閲覧操作ガイド（CSV の形式）/ タクソノミ要素リスト
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import time
import zipfile
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from .data import StockData
from .jquants import Event  # イベントの型は共通

API = "https://api.edinet-fsa.go.jp/api/v2"
CODELIST_URL = "https://disclosure2dl.edinet-fsa.go.jp/searchdocument/codelist/Edinetcode.zip"
EDINET_SITE = "https://disclosure2.edinet-fsa.go.jp/"
PDL_URL = "https://www.digital.go.jp/resources/open_data/public_data_license_v1.0"

DOC_ANNUAL = "120"  # 有価証券報告書


def attribution(author: str) -> str:
    """EDINET 利用規約の記載例に沿った出典表記（加工して利用する場合）。"""
    return (f"出典：EDINET閲覧（提出）サイト（{EDINET_SITE}）の有価証券報告書をもとに{author}作成"
            f"（PDL1.0 {PDL_URL}）")


class EdinetError(RuntimeError):
    pass


class EdinetAuthError(EdinetError):
    """API キーが無効（続けても全部失敗するので、すぐ止める）。"""

    def __init__(self):
        super().__init__("EDINET の API キーが無効です。キーを再発行した場合は、新しいキーを "
                         "setx EDINET_API_KEY \"新しいキー\" で登録し、PowerShell を開き直してください。")


def _check_auth(status) -> None:
    if str(status) in ("401", "403"):
        raise EdinetAuthError()


class EdinetClient:
    def __init__(self, cache_dir: Path, api_key: str | None = None, sleep: float = 1.0):
        import requests

        self.api_key = api_key or os.environ.get("EDINET_API_KEY")
        if not self.api_key:
            raise EdinetError("環境変数 EDINET_API_KEY が未設定です（https://api.edinet-fsa.go.jp/ で登録）")
        self.session = requests.Session()
        self.cache = Path(cache_dir)
        (self.cache / "lists").mkdir(parents=True, exist_ok=True)
        (self.cache / "docs").mkdir(parents=True, exist_ok=True)
        self.sleep = sleep  # 規約の「短時間の大量アクセス禁止」に配慮して1秒間隔

    def _get(self, path: str, **params):
        params["Subscription-Key"] = self.api_key
        for retry in range(3):
            res = self.session.get(f"{API}{path}", params=params, timeout=60)
            time.sleep(self.sleep)
            if res.status_code >= 500:
                time.sleep(5 * (retry + 1))
                continue
            break
        _check_auth(res.status_code)
        if res.status_code != 200:
            raise EdinetError(f"{path} {res.status_code}: {res.text[:200]}")
        return res

    def documents(self, d: date) -> list[dict]:
        """その日に提出された書類の一覧（過去の日付はキャッシュを再利用）。"""
        f = self.cache / "lists" / f"{d.isoformat()}.json"
        if f.exists() and d < date.today() - timedelta(days=1):
            return json.loads(f.read_text(encoding="utf-8"))
        res = self._get("/documents.json", date=d.isoformat(), type=2)
        body = res.json()
        # キーが無効でも HTTP 200 で {"StatusCode": 401, ...} が返ることがある（実際に確認）
        _check_auth(body.get("StatusCode") or body.get("metadata", {}).get("status"))
        if "results" not in body:  # エラー時は metadata / StatusCode にメッセージが入る
            raise EdinetError(f"書類一覧の取得に失敗（{d}）: {str(body)[:200]}")
        f.write_text(json.dumps(body["results"], ensure_ascii=False), encoding="utf-8")
        return body["results"]

    def csv_zip(self, doc_id: str) -> bytes:
        f = self.cache / "docs" / f"{doc_id}.zip"
        if f.exists():
            return f.read_bytes()
        res = self._get(f"/documents/{doc_id}", type=5)
        if "zip" not in res.headers.get("Content-Type", "") and not res.content.startswith(b"PK"):
            raise EdinetError(f"書類 {doc_id} の CSV が取得できません: {res.text[:200]}")
        f.write_bytes(res.content)
        return res.content


# ------------------------------------------------------------ EDINET コードリスト（業種・決算日）
def load_codelist(cache_dir: Path, max_age_days: int = 7) -> dict[str, dict]:
    """{証券コード5桁: {"name", "industry", "fy_end", "capital"(百万円)}}。API キー不要の公開ファイル。"""
    import requests

    f = Path(cache_dir) / "Edinetcode.zip"
    if not f.exists() or time.time() - f.stat().st_mtime > max_age_days * 86400:
        res = requests.get(CODELIST_URL, timeout=60)
        res.raise_for_status()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(res.content)
    return parse_codelist(f.read_bytes())


def parse_codelist(zip_bytes: bytes) -> dict[str, dict]:
    z = zipfile.ZipFile(io.BytesIO(zip_bytes))
    text = z.read(z.namelist()[0]).decode("cp932")
    rows = list(csv.reader(io.StringIO(text)))
    header = rows[1]  # 1行目はダウンロード日などのメタ情報
    idx = {h: i for i, h in enumerate(header)}
    out = {}
    for r in rows[2:]:
        sec = r[idx["証券コード"]].strip() if len(r) > idx["証券コード"] else ""
        if sec:
            out[sec] = {"name": r[idx["提出者名"]], "industry": r[idx["提出者業種"]],
                        "fy_end": r[idx["決算日"]], "capital": r[idx["資本金"]].strip(),
                        "location": r[idx["所在地"]].strip()}
    return out


# ------------------------------------------------------------ 有価証券報告書を探す
def find_annual_reports(client: EdinetClient, sec_codes: set[str], days: int = 400,
                        verbose: bool = True) -> dict[str, dict]:
    """直近 days 日の書類一覧から、各社の最新の有価証券報告書を探す。
    初回は日数分のアクセスが必要（1秒間隔・約7分）。2回目以降はキャッシュで新しい日だけ。"""
    found: dict[str, dict] = {}
    today = date.today()
    for n in range(days):
        d = today - timedelta(days=n)
        if verbose and n % 50 == 0:
            print(f"  EDINET 書類一覧を確認中… {d}")
        try:
            docs = client.documents(d)
        except EdinetAuthError:
            raise
        except EdinetError as e:
            if verbose:
                print(f"  {e}")
            continue
        for doc in docs:
            sec = doc.get("secCode") or ""
            if (sec in sec_codes and sec not in found and doc.get("docTypeCode") == DOC_ANNUAL
                    and doc.get("withdrawalStatus") == "0" and doc.get("csvFlag") == "1"):
                found[sec] = doc
        if len(found) == len(sec_codes):
            break
    return found


# ------------------------------------------------------------ CSV の解析
@dataclass
class Fact:
    element: str      # 例 BasicEarningsLossPerShareSummaryOfBusinessResults（接頭辞なし）
    context: str      # 例 Prior1YearDuration_NonConsolidatedMember
    value: float | None


def _value(s: str) -> float | None:
    s = s.strip()
    if s in ("-", "－"):  # 書類閲覧操作ガイド: 「-」は明示的に 0
        return 0.0
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def parse_csv_zip(zip_bytes: bytes) -> list[Fact]:
    """書類取得API(type=5) の ZIP から本文の CSV を読む。
    形式: タブ区切り・UTF-16LE・各値はダブルクォート。列は 要素ID/項目名/コンテキストID/…/値。"""
    z = zipfile.ZipFile(io.BytesIO(zip_bytes))
    facts = []
    for name in z.namelist():
        base = name.rsplit("/", 1)[-1]
        if not (base.startswith("jpcrp") and base.endswith(".csv")):  # 監査報告書(jpaud)は除く
            continue
        text = z.read(name).decode("utf-16")
        rows = csv.reader(io.StringIO(text), delimiter="\t")
        header = next(rows)
        i_el, i_ctx, i_val = header.index("要素ID"), header.index("コンテキストID"), header.index("値")
        for r in rows:
            if len(r) <= i_val:
                continue
            facts.append(Fact(r[i_el].split(":")[-1], r[i_ctx], _value(r[i_val])))
    return facts


CTX = re.compile(r"^(CurrentYear|Prior(\d)Year)(Duration|Instant)(_NonConsolidatedMember)?$")

# 「主要な経営指標等の推移」の要素名（タクソノミ要素リストで確認）。先に書いたものを優先。
ELEMENTS = {
    "eps": ["BasicEarningsLossPerShareIFRSSummaryOfBusinessResults",
            "BasicEarningsLossPerShareUSGAAPSummaryOfBusinessResults",
            "BasicEarningsLossPerShareJMISSummaryOfBusinessResults",
            "BasicEarningsLossPerShareSummaryOfBusinessResults"],
    # 注意: IFRS/JMIS の「1株当たり親会社所有者帰属持分」の要素名は EquityToAssetRatio…（紛らわしいが正しい）
    "bps": ["EquityToAssetRatioIFRSSummaryOfBusinessResults",
            "EquityAttributableToOwnersOfParentPerShareUSGAAPSummaryOfBusinessResults",
            "EquityToAssetRatioJMISSummaryOfBusinessResults",
            "NetAssetsPerShareSummaryOfBusinessResults"],
    "roe": ["RateOfReturnOnEquityIFRSSummaryOfBusinessResults",
            "RateOfReturnOnEquityUSGAAPSummaryOfBusinessResults",
            "RateOfReturnOnEquityJMISSummaryOfBusinessResults",
            "RateOfReturnOnEquitySummaryOfBusinessResults"],
    "equity_ratio": ["RatioOfOwnersEquityToGrossAssetsIFRSSummaryOfBusinessResults",
                     "EquityToAssetRatioUSGAAPSummaryOfBusinessResults",
                     "RatioOfOwnersEquityToGrossAssetsJMISSummaryOfBusinessResults",
                     "EquityToAssetRatioSummaryOfBusinessResults"],
    "dps": ["DividendPaidPerShareSummaryOfBusinessResults"],
    "interim_dps": ["InterimDividendPaidPerShareSummaryOfBusinessResults"],
    "payout": ["PayoutRatioSummaryOfBusinessResults"],
    "shares": ["TotalNumberOfIssuedSharesSummaryOfBusinessResults"],
}


def series(facts: list[Fact], key: str) -> dict[int, float]:
    """{何期前(0=当期): 値}。連結を優先し、連結が無ければ提出会社単体の値を使う。"""
    for want_consolidated in (True, False):
        for el in ELEMENTS[key]:
            out = {}
            for f in facts:
                if f.element != el or f.value is None:
                    continue
                m = CTX.match(f.context)
                if not m or bool(m.group(4)) == want_consolidated:
                    continue
                out[int(m.group(2) or 0)] = f.value
            if out:
                return out
    return {}


def _ratio(v: float | None) -> float | None:
    """比率は XBRL では小数（0.105）。念のため % 表記にも対応。"""
    if v is None:
        return None
    return v / 100 if abs(v) > 1.5 else v


def split_factors(shares: dict[int, float]) -> dict[int, float]:
    """発行済株式数の急増から株式分割を推定し、{何期前: その期以前の値に掛ける係数} を返す。
    例: 1→2期前で株数が3倍 → 2期前以前の1株配当を 1/3 にする。
    （EPS・BPS は会計基準により過去分も分割後ベースで開示されるが、1株配当は実額のため補正が必要）"""
    factors: dict[int, float] = {}
    cum = 1.0
    for n in sorted(shares):
        factors[n] = cum
        prev = shares.get(n + 1)
        if prev and prev > 0:
            r = shares[n] / prev
            k = round(r)
            if k >= 2 and abs(r - k) / k < 0.08:
                cum /= k
    return factors


def build_stock(ticker: str, doc: dict, facts: list[Fact], code_info: dict | None) -> StockData:
    fy_end = doc.get("periodEnd") or ""
    fy_year = int(fy_end[:4]) if fy_end[:4].isdigit() else None

    eps, bps, roe = series(facts, "eps"), series(facts, "bps"), series(facts, "roe")
    eqr, dps, payout = series(facts, "equity_ratio"), series(facts, "dps"), series(facts, "payout")
    interim = series(facts, "interim_dps")
    adj = split_factors(series(facts, "shares"))

    # 有報では「－」が 0 として記録される。比率がちょうど 0 なのは「記載なし（－）」とみなす
    roe = {k: v for k, v in roe.items() if v != 0}
    payout = {k: v for k, v in payout.items() if v != 0}
    # 年間配当が「－」(=0) なのに中間配当がある → 期中の株式分割などで合計を記載していないケース
    unknown_dps = {k for k, v in dps.items() if v == 0 and interim.get(k, 0) > 0}
    for k in unknown_dps:
        del dps[k]

    s = StockData(ticker=ticker, source="edinet")
    s.name = ((code_info or {}).get("name") or doc.get("filerName", "")).replace("株式会社", "").strip()
    s.sector = (code_info or {}).get("industry", "")
    s.doc_id = doc.get("docID", "")
    s.fy_end = fy_end
    s.eps, s.bps = eps.get(0), bps.get(0)
    s.roe = _ratio(roe.get(0))
    if s.roe is None and s.eps is not None and s.bps:
        s.roe = s.eps / s.bps
    s.equity_ratio = _ratio(eqr.get(0))
    s.dividend_per_share = dps.get(0)
    if 0 in unknown_dps:
        s.data_notes = (f"年間配当の合計が有報に記載なし（期中の株式分割など。中間配当 {interim[0]:g}円）"
                        "→ ir_notes.toml に dividend_forecast を入力")
    s.payout_ratio = _ratio(payout.get(0))
    if s.payout_ratio is None and s.dividend_per_share is not None and s.eps and s.eps > 0:
        s.payout_ratio = s.dividend_per_share / s.eps
    if eps.get(0) is not None and eps.get(1) and eps[1] > 0:
        s.earnings_growth = eps[0] / eps[1] - 1
    if fy_year:
        for n, v in dps.items():
            s.dividend_history[fy_year - n] = round(v * adj.get(n, 1.0), 4)
        s.dividend_history = dict(sorted(s.dividend_history.items()))
    return s


def detect_events(s: StockData, doc: dict, since: str) -> list[Event]:
    """最近提出された有報で、前期より配当が増えた/減ったかを拾う（実績ベース）。"""
    submitted = (doc.get("submitDateTime") or "")[:10]
    if submitted < since or len(s.dividend_history) < 2:
        return []
    years = sorted(s.dividend_history)
    prev, cur = s.dividend_history[years[-2]], s.dividend_history[years[-1]]
    if abs(cur - prev) < 0.01:
        return []
    up = cur > prev
    return [Event(submitted, s.ticker, s.name, "増配" if up else "減配",
                  f"年間配当 {prev:g}円 → {cur:g}円（{years[-1]}年{fy_month(s.fy_end)}期・有価証券報告書）",
                  9 if up else 8)]


def fy_month(fy_end: str) -> str:
    return f"{int(fy_end[5:7])}月" if len(fy_end) >= 7 and fy_end[5:7].isdigit() else ""


# ------------------------------------------------------------ まとめて取得
def to_sec_code(ticker: str) -> str:
    c = ticker.split(".")[0]
    return c + "0" if len(c) == 4 else c


def fetch_all(client: EdinetClient, tickers: list[str], code_list: dict[str, dict],
              event_days: int = 30, scan_days: int = 400,
              verbose: bool = True) -> tuple[list[StockData], list[Event]]:
    secs = {to_sec_code(t): t for t in tickers}
    docs = find_annual_reports(client, set(secs), scan_days, verbose)
    since = (date.today() - timedelta(days=event_days)).isoformat()
    stocks, events = [], []
    for i, (sec, tk) in enumerate(secs.items(), 1):
        doc = docs.get(sec)
        if not doc:
            if verbose:
                print(f"[{i}/{len(secs)}] {tk} 直近{scan_days}日に有価証券報告書が見つかりません")
            continue
        try:
            facts = parse_csv_zip(client.csv_zip(doc["docID"]))
        except EdinetAuthError:
            raise
        except Exception as e:
            if verbose:
                print(f"[{i}/{len(secs)}] {tk} 取得失敗: {e}")
            continue
        try:
            s = build_stock(tk, doc, facts, code_list.get(sec))
            stocks.append(s)
            events += detect_events(s, doc, since)
            if verbose:
                print(f"[{i}/{len(secs)}] {tk} {s.name} OK（{s.fy_end} 期・{doc['docID']}）")
        except Exception as e:
            if verbose:
                print(f"[{i}/{len(secs)}] {tk} 取得失敗: {e}")
    return stocks, events
