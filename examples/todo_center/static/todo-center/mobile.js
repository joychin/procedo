/* Procedo 待办中心 · 移动端页面交互
 * 与桌面端共用同一个 BOOT 与同一套 JSON 端点（C14 同源）：/todos、/done、/cc、
 * /evidence、/instance-detail、/my-instances、/claims；页面不写死任何 /api 前缀。
 * 视觉规范：docs/product/ui-system-design.md；移动端 44px 触摸控件、底部 Sheet。 */
(function () {
  'use strict';
  const BOOT = window.TODO_CENTER_BOOT || {};
  const USERS = BOOT.users || [];
  const USER_ROLES = BOOT.user_roles || {};
  const ACTION_META = BOOT.action_meta || {};
  const NODE_NAMES = BOOT.node_names || {};
  const NODE_KINDS = BOOT.node_kinds || {};
  const NODE_ORDER = BOOT.node_order || [];
  const FLOW_NAME = BOOT.flow_name || BOOT.flow_code || 'todo_center';
  const ROUTES = BOOT.routes || {};
  // 只读设计器入口（可选）：宿主在后端+前端产物都就位时注入；纯 URL 跳转
  const DESIGNER = BOOT.designer || null;

  const STATE_MAP = {
    running: ['blue', '进行中'], completed: ['green', '已完成'], paused: ['orange', '已暂停'],
    suspended: ['red', '技术挂起'], terminated: ['gray', '已终止'], cancelled: ['gray', '已取消'],
    failed: ['red', '失败']
  };
  const OUTCOME_MAP = {
    agree: ['green', '同意'], reject: ['red', '驳回'], withdrawn: ['orange', '已撤回'],
    auto_pass: ['blue', '自动通过'], transfer: ['gray', '已转办'], assist: ['gray', '已协办'],
    assist_cancel: ['gray', '协办取消'], cancelled: ['gray', '已取消']
  };
  const OUTCOME_TEXT = {
    agree: '同意', reject: '驳回', withdrawn: '已撤回', auto_pass: '自动通过',
    transfer: '转办', assist: '已协办', assist_cancel: '协办取消', cancelled: '已取消'
  };
  const TASK_TYPE = { approval: '审批', assist: '协办', consult: '咨询', cc: '传阅' };
  const KIND_PATHS = {
    start: '<path d="M5 3.5l7 4.5-7 4.5z"/>',
    end: '<rect x="3.5" y="3.5" width="9" height="9" rx="1.5"/>',
    user_task: '<circle cx="8" cy="5.5" r="2.5"/><path d="M3.5 13c.6-2.4 2.4-3.5 4.5-3.5s3.9 1.1 4.5 3.5"/>',
    cc_task: '<rect x="2.5" y="3.5" width="11" height="9" rx="1.5"/><path d="M3 4.5l5 4 5-4"/>',
    branch: '<path d="M8 2.5v4"/><path d="M8 6.5L4 10v3.5M8 6.5l4 3.5v3.5"/>',
    service_task: '<circle cx="8" cy="8" r="2.2"/><path d="M8 2v1.6M8 12.4V14M2 8h1.6M12.4 8H14M3.8 3.8l1.1 1.1M11.1 11.1l1.1 1.1M12.2 3.8l-1.1 1.1M4.9 11.1l-1.1 1.1"/>',
    call_activity: '<rect x="2.5" y="2.5" width="11" height="11" rx="1.5"/><path d="M5.5 2.5v11M10.5 2.5v11"/>',
    assign: '<rect x="2.5" y="3.5" width="11" height="9" rx="1.5"/><path d="M4.5 6.5h3M4.5 9.5h3M10 6.5h1.5M10 9.5h1.5"/>',
    wait: '<circle cx="8" cy="8" r="5.5"/><path d="M8 4.5V8l2.5 1.5"/>'
  };
  const ICON = {
    check: '<svg viewBox="0 0 10 10"><path d="M1.5 5.2 4 7.6 8.5 2.4"></path></svg>',
    cross: '<svg viewBox="0 0 10 10"><path d="M2 2l6 6M8 2l-6 6"></path></svg>',
    warn: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 1.8 14.6 13H1.4L8 1.8z"></path><path d="M8 6.2v3.4"></path><path d="M8 11.2v.01" stroke-width="2"></path></svg>',
    file: '<svg viewBox="0 0 16 16"><path d="M4 2h5l3 3v9H4z"></path><path d="M9 2v3h3"></path></svg>',
    tick: '<svg class="tick" viewBox="0 0 16 16"><path d="M3 8.5 6.5 12 13 4.5"></path></svg>',
    close: '<svg viewBox="0 0 16 16"><path d="M3.5 3.5l9 9M12.5 3.5l-9 9"></path></svg>',
    transfer: '<svg viewBox="0 0 20 20"><path d="M3 7h11l-2.5-2.5M17 13H6l2.5 2.5"></path></svg>',
    addsign: '<svg viewBox="0 0 20 20"><circle cx="8" cy="7" r="2.6"></circle><path d="M3.5 16c.5-2.6 2.4-4.2 4.5-4.2 1.2 0 2.3.5 3.1 1.4"></path><path d="M15 11v4M13 13h4"></path></svg>',
    undo: '<svg viewBox="0 0 20 20"><path d="M7 5 3 9l4 4"></path><path d="M3 9h8a5 5 0 0 1 0 10"></path></svg>'
  };
  const EMPTY_ICON = '<svg viewBox="0 0 56 56" aria-hidden="true"><path d="M10 32l6-16h24l6 16v10a2 2 0 0 1-2 2H12a2 2 0 0 1-2-2V32z"></path><path d="M10 32h11l2 5h10l2-5h11"></path></svg>';
  const WIDGETS = ['input', 'textarea', 'amount', 'number', 'select', 'radio',
    'switch', 'date', 'user', 'file', 'subtable'];

  let me = '';
  let tab = 'todo';
  let filter = 'all';
  const cache = { todo: [], done: [], cc: [], mine: [] };
  let withdrawEnabled = true;
  let detail = null; // {kind, item, ev, fi}
  let detailKey = '';
  let detailSeq = 0;
  let formModel = null;
  let loadSeq = 0;
  let loading = false;
  let pushedPages = 0;
  let toastTimer = null;

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.prototype.slice.call((root || document).querySelectorAll(sel));

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[c]);
  }
  function pad2(n) { return String(n).padStart(2, '0'); }
  function parseTs(s) {
    if (!s) return null;
    const text = String(s);
    const norm = /[zZ]|[+-]\d{2}:\d{2}$/.test(text) ? text : text + 'Z';
    const d = new Date(norm);
    return isNaN(d.getTime()) ? null : d;
  }
  function fmtRel(s) {
    const d = parseTs(s);
    if (!d) return '';
    const diff = (Date.now() - d.getTime()) / 1000;
    if (diff < 60) return '刚刚';
    if (diff < 3600) return Math.floor(diff / 60) + ' 分钟前';
    if (diff < 86400) return Math.floor(diff / 3600) + ' 小时前';
    if (diff < 86400 * 2) return '昨天';
    return `${d.getMonth() + 1}-${pad2(d.getDate())}`;
  }
  function fmtClock(s) {
    const d = parseTs(s);
    if (!d) return '—';
    const now = new Date();
    const same = d.getFullYear() === now.getFullYear() && d.getMonth() === now.getMonth();
    if (same && d.getDate() === now.getDate()) return `今天 ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
    if (same && d.getDate() === now.getDate() - 1) return `昨天 ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
    return `${d.getMonth() + 1}月${d.getDate()}日 ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  }
  function fmtFull(s) {
    const d = parseTs(s);
    if (!d) return '—';
    return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ` +
      `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  }
  function fmtMoney(n) {
    if (n === '' || n == null || isNaN(Number(n))) return '—';
    const fixed = Math.abs(Number(n)).toFixed(2).split('.');
    fixed[0] = fixed[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (Number(n) < 0 ? '-' : '') + '¥' + fixed.join('.');
  }
  function fmtNum(n) {
    if (n === '' || n == null || isNaN(Number(n))) return '—';
    const parts = String(Number(n)).split('.');
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return parts.join('.');
  }
  function shortId(id) { return String(id || '').slice(0, 10) + '…'; }
  function designerLinkHtml(definitionCode) {
    if (!DESIGNER || !DESIGNER.view || !definitionCode) return '';
    const href = DESIGNER.view + '?code=' + encodeURIComponent(definitionCode);
    return `<a class="dt-flow-link" href="${esc(href)}" target="_blank" rel="noopener">` +
      '查看流程图 ↗</a>';
  }
  function nodeName(code) { return NODE_NAMES[code] || code || '—'; }
  function kindOf(code) { return NODE_KINDS[code] || 'user_task'; }
  function tag(cls, text) { return `<span class="pui-tag pui-tag-${cls}">${esc(text)}</span>`; }
  function stateTag(st) {
    const v = STATE_MAP[st] || ['gray', st || '未知'];
    return tag(v[0], v[1]);
  }
  function outcomeTag(out) {
    const v = OUTCOME_MAP[out] || ['gray', out || '已处理'];
    return tag(v[0], v[1]);
  }
  function kindIcon(code) {
    const kind = kindOf(code);
    const paths = KIND_PATHS[kind] || KIND_PATHS.user_task;
    return `<span class="kind k-${esc(kind)}"><svg viewBox="0 0 16 16">${paths}</svg></span>`;
  }
  function avatarHtml(user) {
    const clean = String(user || '').replace(/^(user|org):/, '');
    const seg = clean.split(/[_:.]/).filter(Boolean).pop() || clean || '?';
    const cjk = /[\u4e00-\u9fa5]/.test(seg);
    let text;
    if (cjk) text = seg.slice(-2);
    else if (/[a-z].*\d$/i.test(seg)) text = (seg.charAt(0) + seg.slice(-1)).toUpperCase();
    else text = seg.slice(0, 2).toUpperCase();
    let h = 0;
    for (let i = 0; i < clean.length; i += 1) h = (h * 31 + clean.charCodeAt(i)) | 0;
    return `<span class="avatar av-${Math.abs(h) % 6}">${esc(text)}</span>`;
  }
  function actionLabel(action) {
    return (ACTION_META[action] || {}).label || action;
  }
  function dueInfo(dueAt) {
    const d = parseTs(dueAt);
    if (!d) return null;
    const diff = d.getTime() - Date.now();
    if (diff <= 0) return { text: '已逾期', cls: 'over' };
    const hours = diff / 3600000;
    const text = hours < 1 ? `余 ${Math.max(1, Math.round(diff / 60000))} 分钟`
      : hours < 48 ? `余 ${Math.ceil(hours)}h` : `余 ${Math.ceil(hours / 24)} 天`;
    return { text: text, cls: hours < 8 ? 'due' : '' };
  }
  function toast(msg) {
    const wrap = $('#toastWrap');
    wrap.innerHTML = `<div class="toast">${esc(msg)}</div>`;
    requestAnimationFrame(() => wrap.firstChild && wrap.firstChild.classList.add('on'));
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { wrap.innerHTML = ''; }, 2600);
  }
  async function api(path, opts) {
    opts = opts || {};
    const headers = Object.assign({ 'X-Actor': me }, opts.headers || {});
    if (opts.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
    const r = await fetch(path, Object.assign({}, opts, { headers }));
    if (!r.ok) {
      const j = await r.json().catch(() => ({}));
      throw new Error((j.error && j.error.message) || j.detail || ('HTTP ' + r.status));
    }
    return r.json();
  }

  /* ── 数据装载 ─────────────────────────────────────────────────────────── */
  function skeletonHtml() {
    return '<div class="sk"><i></i><i></i><i></i></div>'.repeat(3);
  }
  function renderSkeletonForCurrent() {
    if (tab === 'todo') $('#todoList').innerHTML = skeletonHtml();
    if (tab === 'done') $('#doneList').innerHTML = skeletonHtml();
    if (tab === 'mine') $('#mineList').innerHTML = skeletonHtml();
  }
  async function loadAll(opts) {
    opts = opts || {};
    const seq = ++loadSeq;
    loading = true;
    if (opts.skeleton) renderSkeletonForCurrent();
    const q = '?as=' + encodeURIComponent(me);
    try {
      const rs = await Promise.all([
        api(ROUTES.todos + q),
        api(ROUTES.done + q),
        api(ROUTES.cc + q),
        api(ROUTES.my_instances + q)
      ]);
      if (seq !== loadSeq) return;
      cache.todo = rs[0].items || [];
      cache.done = rs[1].items || [];
      cache.cc = rs[2].items || [];
      cache.mine = rs[3].items || [];
      withdrawEnabled = rs[1].withdraw_enabled !== false;
      renderCurrent();
    } catch (e) {
      if (seq === loadSeq) renderLoadError(e);
    } finally {
      if (seq === loadSeq) loading = false;
    }
  }
  function renderLoadError(e) {
    if (tab === 'me') { toast('加载失败：' + e.message); return; }
    const host = $({ todo: '#todoScroll', done: '#doneList', mine: '#mineList' }[tab]);
    if (!host) return;
    const box = document.createElement('div');
    box.className = 'err-banner';
    box.innerHTML = `<span>加载失败：${esc(e.message)}</span><button type="button">重试</button>`;
    box.querySelector('button').onclick = () => { box.remove(); loadAll({ skeleton: true }); };
    if (tab === 'todo') $('#todoList').innerHTML = '';
    host.insertBefore(box, host.firstChild);
  }

  /* ── 列表 ─────────────────────────────────────────────────────────────── */
  function buckets() {
    const assigned = [];
    const pool = [];
    cache.todo.forEach((it) => { (it.claimable ? pool : assigned).push(it); });
    return {
      assigned: sortTodo(assigned),
      pool: sortTodo(pool),
      cc: cache.cc.slice(),
      all: sortTodo(assigned.concat(pool)).concat(cache.cc)
    };
  }
  function sortTodo(list) {
    return list.slice().sort((a, b) => {
      const ad = parseTs(a.due_at);
      const bd = parseTs(b.due_at);
      if (ad && !bd) return -1;
      if (!ad && bd) return 1;
      if (ad && bd && ad.getTime() !== bd.getTime()) return ad - bd;
      return (parseTs(b.created_at) || 0) - (parseTs(a.created_at) || 0);
    });
  }
  function setText(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = String(text);
  }

  function todoCard(it) {
    const due = dueInfo(it.due_at);
    const tags = [];
    if (it.claimable) tags.push(tag('blue', '候选池'));
    if (it.priority >= 80) tags.push(tag('red', '加急'));
    if (!it.claimable && (!it.available_actions || !it.available_actions.length)) {
      tags.push(tag('orange', it.instance_state && it.instance_state !== 'running' ? '已冻结' : '待外部'));
    }
    let right = '';
    if (it.claimable) {
      right = '<span class="tb-right"><span class="task-status">候选任务</span>' +
        `<button class="claim-link" data-claim="${esc(it.task_id)}">认领 ›</button></span>`;
    } else if (due) {
      right = `<span class="task-status ${due.cls}">${esc(due.text)}</span>`;
    } else if (tags.length) {
      right = `<span class="tb-right">${tags.join('')}</span>`;
    }
    const title = it.business_key ? `${it.business_key} · ${it.name}` : it.name;
    return `<div class="task" data-open="todo:${esc(it.task_id)}" role="button" tabindex="0" ` +
      `aria-label="${esc(title)}">` +
      `<div class="task-top">${kindIcon(it.activity_code)}` +
      `<span class="flow">${esc(FLOW_NAME)} · ${esc(nodeName(it.activity_code))}</span>` +
      `<span class="ago">${esc(fmtRel(it.created_at))}</span></div>` +
      `<p class="task-title">${esc(title)}</p>` +
      `<div class="task-bottom"><span class="task-status">发起人 ${esc(it.start_user || '—')}` +
      `${it.task_type && it.task_type !== 'approval' ? ' · ' + esc(TASK_TYPE[it.task_type] || it.task_type) : ''}</span>` +
      `${right}</div></div>`;
  }
  function ccCard(it) {
    const title = it.business_key ? `${it.business_key} · ${it.title || nodeName(it.activity_code)}`
      : (it.title || nodeName(it.activity_code));
    return `<div class="task" data-open="cc:${esc(it.cc_id)}" role="button" tabindex="0" ` +
      `aria-label="${esc(title)}">` +
      `<div class="task-top">${kindIcon(it.activity_code || 'cc')}` +
      `<span class="flow">${esc(FLOW_NAME)} · ${esc(nodeName(it.activity_code))}</span>` +
      `<span class="ago">${esc(fmtRel(it.created_at))}</span></div>` +
      `<p class="task-title">${esc(title)}</p>` +
      `<div class="task-bottom"><span class="task-status">发起人 ${esc(it.start_user || '—')} · 知会无需审批</span>` +
      `<span class="tb-right">${it.is_read ? tag('gray', '已读') : tag('blue', '未读')}</span></div></div>`;
  }
  function doneCard(it) {
    const note = it.comment ? it.comment : `由 ${it.acted_by || it.assignee} 办理`;
    const title = it.business_key ? `${it.business_key} · ${it.name}` : it.name;
    return `<div class="task" data-open="done:${esc(it.history_id)}" role="button" tabindex="0" ` +
      `aria-label="${esc(title)}">` +
      `<div class="task-top">${kindIcon(it.activity_code)}` +
      `<span class="flow">${esc(FLOW_NAME)} · ${esc(nodeName(it.activity_code))}</span>` +
      `<span class="ago">${esc(fmtRel(it.at))}</span></div>` +
      `<p class="task-title">${esc(title)}</p>` +
      `<div class="task-bottom"><span class="task-status note-1">${esc(note)}</span>${outcomeTag(it.outcome)}</div></div>`;
  }
  function mineCard(it) {
    const nodes = (it.current_nodes || []).map((n) => n.name || nodeName(n.code));
    const title = it.business_key || shortId(it.instance_id);
    const iconCode = nodes.length ? (it.current_nodes[0] || {}).code : 'end';
    return `<div class="task" data-open="mine:${esc(it.instance_id)}" role="button" tabindex="0" ` +
      `aria-label="${esc(title)}">` +
      `<div class="task-top">${kindIcon(iconCode)}` +
      `<span class="flow">${esc(FLOW_NAME)}</span>` +
      `<span class="ago">${esc(fmtRel(it.started_at))}</span></div>` +
      `<p class="task-title">${esc(title)}</p>` +
      (nodes.length ? `<p class="mine-node">当前：${esc(nodes.join('、'))}</p>` : '') +
      `<div class="task-bottom">` +
      `<span class="amount">${it.amount != null ? esc(fmtMoney(it.amount)) : esc(nodes.length ? '进行中' : '已办结')}</span>` +
      `<span class="tb-right">${stateTag(it.state)}</span></div></div>`;
  }
  const EMPTY_COPY = {
    all: ['待办清空了', '新的任务指派或候选池任务会出现在这里。', '发起一张新单据', true],
    assigned: ['没有指派给你的任务', '当流程流转到你这儿时，待办会出现在这里。', '看全部待办', false],
    pool: ['候选池里没有待认领的单子', '财务复核这类候选池任务会按角色推到这里，先认领先办理。', '看全部待办', false],
    cc: ['没有抄送你的单据', '结果知会等传阅件会出现在这里，无需审批。', '看全部待办', false],
    done: ['还没有办过的任务', '你处理的单据会以时间倒序留在这里。', '', false],
    mine: ['还没有发起过单据', '用右上角的「＋」发起一张费用报销，进度会显示在这里。', '', false]
  };
  function emptyHtml(key) {
    const c = EMPTY_COPY[key] || EMPTY_COPY.all;
    const btn = c[2] ? `<button type="button" data-empty="${c[3] ? 'start' : 'all'}">${esc(c[2])}</button>` : '';
    return `<div class="empty">${EMPTY_ICON}<h3>${esc(c[0])}</h3><p>${esc(c[1])}</p>${btn}</div>`;
  }

  function renderTodo() {
    const g = buckets();
    const unread = g.cc.filter((c) => !c.is_read).length;
    const dueSoon = g.all.filter((it) => {
      const d = parseTs(it.due_at);
      return d && d.getTime() - Date.now() < 24 * 3600000;
    }).length;
    setText('cAll', g.all.length);
    setText('cAssigned', g.assigned.length);
    setText('cPool', g.pool.length);
    setText('cCc', g.cc.length);
    $('#ccDot').hidden = unread === 0;
    $('#tabTodoDot').hidden = unread === 0;
    setText('todoEyebrow', '待办中心 · ' + FLOW_NAME);
    const todoTotal = g.assigned.length + g.pool.length;
    setText('todoTitle', todoTotal ? `还有 ${todoTotal} 件待办` : '待办清空了');
    const subs = [];
    if (dueSoon) subs.push(`${dueSoon} 件今日到期`);
    if (g.pool.length) subs.push(`${g.pool.length} 件在候选池`);
    if (unread) subs.push(`${unread} 条传阅未读`);
    setText('todoSub', subs.length ? subs.join(' · ') : (todoTotal ? '没有临期任务' : '新的任务指派会出现在这里'));
    $$('.ftab').forEach((t) => {
      const on = t.dataset.f === filter;
      t.classList.toggle('on', on);
      t.setAttribute('aria-selected', String(on));
    });
    const shown = filter === 'all' ? g.all : g[filter];
    const host = $('#todoList');
    if (!shown.length) {
      host.innerHTML = emptyHtml(filter === 'all' ? 'all' : filter);
      return;
    }
    host.innerHTML = shown.map((it) => (it.cc_id ? ccCard(it) : todoCard(it))).join('');
  }
  function renderDone() {
    const items = cache.done;
    setText('doneSub', items.length ? `共 ${items.length} 件 · 按办理时间倒序` : '处理过的单据会留在这里');
    $('#doneList').innerHTML = items.length ? items.map(doneCard).join('') : emptyHtml('done');
  }
  function renderMine() {
    const items = cache.mine;
    setText('mineSub', items.length ? `共 ${items.length} 件 · 进行中优先显示当前节点` : '发起过的流程实例会留在这里');
    $('#mineList').innerHTML = items.length ? items.map(mineCard).join('') : emptyHtml('mine');
  }
  function renderMe() {
    const roles = USER_ROLES[me] || [];
    $('#meHead').innerHTML = `${avatarHtml(me)}<div><h2>${esc(me || '未登录')}</h2>` +
      `<p>${esc(roles.join(' / ') || '演示身份')} · ${esc(FLOW_NAME)}</p></div>`;
    const sec = $('#idSec');
    if (BOOT.show_user_switcher === false) {
      sec.hidden = true;
    } else {
      sec.hidden = false;
      $('#idList').innerHTML = USERS.map((id) => {
        const on = id === me;
        return `<button class="id-row${on ? ' on' : ''}" data-user="${esc(id)}" aria-pressed="${on}">` +
          `<span class="un">${esc(id)}</span>` +
          `<span class="urole">${esc((USER_ROLES[id] || []).join(' / '))}</span>` +
          `${ICON.tick}</button>`;
      }).join('');
    }
    const link = $('#lnkDesktop');
    link.href = (BOOT.show_user_switcher === false || !me) ? '/' : '/?as=' + encodeURIComponent(me);
  }
  function renderCurrent() {
    if (tab === 'todo') renderTodo();
    else if (tab === 'done') renderDone();
    else if (tab === 'mine') renderMine();
    else renderMe();
  }

  /* ── 详情 ─────────────────────────────────────────────────────────────── */
  function pageEl(name) { return $(`.page[data-page="${name}"]`); }
  function hideAllPages() {
    $$('.page').forEach((p) => p.classList.remove('on'));
  }
  function showPage(name) {
    const el = pageEl(name);
    if (el) el.classList.add('on');
  }
  function pushPage(name) {
    showPage(name);
    history.pushState({ page: name }, '');
    pushedPages += 1;
  }
  function goBack() {
    if (pushedPages > 0) history.back();
    else hideAllPages();
  }
  function closeDetail() {
    pageEl('detail').classList.remove('on');
    detail = null;
    detailKey = '';
    detailSeq += 1;
  }
  function findItem(kind, id) {
    if (kind === 'todo') return cache.todo.find((i) => i.task_id === id);
    if (kind === 'done') return cache.done.find((i) => i.history_id === id);
    if (kind === 'cc') return cache.cc.find((i) => i.cc_id === id);
    if (kind === 'mine') return cache.mine.find((i) => i.instance_id === id);
    return null;
  }
  function splitKey(key) {
    const idx = key.indexOf(':');
    return { kind: key.slice(0, idx), id: key.slice(idx + 1) };
  }
  function openDetail(key) {
    const parts = splitKey(key);
    const item = findItem(parts.kind, parts.id);
    if (!item) return;
    detailKey = key;
    detail = { kind: parts.kind, item: item, ev: null, fi: null };
    $('#dtTitle').textContent = {
      todo: '审批详情', done: '已办详情', cc: '传阅详情', mine: '单据详情'
    }[parts.kind] || '详情';
    $('#dtMore').classList.add('is-hidden');
    pushPage('detail');
    renderDetailLoading();
    fetchDetail();
  }
  async function fetchDetail() {
    const d = detail;
    if (!d) return;
    const seq = ++detailSeq;
    try {
      const rs = await Promise.all([
        api(ROUTES.evidence + '/' + encodeURIComponent(d.item.instance_id)),
        api(ROUTES.instance_detail + '/' + encodeURIComponent(d.item.instance_id))
      ]);
      if (seq !== detailSeq || !detail) return;
      detail.ev = rs[0];
      detail.fi = rs[1];
      renderDetail();
    } catch (e) {
      if (seq !== detailSeq) return;
      $('#dtBody').innerHTML = `<div class="alert err">${ICON.warn}` +
        `<span>详情加载失败：${esc(e.message)}</span></div>` +
        '<button class="btn" id="dtRetry">重新加载</button>';
      const retry = $('#dtRetry');
      if (retry) retry.onclick = () => { renderDetailLoading(); fetchDetail(); };
      $('#dtBar').innerHTML = '';
    }
  }
  function renderDetailSkeletonBar() {
    $('#dtBar').innerHTML = '';
  }
  function renderDetailLoading() {
    $('#dtBody').innerHTML = '<div class="dt-card"><div class="sk"><i></i><i></i><i></i></div></div>' +
      '<div class="dt-card"><div class="sk"><i></i><i></i><i></i></div></div>';
    renderDetailSkeletonBar();
  }
  function stepsOf(d) {
    const tokens = (d.fi.tokens || []).slice().sort((a, b) => (a.token_no || 0) - (b.token_no || 0));
    const latest = {};
    (d.ev.task_history || []).forEach((h) => {
      if (h.task_type === 'approval') latest[h.node] = h.outcome;
    });
    const steps = [];
    const seen = {};
    tokens.forEach((t) => {
      if (t.state === 'cancelled' || t.state === 'revoked') return;
      let s = seen[t.activity_code];
      if (!s) {
        s = { code: t.activity_code, done: false, current: false, count: 0 };
        seen[t.activity_code] = s;
        steps.push(s);
      }
      s.count += 1;
      if (t.state === 'unfinished') s.current = true;
      else if (t.state === 'finished') s.done = true;
    });
    const st = d.ev.state;
    const terminal = ['completed', 'terminated', 'cancelled', 'failed'].indexOf(st) >= 0;
    const currentIdx = steps.findIndex((s) => s.current);
    if (!terminal && currentIdx >= 0) {
      const pos = NODE_ORDER.indexOf(steps[currentIdx].code);
      if (pos >= 0) {
        NODE_ORDER.slice(pos + 1).forEach((code) => {
          if (!seen[code]) {
            seen[code] = true;
            steps.push({ code: code, done: false, current: false, count: 0 });
          }
        });
      }
    }
    return steps.map((s) => {
      let stt = s.current && !terminal ? 'current'
        : (s.done || (terminal && st === 'completed') ? 'done' : '');
      if (stt === 'done' && latest[s.code] === 'reject') stt = 'rej';
      return {
        label: nodeName(s.code) + (s.count > 1 ? ' ×' + s.count : ''),
        st: stt
      };
    });
  }
  function stepHtml(s) {
    const mark = s.st === 'done' ? ICON.check : s.st === 'rej' ? ICON.cross : '';
    return `<div class="step ${s.st}"><span class="dot">${mark}</span>` +
      `<span class="lbl">${esc(s.label)}</span></div>`;
  }

  /* 只读单据：input + form_layout → 单列 KV 灰底格 */
  function propsOf(input) { return (input && input.properties) || {}; }
  function reqSet(input) { return new Set((input && input.required) || []); }
  function sectionsOf(input, layout) {
    const props = propsOf(input);
    const all = Object.keys(props);
    const secs = (layout && Array.isArray(layout.sections)) ? layout.sections : [];
    const seen = new Set();
    const out = [];
    secs.forEach((sec) => {
      const keys = (sec.keys || []).filter((k) => {
        if (Object.prototype.hasOwnProperty.call(props, k) && !seen.has(k)) {
          seen.add(k);
          return true;
        }
        return false;
      });
      if (keys.length) out.push({ title: sec.title || '', keys: keys });
    });
    const rest = all.filter((k) => !seen.has(k));
    if (rest.length) out.push({ title: out.length ? '其他信息' : '', keys: rest });
    return out;
  }
  function cfgOf(layout, key) { return (layout && layout.fields && layout.fields[key]) || {}; }
  function widgetOf(prop, cfg) {
    if (cfg && cfg.widget && WIDGETS.indexOf(cfg.widget) >= 0) return cfg.widget;
    prop = prop || {};
    if (prop.type === 'array' && prop.items && prop.items.type === 'object') return 'subtable';
    if (prop.enum) return 'select';
    if (prop.format === 'date') return 'date';
    if (prop.type === 'boolean') return 'switch';
    if (prop.type === 'array' && prop.format === 'file') return 'file';
    if (prop.type === 'number' || prop.type === 'integer') return 'number';
    return 'input';
  }
  function optionsOf(prop, cfg) {
    const raw = (cfg.props && cfg.props.options) || prop.enum || [];
    return raw.map((o) => (o && typeof o === 'object')
      ? { label: String(o.label), value: o.value }
      : { label: String(o), value: o });
  }
  function roValue(val, widget, prop) {
    if (widget === 'subtable') {
      const rows = Array.isArray(val) ? val : [];
      if (!rows.length) return '<span class="nil">—</span>';
      const cols = Object.keys((prop.items && prop.items.properties) || {});
      return rows.map((row) => {
        const parts = cols.map((c) => {
          const cp = ((prop.items || {}).properties || {})[c] || {};
          const v = row ? row[c] : '';
          return `${cp.title || c}：${v == null || v === '' ? '—' : v}`;
        });
        return `<div>${esc(parts.join(' · '))}</div>`;
      }).join('');
    }
    if (val === undefined || val === null || val === '') return '<span class="nil">—</span>';
    if (prop.type === 'boolean') return val ? '是' : '否';
    if (widget === 'amount') return fmtMoney(val);
    if (widget === 'number' || typeof val === 'number') return fmtNum(val);
    if (widget === 'file' || Array.isArray(val)) {
      const arr = Array.isArray(val) ? val : String(val).split(',').map((s) => s.trim()).filter(Boolean);
      if (!arr.length) return '<span class="nil">—</span>';
      return '<span class="files">' + arr.map((n) =>
        `<span class="file">${ICON.file}${esc(n)}</span>`).join('') + '</span>';
    }
    return esc(val);
  }
  function kvHtml(input, layout, value) {
    const secs = sectionsOf(input, layout);
    const props = propsOf(input);
    if (!secs.length) return '';
    return secs.map((sec) => {
      const rows = sec.keys.map((key) => {
        const prop = props[key] || {};
        const widget = widgetOf(prop, cfgOf(layout, key));
        const val = value ? value[key] : undefined;
        const numCls = (widget === 'amount' || widget === 'number' || typeof val === 'number') ? ' class="num"' : '';
        return `<div class="kv-row"><dt>${esc(prop.title || key)}</dt>` +
          `<dd${numCls}>${roValue(val, widget, prop)}</dd></div>`;
      }).join('');
      return `<div class="sec">` +
        (sec.title ? `<p class="kv-title">${esc(sec.title)}</p>` : '') +
        `<dl class="kv">${rows}</dl></div>`;
    }).join('');
  }

  function votesSection(d) {
    const tokens = (d.fi.tokens || []).filter((t) =>
      (t.item_count || 0) > 1 && t.state !== 'cancelled' && t.state !== 'revoked');
    if (!tokens.length) return '';
    const hist = d.ev.task_history || [];
    const pending = d.fi.pending || [];
    return tokens.map((t) => {
      const votes = hist.filter((h) => h.node === t.activity_code && h.task_type === 'approval' &&
        (h.outcome === 'agree' || h.outcome === 'reject'));
      const rows = votes.map((v) => ({
        name: v.acted_by || v.assignee,
        out: v.outcome === 'agree' ? '同意' : '驳回',
        cls: v.outcome === 'agree' ? 'ok' : 'no',
        time: fmtClock(v.at)
      }));
      pending.filter((p) => p.activity_code === t.activity_code).forEach((p) => {
        const who = p.assignee || '候选人';
        if (!rows.some((r) => r.name === who)) {
          rows.push({ name: who, out: '待办', cls: 'todo', time: '—' });
        }
      });
      const doneCount = (t.approve_count || 0) + (t.disapprove_count || 0);
      const total = t.item_count || 0;
      const due = d.kind === 'todo' && t.state === 'unfinished' ? dueInfo(d.item.due_at) : null;
      const dueHtml = due ? `<span class="sub push due">${esc(due.text)}</span>` : '';
      return '<div class="sec"><p class="sec-t">会签进度' +
        `<span class="sub">已投 ${doneCount}/${total} 票</span>${dueHtml}</p>` +
        rows.map((r) => '<div class="vote">' +
          `<span class="vn">${avatarHtml(r.name)} ${esc(r.name)}</span>` +
          `<span class="vout ${r.cls}">${esc(r.out)}</span>` +
          `<span class="vtime">${esc(r.time)}</span></div>`).join('') +
        '</div>';
    }).join('');
  }
  function routeSection(d) {
    const rd = d.ev.route_decisions || [];
    if (!rd.length) return '';
    const groups = rd.map((r) => {
      const edges = r.edges || [];
      const selected = r.selected || [];
      const rows = edges.map((e) => {
        const isSel = selected.indexOf(e.flow) >= 0;
        const res = e.result === 'true' ? tag('green', 'true')
          : e.result === 'no_fact' ? tag('orange', 'no_fact') : tag('gray', e.result || '—');
        return `<div class="route-row"><code>${esc(e.formula || '—')}</code>${res}` +
          `<span class="sel${isSel ? ' on' : ''}">${isSel ? '已选中' : '未选中'}</span></div>`;
      }).join('');
      const defaults = selected.filter((flow) =>
        !edges.some((e) => e.flow === flow)).map((flow) =>
        `<div class="route-row"><code>默认边 → ${esc(flow)}</code>` +
        '<span class="sel">—</span><span class="sel on">已选中</span></div>').join('');
      return '<div class="route-grp"><div class="route-hd">' +
        `<span class="pui-mono">${esc(r.source || '—')}</span><span>·</span>` +
        `<span>${esc(fmtClock(r.at))}</span></div>${rows}${defaults}</div>`;
    }).join('');
    return '<div class="sec"><p class="sec-t">路由决策<span class="sub">只记已发生，不回改</span></p>' +
      groups + '</div>';
  }
  function timelineSection(d) {
    const inst = d.fi.instance || {};
    const rows = [];
    if (inst.started_at) {
      rows.push({
        at: inst.started_at, who: inst.start_user || '', what: '提交单据',
        cmt: '', cls: 'ok'
      });
    }
    (d.ev.task_history || []).forEach((h) => {
      rows.push({
        at: h.at,
        who: h.acted_by || h.assignee || '系统',
        what: `${nodeName(h.node)} · ${OUTCOME_TEXT[h.outcome] || h.outcome || '已处理'}`,
        cmt: h.comment || '',
        cls: h.outcome === 'agree' ? 'ok' : h.outcome === 'reject' ? 'err'
          : h.outcome === 'withdrawn' ? 'warn' : ''
      });
    });
    rows.sort((a, b) => (parseTs(a.at) || 0) - (parseTs(b.at) || 0));
    if (!rows.length) return '';
    return '<div class="sec"><p class="sec-t">操作记录</p><ol class="tl">' + rows.map((e) =>
      `<li class="${e.cls}"><span class="who">${esc(e.who)}</span> ${esc(e.what)}` +
      `<span class="when">${esc(fmtClock(e.at))}</span>` +
      (e.cmt ? `<p class="cmt">${esc(e.cmt)}</p>` : '') + '</li>').join('') + '</ol></div>';
  }

  function detailHeadHtml(d) {
    const inst = d.fi.instance || {};
    const value = d.fi.value || {};
    const biz = inst.business_key || d.item.business_key || '';
    const amount = (value.amount != null && !isNaN(Number(value.amount)))
      ? fmtMoney(value.amount) : (biz || shortId(d.item.instance_id));
    const stTag = stateTag(inst.state || d.ev.state);
    const flowLink = designerLinkHtml(inst.definition_code);
    return `<div class="dt-card"><div class="dt-row1">` +
      `<span>${esc(FLOW_NAME)}</span>` +
      `<span class="code">${esc(biz || '—')}</span>${stTag}</div>` +
      `<div class="dt-amt">${esc(amount)}</div>` +
      `<div class="dt-meta">${esc(inst.start_user || d.item.start_user || '—')} 发起` +
      `${inst.started_at ? ' · ' + esc(fmtFull(inst.started_at)) : ''}` +
      `<br><span class="pui-mono">${esc(d.item.instance_id)}</span></div>` +
      (flowLink ? `<div class="dt-flow">${flowLink}</div>` : '') + '</div>';
  }
  function detailAlertsHtml(d) {
    const parts = [];
    const inst = d.fi.instance || {};
    if (inst.state === 'paused' || inst.state === 'suspended') {
      parts.push(`<div class="alert ${inst.state === 'suspended' ? 'err' : 'warn'}">${ICON.warn}` +
        `<span>${inst.state === 'suspended'
          ? '流程技术异常挂起（实例已冻结、等待故障修复），当前不可办理。'
          : '实例已暂停（冻结态），恢复后才可办理。'}</span></div>`);
    }
    const rr = (d.fi.value || {}).reject_reason;
    if (rr) {
      const starts = (d.fi.tokens || []).filter((t) => t.activity_code === NODE_ORDER[0]).length;
      parts.push(`<div class="alert warn">${ICON.warn}<span>` +
        `${starts > 1 ? `第 ${starts} 次提交 · ` : ''}上次驳回：${esc(rr)}</span></div>`);
    }
    return parts.join('');
  }
  function renderDetail() {
    const d = detail;
    if (!d || !d.ev || !d.fi) return;
    const steps = stepsOf(d);
    const current = steps.find((s) => s.st === 'current');
    const parts = [];
    parts.push(detailHeadHtml(d));
    parts.push(detailAlertsHtml(d));
    if (steps.length) {
      parts.push('<div class="sec"><p class="sec-t">流程进度' +
        `<span class="sub">${esc(current ? current.label : (STATE_MAP[d.ev.state] || [0, d.ev.state])[1])}</span></p>` +
        '<div class="steps">' + steps.map(stepHtml).join('') + '</div></div>');
    }
    parts.push(votesSection(d));
    if (d.kind === 'todo' && d.item.claimable) {
      parts.push('<div class="sec"><p class="sec-t">候选池</p><div class="poolbox">' +
        '<b>先认领再办理</b>：认领后任务指派给你，其他候选人不再可见；未认领直接办理会被引擎拒绝（409）。' +
        '</div></div>');
    }
    parts.push(kvHtml(d.fi.input, d.fi.form_layout, d.fi.value));
    parts.push(routeSection(d));
    parts.push(timelineSection(d));
    $('#dtBody').innerHTML = parts.join('');
    renderBar();
    $('#dtBody').scrollTop = 0;
  }

  function hasAction(action) {
    return !!detail && (detail.item.available_actions || []).indexOf(action) >= 0;
  }
  function dispatchActions() {
    const dispatch = ['transfer', 'assist', 'consult', 'add_countersigner', 'unclaim'];
    return (detail && detail.item.available_actions || []).filter((a) => dispatch.indexOf(a) >= 0);
  }
  function renderBar() {
    const bar = $('#dtBar');
    const d = detail;
    if (!d) { bar.innerHTML = ''; return; }
    const it = d.item;
    if (d.kind === 'done') {
      if (withdrawEnabled && it.withdrawable) {
        bar.innerHTML = '<div class="actbar"><button class="btn outline-danger full" data-act="withdraw">撤回此票</button></div>';
      } else {
        const note = it.outcome === 'reject' ? '你已驳回 · 退回发起人重报'
          : it.outcome === 'withdrawn' ? '已撤回 · 原票保留留痕'
            : '已办理 · 仅作查看';
        bar.innerHTML = `<div class="actnote">${esc(note)}</div>`;
      }
      $('#dtMore').classList.add('is-hidden');
      return;
    }
    if (d.kind === 'mine') {
      bar.innerHTML = '<div class="actnote">我发起的单据 · 只读查看</div>';
      $('#dtMore').classList.add('is-hidden');
      return;
    }
    if (d.kind === 'cc') {
      bar.innerHTML = it.is_read
        ? '<div class="actnote">已阅 · 传阅无需审批</div>'
        : '<div class="actbar"><button class="btn primary full" data-act="ccread">标记已知悉</button></div>';
      $('#dtMore').classList.add('is-hidden');
      return;
    }
    const dispatch = dispatchActions();
    $('#dtMore').classList.toggle('is-hidden', dispatch.length === 0);
    const acts = it.available_actions || [];
    if (!acts.length) {
      const inst = (d.fi && d.fi.instance) || {};
      const note = (inst.state === 'paused' || inst.state === 'suspended')
        ? '实例已冻结，当前不可办理' : '暂无可执行动作（可能在等咨询意见交回）';
      bar.innerHTML = `<div class="actnote">${esc(note)}</div>`;
      return;
    }
    if (it.claimable || hasAction('claim')) {
      bar.innerHTML = '<div class="actbar col">' +
        '<p class="hint">候选池任务 · 认领后指派给你</p>' +
        '<button class="btn primary full" data-act="claim">认领并办理</button></div>';
      return;
    }
    const buttons = [];
    if (hasAction('reject')) {
      buttons.push(`<button class="btn outline-danger" data-act="reject">${esc(actionLabel('reject'))}</button>`);
    }
    const primary = ['complete', 'complete_assist', 'complete_consult'].find((a) => hasAction(a));
    if (primary) {
      buttons.push(`<button class="btn primary${buttons.length ? '' : ' full'}" data-act="${primary}">` +
        `${esc(actionLabel(primary))}</button>`);
    } else if (hasAction('unclaim')) {
      buttons.push('<button class="btn full" data-act="unclaim">放弃认领</button>');
    } else if (dispatch.length) {
      buttons.push('<button class="btn primary full" data-act="more">更多操作</button>');
    }
    bar.innerHTML = buttons.length
      ? '<div class="actbar">' + buttons.join('') + '</div>'
      : '<div class="actnote">暂无可执行动作</div>';
  }

  /* ── 动作与 Sheet ─────────────────────────────────────────────────────── */
  function sheetHost() { return $('#sheetHost'); }
  function sheetHtml(title, body, footer) {
    return '<div class="sheet" role="dialog" aria-modal="true" aria-labelledby="sheetT">' +
      `<div class="sheet-hd"><h2 id="sheetT">${esc(title)}</h2>` +
      `<button class="close" data-close aria-label="关闭">${ICON.close}</button></div>` +
      `<div class="sheet-bd">${body}</div><div class="sheet-ft">${footer}</div></div>`;
  }
  function openSheetHtml(html) {
    const host = sheetHost();
    host.innerHTML = html;
    $('#mask').classList.add('on');
    const sheet = $('.sheet', host);
    requestAnimationFrame(() => sheet.classList.add('on'));
    const first = $('.ctl', sheet);
    if (first) setTimeout(() => first.focus(), 260);
  }
  function openSheetMore() {
    const d = detail;
    if (!d) return;
    const icons = { transfer: ICON.transfer, assist: ICON.addsign, consult: ICON.addsign,
      add_countersigner: ICON.addsign, unclaim: ICON.undo };
    const subs = { transfer: '由他人继续办理', assist: '增加协办人', consult: '征询他人意见',
      add_countersigner: '追加一名会签人', unclaim: '任务回到候选池' };
    const rows = dispatchActions().map((a) =>
      `<button class="act-row" data-more="${esc(a)}">${icons[a] || ICON.transfer}` +
      `<span class="ar-t">${esc(actionLabel(a))}</span>` +
      `<span class="ar-s">${esc(subs[a] || a)}</span></button>`).join('');
    openSheetHtml(sheetHtml('更多操作', rows || '<p class="note">没有可用的派遣动作</p>',
      '<button class="btn full" data-close>取消</button>'));
  }
  function openSheetAgree(action) {
    const label = actionLabel(action);
    openSheetHtml(sheetHtml(`${label} · ${detail.item.business_key || nodeName(detail.item.activity_code)}`,
      '<div class="fld"><label class="lb" for="shCmt">办理意见</label>' +
      '<textarea class="ctl" id="shCmt" placeholder="补充办理意见（选填）"></textarea>' +
      '<p class="help">意见会写入办理记录，并随结果知会展示。</p></div>',
      '<button class="btn" data-close>取消</button>' +
      `<button class="btn primary" id="shOk">确认${esc(label)}</button>`));
    $('#shOk').onclick = () => submitAction(action, { comment: $('#shCmt').value.trim() });
  }
  function openSheetConsult() {
    openSheetHtml(sheetHtml(`交回咨询意见 · ${detail.item.business_key || ''}`,
      '<div class="fld"><span class="lb">咨询结论</span>' +
      '<select class="ctl" id="shOpinion"><option value="agree">同意</option>' +
      '<option value="reject">反对</option></select></div>' +
      '<div class="fld"><label class="lb" for="shCmt">意见说明（选填）</label>' +
      '<textarea class="ctl" id="shCmt" placeholder="补充你的咨询意见"></textarea></div>',
      '<button class="btn" data-close>取消</button>' +
      '<button class="btn primary" id="shOk">确认提交</button>'));
    $('#shOk').onclick = () => submitAction('complete_consult',
      { opinion: $('#shOpinion').value, comment: $('#shCmt').value.trim() });
  }
  function openSheetReject() {
    openSheetHtml(sheetHtml(`驳回 · ${detail.item.business_key || ''}`,
      '<div class="alert err hidden" id="shAlert" role="alert">' + ICON.warn +
      '<span>驳回理由为必填，未填写时不能提交。</span></div>' +
      '<div class="fld"><label class="lb" for="shCmt">驳回理由<i class="req">*</i></label>' +
      '<textarea class="ctl" id="shCmt" placeholder="请说明驳回原因，发起人重报时会看到这段说明"></textarea>' +
      '<p class="help">驳回理由会回写给发起人，并出现在重报表单中。</p>' +
      '<p class="errmsg" id="shErr" role="alert">请填写驳回理由</p></div>',
      '<button class="btn" data-close>取消</button>' +
      '<button class="btn danger" id="shOk">确认驳回</button>'));
    const cmt = $('#shCmt');
    $('#shOk').onclick = () => {
      const v = cmt.value.trim();
      if (!v) {
        cmt.classList.add('is-error');
        $('#shErr').classList.add('on');
        $('#shAlert').classList.remove('hidden');
        cmt.focus();
        return;
      }
      submitAction('reject', { comment: v, variables: { reject_reason: v } });
    };
    cmt.addEventListener('input', () => {
      if (cmt.value.trim()) {
        cmt.classList.remove('is-error');
        $('#shErr').classList.remove('on');
        $('#shAlert').classList.add('hidden');
      }
    });
  }
  function otherUsers() { return USERS.filter((u) => u !== me); }
  function openSheetPick(action) {
    const single = action === 'transfer';
    const users = otherUsers();
    const rows = users.map((u) =>
      `<button class="pick-row" data-pick="${esc(u)}" aria-pressed="false">` +
      `${avatarHtml(u)}<span class="pick-main"><span class="pick-name">${esc(u)}</span>` +
      `<span class="pick-sub">${esc((USER_ROLES[u] || []).join(' / '))}</span></span>` +
      '<span class="ck">' + ICON.check + '</span></button>').join('');
    const title = single ? '转办给他人' : `${actionLabel(action)} · 选择人员`;
    openSheetHtml(sheetHtml(title,
      `<div class="fld">${single ? '<p class="help">转办后由所选人继续办理。</p>'
        : '<p class="help">可多选；所选人会收到对应任务。</p>'}` +
      `<div id="pickList">${rows || '<p class="note">没有其他可选人员</p>'}</div></div>` +
      '<div class="fld"><label class="lb" for="shCmt">说明（选填）</label>' +
      '<textarea class="ctl" id="shCmt" placeholder="补充说明"></textarea></div>',
      '<button class="btn" data-close>取消</button>' +
      `<button class="btn primary" id="shOk">确认${esc(actionLabel(action))}</button>`));
    const picked = new Set();
    $$('#pickList .pick-row').forEach((row) => {
      row.onclick = () => {
        const u = row.dataset.pick;
        if (single) {
          picked.clear();
          picked.add(u);
        } else if (picked.has(u)) {
          picked.delete(u);
        } else {
          picked.add(u);
        }
        $$('#pickList .pick-row').forEach((r) => {
          const on = picked.has(r.dataset.pick);
          r.classList.toggle('on', on);
          r.setAttribute('aria-pressed', String(on));
        });
      };
    });
    $('#shOk').onclick = () => {
      if (!picked.size) { toast('请先选择人员'); return; }
      const body = { comment: $('#shCmt').value.trim() };
      if (single) body.to = Array.from(picked)[0];
      else body.users = Array.from(picked);
      submitAction(action, body);
    };
  }
  function openSheetUnclaim() {
    openSheetHtml(sheetHtml('放弃认领',
      '<div class="poolbox">放弃后任务回到候选池，其他候选人都可认领。</div>',
      '<button class="btn" data-close>取消</button>' +
      '<button class="btn primary" id="shOk">确认放弃</button>'));
    $('#shOk').onclick = () => submitAction('unclaim', { comment: '' });
  }
  function openSheetWithdraw() {
    openSheetHtml(sheetHtml(`撤回已办 · ${detail.item.business_key || ''}`,
      '<div class="poolbox">撤回为「追加记录 + 重跑」，原票保留留痕；仅本人有效的审批同意票可撤，一票一撤。</div>' +
      '<div class="fld" style="margin-top:12px"><label class="lb" for="shCmt">撤回说明（选填）</label>' +
      '<textarea class="ctl" id="shCmt" placeholder="填写撤回原因"></textarea></div>',
      '<button class="btn" data-close>取消</button>' +
      '<button class="btn danger" id="shOk">确认撤回</button>'));
    $('#shOk').onclick = async () => {
      const btn = $('#shOk');
      btn.disabled = true;
      try {
        await api(ROUTES.done + '/' + encodeURIComponent(detail.item.task_id) + '/withdraw', {
          method: 'POST', body: JSON.stringify({ comment: $('#shCmt').value.trim() })
        });
        closeSheet(true);
        toast('已提交撤回');
        await afterMutationRefresh();
      } catch (e) {
        toast('撤回失败：' + e.message);
        btn.disabled = false;
      }
    };
  }
  function closeSheet(instant) {
    const host = sheetHost();
    const sheet = $('.sheet', host);
    if (!sheet) return;
    sheet.classList.remove('on');
    $('#mask').classList.remove('on');
    if (instant) { host.innerHTML = ''; return; }
    setTimeout(() => { if (!$('.sheet.on', host)) host.innerHTML = ''; }, 260);
  }
  async function submitAction(action, body) {
    if (!detail) return;
    const btn = $('#shOk') || $('[data-act]');
    if (btn) btn.disabled = true;
    try {
      await api(ROUTES.todos + '/' + encodeURIComponent(detail.item.task_id) + '/' +
        encodeURIComponent(action), { method: 'POST', body: JSON.stringify(body || {}) });
      closeSheet(true);
      toast(`「${actionLabel(action)}」已提交`);
      await afterMutationRefresh();
    } catch (e) {
      toast('操作被拒：' + e.message);
      if (btn) btn.disabled = false;
    }
  }
  async function claimTask(taskId) {
    try {
      await api(ROUTES.todos + '/' + encodeURIComponent(taskId) + '/claim', {
        method: 'POST', body: JSON.stringify({ comment: '' })
      });
      toast('已认领 · 任务已指派给你');
      await afterMutationRefresh();
    } catch (e) {
      toast('认领失败：' + e.message);
    }
  }
  async function markCcRead() {
    if (!detail) return;
    try {
      await api(ROUTES.cc + '/' + encodeURIComponent(detail.item.cc_id) + '/read', {
        method: 'POST', body: JSON.stringify({})
      });
      toast('已知悉');
      await afterMutationRefresh();
    } catch (e) {
      toast('操作失败：' + e.message);
    }
  }
  async function afterMutationRefresh() {
    await loadAll({});
    if (!detailKey) return;
    const parts = splitKey(detailKey);
    const item = findItem(parts.kind, parts.id);
    if (!item) { closeDetail(); return; }
    detail.item = item;
    fetchDetail();
  }

  /* ── 发起表单（input + form_layout → 移动端编辑表单） ─────────────────── */
  function openStart() {
    pushPage('start');
    if (formModel) { renderStartForm(); return; }
    $('#stForm').innerHTML = '<div class="sk"><i></i><i></i><i></i></div>';
    api(ROUTES.form_model).then((fm) => {
      formModel = fm;
      renderStartForm();
    }).catch((e) => {
      $('#stForm').innerHTML = `<div class="alert err">${ICON.warn}<span>表单加载失败：${esc(e.message)}</span></div>` +
        '<button class="btn" id="stRetry">重新加载</button>';
      const retry = $('#stRetry');
      if (retry) retry.onclick = () => { formModel = null; openStart(); };
    });
  }
  function editFieldHtml(input, layout, key, values) {
    const prop = propsOf(input)[key] || {};
    const cfg = cfgOf(layout, key);
    const widget = widgetOf(prop, cfg);
    const req = reqSet(input).has(key);
    const val = values && Object.prototype.hasOwnProperty.call(values, key) ? values[key] : prop.default;
    let ctl = '';
    if (widget === 'textarea') {
      ctl = `<textarea class="ctl" data-in="1" placeholder="${esc(cfg.placeholder || prop.description || '')}">${esc(val == null ? '' : val)}</textarea>`;
    } else if (widget === 'switch') {
      ctl = `<button type="button" class="switch${val ? ' on' : ''}" data-switch="1" aria-checked="${val ? 'true' : 'false'}" aria-label="${esc(prop.title || key)}"></button>`;
    } else if (widget === 'select') {
      const opts = optionsOf(prop, cfg).map((o) => {
        const sel = String(val == null ? '' : val) === String(o.value) ? ' selected' : '';
        return `<option value="${esc(o.value)}"${sel}>${esc(o.label)}</option>`;
      }).join('');
      ctl = `<select class="ctl" data-in="1"><option value="">请选择</option>${opts}</select>`;
    } else if (widget === 'radio') {
      const opts = optionsOf(prop, cfg).map((o) => {
        const checked = String(val == null ? '' : val) === String(o.value) ? ' checked' : '';
        return `<label class="radio-opt"><input type="radio" name="r_${esc(key)}" value="${esc(o.value)}"${checked}>${esc(o.label)}</label>`;
      }).join('');
      ctl = `<div class="radio-row" data-in="radio">${opts}</div>`;
    } else if (widget === 'amount') {
      ctl = `<div class="affix"><input class="ctl num" data-in="1" inputmode="decimal" ` +
        `value="${esc(val == null ? '' : val)}" placeholder="${esc(cfg.placeholder || '0.00')}">` +
        '<span class="suffix">CNY</span></div>';
    } else if (widget === 'number') {
      ctl = `<input class="ctl" data-in="1" inputmode="decimal" value="${esc(val == null ? '' : val)}" ` +
        `placeholder="${esc(cfg.placeholder || '')}">`;
    } else if (widget === 'date') {
      ctl = `<input type="date" class="ctl" data-in="1" value="${esc(val || '')}">`;
    } else if (widget === 'subtable') {
      const rows = Array.isArray(val) ? val : [];
      const cols = Object.keys((prop.items && prop.items.properties) || {});
      const rowHtml = (row) => '<div class="sub-row">' + cols.map((c) => {
        const cp = ((prop.items || {}).properties || {})[c] || {};
        return `<input class="ctl" data-sub="${esc(c)}" data-ctype="${cp.type === 'number' || cp.type === 'integer' ? 'number' : 'string'}" ` +
          `value="${esc(row && row[c] != null ? row[c] : '')}" placeholder="${esc(cp.title || c)}">`;
      }).join('') + '<button type="button" class="del" data-del-row="1">删除</button></div>';
      ctl = `<div class="subtable" data-in="subtable"><div class="sub-rows">` +
        (rows.length ? rows.map(rowHtml).join('') : '<div class="sub-empty">暂无明细行</div>') +
        '</div><div class="sub-ft"><button type="button" data-add-row="1">＋ 添加明细行</button></div></div>';
    } else if (widget === 'file') {
      ctl = `<input class="ctl" data-in="1" value="${esc(Array.isArray(val) ? val.join(', ') : (val == null ? '' : val))}" ` +
        `placeholder="${esc(cfg.placeholder || '多个文件名用英文逗号分隔')}">`;
    } else {
      ctl = `<input class="ctl" data-in="1" value="${esc(val == null ? '' : val)}" ` +
        `placeholder="${esc(cfg.placeholder || prop.description || '')}">`;
    }
    const help = cfg.help ? `<p class="help">${esc(cfg.help)}</p>` : '';
    return `<div class="fld" data-field="${esc(key)}" data-widget="${widget}">` +
      `<label class="lb">${esc(prop.title || key)}${req ? '<i class="req">*</i>' : ''}</label>` +
      `<div class="ctl-wrap">${ctl}</div><p class="errmsg"></p>${help}</div>`;
  }
  function renderStartForm() {
    const input = formModel.input || { type: 'object', properties: {} };
    const layout = formModel.form_layout || null;
    const secs = sectionsOf(input, layout);
    const body = secs.map((sec) =>
      (sec.title ? `<p class="kv-title">${esc(sec.title)}</p>` : '') +
      sec.keys.map((k) => editFieldHtml(input, layout, k, null)).join('')).join('');
    $('#stForm').innerHTML = body || '<p class="note">该流程未声明发起表单字段。</p>';
    $('#stTitle').textContent = BOOT.claim_title || '发起单据';
    $('#stSubmit').textContent = BOOT.claim_submit_text || '提交';
    bindStartForm();
  }
  function bindStartForm() {
    $$('#stForm [data-switch]').forEach((sw) => {
      sw.onclick = () => {
        const on = !sw.classList.contains('on');
        sw.classList.toggle('on', on);
        sw.setAttribute('aria-checked', String(on));
      };
    });
    $$('#stForm [data-add-row]').forEach((btn) => {
      btn.onclick = () => {
        const table = btn.closest('.subtable');
        const rows = $('.sub-rows', table);
        const empty = $('.sub-empty', rows);
        if (empty) empty.remove();
        const field = btn.closest('[data-field]');
        const prop = propsOf(formModel.input)[field.dataset.field] || {};
        const cols = Object.keys((prop.items && prop.items.properties) || {});
        const row = document.createElement('div');
        row.className = 'sub-row';
        row.innerHTML = cols.map((c) => {
          const cp = ((prop.items || {}).properties || {})[c] || {};
          const ct = cp.type === 'number' || cp.type === 'integer' ? 'number' : 'string';
          return `<input class="ctl" data-sub="${esc(c)}" data-ctype="${ct}" placeholder="${esc(cp.title || c)}">`;
        }).join('') + '<button type="button" class="del" data-del-row="1">删除</button>';
        rows.appendChild(row);
      };
    });
    if ($('#stForm').__deleteBound) return;
    $('#stForm').__deleteBound = true;
    $('#stForm').addEventListener('click', (e) => {
      const del = e.target.closest('[data-del-row]');
      if (!del) return;
      const row = del.closest('.sub-row');
      if (row) row.remove();
      const table = del.closest('.subtable');
      const rows = $('.sub-rows', table);
      if (rows && !$('.sub-row', rows)) {
        rows.innerHTML = '<div class="sub-empty">暂无明细行</div>';
      }
    });
  }
  function readFormValues() {
    const input = formModel.input || {};
    const out = {};
    $$('#stForm [data-field]').forEach((el) => {
      const key = el.dataset.field;
      const widget = el.dataset.widget;
      const prop = propsOf(input)[key] || {};
      if (widget === 'switch') {
        out[key] = $('.switch', el).classList.contains('on');
      } else if (widget === 'subtable') {
        const rows = [];
        $$('.sub-row', el).forEach((row) => {
          const obj = {};
          let has = false;
          $$('[data-sub]', row).forEach((inp) => {
            const raw = inp.value.trim();
            if (!raw) return;
            has = true;
            obj[inp.dataset.sub] = inp.dataset.ctype === 'number' ? Number(raw.replace(/,/g, '')) : raw;
          });
          if (has) rows.push(obj);
        });
        out[key] = rows;
      } else if (widget === 'number' || widget === 'amount') {
        const raw = $('input', el).value.replace(/,/g, '').trim();
        if (raw !== '' && !isNaN(Number(raw))) out[key] = Number(raw);
      } else if (widget === 'file') {
        const raw = $('input', el).value.trim();
        if (raw) out[key] = raw.split(',').map((s) => s.trim()).filter(Boolean);
      } else if (widget === 'radio') {
        const checked = $('input:checked', el);
        if (checked) {
          const opts = optionsOf(prop, cfgOf(formModel.form_layout, key));
          const match = opts.find((o) => String(o.value) === checked.value);
          out[key] = match ? match.value : checked.value;
        }
      } else if (widget === 'select') {
        const sel = $('select', el).value;
        if (sel !== '') {
          const opts = optionsOf(prop, cfgOf(formModel.form_layout, key));
          const match = opts.find((o) => String(o.value) === sel);
          out[key] = match ? match.value : sel;
        }
      } else {
        const inp = $('[data-in]', el);
        if (inp && inp.value !== '') out[key] = inp.value;
      }
    });
    return out;
  }
  function applyStartErrors(errors) {
    $$('#stForm [data-field]').forEach((el) => {
      const msg = errors[el.dataset.field];
      el.classList.toggle('is-error', Boolean(msg));
      $$('.ctl', el).forEach((c) => c.classList.toggle('is-error', Boolean(msg)));
      const box = $('.errmsg', el);
      if (box) {
        box.textContent = msg || '';
        box.classList.toggle('on', Boolean(msg));
      }
    });
  }
  async function submitStart() {
    const input = formModel ? (formModel.input || {}) : {};
    const vals = readFormValues();
    const errors = {};
    reqSet(input).forEach((key) => {
      const v = vals[key];
      if (v === undefined || v === '' || (Array.isArray(v) && !v.length)) {
        errors[key] = '该项为必填项';
      }
    });
    if (vals.amount != null && Number(vals.amount) <= 0) errors.amount = '金额须大于 0';
    applyStartErrors(errors);
    const alert = $('#stAlert');
    if (Object.keys(errors).length) {
      alert.innerHTML = ICON.warn + `<span>有 ${Object.keys(errors).length} 项内容不符合入参契约` +
        '（边界 start），数据未入库，流程未发起。</span>';
      alert.classList.remove('hidden');
      const first = $('#stForm .is-error .ctl');
      if (first) first.focus();
      return;
    }
    alert.classList.add('hidden');
    const btn = $('#stSubmit');
    btn.disabled = true;
    try {
      const r = await api(ROUTES.claims + '?as=' + encodeURIComponent(me), {
        method: 'POST', body: JSON.stringify(vals)
      });
      toast(`已提交单据 ${r.claim_no || ''}`);
      pageEl('start').classList.remove('on');
      tab = 'mine';
      $$('.tab').forEach((t) => t.classList.toggle('on', t.dataset.tab === 'mine'));
      $$('.view[data-view]').forEach((v) => v.classList.toggle('on', v.dataset.view === 'mine'));
      await loadAll({});
    } catch (e) {
      alert.innerHTML = ICON.warn + `<span>${esc(e.message)}</span>`;
      alert.classList.remove('hidden');
    } finally {
      btn.disabled = false;
    }
  }

  /* ── 导航与事件 ───────────────────────────────────────────────────────── */
  function switchTab(name) {
    tab = name;
    $$('.tab').forEach((t) => t.classList.toggle('on', t.dataset.tab === name));
    $$('.view[data-view]').forEach((v) => v.classList.toggle('on', v.dataset.view === name));
    renderCurrent();
  }
  function setFilter(f) {
    filter = f;
    renderTodo();
  }
  function setUser(u) {
    if (!USERS.includes(u) || u === me) return;
    me = u;
    filter = 'all';
    detailKey = '';
    detail = null;
    hideAllPages();
    switchTab('todo');
    loadAll({ skeleton: true });
    renderMe();
    toast(`已切换为 ${u}`);
  }

  document.addEventListener('click', (e) => {
    const t = e.target;
    if (t.closest('[data-close]')) { closeSheet(); return; }
    const claimEl = t.closest('[data-claim]');
    if (claimEl) {
      e.stopPropagation();
      claimTask(claimEl.dataset.claim);
      return;
    }
    const emptyBtn = t.closest('[data-empty]');
    if (emptyBtn) {
      if (emptyBtn.dataset.empty === 'start') openStart();
      else setFilter('all');
      return;
    }
    const pick = t.closest('[data-pick]');
    if (pick) return; // pick-row 自带 onclick
    const more = t.closest('[data-more]');
    if (more) {
      const action = more.dataset.more;
      closeSheet(true);
      if (action === 'unclaim') openSheetUnclaim();
      else openSheetPick(action);
      return;
    }
    const act = t.closest('[data-act]');
    if (act) {
      const a = act.dataset.act;
      if (a === 'agree' || a === 'complete' || a === 'complete_assist') openSheetAgree(a);
      else if (a === 'reject') openSheetReject();
      else if (a === 'complete_consult') openSheetConsult();
      else if (a === 'claim') {
        if (detail && detail.item.task_id) claimTask(detail.item.task_id);
      } else if (a === 'unclaim') openSheetUnclaim();
      else if (a === 'more') openSheetMore();
      else if (a === 'withdraw') openSheetWithdraw();
      else if (a === 'ccread') markCcRead();
      return;
    }
    const open = t.closest('[data-open]');
    if (open) { openDetail(open.dataset.open); return; }
    const userRow = t.closest('[data-user]');
    if (userRow) { setUser(userRow.dataset.user); return; }
    const tabBtn = t.closest('.tab');
    if (tabBtn) {
      if (tabBtn.dataset.tab === tab) loadAll({});
      else switchTab(tabBtn.dataset.tab);
      return;
    }
    const ftab = t.closest('.ftab');
    if (ftab) { setFilter(ftab.dataset.f); return; }
    if (t.closest('#btnStart') || t.closest('#stSubmit')) return;
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { closeSheet(); return; }
    if (e.key === 'Enter' || e.key === ' ') {
      const el = e.target.closest ? e.target.closest('[data-open]') : null;
      if (el && e.target === el) { e.preventDefault(); openDetail(el.dataset.open); }
    }
  });

  $('#mask').addEventListener('click', () => closeSheet());
  $('#dtBack').addEventListener('click', goBack);
  $('#dtMore').addEventListener('click', openSheetMore);
  $('#btnStart').addEventListener('click', openStart);
  $('#stBack').addEventListener('click', goBack);
  $('#stSubmit').addEventListener('click', submitStart);
  window.addEventListener('popstate', () => {
    if (pushedPages > 0) pushedPages -= 1;
    closeSheet(true);
    hideAllPages();
  });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && !loading) loadAll({});
  });
  window.addEventListener('online', () => { if (!loading) loadAll({}); });

  /* ── 初始化 ───────────────────────────────────────────────────────────── */
  (function init() {
    const initAs = new URLSearchParams(location.search).get('as');
    me = USERS.includes(initAs) ? initAs : (USERS[0] || '');
    renderMe();
    loadAll({ skeleton: true });
  })();
})();
