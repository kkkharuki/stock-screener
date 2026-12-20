// 出品ページ用の制作例画像を作る: node make_images.js
const { chromium } = require('playwright');
const path = require('path');

const css = `
* { box-sizing: border-box; margin: 0; }
body { width: 1200px; height: 900px; display: flex; flex-direction: column; justify-content: center; font-family: 'IPAPGothic', sans-serif; background: #f4f6fa; color: #1d2433; padding: 56px 64px; }
.tag { align-self: flex-start; background: #2f5fd0; color: #fff; font-size: 22px; padding: 6px 16px; border-radius: 6px; }
h1 { font-size: 50px; margin: 18px 0 8px; line-height: 1.25; }
.sub { font-size: 24px; color: #4a5468; margin-bottom: 32px; }
.row { display: flex; gap: 24px; align-items: stretch; }
.card { background: #fff; border-radius: 14px; padding: 22px 24px; box-shadow: 0 2px 10px rgba(20,30,60,.08); flex: 1; }
.card h2 { font-size: 22px; margin-bottom: 12px; }
.before h2 { color: #b23b3b; } .after h2 { color: #1f7a4a; }
.arrow { align-self: center; font-size: 44px; color: #2f5fd0; }
table { border-collapse: collapse; width: 100%; font-size: 17px; }
th, td { border-bottom: 1px solid #e3e7ef; padding: 7px 6px; text-align: left; white-space: nowrap; }
th { background: #eef2fa; }
td.num { text-align: right; }
.bad { color: #b23b3b; }
.points { display: flex; gap: 14px; margin-top: 26px; }
.point { flex: 1; background: #fff; border-left: 6px solid #2f5fd0; border-radius: 8px; padding: 14px 16px; font-size: 21px; }
.mono { font-family: 'IPAGothic', monospace; font-size: 18px; line-height: 1.6; white-space: pre; }
`;

const pages = {
  'gas_sales_report.png': `
<span class="tag">Google スプレッドシート × GAS</span>
<h1>売上の集計と日報メールを<br>毎朝自動で</h1>
<div class="sub">明細を入れておくだけ。月別・担当者別・商品別の集計表と、前日の売上メールを自動で作ります。</div>
<div class="row">
  <div class="card before"><h2>入力：売上明細（表記がバラバラでもOK）</h2>
    <table><tr><th>日付</th><th>担当者</th><th>商品</th><th>金額</th></tr>
    <tr><td>2026/11/03</td><td>佐藤</td><td>商品A</td><td class="num">12000</td></tr>
    <tr><td class="bad">2026年12月1日</td><td>田中</td><td>商品A</td><td class="num">3,000</td></tr>
    <tr><td class="bad">2026-12-01</td><td>佐藤</td><td>商品B</td><td class="num bad">５，０００円</td></tr>
    <tr><td>…</td><td></td><td></td><td></td></tr></table></div>
  <div class="arrow">▶</div>
  <div class="card after"><h2>出力：毎朝7時のメール</h2>
    <div class="mono">2026-12-01 の売上: 2件 / 8,000円

■ 担当者別（累計・上位5名）
  佐藤: 17,000円
  鈴木: 8,000円
  田中: 3,000円

累計: 28,000円</div></div>
</div>
<div class="points"><div class="point">メニューから<br>ボタン1つで実行</div><div class="point">毎朝の<br>自動実行に対応</div><div class="point">壊れた行は飛ばして<br>止まらない</div></div>`,

  'vba_merge.png': `
<span class="tag">Excel マクロ（VBA）</span>
<h1>店舗ごとのExcelを<br>フォルダを選ぶだけで1枚に</h1>
<div class="sub">毎月のコピー＆貼り付けをなくします。元ファイルは読み取り専用で開くので、書き換えません。</div>
<div class="row">
  <div class="card before"><h2>入力：フォルダ内のファイル</h2>
    <table><tr><th>ファイル</th><th>行数</th></tr>
    <tr><td>2026-10_渋谷店.xlsx</td><td class="num">2</td></tr>
    <tr><td>2026-10_新宿店.xlsx</td><td class="num">3</td></tr>
    <tr><td class="bad">2026-10_池袋店.xlsx（列が足りない）</td><td class="num">1</td></tr></table></div>
  <div class="arrow">▶</div>
  <div class="card after"><h2>出力：「結合結果」シート</h2>
    <table><tr><th>元ファイル名</th><th>日付</th><th>店舗</th><th>商品</th><th>金額</th></tr>
    <tr><td>…渋谷店.xlsx</td><td>10-01</td><td>渋谷店</td><td>商品A</td><td class="num">6,000</td></tr>
    <tr><td>…渋谷店.xlsx</td><td>10-02</td><td>渋谷店</td><td>商品B</td><td class="num">8,000</td></tr>
    <tr><td>…新宿店.xlsx</td><td>10-01</td><td>新宿店</td><td>商品C</td><td class="num">15,000</td></tr>
    <tr><td>…</td><td></td><td></td><td></td><td></td></tr></table></div>
</div>
<div class="points"><div class="point">元ファイル名の列を<br>自動で追加</div><div class="point">形の違うファイルは<br>混ぜずにお知らせ</div><div class="point">何十ファイルでも<br>まとめて結合</div></div>`,

  'csv_cleaner.png': `
<span class="tag">CSV・Excel データ整理</span>
<h1>バラバラの顧客リストを<br>1つのきれいな表に</h1>
<div class="sub">文字化け・表記ゆれ・重複をまとめて解消。直せなかった項目は、何行目かをレポートでお知らせします。</div>
<div class="row">
  <div class="card before"><h2>整理前（2ファイル・7件）</h2>
    <table><tr><th>お名前</th><th>TEL</th><th>申込日</th></tr>
    <tr><td>佐々木 花子</td><td class="bad">０８０１１１１２２２２</td><td class="bad">2026年10月5日</td></tr>
    <tr><td>佐々木　花子</td><td>080-1111-2222</td><td>2026/10/01</td></tr>
    <tr><td>伊藤 美咲</td><td class="bad">+81 90 9999 0000</td><td class="bad">2026.12.10</td></tr>
    <tr><td>…</td><td></td><td></td></tr></table></div>
  <div class="arrow">▶</div>
  <div class="card after"><h2>整理後（重複をまとめて5件）</h2>
    <table><tr><th>氏名</th><th>電話番号</th><th>登録日</th></tr>
    <tr><td>佐々木　花子</td><td>080-1111-2222</td><td>2026-10-01</td></tr>
    <tr><td>山田　太郎</td><td>090-1234-5678</td><td>2026-10-20</td></tr>
    <tr><td>伊藤　美咲</td><td>090-9999-0000</td><td>2026-12-10</td></tr>
    <tr><td>…</td><td></td><td></td></tr></table></div>
</div>
<div class="points"><div class="point">Shift_JIS／UTF-8の<br>文字化けを解消</div><div class="point">メールか電話番号で<br>重複をまとめる</div><div class="point">Excelでそのまま<br>開ける形で納品</div></div>`,
};

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1200, height: 900 }, deviceScaleFactor: 2 });
  for (const [file, body] of Object.entries(pages)) {
    await page.setContent(`<html><head><meta charset="utf-8"><style>${css}</style></head><body>${body}</body></html>`);
    await page.screenshot({ path: path.join(__dirname, file) });
    console.log('作成:', file);
  }
  await browser.close();
})();
