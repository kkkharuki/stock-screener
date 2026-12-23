"""隠れ優良企業（上場・中小中堅）を、有価証券報告書の従業員データから探す。

使い方:
  # まず50社だけ試す（初回は書類一覧の確認に約7分＋1社1秒）
  python find_employers.py --limit 50

  # 全社（資本金で絞った範囲）。初回は時間がかかるが、2回目以降はキャッシュで速い
  python find_employers.py

  # API キーなしで出力の形を見る（架空のサンプル企業）
  python find_employers.py --demo

出力: output/employers/ranking.md, ranking.csv, posts.md（X / Instagram 用の文案）, cards.json
画像: node make_cards.js output/employers/cards.json（上位10社の Instagram 用カード。Playwright が必要）
"""
from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path

from screener import edinet, employers

ROOT = Path(__file__).parent


def demo_employers() -> list[employers.Employer]:
    """出力の形を確認するための架空の会社（実在しません）。"""
    E = employers.Employer
    return [
        E("0001", "サンプル精機（架空）", "精密機器", "2026-03-31", employees=420, salary=7_820_000, age=41.2,
          tenure=17.5, female_managers=0.12, male_leave=0.85, roe=0.13, equity_ratio=0.72),
        E("0002", "サンプル化学（架空）", "化学", "2026-03-31", employees=310, salary=7_100_000, age=39.8,
          tenure=15.1, roe=0.09, equity_ratio=0.65),
        E("0003", "サンプル物流（架空）", "陸運業", "2026-03-31", employees=850, salary=5_600_000, age=44.0,
          tenure=12.0, female_managers=0.05, roe=0.07, equity_ratio=0.45),
        E("0004", "サンプルHD（架空）", "情報・通信業", "2026-03-31", employees=25, employees_consol=900,
          salary=11_000_000, age=45.0, tenure=8.0, roe=0.15, equity_ratio=0.6,
          notes=["持株会社の可能性（提出会社の人数が連結の1割未満。平均年収は本社の少人数の値）"]),
        E("0005", "サンプル商事（架空）", "卸売業", "2026-03-31", employees=190, salary=6_900_000, age=38.5,
          tenure=13.4, female_managers=0.22, male_leave=1.0, roe=0.11, equity_ratio=0.58),
    ]


def main() -> int:
    ap = argparse.ArgumentParser(description="隠れ優良企業ランキング")
    ap.add_argument("--config", type=Path, default=ROOT / "config.toml")
    ap.add_argument("--out", type=Path, default=ROOT / "output")
    ap.add_argument("--limit", type=int, help="読み込む有報の数の上限（お試し用）")
    ap.add_argument("--demo", action="store_true", help="架空のサンプル企業で出力を確認する（API キー不要）")
    args = ap.parse_args()

    cfg = tomllib.loads(args.config.read_text(encoding="utf-8"))
    ec = cfg.get("employers", {})
    author = cfg.get("publish", {}).get("author", "作成者")
    out = args.out / ("employers_demo" if args.demo else "employers")
    out.mkdir(parents=True, exist_ok=True)

    if args.demo:
        emps = demo_employers()
    else:
        cache = args.out / "edinet_cache"
        try:
            client = edinet.EdinetClient(cache)
            emps = employers.fetch_employers(
                client, edinet.load_codelist(cache), cfg.get("edinet", {}).get("scan_days", 400),
                ec.get("max_capital_mil") or None, args.limit)
        except RuntimeError as e:
            print(f"エラー: {e}", file=sys.stderr)
            return 1
        employers.save_csv(emps, out / "all.csv")

    ranked = employers.score_all(emps, {k: ec[k] for k in employers.DEFAULTS if k in ec})
    if not ranked:
        print("条件に合う会社がありません（config.toml の [employers] を見直してください）", file=sys.stderr)
        return 1
    top = ranked[: ec.get("top_n", 30)]
    employers.save_csv(ranked, out / "ranking.csv")
    credit = edinet.attribution(author)
    employers.write_markdown(ranked, out / "ranking.md", credit, len(top))
    posts = ["# 投稿の文案（公開前に必ず元の有報で数字を確認してください）", ""]
    for e in top:
        posts += [f"## {e.name}", "", f"書類: https://disclosure2.edinet-fsa.go.jp/（書類管理番号 {e.doc_id}）"
                  if e.doc_id else "", "", "```", employers.post_text(e), "```", ""]
    (out / "posts.md").write_text("\n".join(posts), encoding="utf-8")
    cards = {"author": author, "items": [employers.card_data(e, i) for i, e in enumerate(top[:10], 1)]}
    (out / "cards.json").write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8")

    print((out / "ranking.md").read_text(encoding="utf-8"))
    print(f"→ {out / 'ranking.csv'}, {out / 'posts.md'}")
    print(f"→ 画像を作るには: node make_cards.js {out / 'cards.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
