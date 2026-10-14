import test from 'node:test';
import assert from 'node:assert/strict';
import {calculate,calculateReferenceMultiples} from '../web/core.js';
import {buildFlow,reserveBurnSubset} from '../web/flows.js';
import {moneyFlowMarkup} from '../web/flow-view.js';
import {buildConclusion} from '../web/conclusions.js';
import {createRangeProject} from '../web/periods.js';
import {createRangeEngine} from '../web/range-engine.js';
import {onchainSupplySummary,passiveHolderScope} from '../web/models.js';

const tx=number=>'0x'+number.toString(16).padStart(64,'0');
const series=(usd,patch={})=>({usd,complete:usd!==null,start:'2026-09-03',end:'2026-10-02',days:30,coverage_days:usd!==null?30:0,...patch});
const burn=(date,tokens,number=1,patch={})=>({date,tokens,exact_tokens:String(tokens),verified:true,
  transaction_hash:tx(number),tx_url:'https://bscscan.com/tx/'+tx(number),proof_source_keys:['burn-proof'],usd:null,...patch});
const fixture=()=>({ticker:'ASTER',name:'Aster',flow_end:'2026-10-02',market:{market_cap:100000,fully_diluted_valuation:200000,
  remaining_supply_fdv:200000,circulating_supply:1000,total_supply:2000,current_price:2},
  capture:{holder_requires_action:false,direct_distributions_require_staking:true,passive_scope_from:'2026-06-18',
    passive_scope_note:'6/18起为市场买回cash；旧BSC代币估值不当现金支出。',stat_label:'市场回购支出',permanent_burn_proxy:false},
  flow:{mode:'buyback_staking_reserve_burn',revenue_is_income:true,funding_effective_from:'2026-06-17',
    origins:'永续与现货交易费',funding_rule:'现行99%手续费用于回购',outcome_label:'买回代币 → veASTER质押者',cautions:[]},
  windows:{30:{fees:series(200),revenue:series(null),holders:{...series(100),recurring_usd:100}}},
  data_sources:[{kind:'holders',source_key:'market-buybacks',url:'https://example.com/holders',response_path:'../data/holders.json'},
    {kind:'reserve_burn_proof',source_key:'burn-proof',url:'https://example.com/rpc',response_path:'../data/burn-proof.json'}],
  passive_burns:{records:[burn('2026-09-30',10)],complete:false,cutoff_utc:'2026-10-02',sources:[]},
  analysis:{business:'交易收费随成交量变化。',supply_effect:'释放与完整销毁台账仍未齐'},events:[],event_studies:[]});
const node=(flow,id)=>flow.nodes.find(value=>value.id===id);

test('ASTER market-buyback cash supports passive indirect ratios while veASTER rewards and reserve burns never become extra cash or income',()=>{
  const p=fixture(),before=structuredClone(p),metrics=calculate(p,30,'reported'),ref=calculateReferenceMultiples(p,30);
  assert.equal(metrics.holder,100);assert.equal(metrics.rawHolder,100);assert.equal(metrics.holderScope.eligible,true);
  assert.equal(metrics.holderAnnual,100*365/30);assert.equal(metrics.grossYieldMc,100*365/30/100000);
  assert.equal(metrics.holderCapture,null);assert.equal(metrics.psRevenueMc,null);assert.equal(ref.psMc,null);
  assert.equal(ref.peMc,100000/(100*365/30));
  const flow=buildFlow(p,30);
  assert.equal(flow.mode,'buyback_staking_reserve_burn');assert.equal(flow.marketBuybackCashUsd,100);
  assert.equal(node(flow,'fees').usd,200);assert.equal(node(flow,'revenue').usd,null);
  assert.equal(node(flow,'funding').usd,100);assert.equal(node(flow,'outcome').usd,null);
  assert.equal(node(flow,'outcome').tokens,null);assert.equal(node(flow,'other').tokens,10);assert.equal(node(flow,'other').usd,null);
  assert.equal(flow.unallocatedUsd,null);assert.equal(flow.reserveBurn.complete,false);
  assert.ok(flow.edges.some(edge=>edge.from==='fees'&&edge.to==='funding'&&edge.dashed));
  assert.ok(flow.edges.some(edge=>edge.from==='funding'&&edge.to==='outcome'));
  assert.ok(flow.edges.some(edge=>edge.from==='funding'&&edge.to==='other'));
  assert.deepEqual(p,before);
  p.veASTER={reward_usd:999999};p.windows[30].staking_rewards=series(999999);
  p.passive_burns.records[0].tokens=999999;
  assert.equal(calculate(p,30,'reported').holder,100);assert.equal(calculateReferenceMultiples(p,30).peMc,ref.peMc);
});

