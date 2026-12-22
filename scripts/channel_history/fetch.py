import json,subprocess,gzip,time,datetime as dt,sys
from pathlib import Path
root=Path(__file__).resolve().parents[2]/'outputs/channel-history'
(root/'raw').mkdir(exist_ok=True,parents=True)
A=1795478400; B=1797897600
def call(name,q,hosts):
 p=root/'raw'/(name+'.gz')
 if p.exists():
  x=json.load(gzip.open(p));assert x['q']==q;return x['data']
 for i in range(6):
  url=hosts[i%len(hosts)]
  try:
   v=json.loads(subprocess.check_output(['curl','-fsS','--max-time','18','-H','Content-Type: application/json','-d',json.dumps(q),url]))
   if 'jsonrpc' in q:v=v['result']
   assert v is not None
   with gzip.open(p,'wt') as f:json.dump(dict(q=q,url=url,data=v),f)
   return v
  except Exception as e:print(name,e,flush=True);time.sleep(1+i)
 raise ValueError(name)
def sol(name,m,params):return call(name,dict(jsonrpc='2.0',id=1,method=m,params=params),['https://api.mainnet-beta.solana.com','https://solana-rpc.publicnode.com'])
if __name__=='__main__':
 if sys.argv[1]=='ray':
  cfg=dict(limit=1000,commitment='finalized')
  for i in range(100):
   rows=sol('ray'+str(i),'getSignaturesForAddress',['HQizfg8T6SvFiMvRqbcxFi5mhUzAf5K57SSsyqwVVzvx',cfg])
   print(i,len(rows),rows[-1]['blockTime'],flush=True)
   if rows[-1]['blockTime']<A:break
   cfg['before']=rows[-1]['signature']
   time.sleep(.55)
 else:
  for t in range(A,B,86400):
   start=t*1000;end=(t+86400)*1000
   while start<end:
    rows=call('hl'+str(start),dict(type='userFillsByTime',user='0x'+'fe'*20,startTime=start,endTime=end),['https://api.hyperliquid.xyz/info'])
    print(t,len(rows),rows[0]['time'] if rows else '',flush=True)
    if len(rows)<2000:break
    start=max(x['time'] for x in rows)+1
   time.sleep(.4)
