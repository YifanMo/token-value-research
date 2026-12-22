"""Raydium receipt checks. Raw historical inputs are optional external files."""
from pathlib import Path
import datetime,base64,struct,hashlib,json
from decimal import Decimal as D
from collections import defaultdict,Counter
ROOT=Path(__file__).resolve().parents[2]/"research/buyback_paths/runs"/"20261221T125921Z-01"/"paths/ray"
R=ROOT/'raw'
if not __debug__: raise SystemExit("Run without -O")
BOT='PNLCQcVCD26aC7ZWgRyr5ptfaR7bBrWdTFgRWwu2tvF'
ATA='HQizfg8T6SvFiMvRqbcxFi5mhUzAf5K57SSsyqwVVzvx'
HOLD='DdHDoz94o2WJmD9myRobHCwtx1bESpHTd4SSPe6VEZaz'
DEST='E5BMFn1mzTGuFWzNHZ7cybWfzetmqhFKS7SM91N5WePU'
RAY='4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R'
WSOL='So11111111111111111111111111111111111111112'
CLMM='CAMMCzo5YL8w4VFF8KVHrK22GGUsp5VTaW7grrKgrWqK'
ROUTE='routeUGWgWzqBWFcrCfv8tritsqukccJPu3q5GPP3xS'
def stamp(t):return datetime.datetime.fromtimestamp(t,datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
AMM='675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8'
CFG='9DCxsMizn3H1hprZ7xWe6LDzeUeZBksYFpBWBtSf1PQX'
CPMM='CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C'
ABC='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
def dec(s):
    n=0
    for x in s:n=58*n+ABC.index(x)
    return b'\x00'*(len(s)-len(s.lstrip('1')))+n.to_bytes((n.bit_length()+7)//8,'big')
def enc(s):
    v=int.from_bytes(s,'big');o=''
    while v:v,k=divmod(v,58);o=ABC[k]+o
    return '1'*(len(s)-len(s.lstrip(b'\x00')))+o
def accounts(t):
    keys=t['transaction']['message']['accountKeys']
    bal={}
    for tag in ['pre','post']:
        for v in t['meta'][tag+'TokenBalances']:
            account=keys[v['accountIndex']]['pubkey']; info=v['uiTokenAmount']
            item=bal.setdefault(account,dict(pre=0,post=0,mint=v['mint'],owner=v['owner'],decimals=info['decimals']))
            assert item['mint']==v['mint'] and item['owner']==v['owner'] and item['decimals']==info['decimals']
            item[tag]=int(info['amount'])
    for b in bal.values():b['delta']=b['post']-b['pre']
    # An intermediate ATA can be initialized and closed in one transaction.
    for g in t['meta']['innerInstructions'] or []:
        parsed=[v.get('parsed',{}) for v in g['instructions']]
        for item in parsed:
            if item.get('type')!='initializeAccount3':continue
            info=item['info'];key=info['account']
            if key in bal:continue
            assert any(k.get('type')=='closeAccount' and k['info']['account']==key and k['info']['owner']==info['owner'] for k in parsed)
            p=next(b for b in bal.values() if b['mint']==info['mint'])
            bal[key]=dict(owner=info['owner'],mint=info['mint'],pre=0,post=0,delta=0,decimals=p['decimals'])
    return bal
def spl(ix):
    p=ix.get('parsed',{})
    if p.get('type') in ('transfer','transferChecked'):
        k=p['info'];return k['source'],k['destination'],int(k.get('amount',k.get('tokenAmount',{}).get('amount'))),k['authority']
def clmm(t,key,amount_in,amount_out):
    vals=[]
    for log in t['meta']['logMessages']:
        if not log.startswith('Program data: '):continue
        d=base64.b64decode(log.split()[-1])
        if not d.startswith(hashlib.sha256(b'event:SwapEvent').digest()[:8]+dec(key)):continue
        if len(d) not in [205,221]:continue
        accounts=[enc(d[i:i+32]) for i in (40,72,104)]
        a,t0,b,t1,direction=struct.unpack('<QQQQ?',d[136:169]);fi=0 if direction else 1
        if accounts[2-fi]!=ATA:continue
        assert accounts[0]==BOT and t0==t1==0
        assert (a,b)==((amount_in,amount_out) if direction else (amount_out,amount_in))
        fees=struct.unpack('<QQ',d[205:]) if len(d)==221 else ('','')
        vals.append(dict(event_len=len(d),fee_input_raw=fees[fi],fee_other_raw=fees[1-fi],sqrt_x64=int.from_bytes(d[169:185],'little')))
    assert len(vals)==1,(key,vals)
    return vals[0]
def txdata(v,t):
    r=dict(slot=v['slot'],index=v['transactionIndex'],utc=stamp(v['blockTime']),signature=v['signature'],kind='缺回执')
    if not t:return r
    msg=t['transaction']['message'];m=t['meta'];keys=msg['accountKeys'];aa={i['index']:i['instructions'] for i in m['innerInstructions'] or []}
    own=any(k['pubkey']==BOT and k['signer'] for k in keys)
    r.update(signed=int(own),network_fee_lamports=m['fee'],fee_payer=keys[0]['pubkey'])
    if m['err'] is not None:r.update(kind='执行失败',error=str(m['err']));return r
    bal=accounts(t);top=msg['instructions'];core=[(i,x) for i,x in enumerate(top) if x['programId'] in (AMM,ROUTE)]
    owner_rays=[a for a,o in bal.items() if o['mint']==RAY and o['owner']==BOT]
    assert all(a==ATA for a in owner_rays)
    ray=bal.get(ATA)
    if ray:
        assert ray['mint']==RAY and ray['owner']==BOT and ray['decimals']==6
        r.update(pre_ray_raw=ray['pre'],post_ray_raw=ray['post'],net_ray_raw=ray['delta'])
    if not own:r['kind']='无官方签字';return r
    if ray and ray['delta']<0:
        ds=[(i,spl(x)) for i,x in enumerate(top) if spl(x)]
        assert len(ds)==1 and not core
        i,(a,b,q,o)=ds[0]
        assert a==ATA and b==DEST and o==BOT and q==-ray['delta'] and bal[b]['owner']==HOLD and bal[b]['delta']==q and bal[b]['mint']==RAY
        r.update(kind='入库',outer=i,ray_vault=DEST,vault_in_raw=q,vault_pre_raw=bal[b]['pre'],vault_post_raw=bal[b]['post'])
        return r
    if not core:
        r.update(kind='其他' if not ray else '未知',top='|'.join(i.get('parsed',{}).get('type',i['programId']) for i in top));return r
    if len(core)!=1:r['kind']='未知';return r
    i,x=core[0]
    r.update(outer=i,program=x['programId'])
    if x['programId']==AMM and dec(x['data'])==b'\x07':
        ac=x['accounts'];assert ac[2]==CFG and BOT in ac
        dep=[]
        for j,q in enumerate(aa.get(i,[])):
            if not spl(q):continue
            a,b,n,o=spl(q)
            if bal[b]['owner']!=BOT:continue
            assert bal[a]['owner']==o and bal[b]['delta']==n and bal[a]['delta']==-n and bal[a]['mint']==bal[b]['mint']
            dep.append(dict(outer=i,inner=j,account=b,mint=bal[b]['mint'],decimals=bal[b]['decimals'],raw=n))
        assert dep
        r.update(kind='手续费领取',first_pool=ac[1],pnl_credits=json.dumps(dep,separators=(',',':')))
        return r
    if not ray or ray['delta']<=0 or x['programId']!=ROUTE:
        r.update(kind='未知');return r
    # The outer route provides the input and minimum output. Independently verify from CPI and token balances.
    raw=dec(x['data']);op,amount,minimum=struct.unpack('<BQQ',raw)
    assert op==0 and ray['delta']>=minimum
    assert any('amount_in: '+str(amount)+', minimum_amount_out: '+str(minimum)+' }' in l for l in m['logMessages'])
    hops=[]
    for j,c in enumerate(aa[i]):
        if c['programId'] in (CLMM,AMM,CPMM):
            pool=c['accounts'][{CLMM:2,AMM:1,CPMM:3}[c['programId']]]
            hops.append(dict(program=c['programId'],pool=pool,cpi=j,transfers=[]))
        elif spl(c):
            assert hops
            hops[-1]['transfers'].append((j,*spl(c)))
    if not hops or any(len(k['transfers'])!=2 for k in hops):
        r['kind']='未知';return r
    for j,k in enumerate(hops):
        (i1,src,v1,a,own1),(i2,v2,dst,b,own2)=k['transfers']
        assert own1==BOT and bal[src]['owner']==bal[dst]['owner']==BOT
        assert bal[v2]['owner']==own2 and bal[v1]['delta']==a and bal[v2]['delta']==-b
        assert bal[v1]['mint']==bal[src]['mint'] and bal[v2]['mint']==bal[dst]['mint']
        if j:
            assert hops[j-1]['transfers'][1][2:4]==(src,a) and bal[src]['delta']==0
        else:
            assert a==amount and bal[src]['delta']==-a
            r.update(input_account=src,input_mint=bal[src]['mint'],input_decimals=bal[src]['decimals'],input_raw=a,first_pool=k['pool'])
    assert dst==ATA and b==ray['delta'] and bal[v2]['mint']==RAY
    r.update(kind='直接买入',min_ray_raw=minimum,hops=len(hops),last_cpi_index=k['cpi'],last_payment_index=i1,ray_transfer_index=i2,last_program=k['program'],last_pool=k['pool'],last_mint=bal[src]['mint'],last_decimals=bal[src]['decimals'],last_input_raw=a,received_ray_raw=b)
    if k['program']==CLMM:r.update(**clmm(t,k['pool'],a,b))
    return r
