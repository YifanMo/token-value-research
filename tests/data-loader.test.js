import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import crypto from 'node:crypto';
import {HistoryLoader, createVerifiedReader} from '../web/data-loader.js';
import {createRangeEngine} from '../web/range-engine.js';
import {selectedChartData} from '../web/charts.js';
import {createRangeProject} from '../web/periods.js';
import {historicalLedger} from '../web/burns.js';

const webRoot = new URL('../web/', import.meta.url);
const full = JSON.parse(fs.readFileSync(new URL('../data/dashboard.json', import.meta.url)));
const lite = JSON.parse(fs.readFileSync(new URL('../data/dashboard-lite.json', import.meta.url)));
const readerFixture = () => {
  const reads = [];
  const reader = createVerifiedReader(async path => {
    reads.push(path);
    return new Response(fs.readFileSync(new URL(path, webRoot)));
  });
  return {reads, reader};
};

test('initial ninety days need no history downloads and preserve chart values for every token', () => {
  const {reads, reader} = readerFixture();
  const loader = new HistoryLoader(lite, reader);
  const liteSize=fs.statSync(new URL('../data/dashboard-lite.json', import.meta.url)).size;
  const fullSize=fs.statSync(new URL('../data/dashboard.json', import.meta.url)).size;
  assert.ok(liteSize < fullSize * .15, 'initial delivery must exclude bulk history');
  assert.ok(liteSize < 150000 * full.projects.length, 'initial metadata and 90-day history stay bounded per token');
  for (const original of full.projects) {
    const project = lite.projects.find(p => p.ticker === original.ticker);
    for (const days of [7, 30, 90]) {
      const {start, end} = original.windows[String(days)].fees;
      assert.equal(loader.ready(original.ticker, start, end), true);
      for (const mode of ['price', 'revenue']) {
        assert.deepEqual(selectedChartData({...project, history: loader.rows(project.ticker)}, start, end, mode),
          selectedChartData(original, start, end, mode));
      }
    }
  }
  assert.deepEqual(reads, []);
});

test('one-year selection downloads only selected-token intersecting years and reuses verified chunks', async () => {
  const {reads, reader} = readerFixture();
  const loader = new HistoryLoader(lite, reader);
  const original = full.projects.find(p => p.ticker === 'UNI');
  const {start, end} = original.windows['365'].fees;
  assert.equal(loader.ready('UNI', start, end), false);
  const rows = await loader.load('UNI', start, end);
  assert.equal(loader.ready('UNI', start, end), true);
  assert.equal(reads.length, 2);
  assert.ok(reads.every(path => /history-UNI-(2025|2026)-/.test(path)));
  assert.equal(new Set(rows.map(row => row.date)).size, rows.length);
  for (const mode of ['price', 'revenue']) {
    assert.deepEqual(selectedChartData({...original, history: rows}, start, end, mode), selectedChartData(original, start, end, mode));
  }
  await loader.load('UNI', start, end);
  assert.equal(reads.length, 2);
  assert.equal(loader.ready('RAY', start, end), false);
});

test('initial BNB ledger preserves every burn and source hash while omitting its identical legacy copy', () => {
  const original = full.projects.find(project => project.ticker === 'BNB');
  const project = lite.projects.find(project => project.ticker === 'BNB');
  assert.deepEqual(original.burns.burn_records, original.burns.quarterly_records);
  assert.equal(Object.hasOwn(project.burns, 'burn_records'), false);
  assert.deepEqual(project.burns.quarterly_records, original.burns.quarterly_records);
  assert.deepEqual(project.burns.official_history, original.burns.official_history);
  assert.deepEqual(project.data_sources, original.data_sources);
  assert.deepEqual(historicalLedger(project), historicalLedger(original));
});

test('cross-year custom range loads two chunks, preserving dates and full provenance', async () => {
  const {reads, reader} = readerFixture();
  const loader = new HistoryLoader(lite, reader);
  const [a, b] = await Promise.all([loader.load('UNI', '2024-12-30', '2025-01-02'), loader.load('UNI', '2024-12-30', '2025-01-02')]);
  assert.equal(reads.length, 2, 'concurrent requests share verified fetches');
  const rows = a.filter(row => row.date >= '2024-12-30' && row.date <= '2025-01-02');
  assert.equal(rows.length, 4);
  assert.deepEqual(a, b);
  assert.deepEqual(rows, full.projects.find(p => p.ticker === 'UNI').history.filter(row => row.date >= '2024-12-30' && row.date <= '2025-01-02'));
});

