# 割安株・NISA向け高配当株スクリーナー

日本株を対象に、次の2つを自動で探してレポートとSNS投稿文を作るツールです。

1. **割安株**: 会社の価値（理論株価）に比べて株価が安い銘柄
2. **NISA向け高配当株**: 配当利回り・配当性向・減配の履歴から、長期保有に向いた銘柄

## セットアップ

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Python 3.11 以上が必要です。

## 使い方

```bash
# 1. Yahoo Finance からデータを取って分析（数分かかります）
python main.py --fetch

# 2. 保存済みデータで再分析（config.toml を変えて試すとき）
python main.py --csv output/data.csv

# 3. SNS 投稿文を確認（投稿はしない）
python main.py --csv output/data.csv --sns --details

# 4. 実際に X に投稿
python main.py --csv output/data.csv --sns --post
```

架空データでの動作確認: `python main.py --csv data/sample.csv --sns`

出力:
- `output/report.md` … ランキング表
- `output/results.csv` … 全銘柄の指標とスコア（Excel で開けます）
- `output/data.csv` … 取得した生データ

調べる銘柄は `data/watchlist.txt` に追加してください（`# 社名` が投稿での表示名になります）。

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

- データは Yahoo Finance の非公式APIで、欠損や誤りがあり得ます。気になる銘柄は決算資料で必ず確認してください。
- 銀行・商社など業種によって「適正な PER/PBR」は大きく違います。業種内で比較するのが基本です。
- SNSで特定銘柄を紹介するのは、無料で一般向けに情報を出す範囲なら通常問題ありませんが、
  **有料で銘柄推奨をする場合は金融商品取引法の投資助言業の登録が必要**です。
  また「必ず上がる」等の断定表現は避け、免責文を付けてください（投稿文には自動で付きます）。
