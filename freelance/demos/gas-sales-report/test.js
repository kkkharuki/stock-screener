// Node.js で計算ロジックを確認するテスト: node test.js
const assert = require('assert');
const gas = require('./Code.gs');

const values = [
  ['日付', '担当者', '商品', '金額'],
  [new Date(2026, 10, 3), '佐藤', 'A', 12000],
  ['2026/11/15', '鈴木', 'B', '８，０００円'],
  ['2026-12-01', '佐藤', 'B', '5,000'],
  ['2026年12月1日', '田中', 'A', 3000],
  ['', '空行', 'A', 100],          // 日付なし → 飛ばす
  ['2026/02/30', '不正', 'A', 100],  // 存在しない日付 → 飛ばす
  ['2026/12/02', '鈴木', 'A', 'abc'],// 金額不正 → 飛ばす
];

const rows = gas.parseRows(values, gas.CONFIG.HEADERS);
assert.strictEqual(rows.length, 4);

const s = gas.summarize(rows);
assert.deepStrictEqual(s.byMonth, [['2026-11', 2, 20000], ['2026-12', 2, 8000]]);
assert.deepStrictEqual(s.byStaff[0], ['佐藤', 2, 17000]);
assert.deepStrictEqual(s.byProduct, [['A', 2, 15000], ['B', 2, 13000]]);
assert.strictEqual(s.total, 28000);

const d = gas.dailyTotal(rows, new Date(2026, 11, 1));
assert.deepStrictEqual(d, { date: '2026-12-01', count: 2, amount: 8000 });

assert.throws(() => gas.parseRows([['日付', '金額']], gas.CONFIG.HEADERS), /担当者/);

const body = gas.buildMailBody(d, s);
assert.ok(body.includes('2件 / 8,000円'));
console.log(body);
console.log('\nすべてのテストに合格しました');
