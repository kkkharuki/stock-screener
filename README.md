# 割安株・NISA向け高配当株スクリーナー ＋ ショート動画ネタ帳

日本株を対象に、次のものを自動で作るツールです。

1. **割安株**: 会社の価値（理論株価）に比べて株価が安い銘柄
2. **NISA向け高配当株**: 配当利回り・配当性向・減配の履歴から、長期保有に向いた銘柄
3. **ショート動画のネタ帳**: 増配・減配・業績修正・決算予定・YouTube のトレンドから企画案を優先度順に
4. **X 投稿文**

## データの取り先と使い分け

| 用途 | 取り先 | 公開（動画・SNS）に使えるか |
|---|---|---|
| 財務・配当（5期分） | **EDINET API**（金融庁・有価証券報告書） | ○ 出典と「加工した旨」を書けば商用利用可（PDL1.0） |
| 株価 | **自分で調べて `data/prices.csv` に記入** | 日付と確認先を明記 |
| 配当方針・会社予想 | 各社 IR 資料・決算短信 → `data/ir_notes.toml` に記入 | 出典付きで紹介 |
| 視聴者の関心 | YouTube Data API v3（企画づくりにだけ使う） | － |
| 自分の投資判断用 | J-Quants / Yahoo Finance | **×** 規約上、個人の投資判断専用 |

J-Quants と Yahoo Finance のデータで動画・SNS 向けの出力（`--plan` / `--sns`）を実行すると、エラーで止まります。

EDINET の有価証券報告書は年1回なので、速報性はありません。決算短信の新しい予想は、`ir_notes.toml` に手で入れてください。
株式分割による見かけの減配は、発行済株式数の変化から推定して補正します。

## セットアップ

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
# Yahoo Finance や X 投稿も使う場合: pip install -r requirements-optional.txt
```

Python 3.11 以上が必要です。

### API キーの準備

1. **EDINET**（必須）: https://api.edinet-fsa.go.jp/ で API キーを登録（無料）
2. **YouTube Data API**（任意）: Google Cloud Console で「YouTube Data API v3」を有効化 → API キーを作成（無料・1日10,000ユニット）
3. **J-Quants**（任意・自分の投資判断用）: https://jpx-jquants.com/ でキーを発行

```bash
export EDINET_API_KEY=...
export YOUTUBE_API_KEY=...
```

キーはコードや Git に書かないでください。`config.toml` の `[publish] author` に、出典表記に載せるチャンネル名を入れてください。

## 使い方（毎週の流れ）

```bash
# 1. EDINET から取得（初回は過去400日分の書類一覧を1秒間隔で確認するため約7分。2回目以降は数十秒）
python main.py --source edinet

# 2. 気になる銘柄の株価を自分で調べて data/prices.csv に記入
#    会社予想を使いたい銘柄は data/ir_notes.toml に記入

# 3. 株価を反映して再分析 → ネタ帳
python main.py --csv output/data.csv --plan

# 4.（任意）X 投稿文
python main.py --csv output/data.csv --sns
```

架空データでの動作確認: `python main.py --csv data/sample.csv --plan`

出力（`output/`）:
- `content_plan.md` … **ショート動画のネタ帳**（企画案・伝える数字・**出典表記**・使った有報の書類管理番号・公開前チェックリスト）
- `report.md` … 割安株・高配当株ランキング
- `results.csv` … 全銘柄の指標とスコア（Excel で開けます）
- `data.csv` / `events.json` … 取得した生データ
- `edinet_cache/` … EDINET のキャッシュ（同じ書類を何度も取りに行かないため）

調べる銘柄は `data/watchlist.txt` に追加してください（`# 社名` が表示名になります）。

## ネタ帳の優先度

| 企画 | 基本の優先度 |
|---|---:|
| 増配（有報で前期より配当が増加） | 9 |
| 減配 | 8 |
| 業績の上方・下方修正 | 7 |
| NISA 高配当株 TOP3 | 6 |
| 高利回りの罠 | 5.5 |
| 割安株 TOP3 | 5 |
| 決算直前の注目株 | 4 |

