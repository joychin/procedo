# procedo-reference: feishu_card@0.4.0
# ruff: noqa: E501
"""移动审批响应式 H5 页面（参考实现 H＝宿主面，拷走随便改；数据全走 JSON API）。"""

from __future__ import annotations

_STYLE = """
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, system-ui, sans-serif; background: #f5f6f8; color: #1f2329; }
  .wrap { max-width: 560px; margin: 0 auto; padding: 14px; }
  .card { background: #fff; border-radius: 12px; padding: 16px; margin-bottom: 12px; box-shadow: 0 1px 4px rgba(0,0,0,.06); }
  .title { font-size: 17px; font-weight: 600; margin-bottom: 8px; }
  .meta { color: #646a73; font-size: 14px; line-height: 1.6; }
  button { width: 100%; min-height: 48px; font-size: 16px; border: 0; border-radius: 10px; margin-top: 10px; cursor: pointer; }
  .primary { background: #3370ff; color: #fff; }
  .danger { background: #f54a45; color: #fff; }
  .plain { background: #eff0f1; color: #1f2329; }
  input, textarea { width: 100%; padding: 12px; font-size: 16px; border: 1px solid #dee0e3; border-radius: 8px; margin-top: 8px; }
  #msg { white-space: pre-wrap; font-size: 14px; color: #3370ff; margin-top: 10px; }
</style>
"""

MOBILE_INDEX_HTML = f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>移动待办</title>{_STYLE}</head>
<body><div class="wrap">
  <div class="card">
    <div class="title">移动审批待办（数据来自 /api/todos JSON）</div>
    身份：<input id="as" value="u_bob" style="width:auto;padding:6px">
    <button class="plain" onclick="loadList()">刷新待办</button>
  </div>
  <div id="list"></div>
  <div id="msg"></div>
</div>
<script>
const qs = new URLSearchParams(location.search);
if (qs.get('as')) document.getElementById('as').value = qs.get('as');
function who() {{ return document.getElementById('as').value; }}
function esc(s) {{ return String(s).replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c])); }}
async function loadList() {{
  const r = await fetch('/api/todos?as=' + encodeURIComponent(who()));
  const data = await r.json();
  const box = document.getElementById('list');
  box.innerHTML = '';
  (data.items || []).forEach(item => {{
    const div = document.createElement('div');
    div.className = 'card';
    div.innerHTML = '<div class="title">' + esc(item.name) + '</div><div class="meta">' +
      esc(item.activity_code) + ' · 办理人 ' + esc(item.assignee || '候选池') + '</div>' +
      '<button class="plain" onclick="location.href=\\'/task/' + encodeURIComponent(item.task_id) + '?as=' + encodeURIComponent(who()) + '\\'">打开详情与操作</button>';
    box.appendChild(div);
  }});
  if (!(data.items || []).length) box.innerHTML = '<div class="card meta">暂无待办</div>';
}}
loadList();
</script></body></html>"""

TASK_DETAIL_HTML = f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>审批详情</title>{_STYLE}</head>
<body><div class="wrap">
  <div id="detail" class="card">加载中…</div>
  <div class="card">
    <div class="title">办理意见（驳回必填）</div>
    <input id="comment" placeholder="填写审批意见">
    <div id="action-fields"></div>
    <div id="buttons"></div>
  </div>
  <div id="msg"></div>
</div>
<script>
const taskId = location.pathname.split('/').pop();
const qs = new URLSearchParams(location.search);
const me = qs.get('as') || 'u_bob';
let actionSpecs = [];
const FIELD_LABELS = {{to: '转办给（用户ID）', users: '用户ID列表（逗号分隔）', target: '目标节点 code'}};
function esc(s) {{ return String(s).replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c])); }}
function fieldsOf(spec) {{
  const all = [...(spec.requires || []), ...(spec.policy || [])];
  return Array.from(new Set(all)).filter(f => f !== 'comment');
}}
function renderActionFields() {{
  const box = document.getElementById('action-fields');
  const shown = new Set();
  let html = '';
  actionSpecs.forEach(a => {{
    fieldsOf(a).forEach(f => {{
      if (shown.has(f)) return;
      shown.add(f);
      const req = (a.requires || []).includes(f);
      const label = FIELD_LABELS[f] || f;
      html += '<div class="meta" style="margin-top:8px">' + label + (req ? '（' + a.label + '必填）' : '（可选）') + '</div>' +
        '<input data-param-field="' + f + '" id="fld-' + a.action + '-' + f + '" placeholder="' + label + '">';
    }});
  }});
  box.innerHTML = html;
}}
async function loadDetail() {{
  const r = await fetch('/api/tasks/' + taskId + '?as=' + encodeURIComponent(me));
  const d = await r.json();
  const detail = document.getElementById('detail');
  if (!d.task) {{
    detail.innerHTML = '<div class="title">任务已处理或不存在</div><div class="meta">实例状态：' + esc(d.instance_state || 'unknown') + '</div>';
    document.getElementById('buttons').innerHTML = '';
    document.getElementById('action-fields').innerHTML = '';
    return;
  }}
  const t = d.task;
  detail.innerHTML = '<div class="title">' + esc(t.name) + '</div><div class="meta">节点：' + esc(t.activity_code) +
    '<br>办理人：' + esc(t.assignee || '候选池（请先认领）') + '<br>实例状态：' + esc(d.instance_state) + '</div>';
  actionSpecs = d.actions || [];
  renderActionFields();
  const btns = document.getElementById('buttons');
  btns.innerHTML = '';
  actionSpecs.forEach(a => {{
    const b = document.createElement('button');
    b.className = (a.action === 'complete' ? 'primary' : (a.action === 'reject' ? 'danger' : 'plain'));
    b.textContent = a.label;
    b.onclick = () => act(a.action);
    btns.appendChild(b);
  }});
}}
async function act(action) {{
  const comment = document.getElementById('comment').value.trim();
  const spec = actionSpecs.find(x => x.action === action) || {{requires: [], policy: []}};
  const body = {{comment}};
  const fields = fieldsOf(spec);
  for (const f of fields) {{
    const el = document.getElementById('fld-' + action + '-' + f) || document.querySelector('input[data-param-field="' + f + '"]');
    const raw = el ? el.value.trim() : '';
    if ((spec.requires || []).includes(f) && !raw) {{
      document.getElementById('msg').textContent = '请填写必填参数：' + (FIELD_LABELS[f] || f);
      return;
    }}
    if (raw) body[f] = (f === 'users') ? raw.split(',').map(s => s.trim()).filter(Boolean) : raw;
  }}
  const r = await fetch('/api/todos/' + taskId + '/' + action + '?as=' + encodeURIComponent(me), {{
    method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify(body)
  }});
  const res = await r.json();
  document.getElementById('msg').textContent = r.ok ? '提交成功' : ('未成功：' + JSON.stringify(res.error || res));
  await loadDetail();
}}
loadDetail();
</script></body></html>"""
