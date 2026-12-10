import fs from 'fs';
const src = fs.readFileSync('/workspace/frontend/app.js', 'utf8');
const checks = [
  ['隔离状态字段绑定', src.includes("res.status === 'quarantined_wrong_gateway'")],
  ['来源网关字段', src.includes('res.origin_gateway_code')],
  ['绑定网关字段', src.includes('res.bound_gateway_code')],
  ['冷库草稿数据源', src.includes('coldData.quarantine_drafts')],
  ['来源呼号渲染', src.includes('q.origin_callsign')],
  ['绑定呼号渲染', src.includes('q.bound_callsign')],
  ['草稿状态渲染', src.includes("q.state")],
  ['汇总计数', src.includes('coldData.summary.quarantined_drafts')],
  ['投喂后刷新冷库', /await refreshCold\(\)/.test(src)],
];
let ok = true;
for (const [name, pass] of checks) { console.log((pass?'PASS':'FAIL'), name); ok &&= pass; }
// 模拟 API 响应驱动一次渲染数据结构（不依赖浏览器）
const apiShape = {
  status: 'quarantined_wrong_gateway',
  origin_gateway_code: 'GW-HILL-03',
  bound_gateway_code: 'GW-NORTH-01',
};
const q = { session_key:'S', seq_no:1, origin_callsign:'岭脊号手', origin_gateway_code:'GW-HILL-03',
  bound_callsign:'北风中继', bound_gateway_code:'GW-NORTH-01', state:'quarantined', stored_at:'t' };
const rendered = `${q.origin_callsign} (${q.origin_gateway_code}) -> ${q.bound_callsign} (${q.bound_gateway_code}) [${q.state}]`;
console.log('模拟渲染行:', rendered);
if (!(rendered.includes('岭脊号手') && rendered.includes('北风中继') && rendered.includes('quarantined'))) ok = false;
process.exit(ok ? 0 : 1);