YouTube で関連キーワードがよく見られているほど、最大 +3 されます。

## 評価方法

### 割安度（0〜100点）

| 要素 | 配点 | 内容 |
|---|---:|---|
| 安全域 | 45 | 理論株価 ÷ 株価 − 1 |
| PER | 20 | 低いほど高得点 |
| PBR | 15 | 低いほど高得点 |
| ROE | 20 | 稼ぐ力。安いだけの銘柄を除くため |

理論株価は次の2つの平均です。
- **残余利益モデル（簡易）**: BPS × ROE ÷ 株主資本コスト(8%)。ROE が資本コストを上回る会社は PBR 1倍以上の価値があるという考え方
- **グレアム数**: √(22.5 × EPS × BPS)

**割安の罠チェック**: 赤字・低ROE・高負債・大幅減益の銘柄は減点して ⚠️ を付けます。
「安いのには理由がある」ケースを見分けるためです。

### NISA向き度（0〜100点）

| 要素 | 配点 | 内容 |
|---|---:|---|
| 配当利回り | 30 | 3.5〜5.5% で満点。7% 超は減配リスクとして減点 |
| 配当性向 | 20 | 30〜60% で満点。90% 超は 0 点 |
| 配当の安定性 | 25 | 過去10年の減配回数と増配率 |
| 財務健全性 | 10 | D/Eレシオ（銀行・保険は除外） |
| ROE | 15 | 配当の原資を稼ぐ力 |

60点以上かつ利回り2.5%以上を「NISA推奨」とします。基準は `config.toml` で変えられます。

## X（旧Twitter）への投稿設定

1. [X Developer Portal](https://developer.x.com/) でアプリを作り、権限を **Read and Write** にする
2. API Key / Secret と Access Token / Secret を発行
3. 環境変数に設定（**コードやGitには絶対に書かない**）

```bash
export X_API_KEY=...
export X_API_SECRET=...
export X_ACCESS_TOKEN=...
export X_ACCESS_TOKEN_SECRET=...
```

投稿文は X の文字数制限（日本語140字相当）に自動で収まるようにしています。

## 注意

- データには欠損や誤りがあり得ます。動画にする前に TDnet・会社の IR 資料の原文で必ず確認してください。
- 銀行・商社など業種によって「適正な PER/PBR」は大きく違います。業種内で比較するのが基本です。
- 広告収入目的で一般向けに発信する範囲なら通常は投資助言業の登録は不要ですが、
  **視聴者から対価を得て個別に銘柄を推奨すると登録が必要**です。
  「必ず上がる」「買い」等の断定は避け、免責文を表示してください。
- **自分が保有している銘柄を紹介するときは保有を明示**してください。紹介後に売り抜けると相場操縦等を疑われます。

## 隠れ優良企業ランキング（就活・転職向けの発信用）

有価証券報告書の【従業員の状況】（平均年収・平均勤続年数・平均年齢・従業員数、女性管理職比率・男性育休取得率）と
ROE・自己資本比率から、上場している中小・中堅企業を採点します。

```bash
python find_employers.py --demo          # API キーなしで出力の形を確認（架空の会社）
python find_employers.py --limit 50      # まず50社で試す
python find_employers.py                 # 資本金で絞った全社（初回は時間がかかる。2回目以降はキャッシュ）
node make_cards.js output/employers/cards.json   # 上位10社の Instagram 用画像（1080×1350）
```

- 条件と配点は `config.toml` の `[employers]` と `screener/employers.py` の `score_all` で変えられます
- 平均年収は提出会社（単体）の正社員の平均です。持株会社は本社の少人数の値になるため、既定では除外します
- 公開前に、元の有報で数字を必ず確認してください。「優良」はこのツールの採点による評価です
