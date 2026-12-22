import {DAY,clock,dateOf,atDay,short,loadRange,summarize,shiftPeriod} from './amm-data.js';
import {scatter} from './amm-chart.js';
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=x=>x==null?'—':(Math.abs(x)>0&&Math.abs(x)<1e-8||Math.abs(x)>=1e12)?Number(x).toExponential(4):Number(x).toLocaleString('en-US',{maximumFractionDigits:Math.abs(x)>=1e4?2:Math.abs(x)<1?9:5});
const pct=x=>Number.isFinite(x)?`${x>0?'+':''}${(Math.abs(x)>=1e6||Math.abs(x)>0&&Math.abs(x)<1e-5)?x.toExponential(4):x.toFixed(5)}%`:'—';
const anchor=(url,text)=>url&&/^(https:\/\/|\.\.\/(?:research|data\/amm-checks)\/)/.test(url)?`<a href="${esc(url)}" rel="noreferrer" target="_blank">${esc(text)} ↗</a>`:'';
const tags={direct:'协议直接买入',linked:'第三方关联成交',unknown:'归因待核',book:'订单簿',disclosure:'仅有披露',index:'成交索引',transfer:'转账记录',burn:'销毁记录',test:'测试订单'};
const poolName=p=>`${p.input} → ${p.output} · ${short(p.poolId||p.address)}`;
const quantities=m=>[...m].map(([k,v])=>`${fmt(v)} ${esc(k)}`).join('<br>')||'—';
const dataDay=t=>atDay(dateOf(t));
function overview(p) {
  const has=p.months.length;
  const links=(p.actors||[]).map(a=>anchor(a.url,a.label)).concat((p.excluded||[]).map(s=>anchor(s.url,`${s.label} · ${short(s.id)}`)));
  for(const c of p.channels||[])links.push(anchor(c.guide,c.name+'图解'),anchor(c.chart,c.name+'散点'));
  if(p.example&&!(p.actors||[]).some(a=>a.url===p.example))links.push(anchor(p.example,p.exampleId?`核验样本 ${short(p.exampleId)}`:'核查入口'));
  if(p.sampleFile)links.unshift(`<a href="${esc(p.sampleFile)}" download>下载核验样本 CSV</a>`);
  return `<div class="amm-overview">
    <div class="amm-line"><b>${esc(p.chain)}</b><span class="amm-status ${has&&p.counts.direct?'verified':''}">${p.byKind?'直接与第三方分列':has?tags[p.counts.direct?'direct':'linked']:esc(tags[p.kind]||'未纳入')}</span>
    <span>${has?`${dateOf(p.months[0].first)} – ${dateOf(p.months.at(-1).last)} · 样本首末日`:'未纳入池级统计'}</span>
    <span class="amm-source">${p.guide?anchor(p.guide,'回购图解')+'　'+anchor(p.chart,'逐池散点')+'　'+anchor(p.pack,'数据包')+'　':''}${p.pack===p.source?'':anchor(p.source,'证据与方法')}</span></div>
    <dl class="amm-flow"><div><dt>执行规则</dt><dd>${esc(p.rule)}</dd></div><div><dt>资金路径</dt><dd>${esc(p.path)}</dd></div><div><dt>收款与去向</dt><dd>${esc(p.destination)}</dd></div></dl>
    <div class="amm-scope"><strong>核查范围</strong>　${esc(p.scope)}　${links.join('　')}</div></div>`;
}
function proof(p,row,leg=null) {
  const evm=row.id.startsWith('0x');
  return `<div class="amm-proof"><div class="amm-line"><b>${clock(row.time)} UTC</b> · ${esc(p.chain)} · ${evm?'区块':'Slot'} ${row.block} · ${tags[row.kind]}</div>
    <div class="amm-hash">${evm?'交易哈希':'交易签名'}　${anchor(row.url,row.id)}</div>
    ${(leg?[leg]:row.legs).map(l=>{
      const x=p.pools[l.pool];
      return `<div class="amm-proof-leg">
      ${l.route?`<div><span>来源与去向</span><strong>${esc(p.routes[l.route].name)}</strong></div>`:''}
      <div><span>${evm?'日志':'指令'} ${esc(l.pos)}</span><strong>${esc(l.paid)} ${esc(l.input||x.input)} → ${esc(l.amount)} ${esc(x.output)}</strong></div>
      <div><span>${x.poolId?'池管理器':'池地址'}</span>${anchor(x.poolId?'https://etherscan.io/address/'+x.address:x.url,x.address)}</div>
      ${x.poolId?`<div><span>Pool ID</span>${anchor(x.url,x.poolId)}</div>`:''}
      ${x.program?`<div><span>交易程序</span>${anchor('https://solscan.io/account/'+x.program,x.program)}</div>`:''}
      ${(x.vaults||[]).map((v,i)=>`<div><span>池金库 ${i+1}</span>${anchor('https://solscan.io/account/'+v,v)}</div>`).join('')}
      <div><span>成交前 → 后</span><span>${l.move!=null?`${esc(l.before)} → ${esc(l.after)} ${esc(l.input||x.input)} / ${esc(x.output)}　<b>${pct(l.move)}</b>`:'未核到完整的池价变化'}</span></div></div>`;
    }).join('')}<details class="brief-help"><summary>归因依据</summary><p>${esc(row.label)} · ${esc(p.path)} ${esc(row.note)}</p></details></div>`;
}
function historyMarkup(p,stats,limit) {
  const visible=stats.trades.slice(0,limit);
  return `<div class="amm-line"><h3>逐笔成交</h3><span>最新在前 · 已展示 ${visible.length} / ${stats.trades.length} 笔</span></div>
    <div class="amm-headrow"><span>时间 UTC</span><span>池内支付</span><span>买到</span><span>即时涨幅</span><span>交易凭据</span></div>
    ${visible.map((row,i)=>{
      const l=row.legs[0],single=row.legs.length===1,x=p.pools[l.pool];
      return `<article class="amm-trade"><div class="amm-row">
        <button class="amm-open" data-proof="${i}" aria-expanded="false">${clock(row.time)}</button>
        <span data-label="池内支付">${single?fmt(l.paid)+' '+esc(l.input||x.input):row.legs.length+' 腿 · 展开查看'}</span>
        <span data-label="买到">${single?fmt(l.amount)+' '+esc(x.output):'分腿查看'}</span>
        <span data-label="即时涨幅" class="amm-up">${single?pct(l.move):'分腿查看'}</span>
        <span data-label="交易凭据">${anchor(row.url,short(row.id))}</span>
      </div><div class="amm-expanded" hidden></div></article>`;
    }).join('')}`;
}
export function mountBuybacks(host,p,period) {
  let disposed=false,revision=0,releaseChart=()=>{};
  const $=s=>host.querySelector(s);
  const dispose=()=>{disposed=true;revision++;releaseChart();};
  host.className='amm';
  if(!p){host.innerHTML='<div class="amm-empty">未载入该项目的核查资料，请重载页面。</div>';return dispose;}
  if(period.wallet && p.symbol==='LINK' && !p.months.length){
    host.innerHTML=overview({...p,rule:'按成交日核对同一交易中的 USDC 付款与 LINK 到账。',
      path:'竞拍合约 0x8f3b…bc70 买入 LINK，经 0x5680…171d 汇入战略储备。',
      scope:'按收据核对实际支付和后续入库。钱包买入与储备转账分别统计。'});
    host.insertAdjacentHTML('beforeend','<div class="amm-empty">已核实钱包成交。尚未逐笔定位交易池，暂缺池内价格变化。</div>');
    return dispose;
  }
  host.innerHTML=period.onPath
    ? `<details class="brief-help amm-method"><summary>规则、采样与证据</summary>${overview(p)}</details>`
    : overview(p);
  if(!p.months.length){
    if(period.missingReason){
      host.insertAdjacentHTML('beforeend',`<div class="amm-empty"><h3>本期回购率为何留空</h3><p>${esc(period.missingReason)}</p></div>`);
      return dispose;
    }
    host.insertAdjacentHTML('beforeend',`<div class="amm-empty"><h3>尚无符合条件的 AMM 回购证据</h3>
      <p>当前材料无法同时确认协议买方、具体池和逐笔资金方向。池数、交易数和即时涨幅均未统计。</p>
      <a href="#buybacks/SKY">查看 SKY 已核实的池内回购 →</a></div>`);
    return dispose;
  }
  const global=[atDay(period.start),atDay(period.end)];
  let rows=[],kind=p.counts.direct?'direct':'linked',filter=-1,route='',limit=5,stats;
  if(p.byKind){
    const order=Object.keys(p.byKind).sort((a,b)=>p.byKind[b].last-p.byKind[a].last);
    kind=period.initialKind||(!period.latest && order.find(k=>dataDay(p.byKind[k].last)>=global[0]&&dataDay(p.byKind[k].first)<=global[1]))||order[0];
  }
  const markers=(p.changes||[]).map(m=>({...m,ts:Date.parse(m.time)/1000})).filter(m=>Number.isFinite(m.ts));
  let first,last,spans;
  function setBounds(){
    const bounds=p.byKind?.[kind];
    first=dataDay(bounds?.first??p.months[0].first);
    last=dataDay(bounds?.last??p.months.at(-1).last);
    const lastFill=last;
    // Keep the recent presets anchored to trades. All history also includes later rule changes.
    if(!p.byKind || Object.keys(p.byKind).length===1){
      for(const m of markers){
        first=Math.min(first,dataDay(m.ts));
        last=Math.max(last,dataDay(m.ts));
      }
    }
    spans={global,'7':[Math.max(first,lastFill-6*DAY),lastFill],'30':[Math.max(first,lastFill-29*DAY),lastFill],all:[first,last]};
  }
  setBounds();
  let [start,end]=period.latest&&!period.screenWindow?spans['30']:global;
  const options=p.pools.map((pool,i)=>`<option value="${i}">${esc(poolName(pool))}</option>`).join('');
  host.insertAdjacentHTML('beforeend',`<div class="amm-options">
    <div class="amm-line"><div class="amm-group" aria-label="归因口径">${['direct','linked'].filter(k=>p.counts[k]).map(k=>`<button data-kind="${k}">${tags[k]}</button>`).join('')}</div>
    <select class="amm-pool" aria-label="按池查看" ${p.pools.length===1?'hidden':''}><option value="-1">全部交易池 (${p.pools.length})</option>${options}</select>
    ${p.routes?`<select class="amm-route" aria-label="按资金来源和去向查看">
      <option value="">全部买入 · 含补池</option><option value="Burn">买后销毁 · 两种来源</option><option value="Build">买后补池 · 两种来源</option>
      ${Object.entries(p.routes).map(([id,r])=>`<option value="${esc(id)}">${esc(r.name)}</option>`).join('')}</select>`:''}
    </div>
    <div class="amm-line"><form class="amm-range"><span>池内窗口 · UTC</span><input type="date" aria-label="池内起始日" required><span>至</span><input type="date" aria-label="池内结束日" required><button>应用</button></form>
      <div class="amm-group"><button data-span="global">${period.latest?'筛选期':'跟随全页'}</button><button data-span="7">末 7 天</button><button data-span="30">末 30 天</button><button data-span="all">全部历史</button></div>
    </div>
    <div role="status" class="amm-message"></div>
  </div><div class="amm-body"></div>`);
  if(period.onPath){
    const guides=document.createElement('div');
    guides.className='amm-guides';
    guides.append($('.amm-method'));
    $('.amm-options').before(guides);
  }
  const inputs=host.querySelectorAll('.amm-range input');
  const status=$('.amm-message'),body=$('.amm-body');
  function controls(){
    inputs[0].value=dateOf(start);inputs[1].value=dateOf(end);
    for(const el of host.querySelectorAll('[data-span]')){
      const v=spans[el.dataset.span];
      el.setAttribute('aria-pressed',v[0]===start&&v[1]===end);
    }
    for(const el of host.querySelectorAll('[data-kind]'))el.setAttribute('aria-pressed',kind===el.dataset.kind);
    const menu=$('.amm-pool');
    if(p.byKind&&menu.dataset.poolKind!==kind){
      const indices=p.byKind[kind].pools;
      menu.innerHTML=`<option value="-1">全部交易池 (${indices.length})</option>`+indices.map(i=>`<option value="${i}">${esc(poolName(p.pools[i]))}</option>`).join('');
      menu.dataset.poolKind=kind;
    }
    menu.value=String(filter);
    if(p.routes)$('.amm-route').value=route;
  }
  async function update(a,b) {
    if(!Number.isFinite(a+b)||a>b||a<atDay('2009-01-01')||b>atDay('2100-01-01')){
      status.textContent='请检查日期，起始日须早于或等于结束日。';return;
    }
    period.onPathStatus?.('正在核对回购路径…');
    const current=++revision;
    const alive=()=>!disposed&&revision===current;
    releaseChart();start=a;end=b;limit=5;controls();
    for(const el of host.querySelectorAll('[data-kind],.amm-pool,.amm-route'))el.disabled=true;
    status.textContent='正在读取所选月份的链上证据…';body.setAttribute('aria-busy','true');
    try{
      const data=await loadRange(p,a,b,alive);
      if(!alive())return;
      for(const el of host.querySelectorAll('[data-kind],.amm-pool,.amm-route'))el.disabled=false;
      rows=data;status.textContent='';body.removeAttribute('aria-busy');draw();
    }catch(err){
      if(!alive())return;
      period.onPathStatus?.('本期路径数据未能载入。');
      body.removeAttribute('aria-busy');status.textContent='无法完整读取所选区间，未计算统计。';
      body.innerHTML='<button class="amm-retry">重新加载</button>';
      $('.amm-retry').onclick=()=>update(a,b);
      console.error(err);
    }
  }
  function shift(dx) {
    if(end-start>=last-first){update(first,last);return;}
    const [a,b]=shiftPeriod(start,end,dx,first,last);
    if(a!==start||b!==end)update(a,b);
  }
  function inspect(row,leg,target,jump){
    if(!period.onTrade)return;
    // Filtered chart rows contain only the displayed legs. Use the original decoded record.
    const whole=rows.find(r=>r.id===row.id&&r.kind===row.kind);
    if(!whole)return;
    const back=()=>{
      target.scrollIntoView({block:'center'});
      target.focus({preventScroll:true});
    };
    period.onTrade({row:whole,leg,jump,back,reset:draw});
  }
  function showRule(m){
    $('.amm-selection').innerHTML=`<div class="amm-proof"><b>${esc(clock(m.ts))} UTC</b>　${esc(m.label)}　${anchor(m.url,'查看变更依据')}</div>`;
  }
  function draw() {
    controls();releaseChart();releaseChart=()=>{};
    stats=summarize(rows,p,kind,filter,route);
    period.onPath?.({stats,kind,filter,start,end,choose:i=>{filter=i;limit=5;draw();}});
    const {trades,points,counts,legs,payments,outputs,median}=stats;
    const scoped=markers.filter(m=>(!m.kind||m.kind===kind)&&m.ts>=start&&m.ts<end+DAY);
    const note=p.routes?'按成交腿筛选。同笔可能同时销毁和补池，交易数合并时去重。金额只统计目标池内成交。':kind==='linked'?'数量仅为第三方关联腿，同笔可能结算多张订单，不计入协议直接买入。':'同笔多池按交易去重，池内数量只计换到目标币的成交腿。';
    const totals=m=>m.size>2?`<details class="amm-totals"><summary>${m.size} 种代币</summary>${quantities(m)}</details>`:quantities(m);
    const items=[['独立交易 / 成交腿',`${trades.length.toLocaleString()} / ${legs.toLocaleString()}`],['池内支付',totals(payments)],['池内买到',totals(outputs)],['按腿涨幅中位数',pct(median)]];
    if(!points.length)items.pop();
    const poolTable=[...counts].sort((a,b)=>b[1].legs-a[1].legs).map(([i,c])=>{
      const x=p.pools[i];
      return `<div class="amm-pool-row"><div>${anchor(x.url,poolName(x))}</div><span>${c.tx.size} 笔 · ${c.legs} 腿</span><span>${quantities(c.payments)}</span><span>${fmt(c.amount)} ${esc(x.output)}</span><button data-only="${i}">只看此池</button></div>`;
    }).join('');
    const ruleRows=scoped.map((m,i)=>`<button data-change="${i}" title="${esc(m.label)}"><b>${i+1}</b> ${dateOf(m.ts)}　${esc(m.label)}</button>`).join('');
    body.innerHTML=`<details class="brief-help amm-sample"><summary>统计与读图说明</summary>
      <p>${note}</p><p>每个点代表一次池内兑换。涨幅按成交前后池价计算，不能直接当作收益率。仅有买入证据、缺少前后价格的记录仍计入笔数。</p>
      <p>点击散点查看${period.onTrade?'整笔路径':'凭据'}，左右拖动切换时段。用方向键可逐笔查看。</p></details>
      ${trades.length?`<dl class="amm-stats">${items.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>
        <details class="amm-pools"><summary>分池明细 · ${counts.size} 个池</summary>${poolTable}</details>`:
        `<div class="amm-empty">此窗口没有符合当前筛选的已核记录。证据可能不连续。<button id="amm-reset">查看全部已核样本</button></div>`}
      ${trades.length&&points.length?`<section class="amm-graph"><div class="amm-line"><h3>单笔池内即时涨幅</h3><span>${points.length.toLocaleString()} / ${legs.toLocaleString()} 腿有前后池价</span>
        <div class="amm-group"><button data-shift="-1" ${start<=first?'disabled':''}>← 更早</button><button data-shift="1" ${end>=last?'disabled':''}>更晚 →</button></div></div>

        <div class="amm-plot"><canvas tabindex="0" role="img" aria-label="横轴为 UTC 时间，纵轴为单笔池价涨幅百分比。左右方向键逐笔查看"></canvas><div class="amm-tip" hidden></div></div>
        <div class="amm-legend"><span>拖动切换时段 · 点选查看${period.onTrade?'整笔路径':'凭据'}</span></div></section>`:
        trades.length?'<p class="amm-scope">缺少前后池价，暂无涨幅图。</p>':''}
      ${ruleRows?`<div class="amm-markers"><strong>规则与执行变化</strong>${ruleRows}</div>`:''}
      <div class="amm-selection" aria-live="polite"></div><section class="amm-history"></section>`;
    if(period.onPath){
      const guides=$('.amm-guides'),prev=guides.querySelector('.amm-sample'),next=body.querySelector('.amm-sample');
      next.open=prev?.open||false;
      prev?.remove();guides.append(next);
    }
    const reset=$('#amm-reset');if(reset)reset.onclick=()=>{filter=-1;route='';update(first,last);};
    for(const button of body.querySelectorAll('[data-only]'))button.onclick=()=>{filter=Number(button.dataset.only);limit=5;draw();};
    for(const button of body.querySelectorAll('[data-shift]'))button.onclick=()=>shift(Number(button.dataset.shift)*(end-start+DAY));
    for(const button of body.querySelectorAll('[data-change]'))button.onclick=()=>showRule(scoped[button.dataset.change]);
    if(points.length)releaseChart=scatter($('.amm-plot'),{points,start,end,markers:scoped,linked:kind==='linked',
      pointText:p.routes?q=>{
        const l=q.leg,x=p.pools[l.pool],unit=l.input||x.input;
        return [clock(q.t)+' UTC',p.routes[l.route].name+' #'+l.pos,
          fmt(l.paid)+' '+unit+' → '+fmt(l.amount)+' '+x.output,
          fmt(l.before)+' → '+fmt(l.after)+' '+unit+' / '+x.output,pct(l.move),
          short(x.poolId||x.address),short(q.row.id)].join(' · ');
      }:undefined,
      onSelect:(q,jump)=>{
        const panel=$('.amm-selection');
        panel.innerHTML=proof(p,q.row,q.leg);
        const open=()=>inspect(q.row,q.leg,$('.amm-plot canvas'),true);
        if(period.onTrade){
          const btn=document.createElement('button');
          btn.textContent='查看整笔交易路径 ↑';btn.onclick=open;panel.prepend(btn);
          inspect(q.row,q.leg,$('.amm-plot canvas'),jump);
        }
      },onShift:shift,onMarker:showRule});
    history();
  }
  function history(){
    const list=$('.amm-history'),trades=stats.trades;
    if(!trades.length)return;
    list.innerHTML=historyMarkup(p,stats,limit)+(limit<trades.length?'<button class="amm-more">再加载 20 笔</button>':start>first?'<button class="amm-earlier">查看更早时段</button>':'<p class="amm-foot">当前筛选下的记录已全部展示</p>');
    for(const btn of list.querySelectorAll('[data-proof]'))btn.onclick=()=>{
      const area=btn.closest('article').querySelector('.amm-expanded');
      if(area.hidden){
        const row=trades[btn.dataset.proof];
        area.innerHTML=proof(p,row);
        if(period.onTrade){
          const view=document.createElement('button');
          view.textContent='查看整笔交易路径 ↑';
          view.onclick=()=>inspect(row,null,btn,true);
          area.prepend(view);
          inspect(row,null,btn,false);
        }
      }
      area.hidden=!area.hidden;btn.setAttribute('aria-expanded',String(!area.hidden));
    };
    if($('.amm-more'))$('.amm-more').onclick=()=>{limit+=20;history();};
    if($('.amm-earlier'))$('.amm-earlier').onclick=()=>{
      const prev=p.months.filter(m=>m.first<start).at(-1);
      const stop=prev?Math.min(start-DAY,dataDay(prev.last)):start-DAY;
      update(Math.max(first,stop-Math.max(29*DAY,end-start)),stop);
    };
  }
  $('.amm-range').onsubmit=e=>{e.preventDefault();update(...Array.from(inputs,i=>atDay(i.value)));};
  for(const b of host.querySelectorAll('[data-span]'))b.onclick=()=>update(...spans[b.dataset.span]);
  for(const b of host.querySelectorAll('[data-kind]'))b.onclick=()=>{
    if(kind===b.dataset.kind)return;
    const span=['all','7','30'].find(k=>spans[k][0]===start&&spans[k][1]===end);
    kind=b.dataset.kind;filter=-1;limit=5;setBounds();
    if(span||end<first||start>last)update(...spans[span||'30']);
    else draw();
  };
  if(p.routes)$('.amm-route').onchange=e=>{route=e.target.value;limit=5;draw();};
  $('.amm-pool').onchange=e=>{filter=Number(e.target.value);limit=5;draw();};
  update(start,end);
  return dispose;
}
