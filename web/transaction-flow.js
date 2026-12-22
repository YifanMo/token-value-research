import {clock,dateOf,short} from './amm-data.js';
import {put,link,address,poolActors,actors} from './channel-flow.js';

const cache=new Map();
async function evidence(symbol,row,project) {
  const month=dateOf(row.time).slice(0,7);
  if(project?.receiptFiles){
    const version=project.proofMonths?.[month];
    if(!version)throw Error('missing proof month');
    const path='../data/amm-buybacks/'+encodeURIComponent(symbol)+'/proofs/'+month+'.json?v='+version;
    if(!cache.has(path)){
      cache.set(path,fetch(path).then(r=>{if(!r.ok)throw Error('missing receipt');return r.json();})
        .catch(e=>{cache.delete(path);throw e;}));
      if(cache.size>10)cache.delete(cache.keys().next().value);
    }
    const result=(await cache.get(path))[row.id];
    if(!result?.transfers?.length)throw Error('missing transaction');
    return result;
  }
  const key=symbol+'-'+dateOf(row.time).slice(0,7);
  if(!cache.has(key)){
    const file=fetch('../data/channel-history/paths/'+encodeURIComponent(key)+'.json',{cache:'no-cache'})
      .then(r=>{if(!r.ok)throw Error('missing receipt');return r.json();})
      .catch(e=>{cache.delete(key);throw e;});
    cache.set(key,file);
    if(cache.size>10)cache.delete(cache.keys().next().value);
  }
  const data=await cache.get(key);
  return data.groups?data.groups[data.lookup[row.id]]:data[row.id];
}
const mints={
  So11111111111111111111111111111111111111112:'WSOL',
  '4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R':'RAY',
  EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v:'USDC',
  Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB:'USDT',
  mSoLzYCxHdYgdzU16g5QSh3i5K3z3KZK7ytfqcJm7So:'mSOL'
};
const roleNames={sender:'发起地址',bidder:'竞拍者',auction:'拍卖合约',peer:'对手方',beneficiary:'受益方',entry:'交易入口',signer:'签名人',router:'路由程序',executor:'执行者',buyer:'买方',payer:'付款方',receiver:'收款方',recipient:'收款方',fire:'Firepit'};
const amount=(n,unit)=>String(n).replace(/(\.\d*?[1-9])0+$|\.0+$/,'$1')+' '+unit;
function token(x){return mints[x]|| (x.length>30?short(x):x);}
function explorer(p,id){
  if(p.chain==='Solana')return 'https://solscan.io/account/'+id;
  const tx=p.pools.find(x=>/\/address\//.test(x.url))?.url||p.actors?.find(x=>/\/address\//.test(x.url))?.url;
  return tx?tx.split('/address/')[0]+'/address/'+id:'';
}
function button(host,name,action){
  const b=put(host,'button','',name);b.type='button';b.onclick=action;
}
function render(box,p,row,leg,ev,failed){
  const ray=p.symbol==='RAY'&&ev,uni=p.symbol==='UNI'&&ev;
  const map=actors(p),known=new Map([...map.values()].map(a=>[a.address,a.label]));
  const actor=(label,id)=>({label,address:id,url:explorer(p,id)});
  const ids=new Map();
  function register(a){ids.set(a.address,a);return a;}
  const roles=put(box,'div','tx-roles');
  const grouped=new Map();
  for(const [key,role] of Object.entries(roleNames)){
    if(!ev?.[key])continue;
    for(const id of [].concat(ev[key]))grouped.set(id,[...(grouped.get(id)||[]),role]);
  }
  for(const [id,labels] of grouped){
    const item=put(roles,'div','tx-role');
    const label=labels.join(' / ');
    put(item,'small','cf-caption',label+(known.get(id)&&!labels.includes(known.get(id))?' · '+known.get(id):''));
    address(item,register(actor(label,id)));
  }
  const note=failed?'补充回执读取失败，仅展示已核池内成交。':
    ev?.transfers?'下方转账按回执日志排序，展示已核对的目标币和付款币。'+row.note:
    ray?'按路由指令顺序排列。相邻两跳的中间账户和金额已核对。':
    uni?'各池按日志顺序列出，买入可并列发生。下方另列同笔的其他兑换与 UNI 转账，池内买入量不一定等于最终交币量。':
    '仅展示同笔交易已核实的地址和池内成交。中间调用及额外转账未完整还原。';
  if(failed||(!ray&&!uni))put(box,'p','cf-caption',note);
  else{
    const guide=put(box,'details','brief-help');
    put(guide,'summary','','单笔路径说明');
    put(guide,'p','cf-caption',note);
  }
  const path=put(box,'div','tx-steps');
  function step(pos,pool,payment,output,selected,program){
    const line=put(path,'div','tx-step'+(selected?' tx-focus':''));
    put(line,'span','tx-pos',pos+(selected?' · 选中':''));
    put(line,'strong','tx-pay',payment);
    const node=put(line,'div','tx-pool');
    for(const a of poolActors(p,pool,map)){
      if(pool.poolId)put(node,'small','cf-caption',a.label);
      address(node,register(a));
    }
    if(program){
      const a=register(actor('交易程序',program));
      link(node,a.url,'程序 '+short(program)).title=program;
    }
    put(line,'strong','tx-out',output);
  }
  const transfers=ev?.transfers?[...ev.transfers]:[];
  if(ray){
    ray.hops.forEach((hop,i)=>{
      const [src,dst]=hop.transfers;
      const label=x=>{
        register(actor('代币 Mint',x[4]));
        return amount(x[3],token(x[4]));
      };
      step('第 '+(i+1)+' 跳 · CPI '+hop.pos,{address:hop.pool,url:explorer(p,hop.pool)},label(src),label(dst),
        !!leg&&i===ray.hops.length-1,hop.program);
      transfers.push(src,dst);
    });
    const recv=ray.hops.at(-1).transfers[1];
    const end=put(box,'div','tx-end');
    put(end,'strong','',amount(recv[3],'RAY')+' 到账');
    address(end,register(actor('RAY 收款账户',recv[2])));
  }else{
    for(const l of row.legs){
      const x=p.pools[l.pool];
      step(/^\d+$/.test(l.pos)?'日志 '+l.pos:l.pos,x,amount(l.paid,l.input||x.input),amount(l.amount,x.output),l===leg,x.program);
    }
    if(uni){
      const extras=uni.ledger.filter(([i,from,to,,unit])=>unit==='UNI'&&i<uni.burn&&
        (from===uni.payer||to===uni.payer&&!p.pools.some(x=>x.address===from)));
      const manager='0x000000000004444c5dc75cb358380d2e3de08a90';
      const wrapper='0xe8e1f50392bd61d0f8f48e8e7af51d3b8a52090a';
      if(extras.length){
        put(box,'p','cf-caption','交币前的其他 UNI 收支 · 解包到账与 fwUNI 成交对应，不重复加总');
        for(const [i,from,to,qty] of extras){
          const incoming=to===uni.payer,id=incoming?from:to;
          const title=id===manager?'V4 池管理器':id===wrapper?'fwUNI 解包':'交易对手';
          const line=put(box,'div','tx-extra');
          put(line,'span','cf-caption','日志 '+i+' · '+title);
          address(line,register(actor(title,id)));
          put(line,'strong','', (incoming?'转入 ':'转出 ')+amount(qty,'UNI'));
        }
      }
      put(box,'p','cf-caption','交币前付款人净流入 '+amount(uni.net,'UNI')+' · 按本笔 UNI 转账计算，不含交币后收支');
      const end=put(box,'div','tx-end');
      put(end,'span','','Firepit 兑换 #'+uni.release+' · 交币日志 '+uni.burn+' · 兑换日志 '+uni.log);
      put(end,'strong','',amount(uni.amount,'UNI')+' → 销毁地址');
      address(end,register(actor('销毁地址',uni.dead)));
      transfers.push(...uni.ledger);
      if(uni.v4.length){
        const panel=put(box,'details','tx-ledger');
        put(panel,'summary','','同笔 V4 兑换 '+uni.v4.length+' 条 · 未归因到回购');
        put(panel,'p','cf-caption','此处按链上 Swap 日志列出池 ID 和原始有符号数量。可能包含其他币对，不计入上方买入。');
        address(panel,register(actor('V4 池管理器',manager)));
        for(const [pos,id,sender,d0,d1] of uni.v4){
          const line=put(panel,'div','tx-extra');
          put(line,'span','','日志 '+pos);
          const pool={label:'Pool ID',address:id,url:'https://app.uniswap.org/explore/pools/ethereum/'+id};
          address(line,register(pool));
          put(line,'span','','Δ0 '+d0+' · Δ1 '+d1);
        }
      }
      if(uni.other.length){
        const other=put(box,'details','tx-ledger');
        put(other,'summary','','同笔其他兑换 '+uni.other.length+' 笔 · 未计入关联买入');
        for(const [i,index,buy,cost,qty] of uni.other){
          const x=p.pools[index],a=amount(cost,x.input),b=amount(qty,x.output);
          stepOther(other,'日志 '+i,x,buy?a:b,buy?b:a);
        }
      }
    }
  }
  function stepOther(parent,pos,x,a,b){
    const line=put(parent,'div','tx-end');put(line,'span','',pos);
    address(line,register(actor('其他兑换池',x.address)));
    put(line,'span','',a+' → '+b);
  }
  if(transfers.length){
    const ledger=put(box,'details','tx-ledger');
    put(ledger,'summary','',ray||ev?.transfers?'逐笔代币转账 · '+transfers.length+' 条':'UNI、fwUNI 与匹配到的对价转账 · '+transfers.length+' 条');
    for(const [pos,from,to,qty,unit] of transfers){
      const line=put(ledger,'div','tx-transfer');
      put(line,'span','cf-caption',(ray?'指令 '+ray.outer+' / 内部 ':'日志 ')+pos);
      for(const [i,id] of [from,to].entries()){
        if(i)put(line,'span','tx-arrow','→');
        const a=ids.get(id)||register(actor(known.get(id)||'转账账户',id));
        link(line,a.url,short(id)).title=id;
      }
      put(line,'strong','',amount(qty,token(unit)));
    }
  }
  const details=put(box,'details','cf-details');
  put(details,'summary','','查看本笔完整地址');
  for(const a of ids.values()){
    const line=put(details,'div','');put(line,'span','',a.label);link(line,a.url,a.address);
  }
}
export async function transactionFlow(host,p,{row,leg,back,reset,jump}){
  const root=document.createElement('section');
  root.dataset.tx=row.id;
  host.replaceChildren(root);
  const head=put(root,'div','cf-head');
  put(head,'h3','',p.symbol+' · 单笔回购路径');
  link(head,row.url,short(row.id)).title=row.id;
  button(head,'返回区间路径',reset);
  button(head,leg?'回到散点':'回到成交',back);
  put(root,'p','cf-caption',clock(row.time)+' UTC · '+p.chain+' · '+(row.kind==='linked'?'关联买入':'直接买入')+' · '+row.legs.length+' 条目标池成交');
  const box=put(root,'div','tx-body','正在核对本笔转账…');
  if(jump)host.scrollIntoView({block:'start'});
  let ev,failed=false;
  try{ev=await evidence(p.symbol,row,p);}catch{failed=true;}
  if(root.parentNode!==host)return;
  box.replaceChildren();
  render(box,p,row,leg,ev,failed);
}
