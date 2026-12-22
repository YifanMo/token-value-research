"""Rebuild transaction evidence from local receipts. No RPCs."""
import csv, gzip, json
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
import ray
import verify as sol
import match as eth

base=Path(__file__).resolve().parents[2]
history=base/'data/channel-history'
out=history/'paths'
catalog=json.loads((history/'summary.json').read_text())['patch']
def read(path):
    with gzip.open(path) as f:return json.load(f)
def units(q,d):
    return format(D(q).scaleb(-d),'f')
def ray_route(row,prior):
    ts,h,slot=row[:3]
    old=sol.R/('tx_'+h+'.json.gz')
    if h in prior:t=prior[h]
    elif old.exists():t=read(old)['response']['result']
    else:t=read(ray.root/'raw'/('tx'+h+'.gz'))['data']
    assert t['slot']==slot and t['blockTime']==ts and t['transaction']['signatures'][0]==h
    data=sol.txdata(dict(signature=h,slot=slot,blockTime=ts,transactionIndex=0),t)
    assert data['kind']=='直接买入'
    wallets=sol.accounts(t)
    outer=data['outer']
    inner=next(x['instructions'] for x in t['meta']['innerInstructions'] if x['index']==outer)
    hops=[]
    for i,ix in enumerate(inner):
        prog=ix['programId']
        offset={sol.CLMM:2,sol.AMM:1,sol.CPMM:3}.get(prog)
        if offset is not None:
            hops.append(dict(pool=ix['accounts'][offset],program=prog,pos=i,transfers=[]))
        elif sol.spl(ix):
            a,b,q,_=sol.spl(ix)
            info=wallets[a]
            assert info['mint']==wallets[b]['mint']
            hops[-1]['transfers'].append([i,a,b,units(q,info['decimals']),info['mint']])
    for i,hop in enumerate(hops):
        src,dst=hop['transfers']
        if i:
            prev=hops[i-1]['transfers'][1]
            assert prev[2]==src[1] and prev[3:]==src[3:]
    leg,=row[7]
    assert hops[-1]['pool']==catalog['RAY']['pools'][leg[0]]['address']
    assert D(src[3])==D(leg[2]) and D(dst[3])==D(leg[3]) and dst[2]==sol.ATA
    return dict(signer=sol.BOT,router=sol.ROUTE,outer=outer,hops=hops)

def uni_route(row,r):
    assert r['status']=='0x1' and r['transactionHash']==row[1] and int(r['blockNumber'],16)==row[2]
    wrapper='0xe8e1f50392bd61d0f8f48e8e7af51d3b8a52090a'
    logs=r['logs']
    release,=[g for g in logs if eth.sig(g)==eth.SIG and g['address']==eth.FIRE]
    transfers=[g for g in logs if eth.sig(g)==eth.MOVE and len(g['topics'])==3]
    burn,=[g for g in transfers if g['address']==eth.UNI and eth.addr(g['topics'][2])==eth.DEAD and eth.ix(g)<eth.ix(release)]
    payer=eth.addr(burn['topics'][1])
    inputs={int(v[1].split()[-1]):v for v in row[7]}
    swaps=[];ledger=[];payments=[]
    for g in logs:
        a=g['address'];i=eth.ix(g);s=eth.sig(g)
        if a not in eth.ids or s not in (eth.SWAP,eth.V2):continue
        pool=eth.ids[a];p=eth.pools[pool]
        w=eth.words(g['data'])
        u,v=(eth.sn(w[0]),eth.sn(w[1])) if s==eth.SWAP else (w[0]-w[2],w[1]-w[3])
        if pool==8:u,v=v,u
        if u*v>=0:continue
        decimals={'USDC':6,'USDT':6,'WBTC':8}.get(p['input'],18)
        qty=units(abs(u),18);cost=units(abs(v),decimals)
        # Check input/output counter-asset movement against the pool's exact swap delta.
        target=2 if u<0 else 1
        matches=[z for z in transfers if eth.ix(z)<i and eth.addr(z['topics'][target])==a and int(z['data'],16)==abs(v) and z['address'] not in (eth.UNI,wrapper)]
        if len(matches)==1:
            z=matches[0]
            payments.append([eth.ix(z),eth.addr(z['topics'][1]),eth.addr(z['topics'][2]),cost,p['input']])
        if i in inputs:
            leg=inputs.pop(i)
            assert u<0 and pool==leg[0] and D(cost)==D(leg[2]) and D(qty)==D(leg[3])
            continue
        swaps.append([i,pool,u<0,cost,qty,eth.addr(g['topics'][2])])
    assert not inputs
    for g in transfers:
        if g['address'] not in (eth.UNI,wrapper):continue
        a,b=[eth.addr(z) for z in g['topics'][1:]]
        if payer not in (a,b) and wrapper not in (a,b):continue
        ledger.append([eth.ix(g),a,b,units(int(g['data'],16),18),'UNI' if g['address']==eth.UNI else 'fwUNI'])
    # Separate pre-delivery movements from later fee collections, inventory and settlement.
    paylogs=[z for z in ledger if z[0]<eth.ix(burn) and z[4]=='UNI']
    net=sum((D(z[3]) if z[2]==payer else D(0))-(D(z[3]) if z[1]==payer else D(0)) for z in paylogs)
    v4manager='0x000000000004444c5dc75cb358380d2e3de08a90'
    v4=[[eth.ix(g),g['topics'][1],eth.addr(g['topics'][2]),*[str(eth.sn(w)) for w in eth.words(g['data'])[:2]]]
        for g in logs if g['address']==v4manager and eth.sig(g)=='0x40e9cecb9f5f1f1c5b9c97dec2917b7ee92e57ba5563708daca94dd84ad7112f']
    return dict(net=format(net,'f'),v4=v4,sender=r['from'],entry=r['to'],payer=payer,fire=eth.FIRE,release=int(release['topics'][1],16),
                log=eth.ix(release),burn=eth.ix(burn),dead=eth.DEAD,amount=units(int(burn['data'],16),18),
                ledger=sorted(ledger+payments),other=swaps)

