"""Separate named YFI buybacks, rewards and vault conversion. Enforce independent direction checks."""
from buyback_v15 import records,index,verify_price,json,D,localcontext
RUN='research/buyback_paths/runs/20261221T183738Z-17/paths/yfi/'
SAFE='0xfeb4acf3df3cdea7399794d0869ef76a6efaff52'
TOKEN='0x0bc529c00c6401aef6d220be8c6ea1667f6ad93e'
W='0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2'
LABEL={'listed':'治理帖列明的回购','reward':'奖励兑换','zap':'金库赎回后买入'}
def check(x):
    if not x:raise ValueError('YFI evidence mismatch')
def project(folder):
    proof=json.loads((folder/'checks.json').read_text())
    check(proof['full']==proof['incremental']==proof['repeat'] and proof['overlap']>0 and len(proof['negative'])>=80)
    named={v['tx']for v in records(folder,'history')if v['ref']=='swap'}
    out={v['tx']:v for v in records(folder,'distributed')}
    notpool={v['tx']:v for v in records(folder,'orders')}
    rows={v['tx']:v for v in records(folder,'transactions')}
    pay={(v['tx'],v['log']):v for v in records(folder,'input_signals')if v['selected']=='True'}
    returned={(v['tx'],v['log']):v for v in records(folder,'inbound')}
    hops={(v['tx'],v['log']):v for v in records(folder,'hops')}
    result=[]
    with localcontext() as ctx:
        ctx.prec=90
        for v,l in index(folder):
            h=v['tx'];m=v['method']
            check(h not in out and h not in notpool and m in LABEL and v['buyer']==SAFE and v['kind']=='direct' and v['chain']=='1')
            check(v['output_address']==TOKEN and v['input_address']==W and v['version']=='2' and v['output']=='YFI' and v['input']=='WETH')
            check(v['amount_raw']==v['bought_raw'] and v['outgoing_raw']=='0' and ((h in named)==(m=='listed')))
            check(all(v[k]==val for k,val in rows.pop(h).items()) and all(v[k]==val for k,val in hops[h,v['log']].items()))
            verify_price(v)
            check(pay.pop((h,v['spend_log']))['amount']==v['spent_raw'])
            log=v['receive_log']
            if m=='zap':
                flow=[q for q in records(folder,'zapflow')if q['tx']==h]
                check(len(flow)==10 and flow[-1]['sender']==v['receiver']==flow[-2]['receiver'] and flow[-1]['receiver']==SAFE and flow[-1]['raw']==v['amount_raw'])
                log=flow[-1]['log']
            else:check(v['receiver']==SAFE)
            check(returned[h,log]['yfi_raw']==v['amount_raw'])
            check(int(v['auth'])>int(v['log'])>int(v['receive_log'])>int(v['pay_log'])>=int(v['spend_log']))
            check(int(v['threshold'])==6 and int(v['owner_count'])in [9,10])
            extra=int(v['all_in_raw'])-int(v['bought_raw'])
            check(extra>=0 and v['net_raw']==v['all_in_raw'])
            role={'listed':'多签批准路由','reward':'多签领取 MIC 奖励后换币','zap':'多签撤出金库份额，经转换合约原额转交'}[m]
            note=f"{role}。起始支出 {v['spent']} {v['input_asset']}，目标池收到 {v['paid']} WETH，卖出 {v['amount']} YFI。"
            if extra:note+=f"另有 {D(extra)/10**18:f} YFI 从旧国库取回，已剔除。"
            if m!='listed':note+=' 该笔属于另行核实的国库买入，未列入治理帖回购清单。'
            result.append(dict(time=v['utc'],block=int(v['block']),id=h,url=v['url'],kind='direct',label=LABEL[m],note=note,legs=[l]))
    check(not rows and not pay and {e['id']for e in result if e['label']==LABEL['listed']}==named)
    base='../'+RUN
    return dict(symbol='YFI',name='Yearn Finance',chain='Ethereum',kind='direct',
        rule='历史国库买入。治理帖列明 3 笔回购。其余 3 笔为多签用奖励或金库资产买入，单独标注。时点由多签选择。',
        path='多签直接指定路由，或经奖励兑换、金库赎回合约换币。末腿均用 WETH 在 SushiSwap 或 Uniswap V2 买 YFI。',
        destination='多签直接收币或经转换合约原额转交。另有两笔随即分发、订单撮合、拍卖及原有余额，均不计入。',
        scope='2020-11-21 至 2021-06-25 的历史核查，6 笔含 3 笔治理清单。2026-10-26 至 12-21 仅另查过多签入账。缺口不补零，未开启监控。',
        actors=[dict(label='收款多签',address=SAFE,url='https://etherscan.io/address/'+SAFE+'#code')],
        excluded=[dict(label='另列分发',id=h,url=r['url'])for h,r in out.items()],
        guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md',changes=json.loads((folder/'markers.json').read_text()),events=result,
        channels=[dict(name=v,guide=base+k+'/图解.md',chart=base+k+'/scatter.html')for k,v in LABEL.items()])
def join(root,by):
    check('YFI' not in by);by['YFI']=project(root/RUN)
