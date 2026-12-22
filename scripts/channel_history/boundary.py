from fetch import *
for f in list(root.glob('raw/hl*.gz')):
 rows=json.load(gzip.open(f))['data']
 if len(rows)==2000:
  t=rows[-1]['time']
  data=call('edge'+str(t),dict(type='userFillsByTime',user='0x'+'fe'*20,startTime=t,endTime=t+1),['https://api.hyperliquid.xyz/info'])
  print(t,len(data),len(set(k['tid'] for k in data)-set(k['tid'] for k in rows)))
