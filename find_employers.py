"""隠れ優良企業（上場・中小中堅）のリストを、有価証券報告書の従業員データから作る（点数は付けない）。

使い方:
  # まず50社だけ試す（初回は書類一覧の確認に約7分＋1社1秒）
  python find_employers.py --limit 50

  # 全社（資本金で絞った範囲）。初回は時間がかかるが、2回目以降はキャッシュで速い
  python find_employers.py

  # API キーなしで出力の形を見る（架空のサンプル企業）
  python find_employers.py --demo

採用情報（年間休日・大型休暇・初任給とその推移・賞与・職種・選考の流れ）は有報に無いため、
各社の採用ページで確認して data/employer_notes.toml に書くと、リスト・投稿文・画像に入ります。

出力: output/employers/list.md（一覧と会社ごとの詳細）, list.csv, research.md（未調査の項目）,
      posts.md（X / Instagram 用の文案）, cards.json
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
          tenure=17.5, female_managers=0.12, male_leave=0.85, roe=0.13, equity_ratio=0.72,
          business="半導体製造装置向けの精密測定機器を開発・製造しています。主力の膜厚測定装置は国内外の半導体メーカーに採用されています。",
          business_long="半導体製造装置向けの精密測定機器を開発・製造しています。主力の膜厚測定装置は国内外の半導体メーカーに採用され、"
                        "売上の約6割が海外向けです。設計から製造、保守サービスまでを自社で手がけています。",
          location="長野県松本市", employees_consol=610, wage_gap=0.78,
          sales={2022: 182e8, 2023: 201e8, 2024: 196e8, 2025: 224e8, 2026: 251e8},
          profit={2022: 15.2e8, 2023: 18.9e8, 2024: 14.1e8, 2025: 21.5e8, 2026: 26.3e8},
          employee_history={2022: 372, 2023: 385, 2024: 398, 2025: 405, 2026: 420},
          recruit={"founded": "1968年", "strength": "膜厚測定装置で国内シェア上位（同社発表）", "overtime": "月平均12時間",
                   "paid_leave": "78%", "annual_holidays": 125, "long_holidays": "夏季・年末年始 各9連休", "bonus": "年2回（昨年度実績 5.2か月分）",
                   "starting_salary": {"2024": 235000, "2025": 250000, "2026": 265000},
                   "catch": "転勤なし・年間休日125日。地方発、半導体を支える測定機器メーカー",
                   "transfer": "原則なし（本社と松本工場のみ）",
                   "welfare_highlight": {"name": "住宅手当 月3万円", "detail": "持ち家・賃貸を問わず、入社から10年間支給（同社採用ページより・架空）"},
                   "welfare": ["社員食堂", "資格取得支援", "退職金制度"],
                   "jobs": [{"name": "機械設計", "detail": "測定装置の筐体・搬送機構を3D CADで設計。試作から量産立ち上げまで担当"},
                            {"name": "ソフトウェア開発", "detail": "装置の制御ソフトと測定データの解析ソフトをC#・Pythonで開発"},
                            {"name": "技術営業", "detail": "半導体メーカーへの提案と導入支援。海外顧客の担当もあり"}],
                   "selection": ["エントリーシート", "適性検査", "一次面接", "最終面接", "内定"],
                   "source": "https://example.com/recruit（架空）", "checked": "2026-12-23"}),
        E("0002", "サンプル化学（架空）", "化学", "2026-03-31", employees=310, salary=7_100_000, age=39.8,
          tenure=15.1, roe=0.09, equity_ratio=0.65,
          business="自動車部品向けの機能性樹脂を製造しています。"),
        E("0003", "サンプル物流（架空）", "陸運業", "2026-03-31", employees=850, salary=5_600_000, age=44.0,
          tenure=12.0, female_managers=0.05, roe=0.07, equity_ratio=0.45),
        E("0004", "サンプルHD（架空）", "情報・通信業", "2026-03-31", employees=25, employees_consol=900,
          salary=11_000_000, age=45.0, tenure=8.0, roe=0.15, equity_ratio=0.6,
          notes=["持株会社の可能性（提出会社の人数が連結の1割未満。平均年収は本社の少人数の値）"]),
        E("0005", "サンプル商事（架空）", "卸売業", "2026-03-31", employees=190, salary=6_900_000, age=38.5,
          tenure=13.4, female_managers=0.22, male_leave=1.0, roe=0.11, equity_ratio=0.58),
    ]


def main() -> int:
    ap = argparse.ArgumentParser(description="隠れ優良企業リスト")
    ap.add_argument("--config", type=Path, default=ROOT / "config.toml")
    ap.add_argument("--out", type=Path, default=ROOT / "output")
    ap.add_argument("--limit", type=int, help="読み込む有報の数の上限（お試し用）")
    ap.add_argument("--demo", action="store_true", help="架空のサンプル企業で出力を確認する（API キー不要）")
    ap.add_argument("--notes", type=Path, default=ROOT / "data/employer_notes.toml", help="採用情報のメモ")
    ap.add_argument("--manual", type=Path,
                    help="有報の数字を手で書いた TOML（data/manual/ の例を参照）。API キーなしで1社ずつ画像を作れる")
    args = ap.parse_args()

    cfg = tomllib.loads(args.config.read_text(encoding="utf-8"))
    ec = cfg.get("employers", {})
    author = cfg.get("publish", {}).get("author", "作成者")
    out = args.out / ("employers_demo" if args.demo else "employers")
    if args.manual:                      # 1社ずつ別のフォルダに出す（output/employers_manual/6490_pillar/）
        out = args.out / "employers_manual" / args.manual.stem
    out.mkdir(parents=True, exist_ok=True)

    if args.demo:
        emps = demo_employers()
    elif args.manual:
        emps = [employers.load_manual(args.manual)]
        args.demo = True        # 手入力の会社は絞り込まずにそのまま出す
        ec = {**ec, "min_employees": 0, "max_employees": 10**9, "min_salary": 0}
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

    if not args.demo:
        employers.apply_recruit_notes(emps, employers.load_recruit_notes(args.notes))
    ranked = employers.select(emps, {k: ec[k] for k in employers.DEFAULTS if k in ec})
    if not ranked:
        print("条件に合う会社がありません（config.toml の [employers] を見直してください）", file=sys.stderr)
        return 1
    top = ranked[: ec.get("top_n", 30)]
    employers.save_csv(ranked, out / "list.csv")
    credit = edinet.attribution(author)
    employers.write_markdown(ranked, out / "list.md", credit, len(top))
    employers.write_research_sheet(ranked, out / "research.md", len(top))
    posts = ["# 投稿の文案（公開前に必ず元の有報で数字を確認してください）", ""]
    for e in top:
        posts += [f"## {e.name}", "", f"書類: https://disclosure2.edinet-fsa.go.jp/（書類管理番号 {e.doc_id}）"
                  if e.doc_id else "", "", "```", employers.post_text(e), "```", ""]
    (out / "posts.md").write_text("\n".join(posts), encoding="utf-8")
    # 採用情報が少ない会社は画像にすると中身が薄くなるので、8項目中5項目以上を調べた会社だけ画像にする
    ready = [(i, e) for i, e in enumerate(top, 1) if len(employers.missing_recruit(e)) <= 3]
    cards = {"author": author,
             "items": [employers.card_data(e, i, employers.find_logo(e, ROOT / "data" / "logos")) for i, e in ready[:10]]}
    if len(ready) < min(10, len(top)):
        print(f"※ 画像は採用情報を5項目以上調べた {len(ready)} 社だけ作ります。"
              f"残りは {out / 'research.md'} を見て data/employer_notes.toml に記入してください")
    (out / "cards.json").write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8")

    print((out / "list.md").read_text(encoding="utf-8"))
    print(f"→ {out / 'list.csv'}, {out / 'posts.md'}, 未調査の項目: {out / 'research.md'}")
    print(f"→ 画像を作るには: node make_cards.js {out / 'cards.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
