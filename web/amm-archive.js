import {mountBuybacks} from './amm-view.js';

// Keep the valuation roster and its verified market quotes independent of historical evidence.
export function mountArchive(entries, projects, state, hideDetail) {
  const tickers=new Set(projects.map(p=>p.ticker));
  const directory=new Map([...entries].filter(([symbol])=>!tickers.has(symbol)));
  const host=document.getElementById('pool-research');
  if(!host || !directory.size)return;
  const chooser=host.querySelector('select'), panel=host.querySelector('#archive-panel');
  const body=host.querySelector('#archive-buybacks'), close=host.querySelector('#archive-close');
  const categories=['协议直接买入','第三方关联成交','路径待核或无池级成交'];
  const groups=categories.map(label=>Object.assign(document.createElement('optgroup'),{label}));
  for(const [symbol,p] of [...directory].sort(([a],[b])=>a.localeCompare(b))){
    const k=p.counts?.direct?0:p.counts?.linked?1:2;
    groups[k].append(new Option(symbol+' · '+p.name+' · '+p.chain,symbol));
  }
  chooser.replaceChildren(new Option('查看其他项目与历史样本…',''),...groups.filter(g=>g.childElementCount));
  host.querySelector('#archive-count').textContent=directory.size+' 个补充项目 · 与估值名单分开';
  host.hidden=false;
  let selected, release, dates;
  function hide(){
    if(!selected)return;
    release?.();
    selected=release=null;
    body.replaceChildren();
    panel.hidden=close.hidden=true;
    chooser.value='';
  }
  function draw(latest){
    release?.();
    const {start,end}=state;
    dates=[start,end];
    release=mountBuybacks(body,directory.get(selected),{start,end,latest});
  }
  function open(symbol){
    if(!directory.has(symbol))return false;
    if(selected===symbol)return true;
    hideDetail();
    selected=chooser.value=symbol;
    panel.hidden=close.hidden=false;
    host.querySelector('#archive-title').textContent=symbol+' · 回购计划与执行';
    history.replaceState(history.state,'','#buybacks/'+symbol);
    draw(true);
    host.scrollIntoView({block:'start'});
    return true;
  }
  close.onclick=()=>{
    hide();
    history.replaceState(history.state,'','#buybacks');
    chooser.focus({preventScroll:true});
  };
  chooser.onchange=()=>chooser.value?open(chooser.value):close.click();
  return {open,hide,rangeChanged(){
    if(selected && (state.start!==dates[0]||state.end!==dates[1]))draw(false);
  }};
}
