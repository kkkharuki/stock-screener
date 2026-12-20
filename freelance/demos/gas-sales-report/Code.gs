/**
 * 売上データの自動集計＋毎朝メール通知（Google Apps Script デモ）
 *
 * 「売上」シートの明細から、月別・担当者別・商品別の集計を「集計」シートに作り、
 * 前日分の売上をメールで知らせます。
 *
 * 使い方は README.md を見てください。
 */

// ===== 設定（ここだけ書き換えれば使えます） =====
const CONFIG = {
  SOURCE_SHEET: '売上',      // 明細のシート名
  REPORT_SHEET: '集計',      // 集計を書き出すシート名
  MAIL_TO: '',               // 通知先メールアドレス（空なら送信しない）
  HEADERS: { date: '日付', staff: '担当者', product: '商品', amount: '金額' },
};

// ===== メニュー =====
function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('自動集計')
    .addItem('今すぐ集計する', 'runReport')
    .addItem('毎朝7時に自動実行を設定', 'installDailyTrigger')
    .addItem('自動実行を解除', 'removeTriggers')
    .addToUi();
}

// ===== メイン処理 =====
function runReport() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const src = ss.getSheetByName(CONFIG.SOURCE_SHEET);
  if (!src) throw new Error('「' + CONFIG.SOURCE_SHEET + '」シートが見つかりません');

  const values = src.getDataRange().getValues();
  const rows = parseRows(values, CONFIG.HEADERS);
  const summary = summarize(rows);

  writeReport(ss, summary);

  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  const daily = dailyTotal(rows, yesterday);
  if (CONFIG.MAIL_TO) {
    MailApp.sendEmail(CONFIG.MAIL_TO, '【売上日報】' + formatDate(yesterday), buildMailBody(daily, summary));
  }
}

function writeReport(ss, summary) {
  let sheet = ss.getSheetByName(CONFIG.REPORT_SHEET);
  if (!sheet) sheet = ss.insertSheet(CONFIG.REPORT_SHEET);
  sheet.clear();

  const blocks = [
    ['月別売上', summary.byMonth],
    ['担当者別売上', summary.byStaff],
    ['商品別売上', summary.byProduct],
  ];
  let row = 1;
  blocks.forEach(function (block) {
    const title = block[0];
    const table = block[1];
    sheet.getRange(row, 1).setValue(title).setFontWeight('bold');
    row++;
    sheet.getRange(row, 1, 1, 3).setValues([['項目', '件数', '金額']]).setBackground('#e8eef7');
    row++;
    if (table.length) {
      sheet.getRange(row, 1, table.length, 3).setValues(table);
      sheet.getRange(row, 3, table.length, 1).setNumberFormat('#,##0');
      row += table.length;
    }
    row++; // 空行
  });
  sheet.getRange(row, 1).setValue('更新: ' + formatDate(new Date(), true));
  sheet.autoResizeColumns(1, 3);
}

// ===== 自動実行 =====
function installDailyTrigger() {
  removeTriggers();
  ScriptApp.newTrigger('runReport').timeBased().everyDays(1).atHour(7).create();
  SpreadsheetApp.getUi().alert('毎朝7時ごろに自動で集計します。');
}

function removeTriggers() {
  ScriptApp.getProjectTriggers()
    .filter(function (t) { return t.getHandlerFunction() === 'runReport'; })
    .forEach(function (t) { ScriptApp.deleteTrigger(t); });
}

// ===== 計算ロジック（スプレッドシートに依存しないので、単体でテストできます） =====

/** 1行目を見出しとして読み、{date, staff, product, amount} の配列にする。不正な行は飛ばす。 */
function parseRows(values, headers) {
  if (!values.length) return [];
  const head = values[0].map(function (h) { return String(h).trim(); });
  const idx = {};
  Object.keys(headers).forEach(function (key) {
    idx[key] = head.indexOf(headers[key]);
    if (idx[key] < 0) throw new Error('見出し「' + headers[key] + '」が見つかりません');
  });
  const out = [];
  for (let i = 1; i < values.length; i++) {
    const r = values[i];
    const date = toDate(r[idx.date]);
    const amount = toNumber(r[idx.amount]);
    if (!date || amount === null) continue;
    out.push({
      date: date,
      staff: String(r[idx.staff] || '(未入力)').trim(),
      product: String(r[idx.product] || '(未入力)').trim(),
      amount: amount,
    });
  }
  return out;
}

/** 月別・担当者別・商品別に [項目, 件数, 金額] の表を作る */
function summarize(rows) {
  function group(keyFn, sortByKey) {
    const map = {};
    rows.forEach(function (r) {
      const k = keyFn(r);
      if (!map[k]) map[k] = [k, 0, 0];
      map[k][1] += 1;
      map[k][2] += r.amount;
    });
    const list = Object.keys(map).map(function (k) { return map[k]; });
    return sortByKey
      ? list.sort(function (a, b) { return a[0] < b[0] ? -1 : 1; })
      : list.sort(function (a, b) { return b[2] - a[2]; });
  }
  return {
    byMonth: group(function (r) { return formatMonth(r.date); }, true),
    byStaff: group(function (r) { return r.staff; }, false),
    byProduct: group(function (r) { return r.product; }, false),
    total: rows.reduce(function (s, r) { return s + r.amount; }, 0),
  };
}

/** 指定日の件数と合計金額 */
function dailyTotal(rows, day) {
  const key = formatDate(day);
  const hit = rows.filter(function (r) { return formatDate(r.date) === key; });
  return { date: key, count: hit.length, amount: hit.reduce(function (s, r) { return s + r.amount; }, 0) };
}

function buildMailBody(daily, summary) {
  const lines = [];
  lines.push(daily.date + ' の売上: ' + daily.count + '件 / ' + yen(daily.amount));
  lines.push('');
  lines.push('■ 担当者別（累計・上位5名）');
  summary.byStaff.slice(0, 5).forEach(function (r) { lines.push('  ' + r[0] + ': ' + yen(r[2])); });
  lines.push('');
  lines.push('累計: ' + yen(summary.total));
  return lines.join('\n');
}

// ===== 小さな道具 =====
function toDate(v) {
  if (v instanceof Date) return isNaN(v.getTime()) ? null : v;
  if (v === '' || v === null || v === undefined) return null;
  const s = String(v).trim().replace(/[年月\.]/g, '/').replace(/日/g, '').replace(/-/g, '/');
  const m = s.match(/^(\d{4})\/(\d{1,2})\/(\d{1,2})$/);
  if (!m) return null;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return d.getMonth() === Number(m[2]) - 1 ? d : null;
}

function toNumber(v) {
  if (typeof v === 'number') return isFinite(v) ? v : null;
  if (v === '' || v === null || v === undefined) return null;
  const s = String(v)
    .replace(/[０-９]/g, function (c) { return String.fromCharCode(c.charCodeAt(0) - 0xfee0); })
    .replace(/[,，円¥￥\s]/g, '');
  if (!/^-?\d+(\.\d+)?$/.test(s)) return null;
  return Number(s);
}

function pad(n) { return (n < 10 ? '0' : '') + n; }
function formatMonth(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1); }
function formatDate(d, withTime) {
  const s = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  return withTime ? s + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes()) : s;
}
function yen(n) { return Math.round(n).toLocaleString('ja-JP') + '円'; }

// Node.js でのテスト用（Apps Script では無視されます）
if (typeof module !== 'undefined') {
  module.exports = { parseRows, summarize, dailyTotal, buildMailBody, toDate, toNumber, CONFIG };
}