test('corrupt or failed files are not treated as missing days and remain retryable', async () => {
  let corrupt = true, reads = 0;
  const reader = createVerifiedReader(async path => {
    reads++;
    return new Response(corrupt ? '{}' : fs.readFileSync(new URL(path, webRoot)));
  });
  const loader = new HistoryLoader(lite, reader);
  await assert.rejects(loader.load('HYPE', '2024-12-01', '2024-12-31'), /不一致/);
  assert.equal(loader.ready('HYPE', '2024-12-01', '2024-12-31'), false);
  corrupt = false;
  await loader.load('HYPE', '2024-12-01', '2024-12-31');
  assert.equal(loader.ready('HYPE', '2024-12-01', '2024-12-31'), true);
  assert.equal(reads, 2);
});

test('worker range results match full archived aggregation for every registered project without returning history', async () => {
  const {reader} = readerFixture();
  const engine = createRangeEngine(reader);
  const metadata = lite.projects.map(({history, ...project}) => project);
  const start = '2025-12-30', end = '2026-01-02';
  const result = await engine(metadata, start, end);
  assert.equal(result.projects.length, full.projects.length);
  assert.deepEqual(result.errors, []);
  for (const original of full.projects) {
    const kinds=original.flow?.mode==='reserve_and_gas_burn'?['chain_fees','gas_burn_policy_estimate']:['fees','revenue','holders'];
    const sources = [...original.data_sources.filter(source=>kinds.includes(source.kind)
      && !(source.kind==='revenue'&&source.status==='unsupported')), ...(original.windows['30'].flow_distributions?.sources || [])];
    const responses = Object.fromEntries(sources.map(source => [source.kind, JSON.parse(fs.readFileSync(new URL(source.response_path, webRoot)))]));
    const expected = createRangeProject(original, start, end, responses);
    const actual = result.projects.find(p => p.ticker === original.ticker);
    assert.deepEqual(actual.window, expected.windows['4']);
    assert.deepEqual(actual.custom_range, expected.custom_range);
    assert.equal(Object.hasOwn(actual, 'history'), false);
  }
});

test('one failed source preserves every project and marks only affected flow unknown; a retry restores it', async () => {
  const time=date=>Date.parse(date+'T00:00:00Z')/1000;
  const payload=amount=>JSON.stringify({totalDataChart:[[time('2026-09-30'),amount],[time('2026-10-01'),amount]]});
  const bodies=new Map([['failure-fees.json',payload(100)],['failure-holders.json',payload(25)],['other-fees.json',payload(10)]]);
  const source=(kind,path)=>({kind,response_path:path,stored_sha256:crypto.createHash('sha256').update(bodies.get(path)).digest('hex')});
  const metadata=[{ticker:'FAIL',data_sources:[source('fees','failure-fees.json'),source('holders','failure-holders.json')]},
    {ticker:'OTHER',data_sources:[source('fees','other-fees.json')]}];
  const reader=createVerifiedReader(async path=>new Response(bodies.get(path)));
  const target='failure-holders.json';
  let fail = true;
  const engine = createRangeEngine(async source => {
    if (fail && source.kind === 'holders' && source.response_path === target) throw Error('fixture failure');
    return reader(source);
  });
  const result = await engine(metadata, '2026-09-30', '2026-10-01');
  assert.equal(result.projects.length, metadata.length);
  assert.equal(result.errors.length, 1);
  const affected = result.projects.find(p => p.ticker === 'FAIL');
  assert.equal(affected.window.holders.usd, null);
  assert.equal(affected.window.holders.source_available, false);
  assert.equal(affected.window.fees.usd,200);
  assert.equal(result.projects.find(p=>p.ticker==='OTHER').window.fees.usd,20);
  fail = false;
  const retried = await engine(metadata, '2026-09-30', '2026-10-01');
  assert.deepEqual(retried.errors, []);
  assert.equal(retried.projects.find(p => p.ticker === 'FAIL').window.holders.usd,50);
  assert.equal(retried.projects.find(p => p.ticker === 'OTHER').window.fees.usd,20);
});
