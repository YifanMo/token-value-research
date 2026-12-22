"""Offline, read-only inputs -> validated per-month AMM evidence. Run python3 -B scripts/build_amm.py."""
import csv
import gzip
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal as D, getcontext
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'amm-buybacks'
RUNS = ROOT / 'research/buyback_paths/runs'
FIRST = RUNS / '20261221T125921Z-01'
PRIMARY = 'HYPE PUMP UNI JUP RAY CAKE BNB AAVE ASTER SKY'.split()
getcontext().prec = 72
def require(test, msg):
    if not test:
        raise ValueError(msg)

def sky(root):
    # Read the full table once. Match every leg to the independent raw log archive.
    src = root / 'research/sky_history'
    buyer = '0x374d9c3d5134052bc558f432afa1df6575f07407'
    gov = '0xbe8e3e3618f7474f8cb1d074a26affef007e98fb'
    pair = '0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c'
    token = '0x56072c95faa701256059aa122697b133aded9279'
    usds = '0xdc035d45d973e3ec169d2276ddab16f1e407384f'
    split = '0xbf7111f13386d23cb2fba5a538107a73f6872bcf'
    events = []
    changes = []
    phase = None
    def link(h): return 'https://etherscan.io/tx/'+h+'#eventlog'
    def read_csv(p):
        with p.open(encoding='utf-8-sig') as f:
            yield from csv.DictReader(f)
    overlap = {r['tx']:r for r in read_csv(FIRST/'paths/sky/trades.csv')}
    rows = iter(read_csv(src/'trades.csv'))
    addresses = [buyer,gov,pair,split]
    def topic(x):return '0x'+x[2:].zfill(64)
    transfer='0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef'
    swap='0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822'
    sync='0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1'
    execute='0xffacc3c568d281ed9c440365e37ddd4f3cc5ce8e5ccac4b1c3b178f10c5531f3'
    kick='0xe6dde59cbc017becba89714a037778d234a84ce7f0a137487142a007e580d609'
    scale=10**18
    with gzip.open(src/'evidence.jsonl.gz','rt') as f:
        for line in f:
            stamp,block,_,h,_,_,logs=json.loads(line)
            if not any(a==buyer and t and t[0]==execute for i,a,t,d in logs):continue
            r=next(rows)
            require(r['tx']==h and block==int(r['block']) and datetime.fromisoformat(r['utc']).timestamp()==stamp and r['pool']==pair,h)
            bypos={i:(a,t,d) for i,a,t,d in logs}
            def at(key,who,sig):
                a,t,d=bypos[int(r[key])]
                require(a==who and t[0]==sig,h)
                return [int(d[i:i+64],16) for i in range(2,len(d),64)]
            s=int(r['swap_log']);e=int(r['exec_log']);k=int(r['kick_log'])
            require(int(r['sync_log'])==s-1 and s<e<k and bypos[s][1][1:]==[topic(buyer),topic(gov)],h)
            x,y=at('sync_log',pair,sync)
            a,b,c,d=at('swap_log',pair,swap)
            u,v=at('exec_log',buyer,execute)
            require(u==at('kick_log',split,kick)[1] and v==c and d==0 and b>=u>0 and c>0,h)
            require(D(r['usds_in'])*scale==u and D(r['sky_out'])*scale==v and D(r['extra_usds'])*scale==b-u,h)
            for addr,from_,to,qty in [(usds,buyer,pair,u),(token,pair,gov,v)]:
                require(sum(1 for i,z,t,raw in logs if z==addr and t==[transfer,topic(from_),topic(to)] and i<s and int(raw,16)==qty)==1,h)
            x0,y0=x+c-a,y-b
            require(c==997*u*x0//(1000*y0+997*u),h)
            pre,post=D(y0)/x0,D(y)/x
            move=round((post/pre-1)*100,10)
            require(move==D(r['move_pct']) and round(pre,14)==D(r['before_usds_per_sky']) and round(post,14)==D(r['after_usds_per_sky']),h)
            if h in overlap:
                prior=overlap.pop(h)
                require(int(prior['lot_wei'])==u and int(prior['sky_wei'])==v and int(prior['swap_log'])==s,h)
            if phase!=u and events and block<24656386:
                changes.append(dict(time=r['utc'],label='观察到单笔支付变为 '+r['usds_in']+' USDS（首笔成交）',url=link(h)))
            phase=u
            note=f"Sync #{s-1} · Exec #{e} · Kick #{k}"
            if b!=u:note+=' · 池另收 '+r['extra_usds']+' USDS，未计入协议支付'
            events.append(dict(time=r['utc'],id=h,block=block,kind='direct',url=link(h),label='回购买入',note=note,
                legs=[dict(pool=pair,poolUrl='https://etherscan.io/address/'+pair+'#code',pos=s,input='USDS',output='SKY',
                    paid=r['usds_in'],amount=r['sky_out'],move=float(move),before=r['before_usds_per_sky'],after=r['after_usds_per_sky'])]))
    require(next(rows,None) is None and not overlap and len(events)==21324,'SKY full history/overlap mismatch')
    for row in read_csv(FIRST/'paths/sky/changes.csv'):
        changes.append(dict(time=row['config_utc'],label=f"分配 {row['burn_pct']}% · 每笔 {row['lot_usds']} USDS · 最短 {row['hop_s']} 秒",url=link(row['tx'])))
    return dict(symbol='SKY',name='Sky',chain='Ethereum',kind='direct',
        rule='公开触发，满足账面、冷却和预言机报价门槛后执行。截点配置为每轮 6,000 USDS，55% 买入，最短间隔 2,119 秒。',
        path='Splitter 分配 → Flapper 执行 → Uniswap V2 的 SKY / USDS 池',
        destination='SKY 进入治理代理，后续奖励和销毁可使用历史库存。余下的 USDS 分给质押奖励。',
        scope='从主网区块 20,663,735 查至 26,679,166（2026-12-21 13:50:23 UTC）。只含这条执行路径，末日不完整。逐笔比对 Swap、付款、金库收款及相邻 Sync，按储备比计算池价。',
        source='../research/sky_history/README.md',example='https://etherscan.io/address/'+buyer+'#code',
        actors=[dict(label=n,address=x,url='https://etherscan.io/address/'+x+'#code') for n,x in zip(['执行合约','治理代理','交易池','分配器'],addresses)],
        events=events,changes=changes)

def stamp(time):
    z=datetime.fromisoformat(time.replace('Z','+00:00'))
    require(z.tzinfo is not None,time)
    return int(z.timestamp())

def month(t):return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m')
def positive(v):return v not in ('',None) and D(str(v)).is_finite() and D(str(v))>0
def clean(v):return str(v) if v not in ('',None) else None
def valid_url(url):return isinstance(url,str) and url.startswith('https://') and bool(urlparse(url).hostname)
ADDR=r'0x[0-9A-Fa-f]{40}'
HASH=r'0x[0-9A-Fa-f]{64}'
B58=r'[1-9A-HJ-NP-Za-km-z]'
# PoolKey identities verified for this archive. Unseen shared pools need separate review.
V4_PAIRS={
    '0x37fa6a54975cdc6549ee0862df514515077e30a727ce409ab8c891bdcd78d822':('TITANX', 'TXS'),
    '0x13da7a3d0fa5fb55ba192efea44e00a8ae2c563e28be5dc68b43d0f9db95abdd':('H420', 'BTJ'),
    '0xb596f786d2c98d7641d1bc1256cbf5f1435c8b8b0aa9766a73d9bec1e5c26e2c':('ALXNDRIA', 'ACHILLES'),
    '0x8db111fda9df681a70fed908e10ab52a391ef4a5ae5f937cebf9a0f7ecbbdfe8':('H420', 'EOS'),
    '0xd9aa24b84d61025ce0d7c1536382ed98235e7084a54d4dcf8771aa505946f8ee':('BST', 'BOS'),
    '0x5643e1f0d8220401c60bed3637f39637d29e389a6f362d1a54e809e5f23dce04':('AU', 'VTECH'),
    '0x424283b367104a7e3eb9f4564c89756dfcdd1f6bad1a4a1529c31993342a3fbb':('BTJ', 'BST'),
    '0xcc51f0755b21cb66adb6ca1aff38a7545dfc54e39e58d692bb06c327fb04ce11':('H420', 'MUNCH'),
    '0xe7f34d84826be58565e9159eef823c7919a9718c950c306fef6214a724b2fdd5':('BDX', 'TBTC'),
    '0xe6f7a788650b2cd476fdd5b45d6b62ad3dbf8dd2eab20db78b7ea3e9360922e7':('OMEGA', 'A8'),
    '0x21f6a8cacf76edc0c59752d4119c4013a132f3e1510bd6efa828229578ef913b':('H420', 'EF'),
    '0x2b692e758a30f6e5bda579cbd7752c4ab859bff14829ff63d69f6e7b9ded6b46':('DRAGONX', 'APEXIONX'),
    '0x3f3b405f8f4704d230137ed0c6767bc3e4e257fece852800010c310c382982e5':('H420', 'S420'),
    '0x31d65123187f26a00dd5fd0ef59991c0f4c6d2f1601d5142a5ffe7749cc98345':('AU', 'SYM'),
    '0xc67f95123c82b39cc09dea487d54dad669a64fe0c60510ce42bc6fe8db34be3c':('DRAGONX', 'ERIKX'),
    '0x6ea993179ba800970e64c6c3c7753089558eb75d41342a1ceaa6e9239bc20943':('SMOKE', 'LOUNGE'),
    '0x3b853f6d353b9b1c76a9a90593cd983ae04cab8d8f4712819d1352ff836e5c3e':('BTJ', 'SHAGGY'),
    '0x541b21baf612d20a60b5203a99e44718bae0f2ef79d148b547c2b22f677e1e71':('BTJ', 'W'),
    '0x11ee379d3159994f0201c5720aad778a0742d3db09db75a4f915bb67608dbc0d':('BTJ', 'CHEW'),
    '0x0e8d3cd4c671a3cbc72055d685e01d091a0cf4027134526aabba5667b73d92ba':('ETH', 'BILLD'),
    '0x8b58b8cdac44c450ffd08888ed22e80f1735f53e90c564cc9778cbc024fb449c':('ETH', 'AETH'),
    '0x86c7d11242f66801f08cb4c3fbcb104df2251cb625a266d50771556b5fffa203':('TITANX', 'SREY0X'),
    '0xe6d6228aa8cc589be06e72bc2bf4ed0a3ec7e0acdcffd519f977333b3f817c22':('TXS', 'BSX'),
    '0x089e1e151228a921d00bd94f25eae216a607b1cf8c3fed8dd865450878134b58':('ERIKX', 'ALXNDRIA'),
    '0x18adf6fa633dfadb0aaa108b5773f9a878b293ee180c6b7da8db9a3f88c3bfcf':('ETH','USOCKS'),
    '0xf6187f124e9aca0628d50a59d1c81538a4f961edee92227af5145f1e9f0ca370':('ETH','DNA'),
    '0xefc18ac111d3cc075f7518574971951fc5907ab2e802cc2617f267a32240aa3e':('ETH','CC'),
    '0xddf0d866aead57acd0f1e78094eaf2fe480f63452f64a70cad02ec238ece81bb':('ETH','OLY'),
    '0x230ecd3c25b44af30db59c15f70df7794eb13f67a200f230b7400daa96fe804d': ('ETH','FWA'),
    '0x4bc5c4f252776c4a87047884f42bfa6f7ba98599d30a22496648b9f660354355': ('ETH', 'LINK'),
    '0x50ae33c238824aa1937d5d9f1766c487bca39b548f8d957994e8357eeeca3280': ('USDC', 'LINK'),
    '0xb2b5618903d74bbac9e9049a035c3827afc4487cde3b994a1568b050f4c8e2e4': ('ETH', 'LINK'),
    '0xec219fb1d62c4372bf4ece4d0777a626d20348cc32565923af5cd30bdb9563a8': ('WETH', 'LINK'),
    '0x2e9eef85c2822c6ec9ee3d3e7da32873797c478de9815ca3021c4b21665b619d': ('ETH', 'ETHFI'),
    '0xdc7fce4bd99f38e199da4a12c2c029195aa80c29d86b3176b3c1c99e25278d5c': ('ETH', 'ETHFI'),

    '0x553f5e94603f1fcdaa08eb22499d59e4a39e2f8d071c3c6946c27e5e38754ffc': ('ETH', 'ETHFI'),
    '0x7538d3111238148077980be904fcb7eb6efd7e729978be59c65f5fb1ae2fb309': ('USDT', 'ETHFI'),
    '0x526cc4c56982e84ce640c387c0a5454fc2030d30f7fc77a8bb64d71718edbdaa': ('ETH', 'ETHFI'),

    '0x950dbfdcf1539f6112326ccf59f6c6c6fce494c2ef16a0a21c85aa5945cc6cfd': ('ezETH','REZ'),
    '0xc54493a23ae7d31ebee8a668f1ebf9fd7046ac98670612cc7d9bafd47c7ed963': ('ETH','COW'),
    '0x1c60dc7ce348dc9f1e8992c027350acfda4ba66e2365aa87cbdd98c490185088': ('ETH','AAVE'),
    '0x2187d779d9b173dd7202b38b54dca6eb04d1b32ca261980869195b5b9fa97ef8': ('USDC', 'AAVE'),
    '0xba2b2a8995d4698d7a8be56cf686bee3da8aa9b10b11535c43e91c1a670f7021': ('USDT', 'AAVE'),
    '0xcd019866bb9876e0c3f135bc5fe856a0566d490c1b2fcca97e8205ee25048e6f': ('UNI', 'AAVE'),
    '0x1b41a46ff6d543cff31a027b03fe6299777e9a1db12680a7346f4d138d7c656a': ('USDT', 'COW'),
    '0xeb1aa9f45b04b2a0b8fff2e114d4c9099298ef1403f2ab4d7df502dd8a3362f0': ('USDT', 'COW'),
    '0xe7e64a776c0c57da08b21758e556a6704857c0a6f566f60f583ffe261b13baef': ('USDC', 'REZ'),
    '0xd790576b49a17562cd29054c4dd79d3c3fa17aeb14432cd9c20dc3b382f5042c': ('ETH', 'PENDLE'),
    '0x35a69205bed8888653505ba8bdb26c07682efb3a2ac907fd9a481018e2bcbdeb': ('UNI', 'PENDLE'),
    '0xd2ad94b8525f9e8850e4766339fad4382f95c89a13f0892454d88cfbce04c0c9': ('USDC', 'PENDLE'),
    '0xd1a94ee7e5c1db913ece2db4b671be4b30ba81bf6060cf6d9487c428182cf153': ('ETH', 'PENDLE'),
    '0xdc9c05579031efea5ed16baa1b720871eff7af1e339e335a9cfe294a6e814a8c': ('USDT', 'PENDLE'),
    '0x8e3af7255dfefbcd6c4b0e3680a33a9bd5d588befb2c48f5ae404225b9816045': ('USDC', 'PENDLE'),
    '0xb46ed79ece372d580e01dd798cf8cb2455b48a2c6639b928abd056e7c9bde17a': ('COMP', 'PENDLE'),
    '0xb1aabf4d36e1e062d7cd067b90c740d480934eb6933e47348f2f01f1eb71b1e8': ('ETH', 'SWELL'),
    '0x8592a6b99f79630f1df3781ee89149fbb12b01c7e1df0e82c4069981564cb409': ('USDC', 'SWELL'),
}
EKUBO_CORE='0x00000000000014aa86c5d3c41765bb24e11bd701'
EKUBO_PAIRS={
    '0xedeaae143f233a3a5d4fabd3166afa0e2108fe7741489237274b939ca17fcff8':('ETH', 'EKUBO'),
    '0x3f710124fd42693734ce3843bf74b33bb67f8eacfddf30772225cc0186c8e55f':('WBTC', 'EKUBO'),
    '0x5f06cfafaa77f98acf24f25b7a6d24af7896e165e2e78045855e432e5245d136':('USDC', 'EKUBO'),
    '0x1aaf75dd5f245ecab22d5ef640cfebd553e84e61d097b303fb0bc0ded1b46789':('USDT', 'EKUBO'),
    '0x94e1a3deb56bded513251fb7b7436c14c18e8e7c169138ce525fd94449481831':('USDe', 'EKUBO'),
    '0x5140fda1dac210b280a184953b8977277599acccba7824f425b6db2f36749e09':('BOLD', 'EKUBO'),
}

FAMILY46=('BILLD', 'AETH', 'SREY0X', 'BSX', 'ALXNDRIA')
FAMILY46_POOLS=('0x0e8d3cd4c671a3cbc72055d685e01d091a0cf4027134526aabba5667b73d92ba', '0x8b58b8cdac44c450ffd08888ed22e80f1735f53e90c564cc9778cbc024fb449c', '0x86c7d11242f66801f08cb4c3fbcb104df2251cb625a266d50771556b5fffa203', '0xe6d6228aa8cc589be06e72bc2bf4ed0a3ec7e0acdcffd519f977333b3f817c22', '0x089e1e151228a921d00bd94f25eae216a607b1cf8c3fed8dd865450878134b58')

FAMILY48=('TXS', 'BTJ', 'ACHILLES', 'EOS', 'BOS', 'VTECH', 'BST', 'MUNCH', 'TBTC', 'A8', 'EF', 'APEXIONX', 'S420', 'SYM', 'ERIKX', 'LOUNGE', 'SHAGGY', 'W', 'CHEW')
FAMILY48_POOLS=('0x37fa6a54975cdc6549ee0862df514515077e30a727ce409ab8c891bdcd78d822', '0x13da7a3d0fa5fb55ba192efea44e00a8ae2c563e28be5dc68b43d0f9db95abdd', '0xb596f786d2c98d7641d1bc1256cbf5f1435c8b8b0aa9766a73d9bec1e5c26e2c', '0x8db111fda9df681a70fed908e10ab52a391ef4a5ae5f937cebf9a0f7ecbbdfe8', '0xd9aa24b84d61025ce0d7c1536382ed98235e7084a54d4dcf8771aa505946f8ee', '0x5643e1f0d8220401c60bed3637f39637d29e389a6f362d1a54e809e5f23dce04', '0x424283b367104a7e3eb9f4564c89756dfcdd1f6bad1a4a1529c31993342a3fbb', '0xcc51f0755b21cb66adb6ca1aff38a7545dfc54e39e58d692bb06c327fb04ce11', '0xe7f34d84826be58565e9159eef823c7919a9718c950c306fef6214a724b2fdd5', '0xe6f7a788650b2cd476fdd5b45d6b62ad3dbf8dd2eab20db78b7ea3e9360922e7', '0x21f6a8cacf76edc0c59752d4119c4013a132f3e1510bd6efa828229578ef913b', '0x2b692e758a30f6e5bda579cbd7752c4ab859bff14829ff63d69f6e7b9ded6b46', '0x3f3b405f8f4704d230137ed0c6767bc3e4e257fece852800010c310c382982e5', '0x31d65123187f26a00dd5fd0ef59991c0f4c6d2f1601d5142a5ffe7749cc98345', '0xc67f95123c82b39cc09dea487d54dad669a64fe0c60510ce42bc6fe8db34be3c', '0x6ea993179ba800970e64c6c3c7753089558eb75d41342a1ceaa6e9239bc20943', '0x3b853f6d353b9b1c76a9a90593cd983ae04cab8d8f4712819d1352ff836e5c3e', '0x541b21baf612d20a60b5203a99e44718bae0f2ef79d148b547c2b22f677e1e71', '0x11ee379d3159994f0201c5720aad778a0742d3db09db75a4f915bb67608dbc0d')

def check_leg(e,l,symbol):
    """No protocol metrics are inferred from settlement totals, prices, names or burn events."""
    tx=e.get('id','')
    sol=bool(re.fullmatch(B58+'{84,90}',tx))
    require(sol or re.fullmatch(HASH,tx),f'{symbol}: no on-chain tx {tx}')
    require(valid_url(e.get('url')) and tx.lower() in e['url'].lower(),f'invalid transaction URL: {e.get("url")}')
    require(str(e.get('block','')).isdigit() and int(e['block'])>0,f'missing block {tx}')
    address=l.get('pool','')
    require(re.fullmatch(B58+'{32,44}' if sol else ADDR,address),f'bad pool {address}')
    pid=l.get('poolId')
    if symbol in ('X28','SHOGUN') or l.get('output') in ('X28','SHOGUN') or address.lower() in ('0x99f60479da6a49d55eba34893958cdaacc710ee9','0x25850456e063e9106b3cd2346a665cd7e272ed9f'):
        if __package__:from .buyback_v50 import check_leg as check_duo
        else:from buyback_v50 import check_leg as check_duo
        check_duo(e,l,symbol)
    if symbol=='TITANX' or l.get('output')=='TITANX' or address.lower()=='0xc45a81bc23a64ea556ab4cdf08a86b61cdceea8b':
        if __package__:from .buyback_v49 import check_leg as check_titanx
        else:from buyback_v49 import check_leg as check_titanx
        check_titanx(e,l,symbol)
    if symbol in FAMILY46 or l.get('output') in FAMILY46 or pid in FAMILY46_POOLS:
        if __package__:from .buyback_v46 import check_leg as check_family
        else:from buyback_v46 import check_leg as check_family
        check_family(e,l,symbol)
    if symbol in FAMILY48 or l.get('output') in FAMILY48 or pid in FAMILY48_POOLS:
        if __package__:from .buyback_v48 import check_leg as check_family
        else:from buyback_v48 import check_leg as check_family
        check_family(e,l,symbol)
    if symbol=='USOCKS' or l.get('output')=='USOCKS' or pid=='0x18adf6fa633dfadb0aaa108b5773f9a878b293ee180c6b7da8db9a3f88c3bfcf':
        if __package__:from .buyback_v45 import check_leg as check_usocks
        else:from buyback_v45 import check_leg as check_usocks
        check_usocks(e,l,symbol)
    if symbol=='DNA' or l.get('output')=='DNA' or pid=='0xf6187f124e9aca0628d50a59d1c81538a4f961edee92227af5145f1e9f0ca370':
        if __package__:from .buyback_v44 import check_leg as check_dna
        else:from buyback_v44 import check_leg as check_dna
        check_dna(e,l,symbol)
    if symbol=='SHIB' or l.get('output')=='SHIB' or address.lower()=='0x5764a6f2212d502bc5970f9f129ffcd61e5d7563':
        if __package__:from .buyback_v43 import check_leg as check_shib
        else:from buyback_v43 import check_leg as check_shib
        check_shib(e,l,symbol)
    if symbol=='CC' or l.get('output')=='CC' or pid=='0xefc18ac111d3cc075f7518574971951fc5907ab2e802cc2617f267a32240aa3e':
        if __package__:from .buyback_v42 import check_leg as check_cc
        else:from buyback_v42 import check_leg as check_cc
        check_cc(e,l,symbol)
    if symbol=='OLY' or l.get('output')=='OLY' or pid=='0xddf0d866aead57acd0f1e78094eaf2fe480f63452f64a70cad02ec238ece81bb':
        if __package__:from .buyback_v41 import check_leg as check_oly
        else:from buyback_v41 import check_leg as check_oly
        check_oly(e,l,symbol)
    if symbol=='TORUS' or l.get('output')=='TORUS' or address.lower()=='0x7ff1f30f6e7eec2ff3f0d1b60739115bdf88190f':
        if __package__:from .buyback_v40 import check_leg as check_torus
        else:from buyback_v40 import check_leg as check_torus
        check_torus(e,l,symbol)
    if symbol in ('INFX','HYDRA') or l.get('output') in ('INFX','HYDRA') or address.lower() in ('0x6f6ff23cf120bdd3ea29f1bdf240bbdaed9f7bb7','0xf8f0ef9f6a12336a1e035adddbd634f3b0962f54'):
        if __package__:from .buyback_v39 import check_leg as check_burn
        else:from buyback_v39 import check_leg as check_burn
        check_burn(e,l,symbol)
    if symbol=='GONE' or l.get('output')=='GONE' or address.lower() in ('0x2cd15f5f2e9634f1a8a92f4a5e5a1313ae114d69','0x1d5f026cc3ba68da7251976d65c61a7351667a3a'):
        if __package__:from .buyback_v38g import check_leg as check_gone
        else:from buyback_v38g import check_leg as check_gone
        check_gone(e,l,symbol)
    if symbol=='PSTR' or l.get('output')=='PSTR' or address.lower()=='0xf01e7b40b9da303a0a097b69cd81c06c2c06b658':
        if __package__:from .buyback_v36 import check_leg as check_pstr
        else:from buyback_v36 import check_leg as check_pstr
        check_pstr(e,l,symbol)
    elif symbol in ('RHSTONK', 'BIT', 'BLACKSHEEP', 'RAINBOWHOOD') or l.get('output') in ('RHSTONK', 'BIT', 'BLACKSHEEP', 'RAINBOWHOOD') or pid in ('0x7a665a986c9873dfa704701d978cee175c5cbd3c22aeebcbc7c2d52821286abd', '0x9bfd0d73947c1e53000a38b023dab67920281308b294952f005acc68b6a3dd38', '0xdd77f89d88dc553e16c8dc68aace6bdecd049693a26e3612c17a3454eebd82bc', '0x1f3bc11644c152528ef9c9a3a9ee622232f49397d4ccf096651d3767d14fd4ef'):
        if __package__:from .buyback_v38b import check_leg as check_bst
        else:from buyback_v38b import check_leg as check_bst
        check_bst(e,l,symbol)
    elif symbol=='FAZE' or l.get('output')=='FAZE' or pid=='0xd9133187331e20885fd1b4ff2f18b892f94793ddaf808b1db6d4ef29ca58b943':
        if __package__:from .buyback_v38f import check_leg as check_faze
        else:from buyback_v38f import check_leg as check_faze
        check_faze(e,l,symbol)
    elif symbol=='OVER' or l.get('output')=='OVER' or address.lower()=='0x80e9c33608cdcfc6128b67cff270d8bf4b3a71be':
        if __package__:from .buyback_v38 import check_leg as check_over
        else:from buyback_v38 import check_leg as check_over
        check_over(e,l,symbol)
    elif symbol=='ELCAS' or l.get('output')=='ELCAS' or pid=='0xa12c7c302be7c5c450116b6a471ac1ad59c3005c61cf3f7bf639e396301497fa':
        if __package__:from .buyback_v37 import check_leg as check_elcas
        else:from buyback_v37 import check_leg as check_elcas
        check_elcas(e,l,symbol)
    elif symbol=='HEDGE' or l.get('output')=='HEDGE' or pid=='0xc5c73a17f81e15c4d9b076601476bbf751e0ab51a6eb7262da1b58e2913723be':
        if __package__:from .buyback_v35 import check_leg as check_hedge
        else:from buyback_v35 import check_leg as check_hedge
        check_hedge(e,l,symbol)
    elif symbol in ('ARROWFARM','PACKD') or l.get('output') in ('ARROWFARM','PACKD') or address.lower() in ('0x8366a39cc670b4001a1121b8f6a443a643e40951','0x81af43b4a865633cd16c9758569cdb5846c54caf'):
        if __package__:from .buyback_v34 import check_leg as check_rh
        else:from buyback_v34 import check_leg as check_rh
        check_rh(e,l,symbol)
    if symbol=='AVNT' or l.get('output')=='AVNT':
        require(symbol=='AVNT','wrong AVNT asset')
        if __package__:from .buyback_v33 import check_leg as check_avnt
        else:from buyback_v33 import check_leg as check_avnt
        check_avnt(e,l)
    if symbol=='FWA' or pid=='0x230ecd3c25b44af30db59c15f70df7794eb13f67a200f230b7400daa96fe804d':
        require(symbol=='FWA','wrong V4 asset')
        if __package__:from .buyback_v32 import check_leg as check_fwa
        else:from buyback_v32 import check_leg as check_fwa
        check_fwa(e,l)
    if symbol=='SWELL' or pid in ('0xb1aabf4d36e1e062d7cd067b90c740d480934eb6933e47348f2f01f1eb71b1e8','0x8592a6b99f79630f1df3781ee89149fbb12b01c7e1df0e82c4069981564cb409'):
        require(symbol=='SWELL','wrong V4 asset')
        if __package__:from .buyback_v29 import check_leg as check_swell
        else:from buyback_v29 import check_leg as check_swell
        check_swell(e,l)
    if symbol=='OHM':
        if __package__:from .buyback_v28 import check_leg as check_ohm
        else:from buyback_v28 import check_leg as check_ohm
        check_ohm(e,l)
    if symbol=='GNO':
        if __package__:from .buyback_v27 import check_leg as check_gno
        else:from buyback_v27 import check_leg as check_gno
        check_gno(e,l)
    if symbol=='MOR' or address.lower()=='0xe5cf22ee4988d54141b77050967e1052bd9c7f7a':
        require(symbol=='MOR' and not pid and address.lower()=='0xe5cf22ee4988d54141b77050967e1052bd9c7f7a' and e.get('kind')=='linked','wrong MOR pool or kind')
        require(e['url']=='https://arbiscan.io/tx/'+tx+'#eventlog' and l.get('poolUrl')=='https://arbiscan.io/address/'+address,'wrong MOR chain')
        require(l['input']=='WETH' and l['output']=='MOR','wrong MOR direction')
    if sol:
        require(not pid, 'Solana requires an actual pool account')
        if l.get('vaults'):
            require(len(set(l['vaults']))==2 and all(re.fullmatch(B58+'{32,44}',v) for v in l['vaults']),tx)
    elif address.lower()=='0x000000000004444c5dc75cb358380d2e3de08a90':
        require(V4_PAIRS.get(pid)==(l['input'],l['output']), f'unknown V4 pool or direction {tx}')
    elif address.lower()=='0x8366a39cc670b4001a1121b8f6a443a643e40951':
        require((symbol,pid) in (('FAZE','0xd9133187331e20885fd1b4ff2f18b892f94793ddaf808b1db6d4ef29ca58b943'),('RHSTONK', '0x7a665a986c9873dfa704701d978cee175c5cbd3c22aeebcbc7c2d52821286abd'), ('BIT', '0x9bfd0d73947c1e53000a38b023dab67920281308b294952f005acc68b6a3dd38'), ('BLACKSHEEP', '0xdd77f89d88dc553e16c8dc68aace6bdecd049693a26e3612c17a3454eebd82bc'), ('RAINBOWHOOD', '0x1f3bc11644c152528ef9c9a3a9ee622232f49397d4ccf096651d3767d14fd4ef'),
                                 ('ELCAS','0xa12c7c302be7c5c450116b6a471ac1ad59c3005c61cf3f7bf639e396301497fa'),('PACKD','0xf40adb78665275f2cdd62e06fc29d0a892c359790017612d198086ac6cd392ef'),
                                 ('HEDGE','0xc5c73a17f81e15c4d9b076601476bbf751e0ab51a6eb7262da1b58e2913723be')),'unknown chain-specific pool ID')
    elif address.lower()==EKUBO_CORE:
        require(symbol=='EKUBO' and e.get('kind')=='direct' and EKUBO_PAIRS.get(pid)==(l['input'],l['output']),f'unknown Ekubo pool or direction {tx}')
        require(l.get('poolUrl')==f'https://prod-api.ekubo.org/pools/1/{EKUBO_CORE}/{pid}/key',f'wrong Ekubo pool key {tx}')
    elif address.lower()=='0xba12222222228d8ba445958a75a0704d566bf2c8':
        require(re.fullmatch(HASH,pid or ''),f'no Balancer pool id {tx}')
    elif address.lower()=='0xba1333333333a1ba1108e8412f11850a5c319ba9':
        require(re.fullmatch(ADDR,pid or ''),f'no Balancer pool address {tx}')
    else:
        require(not pid,'unknown shared pool')
    need=(pid[:42] if pid and address.lower().startswith('0xba1') else pid or address)
    require(valid_url(l.get('poolUrl')) and (need in l['poolUrl'] if sol else need.lower() in l['poolUrl'].lower()),f'no pool link {l.get("poolUrl")}')
    require(l.get('pos') not in ('',None) and re.search(r'\d',str(l['pos'])),f'no position {tx}')
    require(positive(l.get('paid')) and positive(l.get('amount')) and l.get('input') and l.get('output') and l['input']!=l['output'],f'bad direction {tx}')
    if l.get('move') is not None:
        require(positive(l.get('before')) and positive(l.get('after')),f'no verified pre/post {tx}')
        pct=(D(str(l['after']))/D(str(l['before']))-1)*100
        tol=max(D('0.00001'),abs(pct)*D('3e-16')) if symbol=='SDEX' else D('0.00001')
        # For the three tiny-reserve legs validate exact JS rounding after the integer reserve proof.
        exact_wei_price = (symbol=='ETHFI' and address.lower()=='0xbcf7fd8fcfafe674b725f6c2dc08e3ff450ebef6'
                           and abs(pct)>D('1e10') and float(pct)==l['move'])
        if symbol=='GNO':
            # The input rows and precise price ratios were already validated. Allow one float rounding.
            tol=abs(pct)*D('3e-16')
        require(exact_wei_price or abs(pct-D(str(l['move']))) < tol,f'bad price {tx}: {pct} / {l["move"]}')

def write_json(path,obj):
    payload=json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
    path.parent.mkdir(exist_ok=True,parents=True)
    if not path.exists() or path.read_bytes()!=payload:
        tmp=path.with_suffix('.tmp')
        tmp.write_bytes(payload);tmp.replace(path)
    return hashlib.sha256(payload).hexdigest()[:16]

def observed_windows(buckets):
    """Separate primary and associated volumes in the research tab without replacing the old snapshot."""
    from datetime import datetime, timezone
    start=int(datetime(2026,11,24,tzinfo=timezone.utc).timestamp())
    day=lambda t:datetime.fromtimestamp(t,timezone.utc).date().isoformat()
    out={}
    for kind in ('direct','linked'):
        rows=[e for part in buckets.values() for e in part if e[3]==kind]
        if not rows:continue
        sample=[r for r in rows if start<=r[0]<start+28*86400]
        counts=Counter(i for r in sample for i in sorted({leg[0]for leg in r[7]}))
        main,hits=counts.most_common(1)[0]if counts else (None,0)
        weeks=[[r for r in sample if (r[0]-start)//604800==w]for w in range(4)]
        out[kind]=dict(weeks=[len(v)for v in weeks],weeklyHits=[sum(any(leg[0]==main for leg in r[7])for r in v)for v in weeks],
            days=len({day(r[0])for r in sample}),buys=len(sample),pools=len(counts),main=main,hits=hits,last=day(max(r[0]for r in rows)),cap=None)
    return dict(start=day(start),end=day(start+27*86400),byKind=out)

def pack(project,directory):
    meta={k:v for k,v in project.items() if k not in ('events','changes')}
    symbol=project['symbol']
    if symbol in ('ARROWFARM','PACKD','HEDGE','ELCAS','OVER','RHSTONK', 'BIT', 'BLACKSHEEP', 'RAINBOWHOOD'):require(project['chain']=='Robinhood Chain' and project['kind']=='direct','wrong Robinhood chain or attribution')
    if symbol in ('X28','SHOGUN'):
        kinds={'direct','linked'} if symbol=='X28' else {'direct'}
        require(project['chain']=='Ethereum' and project['kind']=='direct' and {i['kind']for i in project['events']}==kinds,'wrong X28/SHOGUN network or attribution')
    if symbol=='TITANX':require(project['chain']=='Ethereum' and project['kind']=='direct' and {i['kind']for i in project['events']}=={'direct','linked'},'wrong TITANX network or attribution')
    if symbol in FAMILY46:require(project['chain']=='Ethereum' and project['kind']=='direct','wrong BuilDeFi network or attribution')
    if symbol in FAMILY48:require(project['chain']=='Ethereum' and project['kind']=='direct','wrong BuilDeFi network or attribution')
    if symbol=='USOCKS':require(project['chain']=='Ethereum' and project['kind']=='direct','wrong USOCKS network or attribution')
    if symbol=='DNA':require(project['chain']=='Ethereum' and project['kind']=='direct','wrong DNA network or attribution')
    if symbol=='SHIB':require(project['chain']=='Ethereum' and project['kind']=='linked','wrong SHIB network or attribution')
    if symbol=='CC':require(project['chain']=='Ethereum' and project['kind']=='direct','wrong CC network or attribution')
    if symbol=='OLY':require(project['chain']=='Ethereum' and project['kind']=='direct','wrong OLY network or attribution')
    if symbol=='TORUS':
        require(project['chain']=='Ethereum' and project['kind']=='direct' and project.get('routes'),'wrong TORUS network or attribution')
    if symbol in ('INFX','HYDRA'):require(project['chain']=='Ethereum' and project['kind']=='direct','wrong direct burn network')
    if symbol=='GONE':require(project['chain']=='Monad' and project['kind']=='direct','wrong GONE chain or attribution')
    if symbol=='FAZE':require(project['chain']=='Arc' and project['kind']=='direct','wrong Arc chain or attribution')
    if symbol=='PSTR':require(project['chain']=='HyperEVM' and project['kind']=='direct','wrong PSTR network or attribution')
    if symbol=='AVNT':require(project['chain']=='Base' and project['kind']=='direct','wrong AVNT network or attribution')
    if symbol=='FWA':require(project['chain']=='Ethereum' and project['kind']=='direct','wrong FWA network or attribution')
    if symbol=='SWELL':require(project['chain']=='Ethereum' and project['kind']=='linked','wrong SWELL chain or attribution')
    if symbol=='OHM':require(project['chain']=='Ethereum' and project['kind']=='linked','wrong OHM chain or attribution')
    if symbol=='GNO':require(project['chain']=='Gnosis Chain' and project['kind']=='linked','wrong GNO chain')
    if symbol=='MOR':require(project['chain']=='Arbitrum','wrong MOR network')
    require(re.fullmatch('[A-Z0-9_-]+',symbol) and project['chain'] and project['rule'] and project['scope'],symbol)
    pools=[];seen=set();seen_legs=set();buckets=defaultdict(list);labels=Counter()
    for e in project['events']:
        # Strict whitelist. Only independently attributed direct and explicitly linked trades.
        if project['kind'] not in ('direct','linked') or e['kind'] not in ('direct','linked') or not e.get('legs'):
            if valid_url(e.get('url')) and len(meta.get('excluded',[]))<3:
                meta.setdefault('excluded',[]).append({k:e.get(k,'') for k in ['id','label','url']})
            continue
        require(e['kind']==project['kind'] or e['kind']=='linked', symbol+' attribution')
        require((project['chain']=='Solana')==(not e['id'].startswith('0x')),symbol+' chain')
        txkey=e['id'].lower() if e['id'].startswith('0x') else e['id']
        require(txkey not in seen,'duplicate transaction '+e['id'])
        seen.add(txkey)
        ti=stamp(e['time']);legs=[]
        for l in e['legs']:
            check_leg(e,l,symbol)
            key=(e['id'],str(l['pos']))
            require(key not in seen_legs,'duplicate leg '+str(key));seen_legs.add(key)
            out=l['output']
            require(out.upper() in (symbol,'FW'+symbol,'W'+symbol),f'wrong target {symbol}: {out}')
            pool=dict(address=l['pool'],poolId=l.get('poolId') or '',url=l['poolUrl'],input=l['input'],output=out)
            if l.get('poolInputs'):
                inputs=l['poolInputs']
                require(isinstance(inputs,list) and len(set(inputs))==len(inputs)>1 and
                        l['input'] in inputs and out not in inputs and (not pool['poolId'] or symbol in ('GNO','OHM')),'invalid multi-asset pool')
                pool.update(inputs=inputs,input=' / '.join(inputs))
            if l.get('vaults'):pool['vaults']=l['vaults']
            if l.get('program'):pool['program']=l['program']
            if pool not in pools:
                require(all((x['address'],x['poolId'])!=(pool['address'],pool['poolId']) for x in pools), 'pool metadata conflict')
                pools.append(pool)
            legs.append([pools.index(pool),str(l['pos']),str(l['paid']),str(l['amount']),l.get('move'),clean(l.get('before')),clean(l.get('after'))])
            if 'inputs' in pool:
                legs[-1].append(l['input'])
            if project.get('routes'):
                require(l.get('route') in project['routes'],'unknown executed path')
                if len(legs[-1])==7:legs[-1].append(None)
                legs[-1].append(l['route'])
        labels[e['kind']]+=1
        url=None if e['url']=='https://etherscan.io/tx/'+e['id']+'#eventlog' else e['url']
        buckets[month(ti)].append([ti,e['id'],int(e['block']),e['kind'],e['label'],e.get('note',''),url,legs])
    meta.update(pools=pools,months=[],counts=dict(labels),changes=sorted(project.get('changes',[]),key=lambda r:r['time']))
    if project.get('researchPaths'):meta['fourWeek']=observed_windows(buckets)
    if len(labels)>1:
        meta['byKind']={}
        for kind in labels:
            rows=[row for bucket in buckets.values() for row in bucket if row[3]==kind]
            meta['byKind'][kind]=dict(first=min(r[0] for r in rows),last=max(r[0] for r in rows),
                                      pools=sorted({l[0] for r in rows for l in r[7]}))
    for key,events in sorted(buckets.items()):
        events.sort(key=lambda e:(e[0],e[2],e[1]))
        if project.get('receiptFiles'):
            details={e['id']:e['verifiedFlow']for e in project['events']if month(stamp(e['time']))==key}
            require(set(details)=={e[1]for e in events},symbol+' transaction paths')
            meta.setdefault('proofMonths',{})[key]=write_json(directory/symbol/'proofs'/(key+'.json'),details)
        digest=write_json(directory/symbol/(key+'.json'),events)
        meta['months'].append(dict(key=key,first=events[0][0],last=events[-1][0],n=len(events),version=digest))
    print(symbol,len(seen),len(seen_legs),len(pools),dict(labels))
    return meta

def build():
    from buyback_bridge_web import projects as bridge
    from buyback_paths_web import projects as paths
    from buyback_screen_web import projects as screen, reviews
    entries=[sky(ROOT),*bridge(ROOT),*paths(ROOT),*screen(ROOT)]
    by={p['symbol']:p for p in entries}
    require(len(by)==len(entries) and set(PRIMARY)<=by.keys(),'project coverage')
    for ticker,extra in reviews(ROOT).items():by[ticker].update(extra)
    from buyback_v031 import join
    join(ROOT,by)
    from buyback_v05 import join as join_v05
    join_v05(ROOT,by)
    from buyback_v06 import join as join_v06
    join_v06(ROOT,by)
    from buyback_v07 import join as join_v07
    join_v07(ROOT,by)
    from buyback_v08 import join as join_v08
    join_v08(ROOT,by)
    from buyback_v09 import join as join_v09
    join_v09(ROOT,by)
    from buyback_v10 import join as join_v10
    join_v10(ROOT,by)
    from buyback_v11 import join as join_v11
    join_v11(ROOT,by)
    from buyback_v13 import join as join_v13
    join_v13(ROOT,by)
    from buyback_v16 import join as join_v16
    join_v16(ROOT,by)
    from buyback_v17 import join as join_v17
    join_v17(ROOT,by)
    from buyback_v30 import join as join_v30
    join_v30(ROOT,by)
    from buyback_v19 import join as join_v19
    join_v19(ROOT,by)
    from buyback_v20 import join as join_v20
    join_v20(ROOT,by)
    from buyback_v21 import join as join_v21
    join_v21(ROOT,by)
    from buyback_v22 import join as join_v22
    join_v22(ROOT,by)
    from buyback_v23 import join as join_v23
    join_v23(ROOT,by)
    from buyback_v25 import join as join_v25
    join_v25(ROOT,by)
    from buyback_v26 import join as join_v26
    join_v26(ROOT,by)
    from buyback_v27 import join as join_v27
    join_v27(ROOT,by)
    from buyback_v28 import join as join_v28
    join_v28(ROOT,by)
    from buyback_v29 import join as join_v29
    join_v29(ROOT,by)
    from buyback_v31 import join as join_v31
    join_v31(ROOT,by)
    from buyback_v32 import join as join_v32
    join_v32(ROOT,by)
    from buyback_v33 import join as join_v33
    join_v33(ROOT,by)
    from buyback_v34 import join as join_v34
    join_v34(ROOT,by)
    from buyback_v35 import join as join_v35
    join_v35(ROOT,by)
    from buyback_v36 import join as join_v36
    join_v36(ROOT,by)
    from buyback_v37 import join as join_v37
    join_v37(ROOT,by)
    from buyback_v38 import join as join_v38
    join_v38(ROOT,by)
    from buyback_v38b import join as join_v38b
    join_v38b(ROOT,by)
    from buyback_v38f import join as join_v38f
    join_v38f(ROOT,by)
    from buyback_v38g import join as join_v38g
    join_v38g(ROOT,by)
    from buyback_v39 import join as join_v39
    join_v39(ROOT,by)
    from buyback_v40 import join as join_v40
    join_v40(ROOT,by)
    from buyback_v41 import join as join_v41
    join_v41(ROOT,by)
    from buyback_v42 import join as join_v42
    join_v42(ROOT,by)
    from buyback_v43 import join as join_v43
    join_v43(ROOT,by)
    from buyback_v44 import join as join_v44
    join_v44(ROOT,by)
    from buyback_v45 import join as join_v45
    join_v45(ROOT,by)
    from buyback_v46 import join as join_v46
    join_v46(ROOT,by)
    from buyback_v48 import join as join_v48
    join_v48(ROOT,by)
    from buyback_v49 import join as join_v49
    join_v49(ROOT,by)
    from buyback_v50 import join as join_v50
    join_v50(ROOT,by)
    catalog=[pack(by[k],OUT) for k in [*PRIMARY,*sorted(set(by)-set(PRIMARY))]]
    from catalog_amm_gaps import append_missing,refresh_unchanged_daily_proof
    append_missing(catalog)
    refresh_unchanged_daily_proof(next(p for p in catalog if p['symbol']=='SKY'))
    write_json(OUT/'catalog.json',dict(version=1,projects=catalog))
if __name__=='__main__':build()