test('ASTER missing burns and missing cash stay unknown, while a known zero buyback remains zero',()=>{
  const p=fixture();p.passive_burns.records=[];
  let flow=buildFlow(p,30);assert.equal(node(flow,'other').tokens,null);assert.equal(flow.reserveBurn.count,0);
  assert.equal(node(flow,'other').evidence,'unknown');assert.equal(node(flow,'funding').usd,100);
  p.windows[30].holders=series(null);flow=buildFlow(p,30);
  assert.equal(node(flow,'funding').usd,null);assert.equal(calculate(p,30).grossYieldMc,null);
  p.windows[30].holders={...series(0),recurring_usd:0};flow=buildFlow(p,30);
  assert.equal(node(flow,'funding').usd,0);assert.equal(calculate(p,30,'reported').grossYieldMc,0);
  assert.equal(node(flow,'other').tokens,null);assert.equal(calculateReferenceMultiples(p,30).peMc,null);
});

test('ASTER cash-schema boundary protects old and crossing windows without hiding raw evidence or relabeling it as staking income',()=>{
  const p=fixture();for(const kind of ['fees','revenue','holders'])Object.assign(p.windows[30][kind],{start:'2026-06-16',end:'2026-07-15'});
  const flow=buildFlow(p,30),metrics=calculate(p,30),ref=calculateReferenceMultiples(p,30);
  assert.equal(metrics.rawHolder,100);assert.equal(metrics.holder,null);assert.equal(ref.peMc,null);
  assert.equal(node(flow,'funding').usd,null);assert.equal(node(flow,'revenue').usd,null);
  assert.ok(!Object.hasOwn(node(flow,'funding'),'composition'));
  assert.ok(flow.warnings.some(note=>note.includes('旧BSC')));
  assert.ok(flow.warnings.some(note=>note.includes('不能套用到整段历史')));
  for(const kind of ['fees','revenue','holders'])p.windows[30][kind].start='2026-06-17';
  assert.equal(calculate(p,30).holder,null);
  for(const kind of ['fees','revenue','holders'])p.windows[30][kind].start='2026-06-18';
  assert.equal(calculate(p,30).holder,100);assert.equal(node(buildFlow(p,30),'funding').usd,100);
});

test('reserve subset uses inclusive verified execution dates, deduplicates event identity and excludes forecasts, cutoff and conflicting records',()=>{
  const p=fixture();p.passive_burns.records=[burn('2026-09-03',1,1),burn('2026-10-02',2,2),burn('2026-09-02',50,3),
    burn('2026-10-03',50,4),burn('2026-09-10',50,5,{verified:false}),burn('2026-09-10',50,6,{status:'projected'}),
    burn('2026-02-30',50,7),burn('2026-09-03',1,1,{transaction_hash:tx(1).toUpperCase()}),
    burn('2026-09-20',10,8),burn('2026-09-20',11,8)];
  const before=structuredClone(p),subset=reserveBurnSubset(p,'2026-09-03','2026-10-02');
  assert.equal(subset.tokens,3);assert.equal(subset.count,2);assert.equal(subset.complete,false);assert.equal(subset.conflicts.length,1);
  assert.deepEqual(subset.records.map(record=>record.date),['2026-09-03','2026-10-02']);assert.deepEqual(p,before);
  assert.equal(reserveBurnSubset(p,'2026-10-04','2026-10-05').tokens,null);
  p.passive_burns.records.push(burn('2026-09-02',1,1));
  const dateConflict=reserveBurnSubset(p,'2026-09-03','2026-10-02');
  assert.equal(dateConflict.tokens,2);assert.equal(dateConflict.count,1);assert.equal(dateConflict.conflicts.length,2);
});

test('ASTER flow renders the two destinations, partial token units and transaction/source evidence within existing nodes',()=>{
  const p=fixture(),html=moneyFlowMarkup(p,30);
  assert.match(html,/市场回购支出/);assert.match(html,/veASTER质押者/);assert.match(html,/储备等量销毁/);
  assert.match(html,/10 ASTER（已核部分）/);assert.match(html,/质押分配 · 枚数待核/);
  assert.ok(html.includes('https://bscscan.com/tx/'+tx(1)));assert.ok(html.includes('../data/burn-proof.json'));
  assert.match(html,/储备销毁交易核验/);assert.match(html,/主表使用市场回购支出/);
  assert.equal((html.match(/data-flow-node=/g)||[]).length,5);
});

test('ASTER conclusion distinguishes cash-buyback ratio, participation and partial supply observations without filling protocol income',()=>{
  const p=fixture(),conclusion=buildConclusion(p,30,'2026-10-03');
  assert.equal(conclusion.metrics.holderCapture,null);assert.equal(conclusion.netSupplyStatus,'unverified');
  assert.match(conclusion.sentences[1],/市场回购支出÷手续费为50\.00%/);
  assert.match(conclusion.sentences[1],/回购占协议收入的比例未知/);assert.match(conclusion.sentences[1],/质押奖励须额外参与/);
  assert.match(conclusion.sentences[5],/市场回购支出折年/);assert.match(conclusion.sentences[5],/已核储备销毁10枚（部分记录）/);
  assert.match(conclusion.sentences[5],/未与回购支出再相加/);assert.match(conclusion.sentences[5],/不能据此判定净通缩/);
});

