import {test} from 'node:test';
import assert from 'node:assert/strict';
import {decode, summarize} from '../web/amm-data.js';

const project = {pools: [{input:'USD',output:'COIN'}, {input:'ETH',output:'COIN'}]};
const row = decode([100,'test-tx',1,'direct','demo','',null,[
  [0,'1','10','5',1,2,2.02],
  [1,'2','0.1','4',2,0.025,0.0255],
  [0,'3','2','1',null,null,2.03]
]]);
test('one transaction, three swaps, only two known price changes',()=>{
  const result=summarize([row],project,'direct');
  assert.equal(result.trades.length,1);
  assert.equal(result.legs,3);
  assert.equal(result.points.length,2);
  assert.equal(result.median,1.5);
  assert.equal(result.outputs.get('COIN'),10);
  assert.equal(result.payments.get('USD'),12);
  assert.equal(result.payments.get('ETH'),0.1);
  assert.equal(result.counts.get(0).tx.size,1);
});
test('filtering one pool keeps the original transaction available to the diagram',()=>{
  const result=summarize([row],project,'direct',1);
  assert.equal(result.legs,1);
  assert.equal(result.points[0].row.legs.length,3);
});
test('linked and unclassified transfers never enter the direct total',()=>{
  const result=summarize([{...row,kind:'linked'},{...row,kind:'unknown'}],project,'direct');
  assert.equal(result.trades.length,0);
  assert.equal(result.median,null);
});
