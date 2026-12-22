"""BuilDeFi buy-and-burn modules. Only the final AMM leg enters charts, after validating the separate funding and delivery ledgers."""
import hashlib,json
from pathlib import Path
from functools import lru_cache
from decimal import Decimal as D,localcontext
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T111807Z-48/paths/'
P='0x000000000004444c5dc75cb358380d2e3de08a90'
ZERO='0x'+'0'*40
ROUTE='0xcaced41f1d1deb1c6c87e4499b96500ca9664621'
CORE='0x2ce9a5679e9fd04ba111a1f92236d739ffc4d124'
E='https://etherscan.io/'
PROJECTS={'TXS': {'proxy': '0x9967ab9be1b2632b56d5fa1e49d0fe76d99b4ce1', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0xf19308f923582a6f7c465e5ce7a9dc1bec6665b1', 'token': '0x4ee092e12f1ca20684f416008f14baa1e86cc660', 'asset': 'TITANX', 'id': '0x37fa6a54975cdc6549ee0862df514515077e30a727ce409ab8c891bdcd78d822', 'tax': 33300, 'display': 'BuilDeFi · TXS (0x4ee092…)', 'path': 'ETH（包装为 WETH） → TITANX → TXS', 'destination': '池内输出扣除 3.33%，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-21 21:43:59', 'limit': '仅指本注册表发行的 0x4ee092e1…。12 月已核 8 笔。另排除 1 笔目标池输出为零的事件。第二版买方源码未配对，按部署代码与调用复核。'}, 'BTJ': {'proxy': '0x391ad6f9c4443866d3d9edb9cdbd26306afcbf3a', 'implementation': '0x75ef8a999ec8cbfc1f9529fe5af1b4c697633568', 'hook': '0x803d9db0f5dc76591663c1991fe4f0ba4156bacc', 'quote': '0xaa26754dd0c8310cb70f3b66daeab52c8cff3c30', 'token': '0xc496aa020be20abbb22081833ef08af7bfed7f17', 'asset': 'H420', 'id': '0x13da7a3d0fa5fb55ba192efea44e00a8ae2c563e28be5dc68b43d0f9db95abdd', 'tax': 0, 'display': 'BuilDeFi · BTJ (0xc496aa…)', 'path': 'ETH（包装为 WETH） → TITANX → H420 → BTJ', 'destination': '池内输出未见代币扣减，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-17 14:06:59', 'limit': '仅指本注册表发行的 0xc496aa02…。12 月已核 6 笔。第一版只查询注册表现行 Hook。'}, 'ACHILLES': {'proxy': '0xe93ea4a3e1c204b58f276e97542d5753311a18ac', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0xcee4f4221400c3126b42814cd12da1408cabd40e', 'token': '0x64fcf7a5cab8de3700617464ec5cb07d3ad285d1', 'asset': 'ALXNDRIA', 'id': '0xb596f786d2c98d7641d1bc1256cbf5f1435c8b8b0aa9766a73d9bec1e5c26e2c', 'tax': 0, 'display': 'BuilDeFi · ACHILLES (0x64fcf7…)', 'path': 'ETH（包装为 WETH） → TITANX → DRAGONX → ERIKX → ALXNDRIA → ACHILLES', 'destination': '池内输出未见代币扣减，Hook 额外交付单列', 'scope': '以太坊主网 2026-10-02 16:08:23', 'limit': '仅指本注册表发行的 0x64fcf7a5…。12 月已核 6 笔。第二版买方源码未配对，按部署代码与调用复核。'}, 'EOS': {'proxy': '0xa760313e47bfec6ae9a04be6ff806ed6798ea832', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0xaa26754dd0c8310cb70f3b66daeab52c8cff3c30', 'token': '0x6593c5160b519b8c8ba08f5d1f32d9a27ab7a299', 'asset': 'H420', 'id': '0x8db111fda9df681a70fed908e10ab52a391ef4a5ae5f937cebf9a0f7ecbbdfe8', 'tax': 20000, 'display': 'BuilDeFi · EOS (0x6593c5…)', 'path': 'ETH（包装为 WETH） → TITANX → H420 → EOS', 'destination': '池内输出扣除 2%，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-20 17:56:23', 'limit': '仅指本注册表发行的 0x6593c516…。12 月已核 5 笔。第二版买方源码未配对，按部署代码与调用复核。'}, 'BOS': {'proxy': '0x14c8c369727b83433e2e8d1e5f7506b9ff307c74', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0xcdca2d80601204d6e00e84377cd53dffd925377c', 'token': '0x6a95bd6191a6cc1fc28dbfc3551e5e9c64960870', 'asset': 'BST', 'id': '0xd9aa24b84d61025ce0d7c1536382ed98235e7084a54d4dcf8771aa505946f8ee', 'tax': 0, 'display': 'BuilDeFi · BOS (0x6a95bd…)', 'path': 'ETH（包装为 WETH） → TITANX → H420 → BTJ → BST → BOS', 'destination': '池内输出未见代币扣减，Hook 额外交付单列', 'scope': '以太坊主网 2026-08-17 19:05:47', 'limit': '仅指本注册表发行的 0x6a95bd61…。12 月已核 5 笔。第二版买方源码未配对，按部署代码与调用复核。'}, 'VTECH': {'proxy': '0x5c0638030318fc471bd8b948ca285a6bb2e17959', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0x58d7fa7356d68c494c2de09f95d55c2ff2d38bd3', 'token': '0x646bc5777a0a25eeb745b84f63b4eb26009936cc', 'asset': 'AU', 'id': '0x5643e1f0d8220401c60bed3637f39637d29e389a6f362d1a54e809e5f23dce04', 'tax': 0, 'display': 'BuilDeFi · VTECH (0x646bc5…)', 'path': 'ETH（包装为 WETH） → TITANX → ORX → AU → VTECH', 'destination': '池内输出未见代币扣减，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-20 04:57:11', 'limit': '仅指本注册表发行的 0x646bc577…。12 月已核 4 笔。第二版买方源码未配对，按部署代码与调用复核。'}, 'BST': {'proxy': '0xfbf703d2bce40bbb4c74578188c3420f6c432eed', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0xc496aa020be20abbb22081833ef08af7bfed7f17', 'token': '0xcdca2d80601204d6e00e84377cd53dffd925377c', 'asset': 'BTJ', 'id': '0x424283b367104a7e3eb9f4564c89756dfcdd1f6bad1a4a1529c31993342a3fbb', 'tax': 50000, 'display': 'BuilDeFi · BST (0xcdca2d…)', 'path': 'ETH（包装为 WETH） → TITANX → H420 → BTJ → BST', 'destination': '池内输出扣除 5%，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-28 19:04:59', 'limit': '仅指本注册表发行的 0xcdca2d80…。12 月已核 4 笔。第二版买方源码未配对，按部署代码与调用复核。'}, 'MUNCH': {'proxy': '0x4c34f4c5f99fd6083767fcea59ad980fc8441aea', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0xaa26754dd0c8310cb70f3b66daeab52c8cff3c30', 'token': '0x88e2479e2c401a0c6f715aa57c5e1ea5a39ef76d', 'asset': 'H420', 'id': '0xcc51f0755b21cb66adb6ca1aff38a7545dfc54e39e58d692bb06c327fb04ce11', 'tax': 42000, 'display': 'BuilDeFi · MUNCH (0x88e247…)', 'path': 'ETH（包装为 WETH） → TITANX → H420 → MUNCH', 'destination': '池内输出扣除 4.2%，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-30 18:43:11', 'limit': '仅指本注册表发行的 0x88e2479e…。12 月已核 4 笔。第二版买方源码未配对，按部署代码与调用复核。'}, 'TBTC': {'proxy': '0x7e0ae645122755ce2b337a5e20e718d3b9964443', 'implementation': '0x75ef8a999ec8cbfc1f9529fe5af1b4c697633568', 'hook': '0x803d9db0f5dc76591663c1991fe4f0ba4156bacc', 'quote': '0x9f278dc799bbc61ecb8e5fb8035cbfa29803623b', 'token': '0x6cf92f7752f97350417548c70333b8e0acb7d8e2', 'asset': 'BDX', 'id': '0xe7f34d84826be58565e9159eef823c7919a9718c950c306fef6214a724b2fdd5', 'tax': 81500, 'display': 'BuilDeFi · TBTC (0x6cf92f…)', 'path': 'ETH（包装为 WETH） → TITANX → DRAGONX → BDX → TBTC', 'destination': '池内输出扣除 8.15%，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-18 03:09:35', 'limit': '仅指本注册表发行的 0x6cf92f77…。12 月已核 4 笔。第一版只查询注册表现行 Hook。'}, 'A8': {'proxy': '0x042db8604724d83c8d73e2820eb1d8827696223f', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0x9e06d2b3823c415033a39ba5fd8596629f5186a5', 'token': '0x0830efb647eafad8cf089d22b64defcdeb110d36', 'asset': 'OMEGA', 'id': '0xe6f7a788650b2cd476fdd5b45d6b62ad3dbf8dd2eab20db78b7ea3e9360922e7', 'tax': 50000, 'display': 'BuilDeFi · A8 (0x0830ef…)', 'path': 'ETH（包装为 WETH） → TITANX → ORX → AU → OMEGA → A8', 'destination': '池内输出扣除 5%，Hook 额外交付单列', 'scope': '以太坊主网 2026-08-15 06:27:35', 'limit': '仅指本注册表发行的 0x0830efb6…。12 月已核 4 笔。第二版买方源码未配对，按部署代码与调用复核。'}, 'EF': {'proxy': '0x7e76e28d1a4c8bb2a75d681599b507497d245b13', 'implementation': '0x75ef8a999ec8cbfc1f9529fe5af1b4c697633568', 'hook': '0x803d9db0f5dc76591663c1991fe4f0ba4156bacc', 'quote': '0xaa26754dd0c8310cb70f3b66daeab52c8cff3c30', 'token': '0xcee011f5207dfe15d65ef8730cef520d460ab6a8', 'asset': 'H420', 'id': '0x21f6a8cacf76edc0c59752d4119c4013a132f3e1510bd6efa828229578ef913b', 'tax': 36900, 'display': 'BuilDeFi · EF (0xcee011…)', 'path': 'ETH（包装为 WETH） → TITANX → H420 → EF', 'destination': '池内输出扣除 3.69%，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-18 21:50:23', 'limit': '仅指本注册表发行的 0xcee011f5…。12 月已核 4 笔。第一版只查询注册表现行 Hook。'}, 'APEXIONX': {'proxy': '0x09b596e0ed8abfa5f16c44f12b3f13c6276f4ebd', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0x96a5399d07896f757bd4c6ef56461f58db951862', 'token': '0x94d6a872a7d555da13e9a1d227a10116e7c35ffe', 'asset': 'DRAGONX', 'id': '0x2b692e758a30f6e5bda579cbd7752c4ab859bff14829ff63d69f6e7b9ded6b46', 'tax': 88800, 'display': 'BuilDeFi · APEXIONX (0x94d6a8…)', 'path': 'ETH（包装为 WETH） → TITANX → DRAGONX → APEXIONX', 'destination': '池内输出扣除 8.88%，Hook 额外交付单列', 'scope': '以太坊主网 2026-10-05 23:50:47', 'limit': '仅指本注册表发行的 0x94d6a872…。12 月已核 4 笔。第二版买方源码未配对，按部署代码与调用复核。仅一个自然月有成交，跨月复用待核。'}, 'S420': {'proxy': '0xd4f085c8e7eb4eab22d3bd1e516428f9e49a1a93', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0xaa26754dd0c8310cb70f3b66daeab52c8cff3c30', 'token': '0xc8b5dbe3dbdaede2f6816a51446f8e03a64d9940', 'asset': 'H420', 'id': '0x3f3b405f8f4704d230137ed0c6767bc3e4e257fece852800010c310c382982e5', 'tax': 42000, 'display': 'BuilDeFi · S420 (0xc8b5db…)', 'path': 'ETH（包装为 WETH） → TITANX → H420 → S420', 'destination': '池内输出扣除 4.2%，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-20 02:17:11', 'limit': '仅指本注册表发行的 0xc8b5dbe3…。12 月已核 3 笔。第二版买方源码未配对，按部署代码与调用复核。'}, 'SYM': {'proxy': '0x9058a6268f21a81c372c3c5c97e2985bb91051bf', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0x58d7fa7356d68c494c2de09f95d55c2ff2d38bd3', 'token': '0x27a4e5c6b5d1007e7acf0afa5b02de3841fb5bfc', 'asset': 'AU', 'id': '0x31d65123187f26a00dd5fd0ef59991c0f4c6d2f1601d5142a5ffe7749cc98345', 'tax': 25000, 'display': 'BuilDeFi · SYM (0x27a4e5…)', 'path': 'ETH（包装为 WETH） → TITANX → ORX → AU → SYM', 'destination': '池内输出扣除 2.5%，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-30 18:41:35', 'limit': '仅指本注册表发行的 0x27a4e5c6…。12 月已核 3 笔。第二版买方源码未配对，按部署代码与调用复核。'}, 'ERIKX': {'proxy': '0xc2fd3e1d73cff0edfe08c63b2ba3a544c68b74b4', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0x96a5399d07896f757bd4c6ef56461f58db951862', 'token': '0x882d6e62e87f129cd058d4bd49dcd86811d73721', 'asset': 'DRAGONX', 'id': '0xc67f95123c82b39cc09dea487d54dad669a64fe0c60510ce42bc6fe8db34be3c', 'tax': 0, 'display': 'BuilDeFi · ERIKX (0x882d6e…)', 'path': 'ETH（包装为 WETH） → TITANX → DRAGONX → ERIKX', 'destination': '池内输出未见代币扣减，Hook 额外交付单列', 'scope': '以太坊主网 2026-08-31 22:30:47', 'limit': '仅指本注册表发行的 0x882d6e62…。12 月已核 3 笔。第二版买方源码未配对，按部署代码与调用复核。'}, 'LOUNGE': {'proxy': '0x5b5b0af28876f0648f37744d580c3a35c72cbbcc', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0x6fba5157f650de083bf8ca1b19cb172dc511843d', 'token': '0xf804f85a07db19f9333de93d2ce505c3e09fc4e2', 'asset': 'SMOKE', 'id': '0x6ea993179ba800970e64c6c3c7753089558eb75d41342a1ceaa6e9239bc20943', 'tax': 120000, 'display': 'BuilDeFi · LOUNGE (0xf804f8…)', 'path': 'ETH（包装为 WETH） → TITANX → X28 → SMOKE → LOUNGE', 'destination': '池内输出扣除 12%，Hook 额外交付单列', 'scope': '以太坊主网 2026-09-13 20:22:35', 'limit': '仅指本注册表发行的 0xf804f85a…。12 月已核 3 笔。第二版买方源码未配对，按部署代码与调用复核。'}, 'SHAGGY': {'proxy': '0x9155f93286ea86a3e3481b65c07435d2259fb0cf', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0xc496aa020be20abbb22081833ef08af7bfed7f17', 'token': '0xddb52215178efd89f0807304969c747cd0f14379', 'asset': 'BTJ', 'id': '0x3b853f6d353b9b1c76a9a90593cd983ae04cab8d8f4712819d1352ff836e5c3e', 'tax': 28000, 'display': 'BuilDeFi · SHAGGY (0xddb522…)', 'path': 'ETH（包装为 WETH） → TITANX → H420 → BTJ → SHAGGY', 'destination': '池内输出扣除 2.8%，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-23 15:12:11', 'limit': '仅指本注册表发行的 0xddb52215…。12 月未见合格执行，保留历史。另排除 1 笔目标池输出为零的事件。第二版买方源码未配对，按部署代码与调用复核。'}, 'W': {'proxy': '0x7ef721c4d37f239845692f91ce0499b93fa0077c', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0xc496aa020be20abbb22081833ef08af7bfed7f17', 'token': '0x3f90c48332fdf41c9fb59e82c46d41b753a6f8ef', 'asset': 'BTJ', 'id': '0x541b21baf612d20a60b5203a99e44718bae0f2ef79d148b547c2b22f677e1e71', 'tax': 30000, 'display': 'BuilDeFi · W (0x3f90c4…)', 'path': 'ETH（包装为 WETH） → TITANX → H420 → BTJ → W', 'destination': '池内输出扣除 3%，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-23 15:03:23', 'limit': '仅指本注册表发行的 0x3f90c483…。12 月未见合格执行，保留历史。第二版买方源码未配对，按部署代码与调用复核。'}, 'CHEW': {'proxy': '0xa551786a3c9b911f862d928660652e164fae1f77', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0xc496aa020be20abbb22081833ef08af7bfed7f17', 'token': '0x5d8206d4829b84278e7f9a2400b0160f4f9ab3a8', 'asset': 'BTJ', 'id': '0x11ee379d3159994f0201c5720aad778a0742d3db09db75a4f915bb67608dbc0d', 'tax': 20000, 'display': 'BuilDeFi · CHEW (0x5d8206…)', 'path': 'ETH（包装为 WETH） → TITANX → H420 → BTJ → CHEW', 'destination': '池内输出扣除 2%，Hook 额外交付单列', 'scope': '以太坊主网 2026-07-22 19:51:35', 'limit': '仅指本注册表发行的 0x5d8206d4…。12 月未见合格执行，保留历史。第二版买方源码未配对，按部署代码与调用复核。'}}
def check(x):
    if not x:raise ValueError('BuilDeFi terminal pool, funding or settlement mismatch')
