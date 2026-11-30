const labels = {"joined": "通过", "missing-tile": "缺图块", "not-adjacent": "不相邻", "edge-mismatch": "边线不符", "ready": "窗口合格", "too-short": "共同时间不足", "no-senior-paddler": "缺高等级划手", "paddler-already-paired": "划手已占艇位", "no-boat": "暂无艇位", "guide-limit": "超出带教容量", "advantage-not-established": "净胜未超要求", "evidence-incomplete": "证据不足", "fits": "可携运", "oversize": "超限", "missing-evidence": "缺有效规则", "conflict": "证据冲突", "dimensions-needed": "待补尺寸"};
const stages = ["paid_calibration"];
const element = (id) => document.getElementById(id);
const context = (text) => { element('context').textContent = text; };
function line(target, value) {
  const row = document.createElement('li');
  row.textContent = value;
  element(target).append(row);
  return row;
}
function metric(...values) {
  values.forEach((value, index) => { element(`metric${index}`).textContent = value; });
}
async function request(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}
function paint(report) {
  const {result} = report;
  const h = result.handoff;
  function at(name) {
    const row = report.stages.find((stage) => stage.stage === name && stages.includes(name));
    if (!row) throw new Error(`缺少核验阶段 ${name}`);
    return row.data;
  }
  element('inspection').replaceChildren();
  element('evidence').replaceChildren();
  element('decision').textContent = result.decision === 'issue-quota' ? '签发预售额度' : '暂停投放';
  element('decision').dataset.code = result.decision;
  const buckets = at('paid_calibration').bucket_report;
  metric(h.store_health.length, buckets.length, h.unassigned);
  context('横条为实测频率，右侧为预测均值。');
  for (const row of buckets) {
    const tag = line('inspection', `${row.store} · ${row.metric === 'click' ? '点击' : '付款'} · 桶 ${row.band + 1}`);
    const gauge = document.createElement('progress');
    gauge.max = 1;
    if (row.observed !== null) gauge.value = row.observed;
    gauge.setAttribute('aria-label', `${row.store} 实测频率`);
    tag.append(gauge, `${row.estimate === null ? '缺观测' : (row.estimate * 100).toFixed(1) + '%'} · ${row.size} 次`);
  }
  for (const store of h.store_health) {
    const quota = h.allocations.find((row) => row.store === store.store)?.slots ?? 0;
    line('evidence', `${store.store} · ${store.ready ? '通过校准' : '需复核'} · ${quota} 席`);
  }
  if (!element('evidence').children.length) line('evidence', '本单据无可列出的记录');
}
async function calculate() {
  const mode = element('scenario').value;
  const route = '/api/scenarios/' + mode;
  element('source').href = route;
  element('run').disabled = true;
  element('scenario').disabled = true;
  element('status').textContent = '正在核验';
  try {
    const packet = await request(route);
    const report = await request('/api/run', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(packet.values)});
    paint(report);
    element('status').textContent = `核验凭据 ${report.receipt_sha256.slice(0,20)}`;
  } catch (error) {
    delete element('decision').dataset.code;
    element('decision').textContent = '核验失败';
    element('inspection').replaceChildren();
    element('evidence').replaceChildren();
    metric('—', '—', '—');
    context('');
    element('status').textContent = error.message;
  } finally {
    element('run').disabled = false;
    element('scenario').disabled = false;
  }
}
function paintAmendment(sheet) {
  element('inspection').replaceChildren();
  element('evidence').replaceChildren();
  element('decision').textContent = sheet.decision === 'issue-quota' ? '改单生效 · 签发预售额度' : '改单生效 · 暂停投放';
  element('decision').dataset.code = sheet.decision;
  metric(sheet.total_quota, sheet.frozen_old_quota.reduce((n, r) => n + r.slots, 0), sheet.remaining_integer_quota);
  context('已兑名额保留；未兑旧额按最新校准裁决继续有效或冻结。');
  for (const row of sheet.preserved_redemptions) line('inspection', `已兑保留 · ${row.store} · ${row.slots} 席`);
  for (const row of sheet.continued_old_quota) line('inspection', `旧额继续有效 · ${row.store} · ${row.slots} 席`);
  for (const row of sheet.frozen_old_quota) line('inspection', `旧额冻结 · ${row.store} · ${row.slots} 席`);
  for (const row of sheet.allocations) line('evidence', `${row.store} · ${row.slots} 席`);
  for (const store of sheet.uncalibrated_branches) line('evidence', `${store} · 两段未全过线 · 不新增额度`);
  if (!element('evidence').children.length) line('evidence', '本单据无可列出的记录');
  element('status').textContent = `改单额度单 · 剩余整数额度 ${sheet.remaining_integer_quota} · 核对${sheet.reconciled ? '通过' : '未通过'}`;
}
async function loadAmendment() {
  element('source').href = '/api/amendment';
  element('run').disabled = true;
  element('scenario').disabled = true;
  element('status').textContent = '正在复算改单';
  try {
    const report = await request('/api/amendment');
    paintAmendment(report.sheet);
  } catch (error) {
    delete element('decision').dataset.code;
    element('decision').textContent = '核验失败';
    element('inspection').replaceChildren();
    element('evidence').replaceChildren();
    metric('—', '—', '—');
    context('');
    element('status').textContent = error.message;
  } finally {
    element('run').disabled = false;
    element('scenario').disabled = false;
  }
}
function calculateSelected() {
  return element('scenario').value === 'amendment' && !element('scenario').disabled
    ? loadAmendment()
    : calculate();
}
element('run').addEventListener('click', calculateSelected);
element('print')?.addEventListener('click', () => window.print());
calculate();
