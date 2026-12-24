// アカウント開設時の「このアカウントについて」投稿の画像を作る
//   node sns/intro/make_intro.js
//   → sns/intro/x/intro_1〜4.png（X 用 1080×1350、4枚）
//     sns/intro/tiktok/intro_1〜7.png（TikTok フォトモード用 1080×1920、7枚）
// アカウント名を決めたら ACCOUNT を書き換えて、もう一度実行してください。
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const ACCOUNT = '@アカウント名';

// 使っている数字と出典（画像の下にも小さく入れる）
const SRC_SME = '出典：中小企業庁「2025年版 中小企業白書」（令和3年経済センサス‐活動調査より。企業数は会社＋個人事業者）';
const SRC_JOBS = '出典：リクルートワークス研究所「第43回 ワークス大卒求人倍率調査（2027年卒）」';
const SRC_EX = '例の数字：各社の有価証券報告書（2026年2月期・3月期）、年間休日は就職サイトの掲載より';

// 1枚ごとの中身。kind でレイアウトを変える
const S = {
  hook: { kind: 'hook', small: '就活生のみなさんへ', big: ['就活、', '<em>大企業</em>ばかり', '見ていませんか？'],
          sub: '知名度だけで、会社を選んでいませんか？' },
  sme: { kind: 'stat', title: '会社の数でいうと…', num: '99.7%', label: 'が中小企業',
         note: '働く人の約7割（69.7%）も中小企業で働いています', src: SRC_SME },
  jobs: { kind: 'bars', title: '大卒の求人数（2027年卒）', rows: [['従業員5,000人以上', 5.5, '5.5万人'], ['従業員300人未満', 38.5, '38.5万人']],
          note: '求人の多くは、名前を聞いたことがない会社にあります', src: SRC_JOBS },
  example: { kind: 'example', title: '知られていないだけで、<br>こんな会社があります', items: [
      ['平均年収 797万円', '創業100年・半導体の製造装置を部品で支える大阪のメーカー'],
      ['転居を伴う転勤なし・年間休日126日', '売上の95%超を海外で稼ぐ長野の建機メーカー'],
    ], note: 'どこの会社かは、このあとの投稿で紹介します', src: SRC_EX },
  what: { kind: 'list', title: 'このアカウントでは', lead: 'あまり知られていない中小・中堅企業を<br>1社ずつ紹介します', items: [
      ['🏭', 'どんな会社か', '事業内容・業績の推移'],
      ['💴', 'お金と休み', '平均年収・初任給の推移・賞与・年間休日'],
      ['🏠', '働き方', '転勤の有無・福利厚生・平均勤続年数'],
      ['🧑‍💻', '仕事と選考', '職種ごとの仕事内容・選考の流れ'],
      ['🎓', 'おすすめの人', '対象の学部・役立ちそうな資格'],
    ] },
  policy: { kind: 'list', title: '大事にしていること', items: [
      ['📄', '数字は公式資料から', '国に提出された有価証券報告書・会社の採用情報。出典を必ず書きます'],
      ['✋', 'ほめるだけにしない', '分からないことは「未確認」と書きます'],
      ['🏷️', 'PRは必ず表示', '企業からお金をもらった投稿には「PR」と書きます'],
      ['⚠️', '株は勧めません', '就職・転職先として紹介するアカウントです'],
    ] },
  cta: { kind: 'cta', big: ['大企業だけが、', 'いい会社じゃない。'], sub: 'フォローして、次の1社を待っていてください',
         ask: '紹介してほしい業界・地域があればコメントで教えてください' },
};

const SETS = {
  x: { w: 1080, h: 1350, pages: [['hook', 'sme'], ['jobs', 'example'], ['what'], ['policy', 'cta']] },
  tiktok: { w: 1080, h: 1920, pages: [['hook'], ['sme'], ['jobs'], ['example'], ['what'], ['policy'], ['cta']] },
};

const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

function block(s, tall) {
  const src = s.src ? `<div class="src">${esc(s.src)}</div>` : '';
  switch (s.kind) {
    case 'hook':
      return `<div class="blk hook"><div class="small">${esc(s.small)}</div>
        <div class="big">${s.big.join('<br>')}</div><div class="sub">${esc(s.sub)}</div></div>`;
    case 'stat':
      return `<div class="blk"><div class="title">${esc(s.title)}</div>
        <div class="stat"><span class="num">${esc(s.num)}</span><span class="label">${esc(s.label)}</span></div>
        <div class="note">${esc(s.note)}</div>${src}</div>`;
    case 'bars': {
      const max = Math.max(...s.rows.map(r => r[1]));
      const rows = s.rows.map(([k, v, t], i) => `<div class="bar"><div class="k">${esc(k)}</div>
        <div class="track"><div class="fill ${i ? 'hi' : ''}" style="width:${Math.max(v / max * 100, 6)}%"></div><span>${esc(t)}</span></div></div>`).join('');
      return `<div class="blk"><div class="title">${esc(s.title)}</div>${rows}<div class="note">${esc(s.note)}</div>${src}</div>`;
    }
    case 'example':
      return `<div class="blk"><div class="title">${s.title}</div>
        ${s.items.map(([a, b]) => `<div class="ex"><div class="a">${esc(a)}</div><div class="b">${esc(b)}</div></div>`).join('')}
        <div class="note">${esc(s.note)}</div>${src}</div>`;
    case 'list':
      return `<div class="blk"><div class="title">${esc(s.title)}</div>${s.lead ? `<div class="lead">${s.lead}</div>` : ''}
        ${s.items.map(([i, a, b]) => `<div class="li"><span class="ic">${i}</span><div><div class="a">${esc(a)}</div><div class="b">${esc(b)}</div></div></div>`).join('')}</div>`;
    case 'cta':
      return `<div class="blk cta"><div class="big">${s.big.map(esc).join('<br>')}</div>
        <div class="sub">${esc(s.sub)}</div><div class="ask">${esc(s.ask)}</div></div>`;
  }
}

