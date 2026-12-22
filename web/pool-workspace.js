import {transactionFlow} from './transaction-flow.js';
import {drawChannel} from './channel-flow.js';
import {catalog,short} from './amm-data.js';
import {mountBuybacks} from './amm-view.js';
const el=id=>document.getElementById(id);
const format=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',notation:'compact',maximumFractionDigits:2});
const windowUTC={start:'2026-11-24',end:'2026-12-21'};
const groups={all:'全部',steady:'持续直接回购',other:'其他直接回购',linked:'关联回购',book:'订单簿回购'};
const hints={
  all:'按主要证据类型归类，关联交易与协议自购分列。',
  steady:'四周每周都有直接买入，且 12 月 20 日起仍有记录。频率不一定固定。',
  other:'有直接买入凭据，但尚未满足连续性条件。历史抽样不足也会落入此组。',
  linked:'只计能核对交易池的关联买入，不能把第三方采购全部归给协议。',
  book:'按成交编号去重。同一笔交易可有多次撮合，不适用 AMM 池价指标。'
};
const notes={
 HYPE:'Assistance Fund 在 HyperCore 的 HYPE/USDC 现货订单簿买入。12 月 3 日至 21 日每天都有成交，样本均为挂单成交。此前九天查询为空，首日也可能不完整。',
 RAY:'每天按成功签名顺序分四段，各验一笔。112 笔中有 104 笔买入、5 笔入库、3 笔领取手续费。仅看该抽样，91 笔买入经过同一 WSOL/RAY 末跳池。四周分别为 22/26、23/27、22/25、24/26。上方周统计合并了旧样本，末周采样更密，不能据此推断放量。',
 UNI:'Firepit 兑换按事件序号连续核验。只计能从池子追到付款人或同笔等量解包的关联买入。主池参与率按交易计，同笔可能拆到多池，也可能卖回。'
};
const pct=a=>a.buys&&a.pools?(100*a.hits/a.buys).toFixed(1)+'%':'—';
function node(tag,parent,text){
  const item=document.createElement(tag);item.textContent=text;parent.append(item);return item;
}
async function read(name){
  const r=await fetch('../data/'+name+'.json',{cache:'no-cache'});
  if(!r.ok)throw Error('读取失败 '+name);
  return r.json();
}
function summary(s,a,p,kind=p.kind){
  const box=el('chain-summary');box.replaceChildren();
  const separate=p.fourWeek?.byKind?.direct&&p.fourWeek?.byKind?.linked;
  const line=node('div',box,'');line.className='weeks-head';
  node('span',line,'11/24 – 12/21 UTC'+(separate?(kind==='direct'?' · 直接买入':' · 关联成交'):''));
  if(a.pools)node('span',line,'主池 '+a.hits+' / '+a.buys+' 笔 · '+pct(a));
  if(s==='RAY')node('span',line,'抽样合并 · 各周采样密度不同');
  if(s==='HYPE')node('span',line,'前九天覆盖待核');
  if(a.buys){
    const weeks=node('div',box,'');weeks.className='channel-weeks';
    a.weeks.forEach((n,i)=>{
      const card=node('div',weeks,['11/24 – 11/30','12/01 – 12/07','12/08 – 12/14','12/15 – 12/21'][i]);
      node('b',card,n?n.toLocaleString()+' 笔':'未见记录');
      if(n&&a.pools)node('span',card,'主池 '+a.weeklyHits[i]+' 笔 · '+(100*a.weeklyHits[i]/n).toFixed(1)+'%');
    });
  }else node('span',line,'本期未见记录 · 下方为历史样本');
  if(separate){
    const direct=kind==='direct',other=p.fourWeek.byKind[direct?'linked':'direct'];
    const name=direct?'第三方关联成交':'协议直接买入';
    node('p',box,'另列的'+name+(other.buys?'共有 '+other.buys+' 笔。':'在这四周内未见记录。')+'下方可切换归因口径。');
  }
  if(s==='HYPE'){
    const help=node('details',box,'');help.className='brief-help';
    node('summary',help,'采样说明与下载');
    const line=node('p',help,notes[s]+'　');
    const link=node('a',line,'下载逐笔撮合 CSV');
    link.href='../data/channel-history/'+s+'.csv';link.download=s+'.csv';
  }
}
function book(host){
  let disposed=false;
  host.className='amm';host.textContent='正在载入订单簿成交…';
  read('channel-history/fills').then(rows=>{
    if(disposed)return;
    host.replaceChildren();
    const wrap=node('div',host,'');wrap.className='table-wrap';
    const table=node('table',wrap,'');table.className='book-table';
    const head=table.createTHead().insertRow();
    for(const h of ['时间 UTC','价格 USDC','数量 HYPE','成交编号','交易哈希'])node('th',head,h);
    const body=table.createTBody();
    const more=node('button',host,'加载更多');
    let offset=0;
    function append(n){
      for(const [ms,id,hash,px,sz] of rows.slice(offset,offset+n)){
        const r=body.insertRow();
        for(const val of [new Date(ms).toISOString().replace('T',' ').slice(0,-1),px,sz,id])r.insertCell().textContent=val;
        const a=node('a',r.insertCell(),short(hash));a.href='https://app.hyperliquid.xyz/explorer/tx/'+hash;a.target='_blank';a.rel='noreferrer';
      }
      offset+=n;more.hidden=offset>=rows.length;
    }
    append(5);more.onclick=()=>append(20);
  }).catch(()=>{if(!disposed)host.textContent='订单簿明细读取失败，可下载 CSV 核查。';});
  return ()=>{disposed=true;};
}
export async function initPoolWorkspace(){
  const [entries,{stats,patch}]=await Promise.all([catalog(),read('channel-history/summary')]);
  const list=[];
  for(const [symbol,p] of entries){
    const w=p.fourWeek;
    if(w?.start===windowUTC.start&&w.end===windowUTC.end&&w.byKind[p.kind]){
      stats[symbol]={...w.byKind[p.kind],cap:stats[symbol]?.cap??null};
    }
  }
  for(const [s,a] of Object.entries(stats)){
    const p={...entries.get(s),...patch[s]};
    if(!p.chain||!['direct','linked','book'].includes(p.kind))continue;
    if(patch[s]&&notes[s]){
      p.scope=notes[s]+' 原图解和数据包保留初次研究窗口。';
      p.sampleFile='../data/channel-history/'+s+'.csv';
    }
    const group=p.kind==='direct'?(a.weeks.every(Boolean)&&a.last>='2026-12-20'?'steady':'other'):p.kind;
    list.push({s,a,p,group,cap:a.cap});
  }
  const sort=el('chain-sort'),body=el('chain-rows'),detail=el('chain-detail');
  let selected='',release,filter='all';
  function mark(){
    for(const a of body.querySelectorAll('a'))a.setAttribute('aria-expanded',String(a.dataset.symbol===selected));
  }
  function hide(){
    release?.();release=null;selected='';detail.hidden=true;
    el('chain-trades').replaceChildren();mark();
  }
  const filters=el('channel-filters');filters.replaceChildren();
  for(const [key,label] of Object.entries(groups)){
    const b=node('button',filters,label+' '+list.filter(r=>key==='all'||r.group===key).length);
    b.dataset.group=key;
    b.onclick=()=>{
      if(filter===key)return;
      filter=key;hide();history.replaceState(null,'','#buybacks');render();
    };
  }
  function render(){
    for(const b of filters.children)b.setAttribute('aria-pressed',String(b.dataset.group===filter));
    const score=r=>sort.value==='cap'?r.cap??-1:r.a[sort.value];
    const ordered=list.filter(r=>filter==='all'||r.group===filter).sort((x,y)=>(sort.value==='symbol'?0:score(y)-score(x))||x.s.localeCompare(y.s));
    el('chain-count').textContent=ordered.length+' 个代币';
    el('channel-note').textContent=hints[filter];
    body.replaceChildren();
    for(const {s,a,p,group,cap} of ordered){
      const row=body.insertRow(),lead=row.insertCell(),link=node('a',lead,s+' ›');
      link.href='#buybacks/'+s;link.dataset.symbol=s;link.setAttribute('aria-controls','chain-detail');
      link.onclick=e=>{
        if(e.ctrlKey||e.metaKey||e.shiftKey)return;
        if(selected===s){e.preventDefault();el('chain-close').click();}
      };
      if(cap>0)node('small',lead,format.format(cap));
      if(!a.buys){
        const none=row.insertCell();none.colSpan=4;none.className='no-observations';
        none.textContent='本期未见记录';
      }else{
        const count=row.insertCell();count.textContent=a.buys.toLocaleString('en-US');
        if(s==='RAY'||s==='HYPE')node('small',count,s==='RAY'?'抽样合并':'覆盖待核');
        row.insertCell().textContent=a.days+' / 28';
        if(group==='book'){
          const book=row.insertCell();book.colSpan=2;book.className='no-observations';book.textContent='订单簿无池';
        }else{
          row.insertCell().textContent=a.pools;
          row.insertCell().textContent=pct(a);
        }
      }
      const type=row.insertCell();type.textContent=groups[group];
      node('small',type,p.chain);
      if(p.kind==='direct'&&p.fourWeek?.byKind?.linked?.buys)node('small',type,'另有关联 '+p.fourWeek.byKind.linked.buys+' 笔');
      row.insertCell().textContent=a.last;
    }
    mark();
  }
  function show(s){
    if(s===selected)return;
    hide();
    const item=list.find(r=>r.s===s);
    if(!item)return;
    if(filter!=='all'&&filter!==item.group){filter='all';render();}
    selected=s;detail.hidden=false;
    el('chain-title').textContent=s+' · 回购计划与执行';
    summary(s,item.a,item.p);
    const host=el('chain-trades');
    const flow=el('channel-flow');
    if(item.group==='book'){
      drawChannel(flow,item.p);
      release=book(host);
    }else{
      release=mountBuybacks(host,item.p,{...windowUTC,latest:true,initialKind:item.p.kind,screenWindow:item.a.buys>0,
        onPath:state=>{
          const split=item.p.fourWeek?.byKind;
          if(split?.[state.kind])summary(s,split[state.kind],item.p,state.kind);
          drawChannel(flow,item.p,state);
        },
        onTrade:state=>transactionFlow(flow,item.p,state),
        onPathStatus:message=>{flow.textContent=message;}
      });
    }
    mark();detail.scrollIntoView({block:'start'});
  }
  el('chain-close').onclick=()=>{
    const s=selected;hide();history.replaceState(null,'','#buybacks');
    body.querySelector('[data-symbol="'+s+'"]')?.focus();
  };
  sort.onchange=render;
  render();
  el('chain-error').hidden=true;el('chain-ready').hidden=false;
  return {show,current:()=>selected};
}
