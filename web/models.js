// Economic scope is separate from the API field name. Reserve burns do not
// establish income, buyback cash spending or a shareholder profit claim.
export const isReserveBurn = project => project.flow?.mode === 'reserve_and_gas_burn' || project.capture?.kind === 'reserve_burn';
export const hasIncomeLinkedCapture = project => !isReserveBurn(project) && project.capture?.income_linked !== false;
export const HOLDER_RETURN_RULE = '仅计入持有原代币的分配及回购／销毁间接价值；不计转换、包装、质押、锁仓参与或提供流动性才能获得的收益。';

// Scope is independent of whether a provider reports a valid numeric amount.
// An unresolved historical split is unknown, rather than a zero holder return.
export function passiveHolderScope(project, window) {
  const capture = project.capture || {};
  const note = typeof capture.passive_scope_note === 'string' ? capture.passive_scope_note : '';
  if (capture.holder_requires_action === true) {
    return {eligible:false, status:'requires_action', note:['需额外操作才能获得的收益不计入原币持有收益。',note].filter(Boolean).join(' ')};
  }
  const from = capture.passive_scope_from;
  const start = window?.holders?.start;
  if (typeof from === 'string' && from && (typeof start !== 'string' || !start || start < from)) {
    const customBoundary=typeof capture.passive_scope_boundary_note==='string' && capture.passive_scope_boundary_note.trim();
    const boundary=customBoundary ? capture.passive_scope_boundary_note : '历史统计尚未拆分原币持有收益与需额外操作的收益，合规金额未知。';
    return {eligible:false, status:'historical_unseparated', note:[boundary,note].filter(Boolean).join(' '),
      ...(customBoundary ? {label:'历史口径待核'} : {})};
  }
  return {eligible:true, status:'eligible', note:note || HOLDER_RETURN_RULE};
}
export const statisticLabel = project => project.flow?.revenue_stat_label ||
  (project.flow?.revenue_is_income === false ? project.capture?.stat_label || `${project.ticker} 非营业收入统计` : '协议所得收入');
export const isHypeFeeReconciliation = project => Boolean(project.fee_normalization && project.capture?.eligible_fee_policy &&
  (project.fee_normalization.reconciliation_kind === 'hype_eligible_fees' || project.ticker === 'HYPE'));
export const captureBadge = project => isReserveBurn(project) ? '季度销毁 + Gas销毁' :
  project.capture?.label_short || (project.capture?.kind === 'burn' ? '经济销毁' : project.capture?.kind === 'mixed-uncertain' ? '产品去向待核' : '回购保留');

// Preserve chain-specific observation fields rather than describing an EVM
// contract call as a Solana mint account or its block number as a finalized slot.
export function onchainSupplySummary(project) {
  const observation=project.onchain_supply;
  if (!observation || typeof observation!=='object') return null;
  const supplied=value=>value===null || value===undefined || value==='' ? '未知' : String(value);
  const authority=value=>value===null ? 'null' : supplied(value);
  const unit=project.ticker || '';
  const evm=String(observation.chain || '').toLowerCase()==='bsc' || Boolean(observation.contract);
  const solana=!evm && (String(observation.chain || '').toLowerCase()==='solana' || Object.hasOwn(observation,'slot')
    || Object.hasOwn(observation,'mint_authority'));
  const fields=evm ? [
    {label:'代币合约',value:supplied(observation.contract)},
    {label:'合约 totalSupply',value:supplied(observation.exact_tokens),unit},
    {label:'销毁地址余额',value:supplied(observation.dead_exact_tokens),unit},
    {label:'总量减销毁地址余额（参考）',value:supplied(observation.economic_supply_net_dead),unit},
    {label:'已标记团队来源地址余额',value:supplied(observation.team_source_balance),unit},
    {label:'核验区块',value:supplied(observation.block_number)},
    {label:'区块时间',value:supplied(observation.observed_at)},
  ] : solana ? [
    {label:'实际 mint supply',value:supplied(observation.exact_tokens),unit},
    {label:'mint / freeze authority',value:authority(observation.mint_authority)+' / '+authority(observation.freeze_authority)},
    {label:'finalized slot',value:supplied(observation.slot)},
  ] : [{label:'供应观察量',value:supplied(observation.exact_tokens),unit}];
  const keys=Array.isArray(observation.proof_source_keys) ? observation.proof_source_keys : [];
  const candidates=[observation,...(Array.isArray(observation.sources)?observation.sources:[]),
    ...(project.data_sources || []).filter(source=>keys.includes(source.source_key)
      || Boolean(observation.source_key) && source.source_key===observation.source_key)];
  const sources=[...new Map(candidates.filter(source=>source.url || source.response_path)
    .map(source=>[source.response_path || source.url,source])).values()];
  return {chain:observation.chain || (solana?'Solana':'未知链'),fields,sources,retrievedAt:supplied(observation.retrieved_at),
    note:[observation.note,solana&&project.ticker==='PUMP'?'Token-2022可能仍有其他扩展权限；不能概括所有权限已撤销。':null].filter(Boolean).join(' ')};
}