const css = (w, h) => `
* { box-sizing: border-box; margin: 0; }
body { width: ${w}px; height: ${h}px; font-family: 'IPAPGothic', 'Noto Sans CJK JP', sans-serif; background: #f3f5f9; color: #1b2230;
  padding: ${h > 1500 ? '140px 150px 420px 76px' : '64px 72px 56px'}; display: flex; flex-direction: column; }
/* TikTok：右側のボタンと下のキャプションに文字がかからないよう余白を取り、文字を大きくする */
${h > 1500 ? '.body { zoom: 1.3; } .top, .foot { zoom: 1.3; } .stat { flex-direction: column; align-items: flex-start; }' : ''}
.top { display: flex; justify-content: space-between; align-items: center; font-size: 26px; color: #1f4fbf; }
.tag { background: #1f4fbf; color: #fff; padding: 8px 18px; border-radius: 8px; font-size: 26px; }
.body { flex: 1; display: flex; flex-direction: column; justify-content: center; gap: 44px; }
.blk .title { font-size: 40px; font-weight: bold; color: #1f4fbf; margin-bottom: 18px; line-height: 1.35; }
.hook .small { font-size: 32px; color: #566074; }
.hook .big, .cta .big { font-size: ${h > 1500 ? 74 : 84}px; font-weight: bold; line-height: 1.3; margin-top: 14px; }
.big em { font-style: normal; color: #1f4fbf; }
.hook .sub, .cta .sub { font-size: 34px; margin-top: 26px; color: #3a4357; }
.stat { display: flex; align-items: baseline; gap: 16px; }
.stat .num { font-size: ${h > 1500 ? 140 : 150}px; font-weight: bold; color: #1f4fbf; line-height: 1; }
.stat .label { font-size: 52px; font-weight: bold; }
.note { font-size: 32px; margin-top: 20px; line-height: 1.5; }
.src { font-size: 19px; color: #7a8396; margin-top: 12px; line-height: 1.45; }
.bar { margin-top: 18px; } .bar .k { font-size: 28px; color: #3a4357; }
.track { display: flex; align-items: center; gap: 16px; margin-top: 6px; }
.fill { height: 64px; background: #9fb4e6; border-radius: 0 12px 12px 0; } .fill.hi { background: #1f4fbf; }
.track span { font-size: 40px; font-weight: bold; white-space: nowrap; }
.ex { background: #fff; border-radius: 18px; padding: 24px 30px; margin-top: 16px; border-left: 10px solid #1f4fbf; box-shadow: 0 2px 10px rgba(20,30,60,.06); }
.ex .a { font-size: 40px; font-weight: bold; color: #1f4fbf; } .ex .b { font-size: 28px; margin-top: 8px; line-height: 1.45; }
.lead { font-size: 36px; font-weight: bold; line-height: 1.45; margin-bottom: 18px; }
.li { display: flex; gap: 22px; align-items: center; background: #fff; border-radius: 16px; padding: ${h > 1500 ? '18px' : '16px'} 26px; margin-top: 12px; box-shadow: 0 2px 10px rgba(20,30,60,.06); }
.li .ic { font-size: 46px; width: 60px; text-align: center; font-family: 'Noto Color Emoji', sans-serif; }
.li .a { font-size: 31px; font-weight: bold; } .li .b { font-size: 24px; color: #3a4357; margin-top: 4px; line-height: 1.4; }
.cta .ask { margin-top: 40px; font-size: 30px; background: #fff4dc; color: #7a4b00; padding: 22px 26px; border-radius: 16px; line-height: 1.5; }
.foot { font-size: 24px; color: #6b7487; text-align: right; }
`;

(async () => {
  const browser = await chromium.launch();
  for (const [name, set] of Object.entries(SETS)) {
    const dir = path.join(__dirname, name);
    fs.mkdirSync(dir, { recursive: true });
    const page = await browser.newPage({ viewport: { width: set.w, height: set.h } });
    for (const [i, keys] of set.pages.entries()) {
      const html = `<html><head><meta charset="utf-8"><style>${css(set.w, set.h)}</style></head><body>
        <div class="top"><span class="tag">隠れ優良企業を紹介するアカウント</span><span>${i + 1}/${set.pages.length}</span></div>
        <div class="body">${keys.map(k => block(S[k], set.h > 1500)).join('')}</div>
        <div class="foot">${esc(ACCOUNT)}</div></body></html>`;
      await page.setContent(html);
      const f = path.join(dir, `intro_${i + 1}.png`);
      await page.screenshot({ path: f });
      console.log('作成:', path.relative(process.cwd(), f));
    }
    await page.close();
  }
  await browser.close();
})();
