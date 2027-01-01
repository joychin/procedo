/* todo_center 页面交互：只消费宿主 JSON 端点（C14 同源），配置由 HTML 的 BOOT 注入。
 * 视觉规范：docs/product/ui-system-design.md（白底细线、3px 方角 Tag、下划线 Tab、
 * 浮层才有投影；列表/单据/流程审计按 §4/§5.3/§6）。所有状态标签来自服务端字段。 */
(function () {
  'use strict';
  const BOOT = window.TODO_CENTER_BOOT || {};
  const USERS = BOOT.users || [];
  const USER_ROLES = BOOT.user_roles || {};
  const ACTION_META = BOOT.action_meta || {};
  const NODE_NAMES = BOOT.node_names || {};
  const NODE_KINDS = BOOT.node_kinds || {};
  const FLOW_NAME = BOOT.flow_name || BOOT.flow_code || 'todo_center';
  // 端点一律由宿主注入（HTML 内联 BOOT）——页面不猜 /api 前缀（支持挂载到自定义前缀）
  const ROUTES = BOOT.routes || {};
  // 只读设计器入口（可选）：{view, api_base} 由宿主在「后端+前端产物都就位」时注入；
  // 纯 URL 跳转，不嵌 React、不共享前端 store。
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
  const VIEWS = {
    todo: {
      title: '我的待办', sub: 'assigned ∪ claimable，服务端按当前登录人过滤',
      filters: [['all', '全部'], ['pool', '候选池']]
    },
    done: {
      title: '我的已办', sub: '审批历史只追加；撤回追加新记录并保留原票',
      filters: [['all', '全部'], ['agree', '同意'], ['reject', '驳回'],
        ['withdrawn', '已撤回'], ['other', '其他']]
    },
    mine: {
      title: '我发起的', sub: '我发起并正在流转或已结束的流程实例',
      filters: [['all', '全部'], ['running', '进行中'], ['finished', '已结束']]
    },
    cc: {
      title: '抄送我的', sub: '传阅件是知会通知、不是待办；已读由你显式标记',
      filters: [['all', '全部'], ['unread', '未读']]
    }
  };

  let me = '';
  let nav = 'todo';
  let filter = 'all';
  const caches = { todo: [], done: [], mine: [], cc: [] };
  let withdrawEnabled = true;
  let curItems = [];
  let selectedKey = null;
  let detailState = null;
  let loadedDetailKey = '';
  let detailTab = 'form';
  let evTab = 'form';
  let reqSeq = 0;
  let claimFormModel = null;

  const $ = (id) => document.getElementById(id);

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
  function fmtDT(s) {
    const d = parseTs(s);
    if (!d) return '—';
    return `${d.getMonth() + 1}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  }
  function fmtFull(s) {
    const d = parseTs(s);
    if (!d) return '—';
    return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ` +
      `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  }
  function fmtRel(s) {
    const d = parseTs(s);
    if (!d) return '';
    const diff = (Date.now() - d.getTime()) / 1000;
    if (diff < 60) return '刚刚';
    if (diff < 3600) return Math.floor(diff / 60) + ' 分钟前';
    if (diff < 86400) return Math.floor(diff / 3600) + ' 小时前';
    if (diff < 86400 * 7) return Math.floor(diff / 86400) + ' 天前';
    return fmtDT(s);
  }
  function fmtMoney(n) {
    if (n === '' || n == null || isNaN(Number(n))) return '—';
    const fixed = Math.abs(Number(n)).toFixed(2).split('.');
    fixed[0] = fixed[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (Number(n) < 0 ? '-' : '') + '¥' + fixed.join('.');
  }
  function shortId(id) { return String(id || '').slice(0, 10) + '…'; }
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
  function taskTypeTag(type) {
    if (!type || type === 'approval') return '';
    return tag('gray', TASK_TYPE[type] || type);
  }
  /* 只读设计器 URL（同源页面跳转）：宿主未配设计器或实例没有定义 code 时不出入口 */
  function designerLinkHtml(definitionCode) {
    if (!DESIGNER || !DESIGNER.view || !definitionCode) return '';
    const href = DESIGNER.view + '?code=' + encodeURIComponent(definitionCode);
    return `<a class="tc-flow-link" href="${esc(href)}" target="_blank" rel="noopener" ` +
      'title="在只读设计器里查看流程图">查看流程图 ↗</a>';
  }
  function nodeIconHtml(code) {
    const kind = kindOf(code);
    const paths = KIND_PATHS[kind] || KIND_PATHS.user_task;
    return `<span class="tc-kind k-${esc(kind)}"><svg class="pui-icon" viewBox="0 0 16 16">${paths}</svg></span>`;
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
    return `<span class="tc-avatar tc-av-${Math.abs(h) % 6}">${esc(text)}</span>`;
  }
  function dueBadge(dueAt) {
    const d = parseTs(dueAt);
    if (!d) return '';
    const diff = d.getTime() - Date.now();
    if (diff <= 0) return '<span class="tc-due is-over">已逾期</span>';
    const hours = diff / 3600000;
    const text = hours < 1 ? Math.max(1, Math.round(diff / 60000)) + ' 分钟后到期'
      : hours < 48 ? Math.ceil(hours) + ' 小时后到期'
        : Math.ceil(hours / 24) + ' 天后到期';
    return `<span class="tc-due${hours < 8 ? ' is-near' : ''}">${text}</span>`;
  }
  function toast(msg) {
    const el = document.createElement('div');
    el.className = 'pui-toast';
    el.textContent = msg;
    $('toastRoot').appendChild(el);
    setTimeout(() => el.remove(), 2800);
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
  function rolesOf(u) { return USER_ROLES[u] || []; }
  function updateMobileLink() {
    const link = $('lnkMobile');
    if (!link) return;
    link.href = (BOOT.show_user_switcher === false || !me)
      ? '/m' : '/m?as=' + encodeURIComponent(me);
  }

  function initUsers() {
    const initAs = new URLSearchParams(location.search).get('as');
    me = USERS.includes(initAs) ? initAs : (USERS[0] || '');
    updateMobileLink();
    if (BOOT.show_user_switcher === false) {
      $('userBar').style.display = 'none';
      return;
    }
    $('userSelect').innerHTML = USERS.map((u) => {
      const sel = u === me ? ' selected' : '';
      return `<option value="${esc(u)}"${sel}>${esc(u)}（${esc(rolesOf(u)[0] || '')}）</option>`;
    }).join('');
    $('roleTag').textContent = rolesOf(me).join(' / ');
    $('userSelect').onchange = () => {
      me = $('userSelect').value;
      loadedDetailKey = '';
      detailState = null;
      selectedKey = null;
      $('roleTag').textContent = rolesOf(me).join(' / ');
      updateMobileLink();
      loadAll();
    };
  }

  function matchesFilter(it, key) {
    if (key === 'all') return true;
    if (nav === 'todo') return key === 'pool' ? Boolean(it.claimable) : true;
    if (nav === 'done') {
      if (key === 'other') {
        return !['agree', 'reject', 'withdrawn'].includes(it.outcome);
      }
      return it.outcome === key;
    }
    if (nav === 'mine') {
      const done = ['completed', 'terminated', 'cancelled', 'failed'].includes(it.state);
      return key === 'finished' ? done : !done;
    }
    if (nav === 'cc') return key === 'unread' ? !it.is_read : true;
    return true;
  }
  function matchesKeyword(it, kw) {
    if (!kw) return true;
    return [it.name, it.title, it.activity_code, it.instance_id, it.task_id, it.history_id,
      it.cc_id, it.business_key, it.start_user, it.applicant, it.comment, it.acted_by]
      .filter(Boolean).some((s) => String(s).toLowerCase().includes(kw));
  }
  function baseOf() { return caches[nav] || []; }
  function filterItems(key, kw) {
    return baseOf().filter((it) => matchesFilter(it, key) && matchesKeyword(it, kw || ''));
  }

  async function loadAll() {
    const q = '?as=' + encodeURIComponent(me);
    try {
      const [t, d, m, c] = await Promise.all([
        api(ROUTES.todos + q),
        api(ROUTES.done + q),
        api(ROUTES.my_instances + q),
        api(ROUTES.cc + q)
      ]);
      caches.todo = t.items || [];
      caches.done = d.items || [];
      caches.mine = m.items || [];
      caches.cc = c.items || [];
      withdrawEnabled = d.withdraw_enabled !== false;
      updateBadges();
      // 刷新同时刷新详情（动作后票数/记录/已读态都要跟上）
      loadedDetailKey = '';
      if (nav !== 'evidence') renderList();
    } catch (e) {
      toast('加载失败：' + e.message);
    }
  }
  function updateBadges() {
    $('cntTodo').textContent = String(caches.todo.length);
    $('cntDone').textContent = String(caches.done.length);
    $('cntMine').textContent = String(caches.mine.length);
    const unread = caches.cc.filter((c) => !c.is_read).length;
    $('cntCc').textContent = String(caches.cc.length);
    $('ccUnread').hidden = unread === 0;
    $('ccUnread').title = unread + ' 条未读';
  }

  function itemKey(it) {
    if (nav === 'done') return 'd:' + it.history_id;
    if (nav === 'mine') return 'm:' + it.instance_id;
    if (nav === 'cc') return 'c:' + it.cc_id;
    return 't:' + it.task_id;
  }

  function sortedBase() {
    const kw = $('kw').value.trim().toLowerCase();
    const list = filterItems(filter, kw);
    if (nav === 'todo') {
      return list.slice().sort((a, b) => (b.priority || 0) - (a.priority || 0));
    }
    return list;
  }

  function renderFilterTabs() {
    const view = VIEWS[nav];
    $('listFilterTabs').innerHTML = view.filters.map(([key, label]) => {
      const n = filterItems(key, '').length;
      const cnt = key === 'all' ? '' : `<span class="tc-tab-cnt">${n}</span>`;
      return `<button class="pui-tab${filter === key ? ' on' : ''}" data-filter="${key}">` +
        `${esc(label)}${cnt}</button>`;
    }).join('');
  }

  function rowHtml(it, idx, on) {
    const code = it.activity_code || '';
    const biz = it.business_key ? `<span class="pui-mono">${esc(it.business_key)}</span>` : '';
    if (nav === 'done') {
      const who = it.acted_by || it.assignee;
      const note = it.comment ? esc(it.comment) : `由 ${esc(who)} 办理`;
      return `<button class="tc-item${on}" data-idx="${idx}">
        ${nodeIconHtml(code)}
        <span class="tc-item-main">
          <span class="tc-item-hd">
            <span class="tc-item-name">${esc(it.name)}</span>${outcomeTag(it.outcome)}
            ${taskTypeTag(it.task_type)}
          </span>
          <span class="tc-item-meta">${biz}${code ? ' · ' + esc(code) : ''}</span>
          <span class="tc-item-note">${note}</span>
        </span>
        <span class="tc-item-side"><span class="tc-item-time">${esc(fmtRel(it.at))}</span></span>
      </button>`;
    }
    if (nav === 'mine') {
      const nodes = (it.current_nodes || []).map((n) => n.name || nodeName(n.code));
      const note = nodes.length ? ('当前：' + esc(nodes.join('、'))) : '已办结';
      const title = it.business_key || shortId(it.instance_id);
      return `<button class="tc-item${on}" data-idx="${idx}">
        ${nodeIconHtml(nodes.length ? (it.current_nodes[0] || {}).code : 'end')}
        <span class="tc-item-main">
          <span class="tc-item-hd">
            <span class="tc-item-name">${esc(title)}</span>${stateTag(it.state)}
            ${it.amount != null ? `<span class="tc-item-amt pui-num">${esc(fmtMoney(it.amount))}</span>` : ''}
          </span>
          <span class="tc-item-meta">${esc(FLOW_NAME)} · 发起人 ${esc(it.applicant || me)}</span>
          <span class="tc-item-note">${note}</span>
        </span>
        <span class="tc-item-side"><span class="tc-item-time">${esc(fmtRel(it.started_at))}</span></span>
      </button>`;
    }
    if (nav === 'cc') {
      return `<button class="tc-item${on}" data-idx="${idx}">
        ${nodeIconHtml(code || 'cc')}
        <span class="tc-item-main">
          <span class="tc-item-hd">
            <span class="tc-item-name">${esc(it.title || nodeName(code))}</span>
            ${it.is_read ? tag('gray', '已读') : tag('blue', '未读')}
          </span>
          <span class="tc-item-meta">${biz}${code ? ' · ' + esc(code) : ''}</span>
          <span class="tc-item-note">${it.is_read ? '已读 · ' + esc(fmtDT(it.read_at))
            : '传阅知会，点击查看单据'}</span>
        </span>
        <span class="tc-item-side">
          ${it.is_read ? '' : '<span class="tc-unread-dot"></span>'}
          <span class="tc-item-time">${esc(fmtRel(it.created_at))}</span>
        </span>
      </button>`;
    }
    const flags = [];
    if (it.claimable) flags.push(tag('blue', '候选池'));
    else if (!it.available_actions || !it.available_actions.length) {
      flags.push(tag('orange', it.instance_state && it.instance_state !== 'running' ? '已冻结' : '待外部'));
    }
    if (it.priority >= 80) flags.push(tag('red', '加急'));
    flags.push(taskTypeTag(it.task_type));
    const due = dueBadge(it.due_at);
    const meta = [biz, code ? `<span class="pui-mono">${esc(code)}</span>` : '',
      it.start_user ? '发起人 ' + esc(it.start_user) : ''].filter(Boolean).join(' · ');
    let note = '';
    if (it.claimable) note = '候选池任务，认领后可办理';
    else if (!it.available_actions || !it.available_actions.length) {
      note = '暂无可做动作：可能在等咨询意见交回，或实例已冻结';
    } else {
      note = '指定办理 · 共 ' + it.available_actions.length + ' 项可用动作';
    }
    return `<button class="tc-item${on}" data-idx="${idx}">
      ${nodeIconHtml(code)}
      <span class="tc-item-main">
        <span class="tc-item-hd"><span class="tc-item-name">${esc(it.name)}</span>${flags.join('')}</span>
        <span class="tc-item-meta">${meta}</span>
        <span class="tc-item-note">${esc(note)}</span>
      </span>
      <span class="tc-item-side">
        ${due}
        <span class="tc-item-time">${esc(fmtRel(it.created_at))}</span>
      </span>
    </button>`;
  }

  function renderList() {
    const view = VIEWS[nav];
    $('pageTitle').textContent = view.title;
    $('pageSub').textContent = view.sub;
    $('listView').hidden = false;
    $('evView').hidden = true;
    $('listToolbar').style.visibility = 'visible';
    renderFilterTabs();
    curItems = sortedBase();
    $('listFoot').textContent = curItems.length ? `共 ${curItems.length} 条` : '';
    if (!curItems.length) {
      $('listItems').innerHTML = `<div class="tc-empty">
        <div class="tc-empty-t">暂无符合条件的记录</div>
        <div class="tc-empty-s">${esc(view.sub)}</div></div>`;
      $('detailPane').innerHTML = `<div class="tc-placeholder">
        <div class="tc-placeholder-t">当前列表为空</div>
        <div class="tc-placeholder-s">切换筛选条件或运行演示流程后再看</div></div>`;
      detailState = null;
      loadedDetailKey = '';
      return;
    }
    if (!curItems.some((it) => itemKey(it) === selectedKey)) selectedKey = itemKey(curItems[0]);
    $('listItems').innerHTML = curItems.map((it, i) => {
      return rowHtml(it, i, itemKey(it) === selectedKey ? ' on' : '');
    }).join('');
    const curIdx = curItems.findIndex((it) => itemKey(it) === selectedKey);
    if (selectedKey !== loadedDetailKey) openDetail(Math.max(0, curIdx));
  }

  $('listItems').addEventListener('click', (ev) => {
    const btn = ev.target.closest('[data-idx]');
    if (!btn) return;
    const it = curItems[Number(btn.dataset.idx)];
    selectedKey = itemKey(it);
    Array.prototype.forEach.call($('listItems').children, (c) => c.classList.remove('on'));
    btn.classList.add('on');
    openDetail(curItems.indexOf(it));
  });

  async function openDetail(idx) {
    const item = curItems[idx];
    if (!item) return;
    const seq = ++reqSeq;
    loadedDetailKey = selectedKey;
    $('detailPane').innerHTML = '<div class="tc-loading">加载详情…</div>';
    try {
      const [ev, fi] = await Promise.all([
        api(ROUTES.evidence + '/' + encodeURIComponent(item.instance_id)),
        api(ROUTES.instance_detail + '/' + encodeURIComponent(item.instance_id))
      ]);
      if (seq !== reqSeq) return;
      detailState = { kind: nav, item, ev, fi };
      renderDetail();
    } catch (e) {
      $('detailPane').innerHTML = `<div class="pui-empty">加载详情失败：${esc(e.message)}</div>`;
    }
  }

  function docOf(kind, item, ev, fi) {
    return { kind, item, ev, fi, instance: fi.instance || {} };
  }

  /* ── 流程进度（横向 Steps）：按令牌轨迹展示走到哪；当前节点右侧线为灰 ── */
  function buildSteps(doc) {
    const tokens = doc.fi.tokens || [];
    const steps = [];
    const byCode = {};
    tokens.forEach((t) => {
      let s = byCode[t.activity_code];
      if (!s) {
        s = { code: t.activity_code, done: false, current: false, count: 0 };
        byCode[t.activity_code] = s;
        steps.push(s);
      }
      s.count += 1;
      if (t.state === 'unfinished') s.current = true;
      else if (t.state === 'finished') s.done = true;
    });
    const st = doc.ev.state;
    const terminal = ['completed', 'terminated', 'cancelled', 'failed'].includes(st);
    const currentIdx = steps.findIndex((s) => s.current);
    if (!terminal && currentIdx >= 0) {
      const seen = new Set(steps.map((s) => s.code));
      const order = BOOT.node_order || [];
      const pos = order.indexOf(steps[currentIdx].code);
      order.slice(pos + 1).forEach((code) => {
        if (pos >= 0 && !seen.has(code)) {
          seen.add(code);
          steps.push({ code, done: false, current: false, count: 0, pending: true });
        }
      });
    }
    return steps.map((s) => ({
      code: s.code,
      label: nodeName(s.code) + (s.count > 1 ? ' ×' + s.count : ''),
      st: s.current && !terminal ? 'current'
        : (s.done || (terminal && st === 'completed') ? 'done' : 'pending')
    }));
  }
  function stepsHtml(doc) {
    const list = buildSteps(doc);
    if (!list.length) return '';
    return '<div class="tc-steps-wrap"><div class="pui-steps">' + list.map((s, i) => {
      const dot = s.st === 'done' ? '✓' : (i + 1);
      const line = i < list.length - 1 ? '<span class="pui-step-line"></span>' : '';
      return `<div class="pui-step is-${s.st}"><span class="pui-step-dot">${dot}</span>` +
        `<span class="pui-step-label">${esc(s.label)}</span>${line}</div>`;
    }).join('') + '</div></div>';
  }

  /* ── 单据信息 tab（只读灰底格：PUIForm，绝不用一排禁用输入框） ── */
  function formTabHtml() {
    return '<div id="roFormBox"></div><div id="rejAlert" class="tc-rej-alert" hidden></div>';
  }
  function mountFormTab(doc, box) {
    window.PUIForm.mount(box.querySelector('#roFormBox'), {
      input: doc.fi.input, form_layout: doc.fi.form_layout, mode: 'readonly', value: doc.fi.value
    });
    const rr = doc.fi.value && doc.fi.value.reject_reason;
    const alert = box.querySelector('#rejAlert');
    if (alert && rr) {
      alert.hidden = false;
      alert.innerHTML = '<div class="pui-alert pui-alert-err"><div>' +
        `<b>上次驳回理由</b>：${esc(rr)}<br>` +
        '<span class="pui-muted">重报后此字段保留追溯。</span></div></div>';
    }
  }

  /* ── 流程与路由 tab：路由审计表（时刻/来源节点/条件公式/求值/选中）+ 票数进度 ── */
  function resultTag(res) {
    const cls = res === 'true' ? 'green' : (res === 'no_fact' ? 'orange' : 'gray');
    return `<span class="pui-tag pui-tag-${cls}">${esc(res || '—')}</span>`;
  }
  function routeTableHtml(routeDecisions) {
    const rd = routeDecisions || [];
    if (!rd.length) {
      return '<div class="pui-empty tc-audit-empty">尚未触发条件分支求值</div>';
    }
    let rows = '';
    rd.forEach((r) => {
      const edges = r.edges || [];
      const span = Math.max(edges.length, 1);
      const sel = (r.selected || []).map((s) =>
        `<span class="pui-tag pui-tag-blue pui-mono">${esc(s)}</span>`).join(' ');
      const time = `<td rowspan="${span}" class="tc-mono">${esc(fmtDT(r.at))}</td>`;
      const src = `<td rowspan="${span}" class="pui-mono">${esc(r.source || '—')}</td>`;
      const selCell = `<td rowspan="${span}">${sel || '—'}</td>`;
      if (!edges.length) {
        rows += `<tr>${time}${src}<td class="pui-faint">默认边（无条件）</td>` +
          `<td>—</td>${selCell}</tr>`;
        return;
      }
      edges.forEach((e, i) => {
        rows += '<tr>';
        if (i === 0) rows += time + src;
        rows += `<td class="pui-mono tc-formula">${esc(e.formula || '—')}</td>` +
          `<td>${resultTag(e.result)}</td>`;
        if (i === 0) rows += selCell;
        rows += '</tr>';
      });
    });
    return '<div class="pui-table-wrap"><table class="pui-table tc-audit-table"><thead><tr>' +
      '<th style="width:104px">时刻</th><th style="width:96px">来源节点</th>' +
      '<th>条件公式</th><th style="width:84px">求值</th><th style="width:180px">选中线</th>' +
      `</tr></thead><tbody>${rows}</tbody></table></div>`;
  }
  function votePanelHtml(doc) {
    const tokens = (doc.fi.tokens || []).filter((t) => (t.item_count || 0) > 1);
    if (!tokens.length) return '';
    const due = doc.kind === 'todo' ? dueBadge(doc.item.due_at) : '';
    const chips = tokens.map((t) => {
      const cur = t.state === 'unfinished';
      const counts = `${t.approve_count || 0}/${t.item_count || 0} 票`;
      const deny = (t.disapprove_count || 0) > 0
        ? ` · 反对 ${t.disapprove_count}` : '';
      return `<span class="tc-vote-chip">${tag(cur ? 'blue' : 'gray',
        `${nodeName(t.activity_code)} ${counts}${deny}`)}` + (cur && due ? due : '') + '</span>';
    }).join('');
    return '<div class="tc-vote-panel"><div class="tc-vote-t">会签票数进度</div>' +
      `<div class="tc-vote-list">${chips}</div>` +
      '<div class="pui-faint tc-vote-note">票数只计「审批类 + 同意/驳回」表决行；' +
      '转办、协办、咨询、自动通过、撤回行不计票。</div></div>';
  }
  function flowTabHtml(doc) {
    return votePanelHtml(doc) +
      '<div class="tc-audit-note pui-muted">每次路由决策一行：<code>edges</code> 仅收条件边，' +
      '默认边不进 <code>edges</code> 而体现在选中线；<code>no_fact</code> 表示缺事实' +
      '（评估时引用为空）温和跳过；公式求值异常落故障单、不产审计行。</div>' +
      routeTableHtml(doc.ev.route_decisions);
  }

  /* ── 审批记录 tab：表决统计只认审批类 agree/reject；其他行只进时间线 ── */
  function voteStatsHtml(ev) {
    const hist = ev.task_history || [];
    const votes = hist.filter((h) => h.task_type === 'approval' &&
      (h.outcome === 'agree' || h.outcome === 'reject'));
    const agree = votes.filter((h) => h.outcome === 'agree').length;
    const reject = votes.filter((h) => h.outcome === 'reject').length;
    const people = new Set(votes.map((h) => h.acted_by || h.assignee)).size;
    return '<div class="tc-stats">' +
      `<span class="tc-stat">${tag('green', '同意')} <b class="pui-num">${agree}</b></span>` +
      `<span class="tc-stat">${tag('red', '驳回')} <b class="pui-num">${reject}</b></span>` +
      `<span class="tc-stat">${tag('gray', '已参与')} <b class="pui-num">${people}</b> 人</span>` +
      '</div>';
  }
  function historyTimelineHtml(ev) {
    const hist = ev.task_history || [];
    if (!hist.length) return '<div class="pui-empty">尚无已办记录</div>';
    return '<ul class="pui-tl tc-timeline">' + hist.map((h) => {
      const outcome = h.outcome;
      const cls = outcome === 'agree' ? 'is-ok'
        : (outcome === 'reject' ? 'is-err' : (outcome === 'withdrawn' ? 'is-warn' : 'is-brand'));
      const comment = h.comment ? esc(h.comment) : '<span class="pui-faint">无审批意见</span>';
      const who = h.acted_by || h.assignee;
      return `<li class="pui-tl-item ${cls}"><div class="pui-tl-hd">` +
        `<span class="tc-tl-who">${avatarHtml(who)}` +
        `<span>${esc(nodeName(h.node))} · ${esc(who)}</span>${outcomeTag(outcome)}` +
        `${taskTypeTag(h.task_type)}</span>` +
        `<span class="pui-tl-time" title="${esc(fmtFull(h.at))}">${esc(fmtDT(h.at))}</span></div>` +
        `<div class="pui-tl-bd"><div>${comment}</div>` +
        `<span class="pui-mono pui-faint tc-tl-tid">${esc(h.task_id || '')}</span></div></li>`;
    }).join('') + '</ul>';
  }
  function eventsHtml(ev) {
    const evs = (ev.events || []).slice(-12).reverse();
    if (!evs.length) return '';
    const rows = evs.map((e) =>
      `<div class="tc-ev-row"><span class="pui-mono">${esc(fmtFull(e.at))}</span>` +
      `<span>${esc(e.name)}</span></div>`).join('');
    return '<details class="tc-ev-details"><summary>最近领域事件（' +
      `${(ev.events || []).length} 条）</summary><div class="tc-ev-list">${rows}</div></details>`;
  }
  function historyTabHtml(doc) {
    return voteStatsHtml(doc.ev) + historyTimelineHtml(doc.ev) + eventsHtml(doc.ev);
  }

  const TAB_DEFS = [
    ['form', '单据信息'], ['flow', '流程与路由'], ['history', '审批记录']
  ];
  function tabsHtml(doc, current, idPrefix) {
    const n = (doc.ev.task_history || []).length;
    return `<div class="pui-tabs tc-d-tabs" id="${idPrefix}Tabs">` +
      TAB_DEFS.map(([key, label]) => {
        const suffix = key === 'history' ? `（${n}）` : '';
        return `<button class="pui-tab${current === key ? ' on' : ''}" data-dtab="${key}">` +
          `${esc(label)}${suffix}</button>`;
      }).join('') + '</div>';
  }
  function fillTabBody(box, doc, tab) {
    const body = box.querySelector('.tc-tab-body');
    if (!body) return;
    if (tab === 'form') {
      body.innerHTML = formTabHtml(doc);
      mountFormTab(doc, body);
    } else if (tab === 'flow') {
      body.innerHTML = flowTabHtml(doc);
    } else {
      body.innerHTML = historyTabHtml(doc);
    }
  }

  function docActionsHtml(doc) {
    const it = doc.item;
    const actions = [];
    if (doc.kind === 'todo') {
      const main = [];
      const more = [];
      (it.available_actions || []).forEach((a) => {
        const meta = ACTION_META[a] || {};
        const btn = { action: a, label: meta.label || a, group: meta.group || 'work' };
        if (a === 'transfer' || a === 'assist' || a === 'consult' || a === 'add_countersigner') {
          more.push(btn);
        } else {
          main.push(btn);
        }
      });
      main.forEach((b) => {
        let cls = '';
        if (b.action === 'complete' || b.action === 'claim') cls = ' pui-btn-primary';
        if (b.action === 'reject') cls = ' pui-btn-outline-danger';
        actions.push(`<button class="pui-btn${cls}" data-act="${esc(b.action)}" ` +
          `title="${esc(b.action)}">${esc(b.label)}</button>`);
      });
      if (more.length) {
        const items = more.map((b) =>
          `<button class="tc-menu-item" data-act="${esc(b.action)}">${esc(b.label)}` +
          `<span class="pui-mono pui-faint">${esc(b.action)}</span></button>`).join('');
        actions.push('<div class="tc-more"><button class="pui-btn" id="btnMore">更多操作 ▾</button>' +
          `<div class="tc-menu" id="moreMenu" hidden>${items}</div></div>`);
      }
    } else if (doc.kind === 'done') {
      if (withdrawEnabled && it.withdrawable) {
        actions.push('<button class="pui-btn" data-wd="1">撤回此票</button>');
      }
    } else if (doc.kind === 'cc') {
      if (!it.is_read) {
        actions.push('<button class="pui-btn pui-btn-primary" data-ccread="1">标记已读</button>');
      }
    }
    if (!actions.length) {
      return doc.kind === 'todo'
        ? '<span class="pui-faint tc-noact">暂无可执行动作</span>' : '';
    }
    return actions.join('');
  }

  function docHeaderHtml(doc) {
    const it = doc.item;
    const inst = doc.instance;
    const tags = [stateTag(inst.state || doc.ev.state)];
    if (doc.kind === 'todo') {
      if (it.claimable) tags.push(tag('blue', '候选池'));
      if (it.priority >= 80) tags.push(tag('red', '加急'));
      tags.push(taskTypeTag(it.task_type));
    } else if (doc.kind === 'done') {
      tags.push(outcomeTag(it.outcome));
      tags.push(taskTypeTag(it.task_type));
    } else if (doc.kind === 'cc') {
      tags.push(it.is_read ? tag('gray', '已读') : tag('blue', '未读'));
    }
    const title = doc.kind === 'cc' ? (it.title || nodeName(it.activity_code))
      : (doc.kind === 'mine'
        ? (inst.business_key || it.business_key || shortId(it.instance_id))
        : it.name);
    const meta = [];
    if (it.activity_code) {
      meta.push(`<span>节点 <b>${esc(nodeName(it.activity_code))}</b> ` +
        `<span class="pui-mono pui-faint">${esc(it.activity_code)}</span></span>`);
    }
    if (inst.business_key || it.business_key) {
      meta.push(`<span>单号 <b class="pui-mono">${esc(inst.business_key || it.business_key)}</b></span>`);
    }
    if (inst.start_user || it.start_user || it.applicant) {
      meta.push(`<span>发起人 <b>${esc(inst.start_user || it.start_user || it.applicant)}</b></span>`);
    }
    if (inst.started_at) meta.push(`<span>发起于 ${esc(fmtFull(inst.started_at))}</span>`);
    if (inst.finished_at) meta.push(`<span>结束于 ${esc(fmtFull(inst.finished_at))}</span>`);
    meta.push(`<span>实例 <b class="pui-mono">${esc(it.instance_id)}</b></span>`);
    const flowLink = designerLinkHtml(inst.definition_code);
    if (flowLink) meta.push(flowLink);
    const frozen = inst.state === 'paused' || inst.state === 'suspended';
    const frozenNote = frozen
      ? `<div class="pui-alert ${inst.state === 'suspended' ? 'pui-alert-err' : 'pui-alert-warn'} tc-frozen-alert">` +
        (inst.state === 'suspended'
          ? '流程技术异常挂起（实例已冻结、等待故障修复），当前不可办理。'
          : '实例已暂停（冻结态），恢复后才可办理。') + '</div>'
      : '';
    return `<div class="tc-d-hd">
      <div class="tc-d-hd-top">
        <div class="tc-d-title">${esc(title)}${tags.join('')}</div>
        <div class="tc-d-actions" id="detailActions">${docActionsHtml(doc)}</div>
      </div>
      <div class="tc-d-meta">${meta.join('')}</div>
      ${frozenNote}
    </div>`;
  }

  function renderDetail() {
    const d = docOf(detailState.kind, detailState.item, detailState.ev, detailState.fi);
    $('detailPane').innerHTML = `<div class="tc-doc">${docHeaderHtml(d)}` +
      `<div class="tc-d-body"><div class="tc-steps-box">${stepsHtml(d)}</div>` +
      `${tabsHtml(d, detailTab, 'detail')}<div class="tc-tab-body"></div></div></div>`;
    bindDetailEvents(d);
    fillTabBody($('detailPane'), d, detailTab);
  }

  function bindDetailEvents(doc) {
    const actions = $('detailActions');
    if (actions) {
      actions.addEventListener('click', (ev) => {
        const more = ev.target.closest('#btnMore');
        if (more) {
          const menu = $('moreMenu');
          if (menu) menu.hidden = !menu.hidden;
          return;
        }
        const b = ev.target.closest('button');
        if (!b) return;
        const menu = $('moreMenu');
        if (menu) menu.hidden = true;
        if (b.dataset.wd) { openWithdrawModal(); return; }
        if (b.dataset.ccread) { markCcRead(); return; }
        if (b.dataset.act) triggerAction(b.dataset.act);
      });
    }
    const tabs = $('detailTabs');
    if (tabs) {
      tabs.addEventListener('click', (ev) => {
        const t = ev.target.closest('[data-dtab]');
        if (!t) return;
        detailTab = t.dataset.dtab;
        tabs.querySelectorAll('.pui-tab').forEach((b) => {
          b.classList.toggle('on', b.dataset.dtab === detailTab);
        });
        fillTabBody($('detailPane'), doc, detailTab);
      });
    }
  }

  document.addEventListener('click', (ev) => {
    const menu = $('moreMenu');
    if (menu && !menu.hidden && !ev.target.closest('.tc-more')) menu.hidden = true;
  });

  /* ── 动作与弹窗 ── */
  function openModal(opts) {
    const root = $('modalRoot');
    root.innerHTML = '<div class="pui-modal-mask" id="mMask">' +
      `<div class="pui-modal" style="width:${opts.width || 500}px">` +
      `<div class="pui-modal-hd"><span>${esc(opts.title)}</span>` +
      '<button class="tc-modal-x" id="mCloseX" aria-label="关闭">' +
      '<svg class="pui-icon" viewBox="0 0 16 16"><path d="M4.5 4.5l7 7M11.5 4.5l-7 7"></path></svg>' +
      '</button></div>' +
      '<div class="pui-modal-bd">' +
      '<div id="mErr" class="pui-alert pui-alert-err" hidden></div>' + opts.bodyHtml + '</div>' +
      '<div class="pui-modal-ft">' +
      '<button class="pui-btn" id="mCancel">取消</button>' +
      `<button class="pui-btn ${opts.danger ? 'pui-btn-danger' : 'pui-btn-primary'}" id="mOk">` +
      `${esc(opts.okText || '确定')}</button></div></div></div>`;
    const close = () => { root.innerHTML = ''; };
    $('mMask').onclick = (ev) => { if (ev.target.id === 'mMask') close(); };
    $('mCloseX').onclick = close;
    $('mCancel').onclick = close;
    $('mOk').onclick = async () => {
      const btn = $('mOk');
      btn.disabled = true;
      $('mErr').hidden = true;
      try {
        await opts.onOk();
        close();
        await loadAll();
      } catch (e) {
        $('mErr').textContent = e.message;
        $('mErr').hidden = false;
        btn.disabled = false;
      }
    };
    return close;
  }
  function otherUsers() { return USERS.filter((u) => u !== me); }
  function userChecksHtml() {
    const cks = otherUsers().map((u) =>
      `<label class="tc-check"><input type="checkbox" class="m_user_ck" value="${esc(u)}">` +
      `${avatarHtml(u)}<span>${esc(u)}</span></label>`).join('');
    return `<div class="tc-checks">${cks}</div>`;
  }

  function triggerAction(action) {
    const d = detailState;
    if (!d) return;
    const taskId = d.item.task_id;
    const label = (ACTION_META[action] || {}).label || action;
    const send = async (body) => {
      const url = ROUTES.todos + '/' + encodeURIComponent(taskId) +
        '/' + encodeURIComponent(action);
      await api(url, { method: 'POST', body: JSON.stringify(body) });
      toast(`「${label}」已提交`);
    };
    if (action === 'claim' || action === 'unclaim') {
      if (action === 'unclaim') {
        openModal({
          title: `放弃认领 · ${d.item.name}`,
          bodyHtml: '<div class="pui-alert pui-alert-info">放弃后任务回到候选池，其他候选人都可认领。</div>',
          okText: '确认放弃',
          onOk: async () => { await send({ comment: '' }); }
        });
        return;
      }
      send({ comment: '' }).then(loadAll).catch((e) => toast('操作被拒：' + e.message));
      return;
    }
    const isRej = action === 'reject';
    let extra = '';
    let fieldHtml = '';
    if (action === 'transfer') {
      const opts = otherUsers().map((u) =>
        `<option value="${esc(u)}">${esc(u)}</option>`).join('');
      fieldHtml += '<div class="pui-fitem"><div class="pui-lb">转办给谁<span class="pui-req">*</span></div>' +
        `<select id="m_to" class="pui-select">${opts}</select></div>`;
    } else if (['assist', 'consult', 'add_countersigner'].includes(action)) {
      fieldHtml += '<div class="pui-fitem"><div class="pui-lb">选择办理人（可多选）' +
        '<span class="pui-req">*</span></div>' + userChecksHtml() + '</div>';
    } else if (action === 'complete_consult') {
      fieldHtml += '<div class="pui-fitem"><div class="pui-lb">咨询结论</div>' +
        '<select id="m_opinion" class="pui-select">' +
        '<option value="agree">同意</option>' +
        '<option value="reject">反对</option></select></div>';
    }
    if (fieldHtml) extra = '<div class="tc-form-stack">' + fieldHtml + '</div>';
    const ph = isRej ? '请写明驳回原因（同步写入 reject_reason，供重报回显）' : '填写审批意见（选填）';
    const lbl = isRej ? '驳回理由<span class="pui-req">*</span>' : '审批意见';
    const bodyHtml = extra + '<div class="pui-fitem"><div class="pui-lb">' + lbl + '</div>' +
      `<textarea id="m_comment" class="pui-textarea" placeholder="${esc(ph)}"></textarea>` +
      '<div class="pui-field-err" id="m_comment_err"></div></div>';
    openModal({
      title: `${label} · ${d.item.name}`,
      bodyHtml,
      danger: isRej,
      okText: `确认${label}`,
      onOk: async () => {
        const comment = $('m_comment').value.trim();
        if (isRej && !comment) {
          $('m_comment').classList.add('is-error');
          $('m_comment_err').textContent = '驳回必须填写理由（契约 4）';
          throw new Error('请先填写驳回理由');
        }
        const body = { comment };
        if (action === 'transfer') body.to = $('m_to').value;
        if (['assist', 'consult', 'add_countersigner'].includes(action)) {
          body.users = Array.prototype.map.call(
            document.querySelectorAll('.m_user_ck:checked'), (c) => c.value);
          if (!body.users.length) throw new Error('请至少选择一名办理人');
        }
        if (action === 'complete_consult') body.opinion = $('m_opinion').value;
        if (isRej) body.variables = { reject_reason: comment };
        await send(body);
      }
    });
  }

  function openWithdrawModal() {
    const d = detailState;
    if (!d) return;
    openModal({
      title: `撤回已办 · ${d.item.name}`,
      bodyHtml: '<div class="pui-alert pui-alert-info">撤回为「追加记录 + 重跑」，原票保留留痕；' +
        '仅本人有效的审批同意票可撤，一票一撤。</div>' +
        '<div class="pui-fitem"><div class="pui-lb">撤回说明（选填）</div>' +
        '<textarea id="w_comment" class="pui-textarea" placeholder="填写撤回原因"></textarea></div>',
      okText: '确认撤回',
      onOk: async () => {
        await api(ROUTES.done + '/' + encodeURIComponent(d.item.task_id) + '/withdraw', {
          method: 'POST', body: JSON.stringify({ comment: $('w_comment').value.trim() })
        });
        toast('已提交撤回');
      }
    });
  }

  async function markCcRead() {
    const d = detailState;
    if (!d || d.kind !== 'cc') return;
    try {
      await api(ROUTES.cc + '/' + encodeURIComponent(d.item.cc_id) + '/read', {
        method: 'POST', body: JSON.stringify({})
      });
      toast('已标记已读');
      await loadAll();
    } catch (e) {
      toast('标记失败：' + e.message);
    }
  }

  async function openClaimModal() {
    if (!claimFormModel) claimFormModel = await api(ROUTES.form_model);
    openModal({
      title: BOOT.claim_title || '发起单据',
      width: 620,
      okText: BOOT.claim_submit_text || '提交报销',
      bodyHtml: '<div id="claimFormBox"></div>',
      onOk: async () => {
        const box = $('claimFormBox');
        const errs = window.PUIForm.validateRequired(box);
        const vals = window.PUIForm.readValues(box);
        if (vals.amount != null && Number(vals.amount) <= 0) errs.amount = '金额须大于 0';
        window.PUIForm.applyErrors(box, errs);
        if (Object.keys(errs).length) {
          throw new Error('请修正表单中标红的字段后再提交');
        }
        const r = await api(ROUTES.claims + '?as=' + encodeURIComponent(me), {
          method: 'POST', body: JSON.stringify(vals)
        });
        toast(`已提交单据 ${r.claim_no || ''}，可在「我发起的」跟踪`);
        setNav('mine');
      }
    });
    window.PUIForm.mount($('claimFormBox'), {
      input: claimFormModel.input,
      form_layout: claimFormModel.form_layout,
      mode: 'edit',
      value: {}
    });
  }

  /* ── 导航 ── */
  function setNav(next) {
    nav = next;
    filter = 'all';
    document.querySelectorAll('[data-nav]').forEach((b) => {
      b.classList.toggle('on', b.dataset.nav === nav);
    });
    detailState = null;
    loadedDetailKey = '';
    selectedKey = null;
    if (nav === 'evidence') {
      $('listView').hidden = true;
      $('evView').hidden = false;
      $('listToolbar').style.visibility = 'hidden';
      $('pageTitle').textContent = '流程证据检索';
      $('pageSub').textContent = 'task_history + route_decisions + events 三面合成';
      return;
    }
    renderList();
  }
  document.querySelectorAll('[data-nav]').forEach((btn) => {
    btn.onclick = () => setNav(btn.dataset.nav);
  });
  $('listFilterTabs').addEventListener('click', (ev) => {
    const b = ev.target.closest('[data-filter]');
    if (!b) return;
    filter = b.dataset.filter;
    renderList();
  });
  $('kw').addEventListener('input', renderList);
  $('btnRefresh').onclick = loadAll;
  $('btnNewClaimText').textContent = BOOT.claim_button || '发起报销';
  $('btnNewClaim').onclick = () => openClaimModal().catch((e) => toast(e.message));
  if ($('flowTag')) $('flowTag').textContent = FLOW_NAME;

  /* ── 证据检索（同一证据面 / 同一表单渲染器） ── */
  function renderEvidenceResult(ev, fi, iid) {
    const doc = docOf('mine', {
      instance_id: iid, name: '实例 ' + shortId(iid), activity_code: '',
      business_key: fi.business_key || '', task_id: ''
    }, ev, fi);
    $('evResult').innerHTML = '<div class="tc-doc tc-ev-doc">' +
      `<div class="tc-d-hd"><div class="tc-d-hd-top"><div class="tc-d-title">` +
      `${esc(fi.business_key || shortId(iid))}${stateTag(ev.state)}</div></div>` +
      `<div class="tc-d-meta"><span>单号 <b class="pui-mono">${esc(fi.business_key || '—')}</b></span>` +
      `<span>实例 <b class="pui-mono">${esc(iid)}</b></span>` +
      ((fi.instance || {}).started_at
        ? `<span>发起于 ${esc(fmtFull(fi.instance.started_at))}</span>` : '') +
      designerLinkHtml((fi.instance || {}).definition_code) +
      `</div></div><div class="tc-d-body"><div class="tc-steps-box">${stepsHtml(doc)}</div>` +
      `${tabsHtml(doc, evTab, 'ev')}<div class="tc-tab-body"></div></div></div>`;
    const tabs = $('evTabs');
    if (tabs) {
      tabs.addEventListener('click', (e) => {
        const t = e.target.closest('[data-dtab]');
        if (!t) return;
        evTab = t.dataset.dtab;
        tabs.querySelectorAll('.pui-tab').forEach((b) => {
          b.classList.toggle('on', b.dataset.dtab === evTab);
        });
        fillTabBody($('evResult'), doc, evTab);
      });
    }
    fillTabBody($('evResult'), doc, evTab);
  }
  $('btnLoadEv').onclick = async () => {
    const iid = $('iidInput').value.trim();
    if (!iid) return;
    $('evResult').innerHTML = '<div class="tc-loading">加载中…</div>';
    try {
      const [ev, fi] = await Promise.all([
        api(ROUTES.evidence + '/' + encodeURIComponent(iid)),
        api(ROUTES.instance_detail + '/' + encodeURIComponent(iid))
      ]);
      renderEvidenceResult(ev, fi, iid);
    } catch (e) {
      $('evResult').innerHTML = `<div class="pui-alert pui-alert-err">${esc(e.message)}</div>`;
    }
  };

  initUsers();
  loadAll();
  if (location.hash === '#new') openClaimModal().catch((e) => toast(e.message));
})();