def build():
    out.mkdir(exist_ok=True)
    prior={t['transaction']['signatures'][0]:t for x in read(sol.ROOT.parents[1]/'screen/prior/ray/transactions.json.gz')['transactions'] for t in [x['response']['result']]}
    rc={r['transactionHash']:r for r in eth.raw('receipts')}
    for sym in ['UNI','RAY']:
        totals=Counter()
        for m in catalog[sym]['months']:
            name=sym+'-'+m['key']+'.json'
            data={}
            for row in json.loads((history/name).read_text()):
                tx=row[1]
                assert tx not in data
                data[tx]=ray_route(row,prior) if sym=='RAY' else uni_route(row,rc[tx])
                totals[len(data[tx]['hops']) if sym=='RAY' else len(row[7])]+=1
            assert len(data)==m['n']
            (out/name).write_text(json.dumps(data,separators=(',',':')))
        print(sym,totals)
    # Keep role records for other projects separate from the receipt-level reconstructions.
    import re
    universe=json.loads((history/'summary.json').read_text())['stats']
    count=missing=0
    for p in json.loads((base/'data/amm-buybacks/catalog.json').read_text())['projects']:
        s=p['symbol']
        if s not in universe or s in ('UNI','RAY','HYPE'):continue
        file=(base/'web'/p['pack']).resolve().parent/'transactions.csv'
        assert base in file.parents
        by_hash={}
        files=[file]
        if s=='LINK':
            files.extend((base/'web'/c['guide']).resolve().parent/'transactions.csv' for c in p['channels'])
        aliases={'origin':'sender','initiator':'sender','payers':'payer','receivers':'receiver'}
        for file in files:
            assert base in file.parents
            with file.open(encoding='utf-8-sig') as f:
                for t in csv.DictReader(f):
                    roles=by_hash.setdefault(t['tx'],{})
                    for key in ('sender','entry','executor','payer','buyer','receiver','recipient','bidder','auction','peer','router','beneficiary',*aliases):
                        for a in (t.get(key) or '').split('|'):
                            if re.fullmatch(r'0x[a-fA-F0-9]{40}|[1-9A-HJ-NP-Za-km-z]{32,44}',a):
                                values=roles.setdefault(aliases.get(key,key),[])
                                if a not in values:values.append(a)
        for month in p['months']:
            rows=json.loads((base/'data/amm-buybacks'/s/(month['key']+'.json')).read_text())
            lookup={};groups=[];ids={}
            for row in rows:
                key=row[1]
                roles=by_hash.get(key,{})
                if not roles:missing+=1;continue
                count+=1
                token=json.dumps(roles,sort_keys=True)
                if token not in ids:
                    ids[token]=len(groups);groups.append(roles)
                lookup[key]=ids[token]
            (out/(s+'-'+month['key']+'.json')).write_text(json.dumps(dict(lookup=lookup,groups=groups),separators=(',',':')))
    print('Role index',count,'without verified address',missing)
if __name__=='__main__':build()
