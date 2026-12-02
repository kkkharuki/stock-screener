"""割安株・NISA向け高配当株スクリーナー

使い方:
  # Yahoo Finance から取得して分析（初回・データ更新時）
  python main.py --fetch

  # 保存済みデータで再分析（APIを叩かない）
  python main.py --csv output/data.csv

  # オフラインのサンプルデータで動作確認
  python main.py --csv data/sample.csv

  # 投稿文を確認だけ（デフォルト）/ 実際に X に投稿
  python main.py --csv output/data.csv --sns
  python main.py --csv output/data.csv --sns --post
"""
from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path

from screener import analysis, data, report, sns

ROOT = Path(__file__).parent


def main() -> int:
    ap = argparse.ArgumentParser(description="割安株・NISA向け高配当株スクリーナー")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--fetch", action="store_true", help="Yahoo Finance から取得")
    src.add_argument("--csv", type=Path, help="CSV のデータを使う")
    ap.add_argument("--watchlist", type=Path, default=ROOT / "data/watchlist.txt")
    ap.add_argument("--config", type=Path, default=ROOT / "config.toml")
    ap.add_argument("--out", type=Path, default=ROOT / "output")
    ap.add_argument("--sns", action="store_true", help="SNS 投稿文を生成")
    ap.add_argument("--mode", choices=["value", "nisa", "all"], default="all", help="投稿する内容")
    ap.add_argument("--details", action="store_true", help="上位銘柄の詳細をスレッドで付ける")
    ap.add_argument("--post", action="store_true", help="実際に X に投稿する（指定しなければ表示のみ）")
    args = ap.parse_args()

    cfg = tomllib.loads(args.config.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)

    watch = data.read_watchlist(args.watchlist)
    if args.fetch:
        stocks = data.fetch_yfinance(list(watch))
        data.save_csv(stocks, args.out / "data.csv")
        print(f"→ 取得データを {args.out / 'data.csv'} に保存しました")
    else:
        stocks = data.load_csv(args.csv)

    # ウォッチリストの日本語名を表示名に使う（SNS投稿で短く読みやすくするため）
    for s in stocks:
        if watch.get(s.ticker):
            s.name = watch[s.ticker]

    if not stocks:
        print("データがありません", file=sys.stderr)
        return 1

    results = analysis.analyze(stocks, cfg)
    report.write_csv(results, args.out / "results.csv")
    report.write_markdown(results, cfg, args.out / "report.md")
    print((args.out / "report.md").read_text(encoding="utf-8"))
    print(f"→ 詳細: {args.out / 'results.csv'}")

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
