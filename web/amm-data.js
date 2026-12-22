// All dates in this module are inclusive calendar days in UTC. Months load on demand.
export const DAY=86400;
export const dateOf=t=>new Date(t*1000).toISOString().slice(0,10);
export const atDay=date=>Date.parse(date+'T00:00:00Z')/1000;
export const clock=t=>new Date(t*1000).toISOString().slice(0,19).replace('T',' ');
export const short=s=>s?.length>20?s.slice(0,8)+'…'+s.slice(-6):s;
const dataRoot='../data/amm-buybacks/';
async function json(url) {
  const response=await fetch(url,{cache:'no-cache'});
  if(!response.ok) throw Error('证据文件读取失败 · HTTP '+response.status);
  return response.json();
}
export async function catalog() {
  const data=await json(dataRoot+'catalog.json');
  if(data.version!==1||!Array.isArray(data.projects)) throw Error('回购目录版本不匹配');
  return new Map(data.projects.map(p=>[p.symbol,p]));
}
export function monthsFor(p,start,end) {
  return p.months.filter(m=>m.first<end+DAY&&m.last>=start);
}
export function decode([time,id,block,kind,label,note,url,legs]) {
  return {time,id,block,kind,label,note,url:url||'https://etherscan.io/tx/'+id+'#eventlog',
    legs:legs.map(([pool,pos,paid,amount,move,before,after,input,route])=>({pool,pos,paid,amount,move,before,after,...(input?{input}:{}),...(route?{route}:{})}))};
}
const cache=new Map();
function month(p,m) {
  const url=m.supplement?'../data/channel-history/'+p.symbol+'-'+m.key+'.json?v='+m.version:dataRoot+encodeURIComponent(p.symbol)+'/'+m.key+'.json?v='+m.version;
  if(!cache.has(url)) {
    const promise=json(url).then(raw=>{
      if(raw.length!==m.n)throw Error('月份与目录笔数不一致');
      return raw.map(decode);
    }).catch(e=>{cache.delete(url);throw e;});
    cache.set(url,promise);
    if(cache.size>30)cache.delete(cache.keys().next().value);
  }
  return cache.get(url);
}
export async function loadRange(p,start,end,alive=()=>true) {
  const wanted=monthsFor(p,start,end),data=[];
  for(let i=0;i<wanted.length;i+=3) {
    if(!alive())return [];
    const rows=await Promise.all(wanted.slice(i,i+3).map(m=>month(p,m)));
    for(const list of rows)for(const row of list)if(row.time>=start&&row.time<end+DAY)data.push(row);
  }
  return data.reverse();
}
export function summarize(rows,p,kind,filter=-1,route='') {
  const trades=[], points=[], counts=new Map(), payments=new Map(),outputs=new Map();
  const add=(map,k,v)=>map.set(k,(map.get(k)||0)+Number(v));
  for(const row of rows) {
    if(row.kind!==kind||!['direct','linked'].includes(kind))continue;
    if(p.routes&&row.legs.some(l=>!Object.hasOwn(p.routes,l.route)))throw Error('成交缺少可核对的资金路径');
    const legs=row.legs.filter(l=>(filter===-1||filter===l.pool)&&
      (!route||l.route===route||p.routes?.[l.route]?.purpose===route));
    if(!legs.length)continue;
    trades.push({...row,legs});
    for(const leg of legs) {
      const pool=p.pools[leg.pool];
      const input=leg.input||pool.input;
      if(pool.inputs?!pool.inputs.includes(leg.input):input!==pool.input)throw Error('池内支付币种不匹配');
      if(!counts.has(leg.pool))counts.set(leg.pool,{tx:new Set(),legs:0,amount:0,paid:0,payments:new Map()});
      const item=counts.get(leg.pool);
      item.tx.add(row.id);item.legs++;item.amount+=Number(leg.amount);
      add(item.payments,input,leg.paid);
      item.paid=item.payments.size===1?item.payments.get(input):null;
      add(payments,input,leg.paid);add(outputs,pool.output,leg.amount);
      if(Number.isFinite(leg.move)&&leg.before!=null&&leg.after!=null)
        points.push({t:row.time,y:leg.move,row,leg});
    }
  }
  const ys=points.map(q=>q.y).sort((a,b)=>a-b),i=Math.floor(ys.length/2);
  return {trades,points,counts,payments,outputs,legs:[...counts.values()].reduce((n,c)=>n+c.legs,0),
    median:!ys.length?null:ys.length%2?ys[i]:(ys[i-1]+ys[i])/2};
}
export function shiftPeriod(start,end,delta,min,max) {
  const d=Math.max(min-start,Math.min(max-end,Math.round(delta/DAY)*DAY));
  return [start+d,end+d];
}
