"""割安株・NISA向け高配当株スクリーナー ＋ ショート動画ネタ帳

使い方:
  # EDINET（金融庁）から取得 → 分析 → ネタ帳（動画・SNS用はこちら）
  python main.py --source edinet --plan

  # J-Quants から取得（自分の投資判断用のみ。規約上、動画・SNSには使えない）
  python main.py --source jquants

  # 保存済みデータで再分析（APIを叩かない。config.toml を調整するとき）
  python main.py --csv output/data.csv --plan

  # Yahoo Finance から取得（試作用）
  python main.py --source yfinance

  # オフラインのサンプルデータで動作確認
  python main.py --csv data/sample.csv --plan

  # X 投稿文の確認 / 実際に投稿
  python main.py --csv output/data.csv --sns
  python main.py --csv output/data.csv --sns --post
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
from dataclasses import asdict
from pathlib import Path

from screener import analysis, data, report, sns

ROOT = Path(__file__).parent
# 利用規約上、個人の投資判断にしか使えないデータ元
PRIVATE_ONLY_SOURCES = {"jquants", "yfinance"}


def load_stocks(args, cfg, watch) -> tuple[list[data.StockData], list, list[dict]]:
    """(銘柄データ, 開示イベント, 決算予定) を返す。"""
    from screener.jquants import Event

    events, calendar = [], []
    ev_path, cal_path = args.out / "events.json", args.out / "calendar.json"

    if args.source == "edinet":
        from screener import edinet

        cache = args.out / "edinet_cache"
        client = edinet.EdinetClient(cache)
        ec = cfg.get("edinet", {})
        stocks, events = edinet.fetch_all(client, list(watch), edinet.load_codelist(cache),
                                          ec.get("event_days", 30), ec.get("scan_days", 400))
    elif args.source == "jquants":
        from screener import jquants

        client = jquants.JQuantsClient()
        jc = cfg.get("jquants", {})
        stocks, events = jquants.fetch_all(client, list(watch), jc.get("event_days", 30), jc.get("years", 10))
        calendar = jquants.fetch_calendar(client, jc.get("calendar_days", 14))
    elif args.source == "yfinance":
        stocks = data.fetch_yfinance(list(watch))
    else:
        stocks = data.load_csv(args.csv)
        # 同じ出力フォルダに前回の取得結果（イベント・決算予定）があれば使う
        if args.csv.resolve().parent == args.out.resolve():
            if ev_path.exists():
                events = [Event(**e) for e in json.loads(ev_path.read_text(encoding="utf-8"))]
            if cal_path.exists():
                calendar = json.loads(cal_path.read_text(encoding="utf-8"))

    if args.source:
        ev_path.write_text(json.dumps([asdict(e) for e in events], ensure_ascii=False, indent=1), encoding="utf-8")
        cal_path.write_text(json.dumps(calendar, ensure_ascii=False, indent=1), encoding="utf-8")
        data.save_csv(stocks, args.out / "data.csv")
        print(f"→ 取得データを {args.out / 'data.csv'} に保存しました")
    return stocks, events, calendar


def main() -> int:
    ap = argparse.ArgumentParser(description="割安株・NISA向け高配当株スクリーナー")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--source", choices=["edinet", "jquants", "yfinance"],
                     help="データを取得する先（動画・SNS用は edinet のみ）")
    src.add_argument("--csv", type=Path, help="保存済み CSV のデータを使う")
    ap.add_argument("--watchlist", type=Path, default=ROOT / "data/watchlist.txt")
    ap.add_argument("--ir-notes", type=Path, default=ROOT / "data/ir_notes.toml")
    ap.add_argument("--prices", type=Path, default=ROOT / "data/prices.csv", help="自分で調べた株価")
    ap.add_argument("--config", type=Path, default=ROOT / "config.toml")
    ap.add_argument("--out", type=Path, default=ROOT / "output")
    ap.add_argument("--plan", action="store_true", help="ショート動画のネタ帳を作る")
    ap.add_argument("--no-trends", action="store_true", help="YouTube のトレンド取得をしない")
    ap.add_argument("--sns", action="store_true", help="X 投稿文を生成")
    ap.add_argument("--mode", choices=["value", "nisa", "all"], default="all", help="投稿する内容")
    ap.add_argument("--details", action="store_true", help="上位銘柄の詳細をスレッドで付ける")
    ap.add_argument("--post", action="store_true", help="実際に X に投稿する（指定しなければ表示のみ）")
    args = ap.parse_args()

    cfg = tomllib.loads(args.config.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    watch = data.read_watchlist(args.watchlist)

    try:
        stocks, events, calendar = load_stocks(args, cfg, watch)
    except RuntimeError as e:  # API キー未設定・無効など
        print(f"エラー: {e}", file=sys.stderr)
        return 1
    if not stocks:
        print("データがありません", file=sys.stderr)
        return 1

    # 規約で公開利用が認められていないデータ元からは、ネタ帳・SNS投稿を作らない
    restricted = sorted({s.source for s in stocks} & PRIVATE_ONLY_SOURCES)
    if (args.plan or args.sns) and restricted:
        print(f"エラー: {', '.join(restricted)} のデータは利用規約上、個人の投資判断専用です。\n"
              "動画・SNS 向けの出力（--plan / --sns）には使えません。"
              "ランキング（report.md）は自分の調査用としてご利用ください。", file=sys.stderr)
        return 2

    # 表示名・IRメモ（方針・会社予想）・自分で調べた株価を反映
    missing = data.apply_overrides(stocks, watch, data.load_ir_notes(args.ir_notes), data.load_prices(args.prices))
    if missing:
        print(f"※ 株価が未入力の銘柄があります（{args.prices} に記入すると利回り・PER等を計算します）: "
              + ", ".join(missing))
    for w in data.sanity_warnings(stocks):
        print(f"⚠ 要確認 {w}")
    author = cfg.get("publish", {}).get("author", "作成者")
    credit_lines = data.credits(stocks, author)
    if any(s.source == "edinet" for s in stocks):
        sns.SOURCE_NOTE = "出典:EDINET(金融庁)をもとに作成"
    names = {s.ticker: s.name for s in stocks}
    for e in events:
        e.name = names.get(e.ticker, e.name)

    results = analysis.analyze(stocks, cfg)
    report.write_csv(results, args.out / "results.csv")
    report.write_markdown(results, cfg, args.out / "report.md", credit_lines)
    print((args.out / "report.md").read_text(encoding="utf-8"))
    print(f"→ 詳細: {args.out / 'results.csv'}")

    if args.plan:
        from screener import content

        trends = []
        if not args.no_trends and os.environ.get("YOUTUBE_API_KEY"):
            from screener.trends import YouTubeTrends

            print("YouTube のトレンドを取得中…")
            kws = content.trend_keywords(results, cfg)
            trends = YouTubeTrends().measure(kws, cfg.get("trends", {}).get("days", 7))
        elif not args.no_trends:
            print("（YOUTUBE_API_KEY が未設定のため、トレンドなしでネタ帳を作ります）")
        ideas = content.build_ideas(results, events, calendar, trends, cfg)
        content.write_plan(args.out / "content_plan.md", ideas, events, calendar, trends, results, credit_lines)
        print(f"→ ネタ帳: {args.out / 'content_plan.md'}（企画 {len(ideas)} 件）")

    if args.sns:
        threads = sns.build_posts(results, args.mode, with_details=args.details)
        poster = sns.XPoster() if args.post else None
        for thread in threads:
            print("\n" + "=" * 40)
            for i, text in enumerate(thread):
                label = "投稿" if i == 0 else f"返信{i}"
                print(f"[{label}] ({sns.x_weight(text)}/{sns.X_LIMIT})\n{text}\n")
            if poster:
                ids = poster.post_thread(thread)
                print(f"→ X に投稿しました: https://x.com/i/web/status/{ids[0]}")
        if not args.post:
            print("（表示のみ。実際に投稿するには --post を付けてください）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
