from fetch import *
import os
fire='0x0d5cd355e2abeb8fb1552f56c965b867346d6721'
def fetch(name,req):
 p=root/'raw'/(name+'.gz')
 if not p.exists():
  assert all(m in ('eth_getLogs','eth_getBlockByNumber','eth_getTransactionReceipt','eth_call') for m,a in req)
  port=int(os.environ['ARCHIVE_PORT'])
  script="""import json,urllib.request,gzip,sys
out=[]
for i,(method,params) in enumerate(%r):
 req=urllib.request.Request('http://127.0.0.1:%d',json.dumps(dict(method=method,params=params,jsonrpc='2.0',id=i)).encode(),{'Content-Type':'application/json'})
 res=json.load(urllib.request.urlopen(req,timeout=60))
 if 'error' in res:raise ValueError(res['error'])
 data=res['result']
 if method=='eth_getBlockByNumber':data=data['timestamp']
 out.append(data)
sys.stdout.buffer.write(gzip.compress(json.dumps(out).encode()))
"""%(req,port)
  out=subprocess.check_output(['ssh','-o','BatchMode=yes',os.environ['ARCHIVE_ALIAS'],'python3 -B -'],input=script.encode())
  with gzip.open(p,'wt') as f:json.dump([req,json.loads(gzip.decompress(out))],f)
 q,res=json.load(gzip.open(p));assert q==req
 return res
if __name__=='__main__':
 logs=sum(fetch('fire',[['eth_getLogs',[dict(address=fire,topics=['0x0143172ff1dd87f3691e870b3fb5616db820278d26d2d16c3e03330a240a6c38'],fromBlock=hex(n),toBlock=hex(min(n+19999,26685000)))]] for n in range(26470000,26690000,20000)]),[])
 print(len(logs),str(logs[-1])[:550],flush=True)
 hashes=list(dict.fromkeys(l['transactionHash'] for l in logs))
 rc=fetch('receipts',[['eth_getTransactionReceipt',[h]] for h in hashes])
 ts=fetch('times',[['eth_getBlockByNumber',[b,False]] for b in ['0x%x'%26470000]+[r['blockNumber'] for r in rc]+['0x%x'%26685000]])
 print(len(rc),int(ts[0],16),int(ts[-1],16))
