// 隠れ優良企業の Instagram 用カード（1080×1350）を1社3枚ずつ作る: node make_cards.js output/employers/cards.json
//   card_01_1.png … この会社が気になるポイント（見出し・大きな数字3つ・強み・注目の福利厚生）
//   card_01_2.png … どんな会社か（事業内容・基本情報・売上と利益の推移・初任給の推移）
//   card_01_3.png … 働き方と採用（年収・休日・転勤・福利厚生・職種ごとの仕事内容・選考の流れ）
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
.namerow { display: flex; align-items: center; gap: 22px; margin-top: 8px; }
.namerow h1 { margin-top: 0; }
.logo { border-radius: 18px; object-fit: contain; background: #fff; flex: none; box-shadow: 0 2px 10px rgba(20,30,60,.08); }
.logo.mono { background: #1f4fbf; color: #fff; display: flex; align-items: center; justify-content: center; font-weight: bold; }
.p2 h1, .p3 h1 { font-size: 46px; } .p2 .industry, .p3 .industry { margin-top: 24px; }
.p2 h2, .p3 h2 { margin: 22px 0 10px; }
.p2 .bars { height: 105px; } .p2 .small .bars { height: 70px; } .p2 .business { font-size: 25px; }
.foot { padding-top: 16px; }
/* 1枚目 */
.p1 h1 { font-size: 60px; }
.catch { margin-top: 36px; font-size: 50px; font-weight: bold; line-height: 1.4; color: #1b2230; }
.catch em { font-style: normal; color: #1f4fbf; }
.hl { display: grid; gap: 14px; margin-top: 32px; }
.hl .row { display: flex; align-items: baseline; justify-content: space-between; background: #fff; border-radius: 16px;
  padding: 22px 30px; box-shadow: 0 2px 10px rgba(20,30,60,.06); border-left: 10px solid #1f4fbf; }
.hl .k { font-size: 30px; color: #566074; } .hl .v { font-size: 56px; font-weight: bold; color: #1f4fbf; }
.pill { display: inline-block; margin-top: 26px; background: #fff4dc; color: #7a4b00; font-size: 27px; padding: 12px 22px; border-radius: 14px; }
.pill b { margin-right: 10px; }
.teaser { margin-top: 18px; font-size: 26px; color: #3a4357; line-height: 1.5; }
.rec { margin-top: 24px; background: #fff; border-radius: 16px; padding: 18px 26px; box-shadow: 0 2px 10px rgba(20,30,60,.06); }
.rec .t { font-size: 26px; font-weight: bold; color: #1f4fbf; margin-bottom: 8px; }
.rec .l { font-size: 19px; color: #566074; margin-top: 8px; }
.rec .tags { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 4px; }
.rec .tags span { background: #e4ebf8; color: #1f3f8f; font-size: 22px; padding: 5px 14px; border-radius: 999px; }
.rec .tags.lic span { background: #e7f5ee; color: #17603f; }
.rec .p { font-size: 23px; margin-top: 4px; }
.compact .catch { margin-top: 26px; font-size: 44px; } .compact .hl { margin-top: 22px; gap: 10px; }
.compact .hl .row { padding: 12px 30px; } .compact .hl .v { font-size: 46px; } .compact .pill { margin-top: 18px; }
.compact .next { margin-top: 10px; }
.next { margin-top: 18px; font-size: 26px; color: #1f4fbf; text-align: right; }
/* 3枚目 */
.job { display: grid; grid-template-columns: 210px 1fr; gap: 6px 18px; padding: 10px 0; border-bottom: 1px solid #e6e9f0; }
.job:last-child { border-bottom: none; }
.job .n { font-size: 24px; font-weight: bold; color: #1f3f8f; } .job .d { font-size: 22px; line-height: 1.45; }
.welfare { display: flex; gap: 18px; align-items: baseline; background: #fff4dc; border-radius: 14px; padding: 14px 20px; margin-top: 12px; }
.welfare .n { font-size: 25px; font-weight: bold; color: #7a4b00; white-space: nowrap; } .welfare .d { font-size: 21px; color: #5a4520; }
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
.stat .k { font-size: 21px; color: #566074; } .stat .v { font-size: 34px; font-weight: bold; margin-top: 2px; white-space: nowrap; }
.chips { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 16px; }
.chips span { background: #e4ebf8; color: #1f3f8f; font-size: 22px; padding: 8px 16px; border-radius: 999px; }
.jobs { font-size: 26px; }
.flow { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.flow .step { background: #fff; border: 2px solid #1f4fbf; color: #1f4fbf; border-radius: 10px; padding: 8px 14px; font-size: 22px; }
.flow.tight { gap: 5px; } .flow.tight .step { font-size: 19px; padding: 6px 9px; } .flow.tight .arrow { font-size: 16px; }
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

const PAGE_TITLES = ['', '気になるポイント', 'どんな会社？', '働き方と採用'];
const MIME = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', svg: 'image/svg+xml', webp: 'image/webp' };

function logo(it, size) {
  if (it.logo && fs.existsSync(it.logo)) {
    const ext = path.extname(it.logo).slice(1).toLowerCase();
    const b64 = fs.readFileSync(it.logo).toString('base64');
    return `<img class="logo" style="width:${size}px;height:${size}px" src="data:${MIME[ext] || 'image/png'};base64,${b64}">`;
  }
  // ロゴが無い会社は社名の頭文字のマーク
  const ch = it.name.replace(/[（(].*$/, '').replace(/^(株式会社|\(株\))/, '').trim().charAt(0);
  return `<div class="logo mono" style="width:${size}px;height:${size}px;font-size:${size * 0.5}px">${esc(ch)}</div>`;
}

function header(it, n, big = false) {
  return `<div class="top"><span class="tag">隠れ優良企業 #${it.rank}</span><span class="page">${n}/3 ${PAGE_TITLES[n]}</span></div>
    <div class="industry">${esc(it.industry)}</div>
    <div class="namerow">${logo(it, big ? 96 : 64)}<h1>${esc(it.name)}</h1></div>`;
}

function foot(it) {
  return `<div class="foot">${esc(it.period)} 有価証券報告書より（売上・利益は連結、働く環境は提出会社）<br>
    ${it.recruit_source ? esc(it.recruit_source) + '<br>' : ''}
    出典：EDINET（金融庁）をもとに${esc(data.author)}作成<br>
    ※就職・転職先の候補としての紹介です。株式の売買を勧めるものではありません</div>`;
}

function recBox(rc) {
  if (!rc || !(rc.majors.length || rc.licenses.length || rc.people)) return '';
  const tags = (xs, cls = '') => `<div class="tags ${cls}">${xs.map(x => `<span>${esc(x)}</span>`).join('')}</div>`;
  return `<div class="rec"><div class="t">こんな人におすすめ</div>
    ${rc.majors.length ? `<div class="l">対象の学部・学科（募集要項）${rc.majors_note ? '　' + esc(rc.majors_note) : ''}</div>${tags(rc.majors)}` : ''}
    ${rc.licenses.length ? `<div class="l">${esc(rc.licenses_label)}</div>${tags(rc.licenses, 'lic')}` : ''}
    ${rc.people ? `<div class="l">こんな人に合いそう（編集部の見立て）</div><div class="p">${esc(rc.people)}</div>` : ''}</div>`;
}

function page1(it) {
  const p = it.pages[0];
  const rows = p.highlights.map(([k, v]) => `<div class="row"><span class="k">${esc(k)}</span><span class="v">${esc(v)}</span></div>`).join('');
  const rec = recBox(p.recommend);
  return `<div class="${rec ? 'compact' : ''}" style="display:contents">${header(it, 1, true)}
    <div class="catch">${esc(p.catch)}</div>
    ${rows ? `<div class="hl">${rows}</div>` : ''}
    ${p.welfare ? `<div><span class="pill"><b>注目の福利厚生</b>${esc(p.welfare)}</span></div>` : ''}
    ${rec ? '' : p.strength ? `<div class="teaser">◆ ${esc(p.strength)}</div>` : (p.teaser ? `<div class="teaser">${esc(p.teaser)}</div>` : '')}
    ${rec}
    <div class="next">どんな会社？ →</div>
    ${foot(it)}</div>`;
}

function page2(it) {
  const p = it.pages[1];
  const facts = p.facts.map(([k, v]) => `<div class="fact"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div></div>`).join('');
  const charts = barChart('売上高', p.sales) + barChart('純利益', p.profit);
  const salary = barChart('', p.salary_trend, 55);
  return `${header(it, 2)}
    <h2>事業内容</h2>
    <div class="box"><div class="business">${esc(p.business || '（有報から取得できませんでした）')}</div>
      ${p.strength ? `<div class="strength">◆ ${esc(p.strength)}</div>` : ''}</div>
    <h2>基本情報</h2><div class="box facts">${facts}</div>
    ${charts ? `<h2>業績の推移</h2><div class="box charts">${charts}</div>` : ''}
    ${salary ? `<h2>初任給の推移（月給）</h2><div class="box small">${salary}</div>` : ''}
    ${foot(it)}`;
}

function page3(it) {
  const p = it.pages[2];
  const stats = p.stats.map(([k, v]) => `<div class="stat"><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div></div>`).join('');
  const chips = p.chips.map(c => `<span>${esc(c)}</span>`).join('');
  const flow = p.selection.map(s => `<span class="step">${esc(s)}</span>`).join('<span class="arrow">▶</span>');
  const flowCls = p.selection.length > 5 ? 'flow tight' : 'flow';
  const jobs = p.jobs.map(([n, d]) => `<div class="job"><div class="n">${esc(n)}</div><div class="d">${esc(d || '—')}</div></div>`).join('');
  const empty = '<span class="empty">採用ページで確認してください</span>';
  return `${header(it, 3)}
    <h2>働き方</h2><div class="grid">${stats}</div>
    ${chips ? `<div class="chips">${chips}</div>` : ''}
    ${p.welfare.length ? `<div class="welfare"><span class="n">★ ${esc(p.welfare[0])}</span><span class="d">${esc(p.welfare[1])}</span></div>` : ''}
    <h2>募集職種と仕事内容</h2><div class="box">${jobs || empty}</div>
    <h2>選考の流れ</h2><div class="box">${flow ? `<div class="${flowCls}">${flow}</div>` : empty}</div>
    ${foot(it)}`;
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1080, height: 1350 } });
  for (const it of data.items) {
    for (const [n, body] of [[1, page1(it)], [2, page2(it)], [3, page3(it)]]) {
      await page.setContent(`<html><head><meta charset="utf-8"><style>${css}</style></head><body class="p${n}">${body}</body></html>`);
      const f = path.join(outDir, `card_${String(it.rank).padStart(2, '0')}_${n}.png`);
      await page.screenshot({ path: f });
      console.log('作成:', f);
    }
  }
  await browser.close();
})();
