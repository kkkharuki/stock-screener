# 割安株・NISA向け高配当株スクリーナー ＋ ショート動画ネタ帳

日本株を対象に、次のものを自動で作るツールです。

1. **割安株**: 会社の価値（理論株価）に比べて株価が安い銘柄
2. **NISA向け高配当株**: 配当利回り・配当性向・減配の履歴から、長期保有に向いた銘柄
3. **ショート動画のネタ帳**: 増配・減配・業績修正・決算予定・YouTube のトレンドから企画案を優先度順に
4. **X 投稿文**

## データの取り先

| 役割 | 取り先 | 必要なもの |
|---|---|---|
| 株価・財務・配当・決算予定 | **J-Quants API V2**（日本取引所グループ公式） | `JQUANTS_API_KEY` |
| 増配・減配・業績修正の検出 | J-Quants の決算短信データ（予想の変化を自動で比較） | 同上 |
| 会社の配当方針 | 各社 IR ページ → `data/ir_notes.toml` に手で記入 | なし |
| 視聴者の関心 | **YouTube Data API v3**（公式） | `YOUTUBE_API_KEY`（無くても動く） |
| 試作用 | Yahoo Finance（非公式・個人利用向け） | なし |

株式分割をまたいだ配当や EPS は、株価データの分割係数で自動補正します（分割を減配と誤判定しないため）。

## セットアップ

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Python 3.11 以上が必要です。

### API キーの準備

1. **J-Quants**: https://jpx-jquants.com/ で登録 → ダッシュボードで API キーを発行
   - 無料プランはデータが遅れて届きます。速報性が必要になったら有料プランを検討
   - 料金・取得できるデータ・利用規約（特に**動画など公開コンテンツでの利用・再配布**）は登録時に必ず確認
2. **YouTube Data API**（任意）: Google Cloud Console でプロジェクトを作成 →「YouTube Data API v3」を有効化 → API キーを作成
   - 無料。1日 10,000 ユニットまで（キーワード1つで約101ユニット）

```bash
export JQUANTS_API_KEY=...
export YOUTUBE_API_KEY=...
```

キーはコードや Git に書かないでください（`.env` は `.gitignore` 済み）。

## 使い方

```bash
# 1. J-Quants から取得 → 分析 → ネタ帳（毎週これを実行）
python main.py --source jquants --plan

# 2. 保存済みデータで再分析（config.toml を調整するとき。API を使わない）
python main.py --csv output/data.csv --plan

# 3. X 投稿文の確認 / 投稿
python main.py --csv output/data.csv --sns --details
python main.py --csv output/data.csv --sns --post
```

架空データでの動作確認: `python main.py --csv data/sample.csv --plan`

出力（`output/`）:
- `content_plan.md` … **ショート動画のネタ帳**（企画案・冒頭のひとこと・伝える数字・公開前チェックリスト）
- `report.md` … 割安株・高配当株ランキング
- `results.csv` … 全銘柄の指標とスコア（Excel で開けます）
- `data.csv` / `events.json` / `calendar.json` … 取得した生データ

調べる銘柄は `data/watchlist.txt` に追加してください（`# 社名` が表示名になります）。

## ネタ帳の優先度

| 企画 | 基本の優先度 |
|---|---:|
| 増配（予想の引き上げ） | 9 |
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
