/* todo_center 页面交互：只消费宿主 JSON 端点（C14 同源），配置由 HTML 的 BOOT 注入。 */
(function () {
  'use strict';
  const BOOT = window.TODO_CENTER_BOOT || {};
  const USERS = BOOT.users || [];
  const USER_ROLES = BOOT.user_roles || {};
  const ACTION_META = BOOT.action_meta || {};
  const NODE_NAMES = BOOT.node_names || {};
  const ROUTES = BOOT.routes || {
    todos: '/api/todos', done: '/api/done', claims: '/api/claims',
    form_model: '/api/form-model', instance_detail: '/api/instance-detail',
    evidence: '/api/evidence'
  };

  let me = '';
  let nav = 'todo';
  let filter = 'all';
  let todosCache = [];
  let doneCache = [];
  let withdrawEnabled = true;
  let curItems = [];
  let selectedKey = null;
  let detailState = null;
  let loadedDetailKey = '';
  let detailTab = 'form';
  let reqSeq = 0;
  let claimFormModel = null;

  const $ = (id) => document.getElementById(id);
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[c]);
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
  function stateTag(st) {
    const map = {
      running: ['blue', '运行中'], completed: ['green', '已完成'], paused: ['orange', '已暂停'],
      suspended: ['red', '技术挂起'], terminated: ['gray', '已终止'], cancelled: ['gray', '已取消'],
      failed: ['red', '失败']
    };
    const v = map[st] || ['gray', st];
    return `<span class="pui-tag pui-tag-${v[0]}">${esc(v[1])}</span>`;
  }
  function outcomeTag(out) {
    if (out === 'agree') return '<span class="pui-tag pui-tag-green">同意</span>';
    if (out === 'reject') return '<span class="pui-tag pui-tag-red">驳回</span>';
    if (out === 'withdrawn' || out === 'revoked')
      return '<span class="pui-tag pui-tag-orange">已撤回</span>';
    return `<span class="pui-tag pui-tag-gray">${esc(out || '已处理')}</span>`;
  }

  function rolesOf(u) { return USER_ROLES[u] || []; }
  function initUsers() {
    const initAs = new URLSearchParams(location.search).get('as');
    me = USERS.includes(initAs) ? initAs : (USERS[0] || '');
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
      $('roleTag').textContent = rolesOf(me).join(' / ');
      selectedKey = null;
      detailState = null;
      loadAll();
    };
  }

  async function loadAll() {
    try {
      const [t, d] = await Promise.all([
        api(ROUTES.todos + '?as=' + encodeURIComponent(me)),
        api(ROUTES.done + '?as=' + encodeURIComponent(me))
      ]);
      todosCache = t.items;
      doneCache = d.items;
      withdrawEnabled = d.withdraw_enabled;
      $('cntTodo').textContent = String(todosCache.length);
      $('cntDone').textContent = String(doneCache.length);
      if (nav !== 'evidence') renderList();
    } catch (e) {
      toast('加载失败：' + e.message);
    }
  }

  function renderList() {
    $('listView').hidden = false;
    $('evView').hidden = true;
    $('listToolbar').style.visibility = 'visible';
    const kw = $('kw').value.trim().toLowerCase();
    const base = nav === 'done' ? doneCache : todosCache;
    curItems = base.filter((it) => {
      if (nav === 'todo' && filter === 'pool' && !it.claimable) return false;
      if (!kw) return true;
      return [it.name, it.activity_code, it.instance_id, it.task_id, it.comment]
        .filter(Boolean).some((s) => String(s).toLowerCase().includes(kw));
    });
    if (!curItems.length) {
      $('listItems').innerHTML = '<div class="pui-empty">暂无符合条件的记录</div>';
      $('detailPane').innerHTML =
        '<div class="pui-empty" style="padding-top:180px">当前列表为空</div>';
      detailState = null;
      loadedDetailKey = '';
      return;
    }
    if (!curItems.some((it) => itemKey(it) === selectedKey)) selectedKey = itemKey(curItems[0]);
    $('listItems').innerHTML = curItems.map((it, i) => {
      const on = itemKey(it) === selectedKey ? ' on' : '';
      const shortId = esc(String(it.instance_id).slice(0, 10)) + '…';
      const meta = `<div class="tc-item-meta">${esc(it.activity_code)} · ${shortId}</div>`;
      if (nav === 'done') {
        const note = it.comment ? esc(it.comment)
          : ('由 ' + esc(it.acted_by || it.assignee) + ' 办理');
        return `<button class="tc-item${on}" data-idx="${i}">
          <div class="tc-item-hd">
            <span class="tc-item-name">${esc(it.name)}</span>${outcomeTag(it.outcome)}
          </div>
          ${meta}<div class="tc-item-note">${note}</div></button>`;
      }
      const tag = it.claimable
        ? '<span class="pui-tag pui-tag-blue">候选池</span>'
        : (it.available_actions.length ? '' : '<span class="pui-tag pui-tag-orange">待外部</span>');
      const note = !it.available_actions.length
        ? '暂无可做动作：可能在等咨询意见交回'
        : (it.claimable
          ? '候选池任务，认领后可办理'
          : ('指定办理 · 共 ' + it.available_actions.length + ' 项可用动作'));
      return `<button class="tc-item${on}" data-idx="${i}">
        <div class="tc-item-hd"><span class="tc-item-name">${esc(it.name)}</span>${tag}</div>
        ${meta}<div class="tc-item-note">${esc(note)}</div></button>`;
    }).join('');
    const curIdx = curItems.findIndex((it) => itemKey(it) === selectedKey);
    if (selectedKey !== loadedDetailKey) openDetail(Math.max(0, curIdx));
  }
  function itemKey(it) { return nav === 'done' ? ('d:' + it.history_id) : ('t:' + it.task_id); }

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
    try {
      const [ev, fi] = await Promise.all([
        api(ROUTES.evidence + '/' + encodeURIComponent(item.instance_id)),
        api(ROUTES.instance_detail + '/' + encodeURIComponent(item.instance_id))
      ]);
      if (seq !== reqSeq) return;
      detailState = { item, kind: nav, ev, fi };
      renderDetail();
    } catch (e) {
      $('detailPane').innerHTML = `<div class="pui-empty">加载详情失败：${esc(e.message)}</div>`;
    }
  }

  function buildSteps(d) {
    const nodes = [];
    d.ev.task_history.forEach((h) => {
      if (!nodes.some((n) => n.code === h.node)) nodes.push({ code: h.node, done: true });
    });
    const curCode = d.kind === 'todo' ? d.item.activity_code : '';
    if (curCode && !nodes.some((n) => n.code === curCode)) nodes.push({ code: curCode, done: false });
    return nodes.map((n) => ({
      label: NODE_NAMES[n.code] || n.code,
      st: (curCode && n.code === curCode) ? 'current' : (n.done ? 'done' : 'current')
    }));
  }
  function stepsHtml(d) {
    const list = buildSteps(d);
    if (!list.length) return '';
    return '<div class="pui-steps">' + list.map((s, i) => {
      const dot = s.st === 'done' ? '✓' : (i + 1);
      const line = i < list.length - 1 ? '<span class="pui-step-line"></span>' : '';
      return `<div class="pui-step is-${s.st}"><span class="pui-step-dot">${dot}</span>` +
        `<span class="pui-step-label">${esc(s.label)}</span>${line}</div>`;
    }).join('') + '</div>';
  }

  function renderDetail() {
    const d = detailState;
    const it = d.item;
    let tags = stateTag(d.ev.state);
    if (d.kind === 'todo' && it.claimable) tags += '<span class="pui-tag pui-tag-blue">候选池</span>';
    if (d.kind === 'done') tags += outcomeTag(it.outcome);
    const actions = [];
    if (d.kind === 'todo') {
      it.available_actions.forEach((a) => {
        let cls = '';
        if (a === 'complete' || a === 'claim') cls = ' pui-btn-primary';
        if (a === 'reject') cls = ' pui-btn-outline-danger';
        const label = (ACTION_META[a] || {}).label || a;
        actions.push(
          `<button class="pui-btn${cls}" data-act="${esc(a)}" title="${esc(a)}">`
            + `${esc(label)}</button>`
        );
      });
    } else if (withdrawEnabled && it.withdrawable) {
      actions.push('<button class="pui-btn" data-wd="1">撤回此票</button>');
    }
    const actionHtml = actions.length
      ? actions.join('')
      : '<span class="pui-faint" style="font-size:12.5px">无可执行动作</span>';
    $('detailPane').innerHTML = `<div class="tc-d-hd">
      <div class="tc-d-hd-top">
        <div class="tc-d-title">${esc(it.name)} ${tags}</div>
        <div class="tc-d-actions" id="detailActions">${actionHtml}</div>
      </div>
      <div class="tc-d-meta">
        <span>节点编码 <b class="pui-mono">${esc(it.activity_code)}</b></span>
        <span>单据号 <b class="pui-mono">${esc(d.fi.business_key || '—')}</b></span>
        <span>实例 <b class="pui-mono">${esc(it.instance_id)}</b></span>
      </div>
    </div>
    <div class="tc-d-body">
      <div class="tc-steps-box">${stepsHtml(d)}</div>
      <div class="pui-tabs" id="detailTabs" style="margin-bottom:14px">
        <button class="pui-tab${detailTab === 'form' ? ' on' : ''}" data-dtab="form">单据信息</button>
        <button class="pui-tab${detailTab === 'flow' ? ' on' : ''}"
          data-dtab="flow">流程与路由</button>
        <button class="pui-tab${detailTab === 'history' ? ' on' : ''}" data-dtab="history">` +
        `审批记录（${d.ev.task_history.length}）</button>
      </div>
      <div id="detailBody"></div>
    </div>`;
    $('detailActions').addEventListener('click', (ev) => {
      const b = ev.target.closest('button');
      if (!b) return;
      if (b.dataset.wd) return openWithdrawModal();
      if (b.dataset.act) triggerAction(b.dataset.act);
    });
    $('detailTabs').addEventListener('click', (ev) => {
      const t = ev.target.closest('[data-dtab]');
      if (!t) return;
      detailTab = t.dataset.dtab;
      renderDetail();
    });
    renderDetailBody();
  }

  function renderDetailBody() {
    const d = detailState;
    const box = $('detailBody');
    if (detailTab === 'form') {
      box.innerHTML = '<div id="roFormBox"></div><div id="rejAlert" style="margin-top:14px"></div>';
      window.PUIForm.mount($('roFormBox'), {
        input: d.fi.input, form_layout: d.fi.form_layout, mode: 'readonly', value: d.fi.value
      });
      const rr = d.fi.value && d.fi.value.reject_reason;
      if (rr) {
        $('rejAlert').innerHTML = '<div class="pui-alert pui-alert-err"><div>' +
          `<b>上次驳回理由</b>：${esc(rr)}<br>` +
          '<span class="pui-muted">重报后此字段保留追溯。</span></div></div>';
      }
      return;
    }
    if (detailTab === 'flow') {
      const rd = d.ev.route_decisions || [];
      let html = '<div class="pui-muted" style="font-size:12.5px;margin-bottom:10px">' +
        '每条对应一次真实路由计算（edges 仅含条件边；求值技术异常落故障单而非审计行）。</div>';
      if (!rd.length) {
        html += '<div class="pui-empty" style="border:1px dashed var(--pui-border)">' +
          '尚未触发条件分支求值</div>';
      } else {
        html += '<div class="pui-table-wrap"><table class="pui-table"><thead><tr>' +
          '<th style="width:54px">轮次</th><th>条件边判定</th>' +
          '<th style="width:190px">选中线</th></tr></thead><tbody>';
        rd.forEach((r, i) => {
          const es = (r.edges || []).map((e) => {
            const res = e.result || '';
            const cls = res === 'true' ? 'green' : (res === 'no_fact' ? 'orange' : 'gray');
            return `<span class="pui-mono">${esc(e.flow || '')}</span> ` +
              `<span class="pui-tag pui-tag-${cls}">${esc(res)}</span>`;
          }).join('<br>') || '<span class="pui-faint">无条件边</span>';
          const sel = (r.selected || [])
            .map((s) => `<span class="pui-tag pui-tag-blue">${esc(s)}</span>`).join(' ');
          html += `<tr><td class="pui-mono">#${i + 1}</td><td>${es}</td><td>${sel || '—'}</td></tr>`;
        });
        html += '</tbody></table></div>';
      }
      box.innerHTML = html;
      return;
    }
    const hist = d.ev.task_history || [];
    const tl = hist.length ? '<ul class="pui-tl">' + hist.map((h) => {
      const cls = h.outcome === 'agree' ? 'is-ok' : (h.outcome === 'reject' ? 'is-err' : 'is-brand');
      const comment = h.comment ? esc(h.comment) : '无审批意见';
      const tid = `<span class="pui-mono" style="margin-left:8px">${esc(h.task_id || '')}</span>`;
      return `<li class="pui-tl-item ${cls}"><div class="pui-tl-hd">` +
        `<span>${esc(h.node)} · ${esc(h.assignee)} ${outcomeTag(h.outcome)}</span>` +
        `<span class="pui-tl-time">${esc(h.at)}</span></div>` +
        `<div class="pui-tl-bd">${comment}${tid}</div></li>`;
    }).join('') + '</ul>' : '<div class="pui-empty">尚无已办记录</div>';
    const evs = (d.ev.events || []).slice(-8).reverse().map((e) => {
      return `<div class="pui-mono" style="padding:2px 0">${esc(e.at || '')} · ${esc(e.name)}</div>`;
    }).join('');
    box.innerHTML = tl +
      `<div class="tc-ev-box" style="margin-top:16px">` +
      `<b>最近领域事件（${d.ev.events.length} 条）</b><div style="margin-top:6px">${evs}</div></div>`;
  }

  function openModal(opts) {
    const root = $('modalRoot');
    root.innerHTML = `<div class="pui-modal-mask" id="mMask">` +
      `<div class="pui-modal" style="width:${opts.width || 500}px">` +
      `<div class="pui-modal-hd"><span>${esc(opts.title)}</span>` +
      '<button class="tc-modal-x" id="mCloseX" aria-label="关闭">' +
      '<svg class="pui-icon" viewBox="0 0 16 16"><path d="M4.5 4.5l7 7M11.5 4.5l-7 7"></path></svg>' +
      '</button></div>' +
      `<div class="pui-modal-bd">` +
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
      send({ comment: '' }).then(loadAll).catch((e) => toast('操作被拒：' + e.message));
      return;
    }
    let extra = '';
    if (action === 'transfer') {
      const opts = otherUsers().map((u) => `<option value="${esc(u)}">${esc(u)}</option>`).join('');
      extra = '<div class="pui-fitem" style="margin-bottom:12px">' +
        '<div class="pui-lb">转办给谁<span class="pui-req">*</span></div>' +
        `<select id="m_to" class="pui-select">${opts}</select></div>`;
    } else if (['assist', 'consult', 'add_countersigner'].includes(action)) {
      const cks = otherUsers().map((u) =>
        `<label class="tc-check"><input type="checkbox" class="m_user_ck" value="${esc(u)}">`
        + `${esc(u)}</label>`
      ).join('');
      extra = '<div class="pui-fitem" style="margin-bottom:12px">' +
        '<div class="pui-lb">选择办理人（可多选）<span class="pui-req">*</span></div>' +
        `<div class="tc-checks">${cks}</div></div>`;
    } else if (action === 'complete_consult') {
      extra = '<div class="pui-fitem" style="margin-bottom:12px"><div class="pui-lb">咨询结论</div>' +
        '<select id="m_opinion" class="pui-select">' +
        '<option value="agree">agree（同意）</option>' +
        '<option value="reject">reject（反对）</option></select></div>';
    }
    const isRej = action === 'reject';
    const ph = isRej ? '请写明驳回原因（同步写入 reject_reason）' : '填写审批意见';
    const lbl = isRej ? '驳回理由<span class="pui-req">*</span>' : '审批意见（选填）';
    const initText = action === 'complete' ? '同意' : '';
    const bodyHtml = extra + `<div class="pui-fitem"><div class="pui-lb">${lbl}</div>` +
      `<textarea id="m_comment" class="pui-textarea" placeholder="${esc(ph)}">` +
      `${initText}</textarea>` +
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
          $('m_comment_err').textContent = '契约 4：驳回必须填写理由';
          throw new Error('请先填写驳回理由');
        }
        const body = { comment };
        if (action === 'transfer') body.to = $('m_to').value;
        if (['assist', 'consult', 'add_countersigner'].includes(action)) {
          body.users = Array.prototype.map.call(
            document.querySelectorAll('.m_user_ck:checked'), (c) => c.value);
          if (!body.users.length) throw new Error('请至少选择一名人员');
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
      bodyHtml: '<div class="pui-alert pui-alert-info" style="margin-bottom:12px">' +
        '撤回为「追加记录 + 重跑」，原记录保留留痕；仅本人有效的 approval+agree 票可撤。</div>' +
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

  async function openClaimModal() {
    if (!claimFormModel) claimFormModel = await api(ROUTES.form_model);
    openModal({
      title: BOOT.claim_title || '发起单据',
      width: 560,
      okText: BOOT.claim_submit_text || '提交报销',
      bodyHtml: '<div id="claimFormBox"></div>',
      onOk: async () => {
        const box = $('claimFormBox');
        const errs = window.PUIForm.validateRequired(box);
        const vals = window.PUIForm.readValues(box);
        if (vals.amount != null && Number(vals.amount) <= 0) errs.amount = '金额须大于 0';
        window.PUIForm.applyErrors(box, errs);
        if (Object.keys(errs).length) throw new Error('请修正表单中标红的字段后再提交');
        const r = await api(ROUTES.claims + '?as=' + encodeURIComponent(me), {
          method: 'POST', body: JSON.stringify(vals)
        });
        toast(`已提交单据 ${r.claim_no || ''}`);
      }
    });
    window.PUIForm.mount($('claimFormBox'), {
      input: claimFormModel.input,
      form_layout: claimFormModel.form_layout,
      mode: 'edit',
      value: { amount: 800 }
    });
  }

  document.querySelectorAll('[data-nav]').forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll('[data-nav]').forEach((b) => b.classList.remove('on'));
      btn.classList.add('on');
      nav = btn.dataset.nav;
      if (nav === 'evidence') {
        $('listView').hidden = true;
        $('evView').hidden = false;
        $('listToolbar').style.visibility = 'hidden';
        $('pageTitle').textContent = '流程证据检索';
        $('pageSub').textContent = 'task_history + route_decisions + events 三面合成';
        return;
      }
      $('pageTitle').textContent = nav === 'done' ? '我的已办' : '我的待办';
      $('pageSub').textContent = nav === 'done'
        ? '审批历史只追加；撤回走下游重跑并保留原记录' : 'assigned ∪ claimable，服务端按登录人过滤';
      $('listFilterTabs').style.display = nav === 'todo' ? 'flex' : 'none';
      detailState = null;
      loadedDetailKey = '';
      renderList();
    };
  });
  $('listFilterTabs').addEventListener('click', (ev) => {
    const b = ev.target.closest('[data-filter]');
    if (!b) return;
    document.querySelectorAll('[data-filter]').forEach((x) => x.classList.remove('on'));
    b.classList.add('on');
    filter = b.dataset.filter;
    renderList();
  });
  $('kw').addEventListener('input', renderList);
  $('btnRefresh').onclick = loadAll;
  $('btnNewClaim').textContent = '＋ ' + (BOOT.claim_button || '发起报销');
  $('btnNewClaim').onclick = () => openClaimModal().catch((e) => toast(e.message));
  $('btnLoadEv').onclick = async () => {
    const iid = $('iidInput').value.trim();
    if (!iid) return;
    $('evResult').innerHTML = '<div class="pui-empty">加载中…</div>';
    try {
      const [ev, fi] = await Promise.all([
        api(ROUTES.evidence + '/' + encodeURIComponent(iid)),
        api(ROUTES.instance_detail + '/' + encodeURIComponent(iid))
      ]);
      $('evResult').innerHTML = '<div style="margin-bottom:12px">实例状态：' + stateTag(ev.state) +
        '</div><div id="evRoBox"></div>';
      window.PUIForm.mount($('evRoBox'), {
        input: fi.input, form_layout: fi.form_layout, mode: 'readonly', value: fi.value
      });
    } catch (e) {
      $('evResult').innerHTML = `<div class="pui-alert pui-alert-err">${esc(e.message)}</div>`;
    }
  };

  initUsers();
  loadAll();
  if (location.hash === '#new') openClaimModal().catch((e) => toast(e.message));
})();
