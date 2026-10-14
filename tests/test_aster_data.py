import copy
import datetime as dt
import unittest
from scripts import aster_data as a


class AsterEvidence(unittest.TestCase):
    def fixture(self):
        tx_hash, block_hash = '0x'+'1'*64, '0x'+'2'*64
        stamp = int(dt.datetime(2026,10,5,8,35,21,tzinfo=dt.timezone.utc).timestamp())
        block = {'hash':block_hash,'number':'0x100','timestamp':hex(stamp)}
        tx = {'hash':tx_hash,'blockHash':block_hash,'blockNumber':'0x100'}
        log = {'address':a.TOKEN,'topics':[a.TRANSFER,'0x'+a.TEAM[2:].rjust(64,'0'),'0x'+a.DEAD[2:].rjust(64,'0')],
               'data':hex(310896613*10**16),'logIndex':'0x3','removed':False}
        receipt = {'transactionHash':tx_hash,'blockHash':block_hash,'blockNumber':'0x100','status':'0x1','logs':[log]}
        wrap = lambda pairs: [{'id':key,'result':value} for key,value in pairs]
        raw = {a.BLOCK:wrap([('chain-id','0x38'),('block',block)]),
               a.SUPPLY:wrap([('chain-id','0x38'),('supply-block',block),('total',hex(8000000000*10**18)),
                              ('decimals','0x12'),('dead',hex(207367327*10**18)),('team',hex(370413857*10**18)),('code','0x6000')]),
               a.TRANSACTIONS:wrap([('chain-id','0x38'),('tx-'+tx_hash,tx),('receipt-'+tx_hash,receipt)]),
               a.BLOCKS:wrap([('chain-id','0x38'),('block-'+block_hash,block)])}
        registry = {'records':[{'transaction_hash':tx_hash,'from_address':a.TEAM}]}
        return raw,registry

    def test_supply_keeps_contract_total_distinct_from_dead_and_burn_samples(self):
        raw,registry=self.fixture();out=a.compile_sources(raw,{},registry,'2026-10-12')
        self.assertEqual(out['onchain_supply']['tokens'],8000000000)
        self.assertEqual(out['onchain_supply']['economic_supply_net_dead'],7792632673)
        self.assertFalse(out['passive_burns']['complete'])
        self.assertAlmostEqual(out['passive_burns']['records'][0]['tokens'],3108966.13)
        self.assertIsNone(out['passive_burns']['records'][0]['usd'])

    def test_supply_rejects_different_pinned_block(self):
        raw,registry=self.fixture();raw[a.SUPPLY][1]['result']=dict(raw[a.SUPPLY][1]['result'],hash='0x'+'3'*64)
        self.assertIsNone(a.compile_sources(raw,{},registry,'2026-10-12')['onchain_supply'])

    def test_only_issuer_tagged_aster_reserve_to_dead_counts(self):
        for field,value in [('address','0x'+'9'*40),('to','0x'+'0'*64),('from','0x'+'1'*64)]:
            raw,registry=self.fixture();log=raw[a.TRANSACTIONS][2]['result']['logs'][0]
            if field=='address':log['address']=value
            else:log['topics'][2 if field=='to' else 1]=value
            result=a.compile_sources(raw,{},registry,'2026-10-12')['passive_burns']
            self.assertEqual(result['records'],[]);self.assertTrue(result['issues'])

    def test_failed_receipt_and_unfinished_day_do_not_become_burns(self):
        raw,registry=self.fixture()
        self.assertEqual(a.compile_sources(raw,{},registry,'2026-10-04')['passive_burns']['records'],[])
        raw[a.TRANSACTIONS][2]['result']['status']='0x0'
        self.assertEqual(a.compile_sources(raw,{},registry,'2026-10-12')['passive_burns']['records'],[])

    def test_rpc_wrong_chain_duplicate_or_missing_results_are_rejected(self):
        job=a.block_job();valid=[{'id':'chain-id','result':'0x38'},{'id':'block','result':{'hash':'ok'}}]
        self.assertTrue(a.valid_response(a.BLOCK,valid,job[2]))
        for response in [valid[:1],valid+[valid[0]],[{'id':'chain-id','result':'0x1'},valid[1]],
                         [{'id':'chain-id','result':'not-hex'},valid[1]]]:
            self.assertFalse(a.valid_response(a.BLOCK,response,job[2]))

    def test_cash_audit_uses_buy_fills_not_sell_not_99_percent_budget(self):
        payload=a.fills_job(1000,2000)[2]
        self.assertEqual(payload['params'][0],'0xa0edBaBcb48034e368de286b49F9603C7AfA1b60')
        raw={'result':{'address':a.BUYBACK,'fills':[{'symbol':'ASTERUSDT','side':'BUY','price':'0.7','qty':'10','time':1000},
              {'symbol':'ASTERUSDT','side':'SELL','price':'0.7','qty':'999','time':1200}]}}
        self.assertTrue(a.valid_response('aster-fills-test',raw,payload))
        cash,tokens,count=a.fill_totals(raw)
        self.assertEqual(str(cash),'7.0');self.assertEqual(tokens,10);self.assertEqual(count,1)
        raw['result']['fills'][0]['time']=2001
        self.assertFalse(a.valid_response('aster-fills-test',raw,payload))


if __name__=='__main__':
    unittest.main()
