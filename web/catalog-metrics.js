// A single roster drives the comparison, chooser and detail panels. The main
// snapshot owns overlaps. Archived execution samples are never zero-filled.
export function mergeCatalog(base, catalog, addOn) {
  const existing = new Set(base.projects.map(p=>p.ticker));
  const metrics = new Map((addOn?.projects || []).map(p=>[p.ticker,p]));
  const extra = [], issues=[];
  const aligned = addOn?.version===1 && addOn.completed_day_cutoff_utc===base.completed_day_cutoff_utc;
  for (const [ticker, entry] of catalog) {
    if (existing.has(ticker)) continue;
    const data=metrics.get(ticker);
    if (!data || !aligned) issues.push(ticker);
    const fields=data?.catalog_metrics || {};
    const release=fields.supply?.as_of===base.as_of ? fields.supply : null;
    const project={
      ...data,ticker,name:entry.name,market:data?.market || {},sector:entry.chain,
      capture:data?.capture || {stat_label:'待核实', stat_note:'暂无同期回购数据。'},
      data_sources:data?.data_sources || [],
      catalog_metrics:{...fields,supply:release},
      windows:aligned && data ? data.windows : {},
    };
    extra.push(project);
    existing.add(ticker);
  }
  return {snapshot:{...base,projects:[...base.projects,...extra]},issues};
}

export async function loadCatalogMetrics() {
  const r=await fetch('../data/catalog-metrics/overview.json',{cache:'no-cache'});
  if(!r.ok)throw Error('读取扩展指标失败 ('+r.status+')');
  const body=await r.json();
  if (body.version!==1 || !Array.isArray(body.projects)) throw Error('扩展指标版本不匹配');
  return body;
}

// The comparison and custom dates use the same normalized daily fields.
// A missing component invalidates only its own window and ratios.
export function catalogWindow(rows,start,end,days) {
  const period=rows.filter(row=>row[0]>=start&&row[0]<=end);
  if(new Set(period.map(row=>row[0])).size!==period.length) throw Error('历史记录日期重复');
  return Object.fromEntries(['fees','revenue','holders','comparison_only'].map((kind,index)=>{
    const amounts=period.map(row=>row[index+1]).filter(Number.isFinite);
    const complete=amounts.length===days;
    const total=amounts.length ? amounts.reduce((a,b)=>a+b,0) : null;
    return [kind, {start,end,days,coverage_days:amounts.length,complete,observed_usd:total,usd:complete?total:null}];
  }));
}

// Reconcile the user-selected range to the archived wallet totals, independently
// of the pool viewer's own range and filters.
export function walletSummary(proof, ticker, window) {
  if (proof.name!==ticker || !Array.isArray(proof.proof)) throw Error('钱包凭证与项目不符');
  const rows=proof.proof.filter(([day])=>day>=window.start && day<=window.end);
  const result={count:0,paid:0,tokens:0,usd:0,currency:proof.currency,active:[]};
  const dates=new Set(), hashes=new Set();
  for (const row of rows) {
    const [day,n,paid,tokens,price,usd]=row;
    if (dates.has(day) || !Number.isInteger(n) || n<0 || !Number.isFinite(usd) ||
        !(Number(paid)>=0 && Number(tokens)>=0) ||
        (n ? !(price>0 && Number(paid)>0 && Number(tokens)>0 && Math.abs(Number(paid)*price-usd)<1e-5)
           : usd!==0 || Number(paid)!==0 || Number(tokens)!==0)) throw Error('钱包凭证金额或日期异常');
    dates.add(day);
    result.count+=n;
    result.paid+=Number(paid);
    result.tokens+=Number(tokens);
    result.usd+=usd;
    if(n){
      const fills=proof.trades?.[day];
      if (!Array.isArray(fills) || fills.length!==n) throw Error('钱包成交笔数不匹配');
      let cost=0, qty=0;
      for (const [tx,p,q] of fills){
        if(!/^0x[0-9a-f]{64}$/.test(tx) || hashes.has(tx) || !(Number(p)>0 && Number(q)>0))
          throw Error('钱包成交重复或无效');
        hashes.add(tx);
        cost+=Number(p);
        qty+=Number(q);
      }
      if(Math.abs(cost-Number(paid))>1e-6 || Math.abs(qty-Number(tokens))>1e-6)throw Error('逐笔成交与日汇总不符');
      result.active.push(row);
    }
  }
  if (dates.size!==window.coverage_days ||
      (dates.size && (!Number.isFinite(window.observed_usd) || Math.abs(result.usd-window.observed_usd)>1e-5)))
    throw Error('钱包凭证与表格金额不符');
  return result;
}

export const supplyAmount=(s,days)=>s?.[{30:'tokens_30',90:'tokens_90',365:'tokens'}[days]] ?? null;
