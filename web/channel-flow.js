import {dateOf,short} from './amm-data.js';

// Named roles keep implementation contracts and reference tokens out of the payment path.
// Each array groups alternative actors at the same stage. A null denotes the traded pool.
const recipes={
 SKY:['任务合约','分配器','执行合约',null,'治理代理'],
 RAY:['收集人','Raydium 路由',null,'RAY 收款账户'],
 UNI:['第三方采购',null,'付款人收币或解包','Firepit','销毁地址'],
 JUP:['Jupiter 路由',null,'收款代币账户'],
 PUMP:[['关联买方 1','关联买方 2'],'Jupiter 路由',null,'原钱包收币'],
 AAVE:['Collector','Steward','CoW 结算',null,'Collector'],
 AVNT:['领取合约','付款钱包','授权入口','0x 路由',null,'销毁地址'],
 AJNA:['第三方竞拍',null,'竞拍者','借贷池收币'],
 ARROWFARM:['执行器',null,'同笔销毁'],
 COW:[['费用钱包','回购钱包'],'CoW 结算',null,'收款钱包'],
 DNA:['支付和销毁',null,'支付和销毁'],
 EKUBO:['费用回购','分时扩展',null,'治理代理'],
 ELCAS:[['旧执行合约','V3 执行合约'],null,'ELCAS 收币地址'],
 ETHFI:[['买入代理','多签买方'],'CoW 求解器',null,'原买方收币'],
 FAZE:['付款合约','适配器',null,'收币地址'],
 FLUID:['回购代理','DSA 聚合器',null,'回购代理'],
 FWA:[['V1 代币与执行','V2 回购','主费用','周奖励'],null,'销毁或奖励'],
 GNO:['运营多签','条件订单','结算',null,'运营多签'],
 GONE:['金库','路由',null,'金库',['挖矿接收','质押接收']],
 HEDGE:['拨款模块','执行合约',null,'多签'],
 INV:['竞拍者',null,'DBR 拍卖'],
 LDO:['增长委员会','CoW 结算',null,'增长委员会','国库'],
 MKR:['盈余账户','执行合约',null,'回池做市','LP 接收方'],
 MNDE:['签名付款钱包','路由选池',null,'MNDE 收款账户'],
 MOR:['社区多签','CoW 结算',null,'社区多签'],
 OGN:[['协议分账','运营账户分期单'],'CoW 结算',null,'奖励合约'],
 OHM:['竞拍者',null,'收付合约','协议收购'],
 OLY:['启动合约','付款与销毁',null,'付款与销毁'],
 OVER:['交易入口','付款合约',null,'收款地址'],
 PACKD:['收费钱包',null,'收费钱包'],
 PENDLE:['回购代理','路由拆单',null,'代理或其他收款人'],
 PSTR:['执行合约','路由',null,'执行合约'],
 REZ:[['公告钱包','其他付款方'],'ETHFlow','CoW 结算',null,'付款方收币'],
 RSR:['竞拍者',null,'收入交易器','质押合约'],
 SDEX:[['旧执行合约','新执行合约'],null,'质押收款'],
 SHIB:['外部平台付款','路由',null,'销毁与分红'],
 SUSHI:[['运营多签','旧 SushiMaker','Kashi 费用转换'],null,'收款合约'],
 SWELL:['竞拍者',null,'收款地址'],
 TORUS:['买入合约',null,'买入合约','销毁或补池'],
 USOCKS:['代币与付款','市场路由',null,'代币与付款'],
 YFI:['第三方采购',null,'收款多签']
};
const stages={
 SKY:['任务合约','分配额度','执行回购','Uniswap V2 流动性池','收币账户'],
 UNI:['执行者','交易池','收币','兑换合约','交币去向'],
 RAY:['签名账户','路由程序','流动性池账户','收币账户'],
 HYPE:['挂单买方','现货订单簿','成交后'],
 OLY:['读取池键','执行回购','Uniswap V4 共享池','收币并销毁']
};
const names={任务合约:'FlapJob',分配器:'Splitter',治理代理:'治理代理',收集人:'手续费收集人',启动合约:'池配置来源'};
function recipe(p,kind){
  if(p.researchPaths?.[kind])return p.researchPaths[kind];
  if(p.symbol==='LINK')return kind==='direct'?['旧执行器','中转池',null,'中间合约']:['第三方采购',null,'拍卖合约','中间合约','战略储备'];
  if(recipes[p.symbol])return recipes[p.symbol];
  const has=label=>p.actors.some(a=>a.label===label);
  if(has('收费与回买'))return ['收费与回买',null,'接收地址'];
  if(has('付款与销毁'))return ['付款与销毁',null,'付款与销毁'];
  if(has('回购代理')&&has('路由'))return ['回购代理','路由',null,'回购代理'];
  return ['入口待核',null,'去向待核'];
}
const etherscan=address=>'https://etherscan.io/address/'+address;
function actors(p){
  const map=new Map((p.actors||[]).map(a=>[a.label,a]));
  function add(label,address,url){map.set(label,{label,address,url});}
  if(p.symbol==='SKY'){
    const job='0xe564c4e237f4d7e0130fdff6ecc8a5e931c51494';
    add('任务合约',job,etherscan(job)+'#code');
  }
  if(p.symbol==='RAY'){
    const router='routeUGWgWzqBWFcrCfv8tritsqukccJPu3q5GPP3xS';
    add('Raydium 路由',router,'https://solscan.io/account/'+router);
  }
  if(p.symbol==='UNI'){
    const dead='0x000000000000000000000000000000000000dead';
    add('销毁地址',dead,etherscan(dead));
  }
  if(p.symbol==='HYPE'){
    const fund='0x'+'fe'.repeat(20);
    add('Assistance Fund',fund,'https://app.hyperliquid.xyz/explorer/address/'+fund);
  }
  return map;
}
function put(parent,tag,cls,text=''){
  const n=document.createElement(tag);n.className=cls;n.textContent=text;parent.append(n);return n;
}
function link(host,url,text){
  if(!/^https:\/\//.test(url))return put(host,'span','',text);
  const a=put(host,'a','',text+' ↗');a.href=url;a.target='_blank';a.rel='noreferrer';return a;
}
function address(host,a){
  const row=put(host,'div','cf-address');
  link(row,a.url,short(a.address)).title=a.address;
  const btn=put(row,'button','cf-copy','复制');btn.type='button';
  btn.setAttribute('aria-label','复制'+a.label+'地址');
  btn.onclick=async()=>{
    try{await navigator.clipboard.writeText(a.address);btn.textContent='已复制';}
    catch{row.replaceChildren();put(row,'code','',a.address);}
    setTimeout(()=>{btn.textContent='复制';},1600);
  };
}
function poolActors(p,pool,map){
  const shared=!!pool.poolId;
  const manager=[...map.values()].find(a=>a.address===pool.address);
  const explorer=manager?.url||({Ethereum:'https://etherscan.io/address/',Base:'https://basescan.org/address/','Gnosis Chain':'https://gnosisscan.io/address/'}[p.chain]||'')+pool.address;
  const items=[{label:shared?'池管理合约':p.chain==='Solana'?'池账户':'交易池',address:pool.address,url:shared?explorer:pool.url}];
  if(shared)items.push({label:'Pool ID',address:pool.poolId,url:pool.url});
  return items;
}
export function drawChannel(host,p,state){
  host.replaceChildren();
  const map=actors(p),book=p.kind==='book';
  const {stats,filter=-1,kind=p.kind}=state||{};
  const pools=stats?[...stats.counts].sort((a,b)=>b[1].tx.size-a[1].tx.size||a[0]-b[0]):[];
  const idx=filter>=0?filter:pools[0]?.[0];
  const pool=p.pools[idx];
  const path=book?['Assistance Fund','HyperCore 现货','基金持有 HYPE']:recipe(p,kind);
  const head=put(host,'div','cf-head');
  put(head,'h3','',p.symbol+' 回购路径');
  put(head,'span','cf-caption',book?'订单簿成交 · 无 AMM 池':(kind==='linked'?'第三方关联成交':'协议直接买入')+' · '+dateOf(state.start)+' 至 '+dateOf(state.end)+' UTC');
  const track=put(host,'ol','cf-track');
  const pivot=book?1:path.indexOf(null);
  const addresses=new Map();
  path.forEach((part,i)=>{
    const focus=i===pivot;
    const list=part===null?[]:[].concat(part);
    const stage=put(track,'li','cf-node'+(focus?' cf-pool':i>pivot?' cf-receive':''));
    const label=stages[p.symbol]?.[i]??(focus?(book?'订单簿':pool?.poolId?'共享合约池':p.chain==='Solana'?'流动性池账户':'流动性池'):i===0?(p.symbol==='SKY'?'任务入口':p.symbol==='OLY'?'读取池键':'起点'):i<pivot?'执行路径':i===path.length-1?'去向':'交付');
    put(stage,'small','cf-label',String(i+1).padStart(2,'0')+'  '+label);
    if(focus){
      put(stage,'strong','',book?'HYPE / USDC':pool?[pool.input,pool.output].join(' → '):'本期未见成交');
      if(book)put(stage,'span','cf-caption','HyperCore · @107');
      if(pool)for(const a of poolActors(p,pool,map)){
        if(pool.poolId)put(stage,'small','cf-caption',a.label);
        address(stage,a);addresses.set(a.address,a);
      }
    }else for(const key of list){
      const a=map.get(key);
      put(stage,'strong','',p.symbol==='SKY'&&key==='执行合约'?'Flapper':names[key]||key);
      if(a?.address){address(stage,a);addresses.set(a.address,a);}
    }
  });
  const footer=put(host,'div','cf-foot');
  if(pool){
    const count=stats.counts.get(idx)?.tx.size||0;
    put(footer,'span','',filter>=0?'所选池 · '+count+' 笔':pools.length+' 个池 · 图示主池参与 '+count+' / '+stats.trades.length+' 笔');
    if(p.pools.length>1){
      const select=put(footer,'select','');select.setAttribute('aria-label','切换路径中的交易池');
      const eligible=p.byKind?.[kind]?.pools||p.pools.map((_,i)=>i);
      select.add(new Option('全部池 · 图示主池','-1'));
      for(const i of eligible){
        const q=p.pools[i];select.add(new Option(q.input+' / '+q.output+' · '+short(q.poolId||q.address),String(i)));
      }
      select.value=String(filter);select.onchange=()=>state.choose(Number(select.value));
    }
    const example=p.symbol==='SKY'&&stats.trades.find(r=>r.id==='0x7c1a1b68122b6254e70f118b66bdedf75221ef0a7ba7cf9ad1cd843a624b9937');
    const trade=example||stats.trades.find(r=>r.legs.some(l=>l.pool===idx));
    if(trade)link(footer,trade.url,example?'查看示例交易 · 3,300 USDS → 71,485.54 SKY':'查看该池成交');
  }
  if(book)link(footer,p.example,'查看订单簿成交');
  const details=put(host,'details','cf-details');
  put(details,'summary','','查看完整地址');
  for(const a of addresses.values()){
    const row=put(details,'div','');put(row,'span','',a.label);link(row,a.url,a.address);
  }
  const hint=book?'USDC 挂单买入 HYPE，买方和收币方均为基金账户。':
    p.symbol==='SKY'?'以公开任务入口为例，任何钱包都能尝试触发。协议拨款，Flapper 在固定池买入，治理代理收币。':
    p.symbol==='UNI'?'付款人从池中买入后向 Firepit 交币兑换，也可使用库存。Firepit 不指定采购池。':
    '箭头表示主要业务环节，省略中转。并列地址代表不同入口或版本，单笔路径请核对成交凭据。';
  const guide=put(host,'details','brief-help');
  put(guide,'summary','','路径说明');
  put(guide,'p','cf-caption',hint);
}

export {put,link,address,poolActors,actors};
