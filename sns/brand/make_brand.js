// プロフィール画像（X・TikTok 共通、1080×1080）と X のヘッダー画像（1500×500）を作る
//   node sns/brand/make_brand.js
//   → sns/brand/icon_a.png / icon_b.png / icon_c.png（アイコン3案）
//     sns/brand/header_x.png（X のヘッダー）
//     sns/brand/preview.png（丸く切り抜いたときの見え方とヘッダーの確認用）
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const BLUE = '#1f4fbf';
const NAVY = '#14306f';
const GOLD = '#f2b33d';
const BG = '#f3f5f9';

// 虫めがねの中に、小さなビルと光（＝隠れた優良企業を見つける）
function mark(size, { lens = '#ffffff', ring = BLUE, building = BLUE, spark = GOLD } = {}) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 200 200" xmlns="http://www.w3.org/2000/svg">
    <line x1="128" y1="128" x2="176" y2="176" stroke="${ring}" stroke-width="20" stroke-linecap="round"/>
    <circle cx="88" cy="88" r="62" fill="${lens}" stroke="${ring}" stroke-width="14"/>
    <g fill="${building}">
      <rect x="56" y="76" width="26" height="46" rx="3"/>
      <rect x="86" y="58" width="34" height="64" rx="3"/>
    </g>
    <g fill="${lens}">
      <rect x="62" y="84" width="6" height="7"/><rect x="71" y="84" width="6" height="7"/>
      <rect x="62" y="96" width="6" height="7"/><rect x="71" y="96" width="6" height="7"/>
      <rect x="93" y="66" width="7" height="8"/><rect x="106" y="66" width="7" height="8"/>
      <rect x="93" y="80" width="7" height="8"/><rect x="106" y="80" width="7" height="8"/>
      <rect x="93" y="94" width="7" height="8"/><rect x="106" y="94" width="7" height="8"/>
      <rect x="98" y="108" width="10" height="14"/>
    </g>
    <path d="M124 40 l5 12 12 5 -12 5 -5 12 -5 -12 -12 -5 12 -5z" fill="${spark}"/>
  </svg>`;
}

const ICONS = {
  // A：青地に白いマーク（タイムラインで目立つ）
  icon_a: `<div class="ic" style="background:${BLUE}">${mark(700, { lens: '#fff', ring: '#fff', building: BLUE })}</div>`,
  // B：白地に青いマーク＋「隠れ優良企業」の文字
  icon_b: `<div class="ic" style="background:#fff;flex-direction:column;gap:10px">
      ${mark(560)}<div style="font-size:110px;font-weight:bold;color:${NAVY};letter-spacing:4px">隠れ優良企業</div></div>`,
  // C：文字だけ（「隠れ」を小さく、「優良企業」を大きく）
  icon_c: `<div class="ic" style="background:${BLUE};flex-direction:column;color:#fff">
      <div style="font-size:120px;color:${GOLD};font-weight:bold">隠れ</div>
      <div style="font-size:210px;font-weight:bold;line-height:1.05">優良</div>
      <div style="font-size:210px;font-weight:bold;line-height:1.05">企業</div></div>`,
};

// X のヘッダー。左下はアイコンが重なるので文字を置かない。上下はスマホで少し切れるので中央寄せ
const HEADER = `<div class="hd">
  <div class="city">
    ${[[60, 150], [130, 220], [215, 120], [300, 260], [380, 170], [470, 210], [560, 130], [640, 240], [730, 160], [820, 200], [905, 140]]
      .map(([x, h]) => `<div class="b" style="left:${x}px;height:${h}px"></div>`).join('')}
  </div>
  <div class="glass">${mark(330, { lens: 'rgba(255,255,255,.95)' })}</div>
  <div class="txt">
    <div class="t1">大企業だけが、<br>いい会社じゃない。</div>
    <div class="t2">あまり知られていない中小・中堅の優良企業を、1社ずつ紹介します</div>
    <div class="t3">${['平均年収', '休日', '転勤', '初任給', '仕事内容', '選考の流れ'].map(x => `<span>${x}</span>`).join('')}</div>
    <div class="t4">数字は有価証券報告書・採用情報から／出典つき</div>
  </div>
</div>`;

const css = `
* { box-sizing: border-box; margin: 0; }
body { font-family: 'IPAPGothic', 'Noto Sans CJK JP', sans-serif; }
.ic { width: 1080px; height: 1080px; display: flex; align-items: center; justify-content: center; }
.hd { width: 1500px; height: 500px; position: relative; overflow: hidden;
  background: linear-gradient(120deg, #eef2fb 0%, #dfe7f8 55%, #cbd8f3 100%); }
.city { position: absolute; left: 520px; bottom: 0; width: 1000px; height: 300px; }
.city .b { position: absolute; bottom: 0; width: 70px; background: #b8c7ea; border-radius: 6px 6px 0 0; }
.city .b:nth-child(odd) { background: #a9bbe4; width: 80px; }
.glass { position: absolute; right: 120px; top: 70px; filter: drop-shadow(0 8px 18px rgba(20,48,111,.25)); }
.txt { position: absolute; left: 90px; top: 70px; width: 900px; }
.t1 { font-size: 64px; font-weight: bold; color: ${NAVY}; line-height: 1.25; }
.t2 { font-size: 27px; color: #2b3550; margin-top: 18px; }
.t3 { display: flex; gap: 10px; margin-top: 18px; }
.t3 span { background: ${BLUE}; color: #fff; font-size: 22px; padding: 6px 14px; border-radius: 999px; }
.t4 { font-size: 19px; color: #4a5672; margin-top: 14px; }
`;

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const shot = async (html, w, h, name) => {
    await page.setViewportSize({ width: w, height: h });
    await page.setContent(`<html><head><meta charset="utf-8"><style>${css}</style></head><body>${html}</body></html>`);
    await page.screenshot({ path: path.join(__dirname, name) });
    console.log('作成:', path.join('sns/brand', name));
  };
  for (const [name, html] of Object.entries(ICONS)) await shot(html, 1080, 1080, `${name}.png`);
  await shot(HEADER, 1500, 500, 'header_x.png');

  // 確認用：アイコンを丸く切り抜いた見え方（大・小）と、ヘッダーにアイコンが重なったときの見え方
  const img = n => `data:image/png;base64,${fs.readFileSync(path.join(__dirname, n)).toString('base64')}`;
  const circles = Object.keys(ICONS).map(n => `<div style="text-align:center;font-size:22px">
      <img src="${img(n + '.png')}" style="width:220px;height:220px;border-radius:50%;display:block;border:1px solid #ddd">
      <img src="${img(n + '.png')}" style="width:48px;height:48px;border-radius:50%;margin-top:10px">
      <div>${n.slice(-1).toUpperCase()}案</div></div>`).join('');
  await shot(`<div style="padding:30px;background:#fff;width:1560px">
      <div style="display:flex;gap:60px;margin-bottom:30px">${circles}</div>
      <div style="position:relative;width:1500px;height:600px">
        <img src="${img('header_x.png')}" style="width:1500px;display:block">
        <img src="${img('icon_a.png')}" style="position:absolute;left:40px;top:390px;width:200px;height:200px;border-radius:50%;border:6px solid #fff">
      </div></div>`, 1560, 1000, 'preview.png');
  await browser.close();
})();