test('custom-range computations keep actual cash and only filter the separately registered reserve burn records',()=>{
  const p=fixture(),stamp=date=>Date.parse(date+'T00:00:00Z')/1000;
  const response=amount=>({totalDataChart:[[stamp('2026-09-29'),amount],[stamp('2026-09-30'),amount],[stamp('2026-10-01'),amount]]});
  const custom=createRangeProject(p,'2026-09-29','2026-10-01',{fees:response(100),holders:response(40)});
  const metrics=calculate(custom,3,'reported'),flow=buildFlow(custom,3);
  assert.equal(metrics.holder,120);assert.equal(metrics.revenue,null);assert.equal(metrics.grossYieldMc,120*365/3/100000);
  assert.equal(flow.reserveBurn.count,1);assert.equal(flow.reserveBurn.tokens,10);assert.equal(node(flow,'funding').usd,120);
  const outside=createRangeProject(p,'2026-10-01','2026-10-01',{fees:response(100),holders:response(40)});
  assert.equal(buildFlow(outside,1).reserveBurn.tokens,null);
});

test('the cash-statistic boundary uses its specific explanation and other coins retain the original scope guard',()=>{
  const p=fixture();p.capture.passive_scope_boundary_note='该窗口跨越市场回购现金统计边界，不能与旧钱包收币估值混为同一种金额。';
  p.windows[30].holders.start='2026-06-17';
  const scope=passiveHolderScope(p,p.windows[30]);
  assert.equal(scope.eligible,false);assert.equal(scope.label,'历史口径待核');assert.match(scope.note,/市场回购现金统计边界/);
  assert.doesNotMatch(scope.note,/原币持有收益与需额外操作的收益/);
  delete p.capture.passive_scope_boundary_note;
  assert.match(passiveHolderScope(p,p.windows[30]).note,/原币持有收益与需额外操作的收益/);
  p.windows[30].holders.start='2026-06-18';assert.equal(passiveHolderScope(p,p.windows[30]).eligible,true);
});

test('BSC supply observations use contract and pinned-block fields with raw proof while Solana retains its mint and slot meanings',()=>{
  const p=fixture();p.onchain_supply={chain:'BSC',contract:'0x'+'a'.repeat(40),exact_tokens:'8000000000',dead_exact_tokens:'100.123456789',
    economic_supply_net_dead:'7999999899.876543211',team_source_balance:'400000000',block_number:100,
    observed_at:'2026-10-03T10:00:00Z',retrieved_at:'2026-10-03T10:01:00Z',
    source_key:'rpc-aster-supply',url:'https://example.com/bsc-rpc',response_path:'../data/supply-proof.json',
    note:'总量和地址余额在同一区块读取，不替代流通供应。'};
  const summary=onchainSupplySummary(p);
  assert.equal(summary.chain,'BSC');assert.equal(summary.fields.find(field=>field.label==='合约 totalSupply').value,'8000000000');
  assert.equal(summary.fields.find(field=>field.label==='销毁地址余额').value,'100.123456789');
  assert.equal(summary.fields.find(field=>field.label==='核验区块').value,'100');
  assert.equal(summary.sources.length,1);assert.equal(summary.sources[0].response_path,'../data/supply-proof.json');
  assert.ok(summary.fields.every(field=>!/mint|freeze|slot/.test(field.label)));
  const solana=onchainSupplySummary({ticker:'PUMP',onchain_supply:{exact_tokens:'1000',mint_authority:null,freeze_authority:null,slot:123}});
  assert.equal(solana.chain,'Solana');assert.equal(solana.fields.find(field=>field.label==='finalized slot').value,'123');
  assert.equal(solana.fields.find(field=>field.label==='mint / freeze authority').value,'null / null');
  assert.match(solana.note,/Token-2022/);
  delete p.onchain_supply.dead_exact_tokens;
  assert.equal(onchainSupplySummary(p).fields.find(field=>field.label==='销毁地址余额').value,'未知');
});

test('explicit unsupported protocol income does not fail custom dates, but genuine cash source failures remain reported',async()=>{
  const p=fixture();p.data_sources.push({kind:'revenue',status:'unsupported',source_key:'no-income',url:'https://example.com/unsupported'});
  const date='2026-09-30',stamp=Date.parse(date+'T00:00:00Z')/1000,reads=[];
  p.data_sources.push({kind:'fees',source_key:'fee-data',response_path:'../data/fees.json'});
  let fail=false;
  const engine=createRangeEngine(async source=>{
    reads.push(source.kind);
    if (source.kind==='revenue') throw Error('unsupported source must not be read');
    if (fail&&source.kind==='holders') throw Error('actual cash source failed');
    return {totalDataChart:[[stamp,source.kind==='fees'?100:40]]};
  });
  let result=await engine([p],date,date);
  assert.deepEqual(result.errors,[]);assert.deepEqual(reads.sort(),['fees','holders']);
  assert.equal(result.projects[0].window.fees.usd,100);assert.equal(result.projects[0].window.holders.usd,40);
  assert.equal(result.projects[0].window.revenue.usd,null);assert.equal(result.projects[0].window.revenue.complete,false);
  fail=true;result=await engine([p],date,date);
  assert.equal(result.errors.length,1);assert.match(result.errors[0],/actual cash source failed/);
  assert.equal(result.projects[0].window.fees.usd,100);assert.equal(result.projects[0].window.holders.usd,null);
});
