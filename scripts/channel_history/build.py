from ray import index,get
from fetch import *
from decimal import Decimal as D
from collections import Counter
import hashlib,csv
base=root.parents[1]/'data'
src=base/'amm-buybacks'
dest=base/'channel-history'
dest.mkdir(exist_ok=True)
catalog={p['symbol']:p for p in json.load(open(src/'catalog.json'))['projects']}
def dump(path,x):
 path.write_text(json.dumps(x,ensure_ascii=False,separators=(',',':')))
def day(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc).date().isoformat()
def csvout(name,x):
 with open(dest/(name+'.csv'),'w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(x[0]));w.writeheader();w.writerows(x)
def rows(s,k):
 return {r[1]:r for m in catalog[s]['months'] for r in json.load(open(src/s/(m['key']+'.json'))) if r[3]==k}
def patch(s,x):
 months=[]
 for m in sorted({day(r[0])[:7] for r in x.values()}):
  v=sorted(r for r in x.values() if day(r[0])[:7]==m)
  path=dest/(s+'-'+m+'.json')
  dump(path,v)
  months.append(dict(key=m,n=len(v),first=v[0][0],last=v[-1][0],version=hashlib.sha256(path.read_bytes()).hexdigest()[:16],supplement=True))
 return dict(months=months,counts={catalog[s]['kind']:len(x)},pools=catalog[s]['pools'])
def stats(x):
 r=[t for t in x.values() if A<=t[0]<B]
 c=Counter(i for t in r for i in {z[0] for z in t[7]})
 main=c.most_common(1)[0] if c else (None,0)
 weeks=[sum((t[0]-A)//604800==w for t in r) for w in range(4)]
 weeklyHits=[sum((t[0]-A)//604800==w and any(z[0]==main[0] for z in t[7]) for t in r) for w in range(4)]
 assert sum(weeklyHits)==main[1]
 return dict(weeks=weeks,weeklyHits=weeklyHits,days=len({day(t[0]) for t in r}),buys=len(r),pools=len(c),main=main[0],hits=main[1],last=day(max(t[0] for t in x.values())))
def ray():
 x=rows('RAY','direct');v=index();pools=catalog['RAY']['pools']
 report=[]
 for f in sorted(root.glob('raw/tx*.gz')):
  h=f.stem[2:];t=v[h]
  try:y=get(t)
  except (ValueError,KeyError,AssertionError) as e:print('unresolved',h,e);continue
  report.append(dict(utc=y['utc'],signature=h,kind=y['kind'],pool=y.get('last_pool','')))
  if y['kind']!='直接买入' or h in x:continue
  key=y['last_pool']
  if not any(q['address']==key for q in pools):
   pools.append(dict(address=key,url='https://solscan.io/account/'+key,input=y['last_mint'],output='RAY',program=y['last_program']))
  i=next(i for i,q in enumerate(pools) if q['address']==key)
  x[h]=[t['blockTime'],h,t['slot'],'direct','收集人买入 RAY','分时抽样，签名、末跳金库与到账一致。未核成交前池价。','https://solscan.io/tx/'+h,[[i,'指令 '+str(y['outer'])+' · 内部 '+str(y['last_cpi_index']),str(D(y['last_input_raw']).scaleb(-y['last_decimals'])),str(D(y['received_ray_raw']).scaleb(-6)),None,None,None]]]
 csvout('RAY',report)
 print('RAY',len(report),Counter(r['kind'] for r in report),Counter(r['pool'][:6] for r in report))
 print('RAY sample days',len({r['utc'][:10] for r in report if r['pool']}))
 return x
def hype():
 r={}
 for f in [*root.glob('raw/hl*.gz'),*root.glob('raw/edge*.gz')]:
  v=json.load(gzip.open(f));assert v['q']['user']=='0x'+'fe'*20
  for t in v['data']:
   if t['coin']=='@107' and t['side']=='B' and A*1000<=t['time']<B*1000:
    assert t['tid'] not in r or r[t['tid']]==t
    r[t['tid']]=t
 z=sorted(r.values(),key=lambda t:t['time'],reverse=True)
 assert all(not t['crossed'] for t in z)
 csvout('HYPE',[{k:t[k] for k in ('time','tid','hash','coin','px','sz','side','crossed')} for t in z])
 dump(dest/'fills.json',[[t['time'],t['tid'],t['hash'],t['px'],t['sz']] for t in z])
 return {t['tid']:[t['time']//1000,*([None]*6),[]] for t in z}
def uni():
 import match as m
 old=rows('UNI','linked');x=dict(old);audit=[]
 states=m.state(); rebuilt=0
 for t,k,h,legs,q in m.matches():
  parts=[]
  for n,a,s,i,p,u,order in legs:
   assert order==0 or (order==1 and m.ids[a]==8)
   prev,logs=states[n,a,s]
   prior=m.words(prev)
   pool=m.ids[a];d={'USDC':6,'USDT':6,'WBTC':8}.get(m.pools[pool]['input'],18)
   for g in logs:
    w=m.words(g['data'])
    if m.sig(g)==m.sync:
     sync=w;continue
    after=[w[2]] if s==m.SWAP else sync
    if m.ix(g)==i:
     assert g['transactionHash']==h
     scale=D(10)**(18-d)
     def price(v):return (D(v[0]**2)/2**192 if s==m.SWAP else D(v[1-order])/v[order])*scale
     pre,post=price(prior),price(after)
     assert post>pre>0
     parts.append([pool,'日志 '+str(i),str(D(p).scaleb(-d)),str(D(u).scaleb(-18)),float((post/pre-1)*100),str(pre),str(post)])
     break
    prior=after
   else:raise AssertionError(h)
  assert len({z[1] for z in parts})==len(parts)
  if h in old:
   for z in parts:
    z0=next((v for v in old[h][7] if v[1]==z[1]),None)
    if z0:
     assert z0[0]==z[0] and D(z[2])==D(z0[2]) and D(z[3])==D(z0[3]) and abs(z[4]-z0[4])<1e-7
     rebuilt+=1
  elif parts:
   x[h]=[t,h,legs[0][0],'linked','第三方关联买入',f'兑换 {k}。已知池直接交付或同笔等量解包交付付款人，按毛额统计。',None,parts]
  audit.append(dict(utc=dt.datetime.utcfromtimestamp(t).isoformat(),release=k,hash=h,paidUNI=str(D(q).scaleb(-18)),matched=int(h in x),main=int(any(z[0]==0 for z in parts))))
 assert set(old)<=set(y['hash'] for y in audit)
 csvout('UNI',audit)
 print('UNI',len(x),rebuilt,len(audit),sum(y['main'] for y in audit),len(set(r['utc'][:10] for r in audit)))
 return x
if __name__=='__main__':
 info={};extra={}
 caps={p['ticker']:p['market']['market_cap'] for p in json.load(open(base/'dashboard-lite.json'))['projects']}
 for ticker,asset in json.load(open(base/'confirmed-buybacks.json'))['assets'].items():
  if caps.get(ticker) is None:caps[ticker]=asset['market']['market_cap']
 for s,p in catalog.items():
  kind=p['kind']
  if s=='HYPE':x=hype()
  elif s=='RAY':x=ray()
  elif s=='UNI':x=uni()
  elif not p['counts'].get(kind) or kind not in ['direct','linked']:continue
  else:x=rows(s,kind)
  if s in ('RAY','UNI'):extra[s]=patch(s,x)
  info[s]=stats(x)
  info[s]['cap']=caps.get(s)
  if s in ['HYPE','UNI','RAY']:print(s,info[s])
 dump(dest/'summary.json',dict(stats=info,patch=extra))
