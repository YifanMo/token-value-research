from uni import *
from collections import Counter
from decimal import Decimal as D
def raw(n):return json.load(gzip.open(root/'raw'/(n+'.gz')))[1]
from replay import SIG,UNI,DEAD,FIRE,MOVE,SWAP,addr,ix,sig,words,sn
pools=next(p['pools'] for p in json.load(open(root.parents[1]/'data/amm-buybacks/catalog.json'))['projects'] if p['symbol']=='UNI')
ids={p['address']:i for i,p in enumerate(pools)}
V2='0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822'
sync='0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1'
def matches():
 logs=sum(raw('fire'),[]);receipts=raw('receipts');times=[int(t,16) for t in raw('times')]
 assert times[0]<=A and times[-1]>=B and len(logs)==len(receipts)==len(times)-2
 seq=[int(l['topics'][1],16) for l in logs];assert seq==list(range(seq[0],seq[-1]+1))
 for l,r,t,k in zip(logs,receipts,times[1:-1],seq):
  if not A<=t<B:continue
  assert l['address']==FIRE and sig(l)==SIG and l['transactionHash']==r['transactionHash'] and l['blockHash']==r['blockHash'] and r['status']=='0x1'
  ls=r['logs'];moves=[g for g in ls if g['address']==UNI and sig(g)==MOVE and ix(g)<ix(l)]
  burn,=[g for g in moves if addr(g['topics'][2])==DEAD]
  payer=addr(burn['topics'][1]);legs=[]
  wrapper='0xe8e1f50392bd61d0f8f48e8e7af51d3b8a52090a'
  fw=[g for g in ls if g['address']==wrapper and sig(g)==MOVE and ix(g)<ix(burn)]
  for g in moves+fw:
   a=addr(g['topics'][1])
   if a not in ids or addr(g['topics'][2])!=payer or ix(g)>=ix(burn):continue
   qty=int(g['data'],16)
   for j in ls:
    if not (ix(g)<ix(j)<ix(burn) and j['address']==a and sig(j) in (V2,SWAP) and addr(j['topics'][2])==payer):continue
    w=words(j['data'])
    n=int(r['blockNumber'],16)
    if sig(j)==SWAP:
     if -sn(w[0])==qty:amount=sn(w[1]);order=0
     elif -sn(w[1])==qty:amount=sn(w[0]);order=1
     else:continue
    else:
     if w[2]==qty:amount=w[1];order=0
     elif w[3]==qty:amount=w[0];order=1
     else:continue
    if g in fw:
     if ids[a]!=8 or not any(addr(v['topics'][1])==payer and int(v['topics'][2],16)==0 and v['data']==g['data'] and ix(j)<ix(v) and any(ix(v)<ix(z)<ix(burn) and addr(z['topics'][1])==wrapper and addr(z['topics'][2])==payer and z['data']==v['data'] for z in moves) for v in fw):continue
    assert amount>0
    legs.append((n,a,sig(j),ix(j),amount,qty,order));break
  yield t,k,r['transactionHash'],legs,int(burn['data'],16)
def state():
 keys=sorted(set(z[:3] for *_,legs,q in matches() for z in legs))
 req=[]
 for n,a,s in keys:
  req.extend([['eth_call',[dict(to=a,data='0x3850c7bd' if s==SWAP else '0x0902f1ac'),hex(n-1)]],['eth_getLogs',[dict(address=a,fromBlock=hex(n),toBlock=hex(n),topics=[SWAP] if s==SWAP else [[V2,sync]])]]])
 out=fetch('state2',req)
 return {k:out[2*i:2*i+2] for i,k in enumerate(keys)}
if __name__=='__main__':
 print(len(list(matches())),Counter((ids[a],o) for t,k,h,legs,q in matches() for n,a,s,i,m,u,o in legs),flush=True)
 print(len(state()))
