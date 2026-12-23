// 隠れ優良企業の Instagram 用カード（1080×1350）を作る: node make_cards.js output/employers/cards.json
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const file = process.argv[2];
if (!file) { console.error('使い方: node make_cards.js cards.json'); process.exit(1); }
const data = JSON.parse(fs.readFileSync(file, 'utf-8'));
const outDir = path.join(path.dirname(file), 'cards');
fs.mkdirSync(outDir, { recursive: true });
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

const css = `
* { box-sizing: border-box; margin: 0; }
body { width: 1080px; height: 1350px; font-family: 'IPAPGothic', 'Noto Sans CJK JP', 'Hiragino Sans', sans-serif;
  background: #f3f5f9; color: #1b2230; padding: 80px 72px; display: flex; flex-direction: column; }
.top { display: flex; justify-content: space-between; align-items: center; }
.tag { background: #1f4fbf; color: #fff; font-size: 30px; padding: 10px 22px; border-radius: 8px; }
.rank { font-size: 34px; color: #1f4fbf; font-weight: bold; }
.industry { margin-top: 48px; font-size: 32px; color: #566074; }
.business { margin-top: 18px; font-size: 30px; line-height: 1.55; color: #2c3445; }
h1 { font-size: 76px; line-height: 1.2; margin-top: 10px; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-top: 40px; }
.stat { background: #fff; border-radius: 18px; padding: 30px 32px; box-shadow: 0 2px 12px rgba(20,30,60,.07); }
.stat .k { font-size: 28px; color: #566074; }
.stat .v { font-size: 64px; font-weight: bold; margin-top: 6px; }
.extra { margin-top: 32px; display: flex; flex-wrap: wrap; gap: 14px; }
.extra span { background: #e4ebf8; color: #1f3f8f; font-size: 28px; padding: 10px 20px; border-radius: 999px; }
.foot { margin-top: auto; font-size: 22px; color: #6b7487; line-height: 1.6; }
`;

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1080, height: 1350 } });
  for (const it of data.items) {
    const stats = it.stats.map(([k, v]) => `<div class="stat"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div></div>`).join('');
    const extra = it.extra.map(x => `<span>${esc(x)}</span>`).join('');
    const html = `<html><head><meta charset="utf-8"><style>${css}</style></head><body>
      <div class="top"><span class="tag">隠れ優良企業</span><span class="rank">#${it.rank}</span></div>
      <div class="industry">${esc(it.industry)}</div>
      <h1>${esc(it.name)}</h1>
      ${it.business ? `<div class="business">${esc(it.business)}</div>` : ''}
      <div class="grid">${stats}</div>
      <div class="extra">${extra}</div>
      <div class="foot">${esc(it.period)} 有価証券報告書（提出会社）より<br>
      ${it.recruit_source ? esc(it.recruit_source) + '<br>' : ''}
      出典：EDINET（金融庁）をもとに${esc(data.author)}作成<br>
      ※就職・転職先の候補としての紹介です。株式の売買を勧めるものではありません</div>
    </body></html>`;
    await page.setContent(html);
    const f = path.join(outDir, `card_${String(it.rank).padStart(2, '0')}.png`);
    await page.screenshot({ path: f });
    console.log('作成:', f);
  }
  await browser.close();
})();
