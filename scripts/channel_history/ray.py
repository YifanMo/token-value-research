from fetch import *
import glob,collections
from verify import txdata
def index():
 v={}; before=None
 for i in range(100):
  r=json.load(gzip.open(root/'raw'/('ray%d.gz'%i)))
  assert r['q']['params'][1].get('before')==before
  for t in r['data']:
   if A<=t['blockTime']<B and t['err']==None:v[t['signature']]=t
  before=t['signature']
  if t['blockTime']<A:break
 return v
def get(t):
 h=t['signature']
 data=sol('tx'+h,'getTransaction',[h,dict(encoding='jsonParsed',commitment='finalized',maxSupportedTransactionVersion=0)])
 assert data['transaction']['signatures'][0]==h and data['slot']==t['slot'] and data['blockTime']==t['blockTime']
 return txdata(t,data)
if __name__=='__main__':
 rows=index()
 for i in range(4):
  for d in range(28):
   v=sorted((x for x in rows.values() if (x['blockTime']-A)//86400==d),key=lambda x:(x['blockTime'],x['signature']))
   t=v[int(len(v)*(i+.5)/4)]
   try: print(d,i,get(t)['kind'],flush=True)
   except Exception as e: print(d,i,repr(e),flush=True)
   time.sleep(.65)