def money(v):
    with localcontext()as c:
        c.prec=85
        return format(D(v)/10**18,'f')
@lru_cache(maxsize=19)
def trusted(symbol):
    f=Path(__file__).resolve().parents[1]/RUN/symbol.lower()
    return {(r['tx'],r['log']):r for r in records(f,'swaps')}
def leg(s,r):
    p=PROJECTS[s]
    check(r['symbol']==s and r['v']=='registry48.2'and r['kind']=='direct'and r['chain']=='1'and not r['flag'])
    check(r['payer']==r['entry']==r['recipient']==p['proxy']and r['implementation']==p['implementation']and r['registry']==CORE and r['route']==ROUTE)
    check(r['hook']==p['hook']and r['input_token']==p['quote']and r['output_token']==p['token'])
    check(r['pool']==P and r['pool_id']==p['id']and r['pool_url']=='https://app.uniswap.org/explore/pools/ethereum/'+p['id'])
    check(r['input']==p['asset']and r['output']==s and r['input_decimals']==r['output_decimals']=='18'and r['protocol']=='Uniswap V4')
    check(r['url']==E+'tx/'+r['tx']+'#eventlog'and r['fee_ppm']=='10000'and r['spacing']=='200')
    check(r['pool_call'].startswith(r['route_call']+'.')and r['zero_for_one']==str(int(p['quote']<p['token'])))
    order=[int(r[k])for k in ('log','received_via','received_log','burn_log','event_log')]
    check(order==sorted(set(order)))
    spent,refund,cost,real,net,gross,tax,received,inventory,burn=[int(r[k])for k in 'operator_budget_raw refund_raw paid_raw settled_raw route_raw amount_raw tax_raw received_raw inventory_raw burn_raw'.split()]
    check(spent==net+refund and net>0 and 0<=refund<=spent*int(r['operator_cap_bps'])//10000)
    check(real>=cost>0 and real-cost==int(r['extra_in_raw']) and gross>0 and inventory>=0)
    check(gross+int(r['extra_out_raw'])==received+tax and received>0 and burn==received+inventory)
    check(tax==gross*int(r['tax_ppm'])//10**6 and int(r['tax_ppm'])==p['tax'] and bool(tax)==bool(r['tax_log']))
    check(r['variant']==('split'if int(r['extra_out_raw'])else'standard')and bool(int(r['extra_out_raw']))==bool(r['extra_log']))
    if p['quote']==ZERO:check(real==net)
    else:check(int(r['n_hops'])>=2)
    with localcontext()as c:
        c.prec=85
        check(D(r['paid'])*10**18==cost and D(r['amount'])*10**18==gross)
        a,b=D(r['sqrt0']),D(r['sqrt1'])
        if r['zero_for_one']=='1':x,y,m=D(2**192)/a**2,D(2**192)/b**2,((a/b)**2-1)*100
        else:x,y,m=a**2/D(2**192),b**2/D(2**192),((b/a)**2-1)*100
        check(D(r['before'])==x and D(r['after'])==y and D(r['move_pct'])==m)
    return dict(pool=P,poolId=p['id'],poolUrl=r['pool_url'],pos=int(r['log']),input=p['asset'],output=s,paid=r['paid'],amount=r['amount'],before=r['before'],after=r['after'],move=float(r['move_pct']))
def check_leg(e,l,s):
    check(s in PROJECTS and e['kind']=='direct')
    r=trusted(s).get((e.get('id'),str(l.get('pos'))))
    check(r and e['block']==int(r['block'])and e['time']==r['utc']and e['url']==r['url']and l==leg(s,r))
def join(root,by):
    for s,p in PROJECTS.items():
        check(not by.get(s,{}).get('events'))
        f=root/RUN/s.lower();cp=json.loads((f/'checkpoint.json').read_text())
        check(cp['chain']==1 and cp['rule']=='registry48.2'and cp['pool_id']==p['id'])
        for fn,digest in cp['sha'].items():check(hashlib.sha256((f/fn).read_bytes()).hexdigest()==digest)
        raw={r['tx']:r for r in records(f,'transactions')}
        market={(r['tx'],r['log']):r for r in records(f,'market')if r['assigned']=='True'}
        flow={(r['tx'],r['log']):r for r in records(f,'flow')}
        expense={(r['tx'],r['log']):r for r in records(f,'ledger') if r['kind']=='expense'}
        hops={}
        for r in records(f,'hops'):hops.setdefault(r['tx'],[]).append(r)
        split={(r['tx'],r['log']):r for r in records(f,'split')}
        depth={(r['tx'],r['log']):r for r in records(f,'trade_depth')}
        unrelated={r['tx']for r in records(f,'other_routes')}
        check(unrelated.isdisjoint(raw))
        dropped={r['tx']for r in records(f,'exceptions')}
        check(dropped.isdisjoint(raw))
        out=[];qty=paid=0
        for r in records(f,'swaps'):
            h=r['tx'];m=market.pop((h,r['log']));t=raw.pop(h)
            check(all(r[k]==v for k,v in t.items()))
            check(m['hash']==r['hash'] and m['output']==r['amount_raw']and m['cost']==r['paid_raw'])
            check(m['sqrt0']==r['sqrt0']and m['sqrt1']==r['sqrt1']and m['fee_ppm']==r['fee_ppm']and m['sender']==r['router'])
            a=flow[h,r['received_log']];b=flow[h,r['burn_log']];d=expense[h,r['event_log']]
            check(a['sender']==ROUTE and b['sender']==a['recipient']==p['proxy']and b['recipient']==ZERO)
            check(a['raw']==r['received_raw']and b['raw']==r['burn_raw']and b['after']=='0')
            check(-int(d['delta'])==int(r['operator_budget_raw']))
            legs=hops[h]
            check(len(legs)==int(r['n_hops'])and legs[0]['real']==r['route_raw'])
            check(all(a['received']==b['real']and a['output']==b['input']for a,b in zip(legs,legs[1:])))
            check(sum(j['final']=='True'for j in legs)==1 and legs[-1]['log']==r['log']and legs[-1]['out']==r['amount_raw'])
            qty+=int(r['amount_raw']);paid+=int(r['paid_raw'])
            note=f"预算 {money(r['operator_budget_raw'])} ETH，操作员补偿 {money(r['refund_raw'])} ETH。"
            x=split.pop((h,r['log']))
            check(x['variant']==r['variant'] and x['pool_id']==p['id'] and x['gross']==r['amount_raw'] and x['pool_cost']==r['paid_raw'])
            check(x['supply']==r['extra_out_raw'] and x['tax']==r['tax_raw'] and x['received']==r['received_raw'])
            check(int(x['input_tax'])+int(x['to_hook'])==int(r['extra_in_raw']) and int(x['input_tax'])==int(r['settled_raw'])*int(x['input_tax_bps'])//10000)
            if int(x['input_tax']):note+=f"末段输入扣减 {money(x['input_tax'])} {p['asset']}。"
            if int(x['to_hook']):note+=f"另有 {money(x['to_hook'])} {p['asset']} 支付给 Hook。"
            if len(legs)>1:note+=f"经过 {len(legs)} 个池，图中只计末段。"
            if int(r['extra_out_raw']):note+=f"Hook 额外交付 {money(r['extra_out_raw'])} {s}，与池内输出分开。"
            if int(r['tax_raw']):note+=f"输出扣减 {money(r['tax_raw'])} {s}。"
            note+=f"到账 #{r['received_log']}，实收 {money(r['received_raw'])} {s}，销毁 #{r['burn_log']}，回购事件 #{r['event_log']}。"
            if int(r['inventory_raw']):note+='另有旧库存销毁，已剔除。'
            lp=depth.pop((h,r['log']))
            check(lp['active_after']==m['liquidity']and lp['sqrt_before']==r['sqrt0']and lp['sqrt_after']==r['sqrt1'])
            note+=f" 活跃流动性 L 从 {lp['active_before']} 到 {lp['active_after']}，同笔非零增减仓 {lp['same_tx_mods']} 次。L 只衡量该池当前价位的深度。"
            out.append(dict(id=h,time=r['utc'],block=int(r['block']),url=r['url'],label='指定执行人触发回购销毁',kind='direct',legs=[leg(s,r)],note=note))
        check(len(split)==len(dropped) and {x[0]for x in split}==dropped and all(int(x['gross'])==0 for x in split.values()))
        edges=list(records(f,'edges'))
        check(not depth and not raw and not market and len(out)==cp['count'] and edges[-1]['hash']==cp['hash'])
        check(sum(int(i['paid'])for i in edges)==paid and sum(int(i['gross'])for i in edges)==qty)
        a='../'+RUN+s.lower()+'/'
        by[s]=dict(symbol=s,name=p['display'],chain='Ethereum',kind='direct',
          rule='注册合约指定操作员，由操作员选择预算、最少收币量与截止时间。合约检查可用资金和补偿上限。不保证固定时刻或连续执行。',
          path=p['path']+'。剔除操作员补偿、前置换汇及 Hook 单独交付，图中只计目标池的真实成交。',
          destination=p['destination']+'。回购合约收到后销毁。池内输出和买方实收分别列在交易详情。',
          scope=p['scope']+' 至 '+cp['through'].replace('T',' ')[:19]+' UTC。'+p['limit']+'未启用监控。',
          actors=[dict(label=k,address=x,url=E+'address/'+x+'#code')for k,x in [('回购代理',p['proxy']),('执行实现',p['implementation']),('路由',ROUTE),('目标代币',p['token']),('池规则',p['hook'])]],
          source=a+'核验.md',guide=a+'图解.md',chart=a+'scatter.html',pack=a+'README.md',changes=list(records(f,'changes')),events=out)
