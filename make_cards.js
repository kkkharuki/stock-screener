// 隠れ優良企業の Instagram 用カード（1080×1350）を1社2枚ずつ作る: node make_cards.js output/employers/cards.json
//   card_01_1.png … どんな会社か（事業内容・基本情報・売上と利益の推移）
//   card_01_2.png … 働く環境と採用情報（平均年収・勤続・休日・初任給の推移・職種・選考の流れ）
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const file = process.argv[2];
if (!file) { console.error('使い方: node make_cards.js cards.json'); process.exit(1); }
const data = JSON.parse(fs.readFileSync(file, 'utf-8'));
const outDir = path.join(path.dirname(file), 'cards');
fs.mkdirSync(outDir, { recursive: true });
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

const css = `
* { box-sizing: border-box; margin: 0; }
body { width: 1080px; height: 1350px; font-family: 'IPAPGothic', 'Noto Sans CJK JP', 'Hiragino Sans', sans-serif;
  background: #f3f5f9; color: #1b2230; padding: 64px 68px 56px; display: flex; flex-direction: column; }
.top { display: flex; justify-content: space-between; align-items: center; }
.tag { background: #1f4fbf; color: #fff; font-size: 28px; padding: 8px 20px; border-radius: 8px; }
.page { font-size: 26px; color: #1f4fbf; }
.industry { margin-top: 34px; font-size: 28px; color: #566074; }
h1 { font-size: 64px; line-height: 1.15; margin-top: 6px; }
.p2 h1 { font-size: 46px; } .p2 .industry { margin-top: 24px; } .p2 h2 { margin: 22px 0 10px; }
.p2 .bars { height: 120px; }
h2 { font-size: 26px; color: #1f4fbf; margin: 30px 0 12px; }
.box { background: #fff; border-radius: 16px; padding: 22px 26px; box-shadow: 0 2px 10px rgba(20,30,60,.06); }
.business { font-size: 27px; line-height: 1.6; }
.strength { margin-top: 12px; font-size: 25px; color: #1f3f8f; }
.facts { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 24px; }
.fact .k { font-size: 21px; color: #566074; } .fact .v { font-size: 29px; font-weight: bold; margin-top: 2px; }
.charts { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
.chart .title { font-size: 22px; color: #566074; margin-bottom: 8px; }
.bars { display: flex; align-items: flex-end; gap: 10px; height: 170px; border-bottom: 2px solid #d5dbe6; }
.bar { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: flex-end; height: 100%; }
.bar .fill { width: 100%; background: #5b84e0; border-radius: 6px 6px 0 0; }
.bar.neg .fill { background: #d9776b; }
.bar.last .fill { background: #1f4fbf; }
.bar .val { font-size: 16px; color: #2c3445; margin-bottom: 4px; white-space: nowrap; }
.years { display: flex; gap: 10px; } .years span { flex: 1; text-align: center; font-size: 17px; color: #6b7487; margin-top: 4px; }
.grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
.stat { background: #fff; border-radius: 14px; padding: 18px 20px; box-shadow: 0 2px 10px rgba(20,30,60,.06); }
.stat .k { font-size: 21px; color: #566074; } .stat .v { font-size: 38px; font-weight: bold; margin-top: 2px; white-space: nowrap; }
.chips { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 16px; }
.chips span { background: #e4ebf8; color: #1f3f8f; font-size: 22px; padding: 8px 16px; border-radius: 999px; }
.jobs { font-size: 26px; }
.flow { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.flow .step { background: #fff; border: 2px solid #1f4fbf; color: #1f4fbf; border-radius: 10px; padding: 8px 14px; font-size: 22px; }
.flow .arrow { color: #8a94a8; font-size: 22px; }
.empty { font-size: 22px; color: #8a94a8; }
.foot { margin-top: auto; font-size: 18px; color: #6b7487; line-height: 1.55; }
`;

function barChart(title, series, maxPx = 120) {
  if (!series || series.length < 2) return '';
  const max = Math.max(...series.map(s => Math.abs(s[1])), 1);
  const bars = series.map(([y, v, label], i) =>
    `<div class="bar ${v < 0 ? 'neg' : ''} ${i === series.length - 1 ? 'last' : ''}">
       <div class="val">${esc(label)}</div>
       <div class="fill" style="height:${Math.max(Math.abs(v) / max * maxPx, 3)}px"></div></div>`).join('');
  const years = series.map(([y]) => `<span>${esc(String(y).slice(-2))}年</span>`).join('');
  return `<div class="chart">${title ? `<div class="title">${esc(title)}</div>` : ''}<div class="bars">${bars}</div><div class="years">${years}</div></div>`;
}

function header(it, n) {
  return `<div class="top"><span class="tag">隠れ優良企業 #${it.rank}</span><span class="page">${n}/2 ${n === 1 ? 'どんな会社？' : '働く環境と採用'}</span></div>
    <div class="industry">${esc(it.industry)}</div><h1>${esc(it.name)}</h1>`;
}

function foot(it) {
  return `<div class="foot">${esc(it.period)} 有価証券報告書より（売上・利益は連結、働く環境は提出会社）<br>
    ${it.recruit_source ? esc(it.recruit_source) + '<br>' : ''}
    出典：EDINET（金融庁）をもとに${esc(data.author)}作成<br>
    ※就職・転職先の候補としての紹介です。株式の売買を勧めるものではありません</div>`;
}

function page1(it) {
  const p = it.pages[0];
  const facts = p.facts.map(([k, v]) => `<div class="fact"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div></div>`).join('');
  const charts = barChart('売上高', p.sales) + barChart('純利益', p.profit);
  return `${header(it, 1)}
    <h2>事業内容</h2>
    <div class="box"><div class="business">${esc(p.business || '（有報から取得できませんでした）')}</div>
      ${p.strength ? `<div class="strength">◆ ${esc(p.strength)}</div>` : ''}</div>
    <h2>基本情報</h2><div class="box facts">${facts}</div>
    ${charts ? `<h2>業績の推移</h2><div class="box charts">${charts}</div>` : ''}
    ${foot(it)}`;
}

function page2(it) {
  const p = it.pages[1];
  const stats = p.stats.map(([k, v]) => `<div class="stat"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div></div>`).join('');
  const chips = p.chips.map(c => `<span>${esc(c)}</span>`).join('');
  const flow = p.selection.map(s => `<span class="step">${esc(s)}</span>`).join('<span class="arrow">▶</span>');
  const salary = barChart('', p.salary_trend, 70);
  return `${header(it, 2)}
    <h2>働く環境</h2><div class="grid">${stats}</div>
    ${chips ? `<div class="chips">${chips}</div>` : ''}
    ${salary ? `<h2>初任給の推移（月給）</h2><div class="box">${salary}</div>` : ''}
    <h2>募集職種</h2><div class="box jobs">${p.jobs ? esc(p.jobs) : '<span class="empty">採用ページで確認してください</span>'}</div>
    <h2>選考の流れ</h2><div class="box">${flow ? `<div class="flow">${flow}</div>` : '<span class="empty">採用ページで確認してください</span>'}</div>
    ${foot(it)}`;
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1080, height: 1350 } });
  for (const it of data.items) {
    for (const [n, body] of [[1, page1(it)], [2, page2(it)]]) {
      await page.setContent(`<html><head><meta charset="utf-8"><style>${css}</style></head><body class="p${n}">${body}</body></html>`);
      const f = path.join(outDir, `card_${String(it.rank).padStart(2, '0')}_${n}.png`);
      await page.screenshot({ path: f });
      console.log('作成:', f);
    }
  }
  await browser.close();
})();
