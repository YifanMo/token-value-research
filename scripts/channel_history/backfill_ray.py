"""Resume checking the fixed 28-day signature index. Keep census and sample apart."""
import fcntl,sys,time,json,gzip,datetime,subprocess
from ray import index,root,txdata
out=root/'census'
def main():
 out.mkdir(exist_ok=True)
 lock=(out/'worker.lock').open('w')
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 v=index()
 todo=sorted(v.values(),key=lambda t:(t['blockTime'],t['signature']))
 seen=set()
 ledger=out/'receipts.jsonl'
 if ledger.exists():
  with ledger.open('r+b') as f:
   while True:
    start=f.tell();line=f.readline()
    if not line:break
    if not line.endswith(b'\n'):
     f.seek(start);f.truncate();break
    seen.add(json.loads(line)['signature'])
 def checkpoint(status):
  temp=out/'progress.tmp'
  temp.write_text(json.dumps(dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),status=status,checked=len(seen),target=len(v)),ensure_ascii=False))
  temp.replace(out/'progress.json')
 errors=0
 with ledger.open('a') as f:
  for t in todo:
   h=t['signature']
   if h in seen:continue
   path=root/'raw'/('tx'+h+'.gz')
   if not path.exists():
    path=out/(h+'.gz')
   if not path.exists():
    q=dict(jsonrpc='2.0',id=1,method='getTransaction',params=[h,dict(encoding='jsonParsed',commitment='finalized',maxSupportedTransactionVersion=0)])
    try:
     time.sleep(1.5)
     buf=subprocess.check_output(['curl','-fsS','--max-time','25','-H','Content-Type: application/json','-d',json.dumps(q),'https://api.mainnet-beta.solana.com'])
     r=json.loads(buf)['result']
     if not r:raise ValueError('empty')
     tmp=path.with_suffix('.tmp')
     with gzip.open(tmp,'wt') as z:json.dump(dict(q=q,data=r),z)
     tmp.replace(path);errors=0
    except Exception as e:
     errors+=1;print(h,repr(e),flush=True)
     if errors>=4:checkpoint('paused after repeated RPC failures');return
     time.sleep(20*errors);continue
   with gzip.open(path) as z:r=json.load(z)['data']
   assert r['slot']==t['slot'] and r['blockTime']==t['blockTime'] and r['transaction']['signatures'][0]==h
   try:row=txdata(t,r)
   except (AssertionError,KeyError,IndexError,ValueError) as e:
    row=dict(signature=h,slot=t['slot'],kind='待核',error=repr(e))
   f.write(json.dumps(row,ensure_ascii=False)+'\n');f.flush();seen.add(h)
   checkpoint('running')
 checkpoint('receipts checked' if len(seen)==len(v) else 'retry gaps')
if __name__=='__main__':main()
