/* Procedo UI — PUIForm 原生表单渲染器
 * 权威规格：docs/product/ui-system-design.md §6
 * 输入：definition.input（JSON Schema 2020-12）+ form_layout（展示层，独立存储，可为 null）
 * 无依赖、不引构建工具；所有文本与属性值经 esc 转义。
 */
(function (global) {
  'use strict';

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function propsOf(input) {
    return (input && input.properties) || {};
  }

  function reqSet(input) {
    var arr = (input && input.required) || [];
    return new Set(arr);
  }

  // form_layout.widget 只认规格闭合词表（ui-system-design.md §6）——来源是宿主
  // 可写的布局存储，白名单防 HTML 属性逃逸注入（未知值回退按类型推断）
  var WIDGETS = ['input', 'textarea', 'amount', 'number', 'select', 'radio',
    'switch', 'date', 'user', 'file', 'subtable'];

  function defaultWidget(prop, cfg) {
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

  function defaultSpan(widget) {
    return (widget === 'textarea' || widget === 'subtable') ? 24 : 12;
  }

  function cfgOf(layout, key) {
    return (layout && layout.fields && layout.fields[key]) || {};
  }

  function spanOf(layout, key, widget) {
    var s = Number(cfgOf(layout, key).span || defaultSpan(widget));
    if (!s || s < 1) return 12;
    return Math.min(24, Math.round(s));
  }

  function sectionsOf(input, layout) {
    var props = propsOf(input);
    var all = Object.keys(props);
    var secs = (layout && Array.isArray(layout.sections)) ? layout.sections : [];
    var seen = new Set();
    var out = [];
    secs.forEach(function (sec) {
      var keys = (sec.keys || []).filter(function (k) {
        if (Object.prototype.hasOwnProperty.call(props, k) && !seen.has(k)) {
          seen.add(k);
          return true;
        }
        return false;
      });
      if (keys.length) out.push({ title: sec.title || '', keys: keys });
    });
    var rest = all.filter(function (k) { return !seen.has(k); });
    if (rest.length) out.push({ title: out.length ? '其他信息' : '', keys: rest });
    return out;
  }

  function optionsOf(prop, cfg) {
    var raw = (cfg.props && cfg.props.options) || prop.enum || [];
    return raw.map(function (o) {
      if (o && typeof o === 'object') return { label: String(o.label), value: o.value };
      return { label: String(o), value: o };
    });
  }

  function fmtNum(n) {
    if (n === '' || n == null || isNaN(Number(n))) return '0.00';
    var parts = String(Number(n)).split('.');
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return parts.join('.');
  }

  function fmtMoney(n) {
    if (n === '' || n == null || isNaN(Number(n))) return '0.00';
    var neg = Number(n) < 0;
    var fixed = Math.abs(Number(n)).toFixed(2);
    var parts = fixed.split('.');
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
    return (neg ? '-' : '') + parts.join('.');
  }

  function subCols(prop) {
    return Object.keys((prop.items && prop.items.properties) || {});
  }

  function subRowHtml(prop, row, idx) {
    var itemsProps = (prop.items && prop.items.properties) || {};
    var cols = subCols(prop);
    var h = '<div class="pui-subtable-row"><span class="pui-sub-idx">#' + (idx + 1) + '</span>';
    cols.forEach(function (c) {
      var cp = itemsProps[c] || {};
      var ct = (cp.type === 'number' || cp.type === 'integer') ? 'number' : 'string';
      var val = row && row[c] != null ? row[c] : '';
      h += '<div style="flex:1;min-width:0"><input class="pui-input sub-input" style="height:30px;font-size:13px"' +
        ' data-col="' + esc(c) + '" data-ctype="' + ct + '" value="' + esc(val) + '" placeholder="' + esc(cp.title || c) + '"></div>';
    });
    h += '<button type="button" class="pui-btn-text" data-pui-del-row data-row-idx="' + idx + '" style="width:44px;flex:none;color:var(--pui-faint)">删除</button></div>';
    return h;
  }

  function subTableHtml(key, prop, rows) {
    var itemsProps = (prop.items && prop.items.properties) || {};
    var cols = subCols(prop);
    var list = Array.isArray(rows) ? rows : [];
    var h = '<div class="pui-subtable" data-sub-key="' + esc(key) + '"><div class="pui-subtable-hd"><span class="pui-sub-idx">#</span>';
    cols.forEach(function (c) {
      var t = (itemsProps[c] && itemsProps[c].title) || c;
      h += '<div style="flex:1;min-width:0">' + esc(t) + '</div>';
    });
    h += '<span style="width:44px;flex:none"></span></div><div class="pui-sub-rows">';
    if (!list.length) {
      h += '<div class="sub-empty pui-empty" style="padding:14px">暂无明细行，点击下方「添加明细行」</div>';
    } else {
      list.forEach(function (r, i) { h += subRowHtml(prop, r, i); });
    }
    h += '</div><div class="pui-subtable-ft"><button type="button" class="pui-btn-text" data-pui-add-row="' + esc(key) + '">＋ 添加明细行</button><span class="pui-faint" style="font-size:11.5px">array&lt;object&gt;</span></div></div>';
    return h;
  }

  function editCtlHtml(key, prop, cfg, w, val) {
    var ph = cfg.placeholder || prop.description || '';
    if (w === 'textarea') return '<textarea class="pui-textarea" placeholder="' + esc(ph) + '">' + esc(val == null ? '' : val) + '</textarea>';
    if (w === 'switch') return '<button type="button" class="pui-switch' + (val ? ' on' : '') + '" data-val="' + (val ? 'true' : 'false') + '" aria-label="' + esc(prop.title || key) + '"></button>';
    if (w === 'select') {
      var opts = optionsOf(prop, cfg);
      var h = '<select class="pui-select"><option value="">请选择</option>';
      opts.forEach(function (o) {
        var sel = String(val == null ? '' : val) === String(o.value) ? ' selected' : '';
        h += '<option value="' + esc(o.value) + '"' + sel + '>' + esc(o.label) + '</option>';
      });
      return h + '</select>';
    }
    if (w === 'amount') {
      var mv = (val === '' || val == null || isNaN(Number(val))) ? '' : fmtMoney(val);
      return '<div class="pui-input-affix"><input class="pui-input pui-amount-in" inputmode="decimal" value="' + esc(mv) + '" placeholder="' + esc(ph || '0.00') + '"><span class="pui-suffix">CNY</span></div>';
    }
    if (w === 'number') {
      return '<input class="pui-input pui-num-in" inputmode="decimal" value="' + esc(val == null ? '' : val) + '" placeholder="' + esc(ph) + '">';
    }
    if (w === 'date') {
      return '<input type="date" class="pui-input" value="' + esc(val || '') + '">';
    }
    var p2 = w === 'file' ? (cfg.placeholder || '多个文件名用英文逗号分隔') : ph;
    var v2 = Array.isArray(val) ? val.join(', ') : (val == null ? '' : val);
    return '<input class="pui-input" value="' + esc(v2) + '" placeholder="' + esc(p2) + '">';
  }

  function editFieldHtml(input, layout, key, values, showKey) {
    var prop = propsOf(input)[key] || {};
    var cfg = cfgOf(layout, key);
    var w = defaultWidget(prop, cfg);
    var span = spanOf(layout, key, w);
    var req = reqSet(input).has(key);
    var title = prop.title || key;
    var val = values && Object.prototype.hasOwnProperty.call(values, key) ? values[key] : prop.default;
    var lbl = '<div class="pui-lb"><span class="pui-lb-l">' + esc(title) + (req ? '<span class="pui-req">*</span>' : '') + '</span>' +
      (showKey ? '<span class="pui-lb-key">' + esc(key) + '</span>' : '') + '</div>';
    var ctl = w === 'subtable' ? subTableHtml(key, prop, val) : editCtlHtml(key, prop, cfg, w, val);
    var help = cfg.help ? '<div class="pui-help">' + esc(cfg.help) + '</div>' : '';
    return '<div class="pui-fitem" data-pui-key="' + esc(key) + '" data-pui-widget="' + w + '" style="grid-column: span ' + span + '">' +
      lbl + '<div class="pui-fctl">' + ctl + '</div><div class="pui-field-err"></div>' + help + '</div>';
  }

  var FILE_SVG = '<svg class="pui-icon" width="14" height="14" viewBox="0 0 16 16"><path d="M4 1.5h5l3 3V14.5H4z"/><path d="M9 1.5V5h3"/></svg>';

  function roValHtml(val, w, prop) {
    if (w === 'subtable') {
      var rows = Array.isArray(val) ? val : [];
      var cols = subCols(prop);
      if (!cols.length) return '<span class="pui-empty-val">—</span>';
      var h = '<table class="pui-table" style="margin:2px 0"><thead><tr>';
      cols.forEach(function (c) { h += '<th>' + esc(((prop.items || {}).properties || {})[c] && prop.items.properties[c].title || c) + '</th>'; });
      h += '</tr></thead><tbody>';
      rows.forEach(function (r) {
        h += '<tr>';
        cols.forEach(function (c) {
          var v = r ? r[c] : '';
          var empty = v === '' || v == null;
          h += '<td class="' + (typeof v === 'number' ? 'pui-num' : '') + '">' + (empty ? '<span class="pui-empty-val">—</span>' : esc(v)) + '</td>';
        });
        h += '</tr>';
      });
      return h + '</tbody></table>';
    }
    if (val === undefined || val === null || val === '') return '<span class="pui-empty-val">—</span>';
    if (prop.type === 'boolean') return val ? '是' : '否';
    if (w === 'amount') return '<span class="pui-num-val">¥' + fmtMoney(val) + '</span>';
    if (typeof val === 'number' || w === 'number') return '<span class="pui-num-val">' + fmtNum(val) + '</span>';
    if (w === 'file') {
      var arr = Array.isArray(val) ? val : String(val).split(',').map(function (s) { return s.trim(); }).filter(Boolean);
      return '<div class="pui-files">' + arr.map(function (f) { return '<span class="pui-file">' + FILE_SVG + esc(f) + '</span>'; }).join('') + '</div>';
    }
    if (Array.isArray(val)) return esc(val.join('、'));
    return esc(val);
  }

  function readonlyHtml(input, layout, values) {
    var props = propsOf(input);
    var secs = sectionsOf(input, layout);
    var body = '';
    secs.forEach(function (sec) {
      if (sec.title) {
        body += '<tr><td colspan="4" style="background:var(--pui-bg);font-weight:600;padding:8px 14px;font-size:12.5px;color:var(--pui-sub)">' + esc(sec.title) + '</td></tr>';
      }
      var pending = null;
      function flushHalf() {
        if (!pending) return;
        body += '<tr><td class="pui-kv-lb">' + esc(pending.l) + '</td><td class="pui-kv-val" colspan="3">' + pending.v + '</td></tr>';
        pending = null;
      }
      sec.keys.forEach(function (key) {
        var prop = props[key] || {};
        var w = defaultWidget(prop, cfgOf(layout, key));
        var full = spanOf(layout, key, w) >= 20 || w === 'subtable' || w === 'textarea';
        var lh = '<td class="pui-kv-lb">' + esc(prop.title || key) + '</td>';
        var valHtml = roValHtml(values ? values[key] : undefined, w, prop);
        if (full) {
          flushHalf();
          body += '<tr>' + lh + '<td class="pui-kv-val" colspan="3">' + valHtml + '</td></tr>';
        } else if (!pending) {
          pending = { l: prop.title || key, v: valHtml };
        } else {
          body += '<tr><td class="pui-kv-lb">' + esc(pending.l) + '</td><td class="pui-kv-val">' + pending.v + '</td>' + lh + '<td class="pui-kv-val">' + valHtml + '</td></tr>';
          pending = null;
        }
      });
      flushHalf();
    });
    return '<table class="pui-kv">' + body + '</table>';
  }

  function readValues(container) {
    var st = container.__puiState;
    if (!st) return {};
    if (st.mode === 'readonly') return st.values || {};
    var props = propsOf(st.input);
    var out = {};
    Array.prototype.forEach.call(container.querySelectorAll('.pui-fitem'), function (el) {
      var key = el.dataset.puiKey;
      var w = el.dataset.puiWidget;
      var prop = props[key] || {};
      if (w === 'switch') {
        out[key] = el.querySelector('.pui-switch').dataset.val === 'true';
      } else if (w === 'subtable') {
        var rows = [];
        Array.prototype.forEach.call(el.querySelectorAll('.pui-subtable-row'), function (tr) {
          var row = {};
          var hasVal = false;
          Array.prototype.forEach.call(tr.querySelectorAll('.sub-input'), function (inp) {
            var raw = inp.value.trim();
            if (!raw) return;
            hasVal = true;
            row[inp.dataset.col] = inp.dataset.ctype === 'number' ? Number(raw.replace(/,/g, '')) : raw;
          });
          if (hasVal) rows.push(row);
        });
        out[key] = rows;
      } else if (w === 'number' || w === 'amount') {
        var rawN = el.querySelector('input').value.replace(/,/g, '').trim();
        if (rawN !== '' && !isNaN(Number(rawN))) out[key] = Number(rawN);
      } else if (w === 'file') {
        var rawF = el.querySelector('input').value.trim();
        if (rawF) out[key] = rawF.split(',').map(function (s) { return s.trim(); }).filter(Boolean);
      } else if (w === 'select') {
        var sv = el.querySelector('select').value;
        if (sv !== '') {
          var match = (prop.enum || optionsOf(prop, cfgOf(st.layout, key)).map(function (o) { return o.value; })).find(function (e) { return String(e) === sv; });
          out[key] = match !== undefined ? match : sv;
        }
      } else {
        var inp = el.querySelector('input,textarea');
        if (inp && inp.value !== '') out[key] = inp.value;
      }
    });
    return out;
  }

  function applyErrors(container, errorMap) {
    errorMap = errorMap || {};
    var count = 0;
    Array.prototype.forEach.call(container.querySelectorAll('.pui-fitem'), function (el) {
      var key = el.dataset.puiKey;
      var msg = errorMap[key];
      el.classList.toggle('is-error', Boolean(msg));
      Array.prototype.forEach.call(el.querySelectorAll('.pui-input, .pui-select, .pui-textarea'), function (c) { c.classList.toggle('is-error', Boolean(msg)); });
      var box = el.querySelector('.pui-field-err');
      if (box) box.textContent = msg || '';
      if (msg) count += 1;
    });
    return count;
  }

  function validateRequired(container) {
    var st = container.__puiState || {};
    var vals = readValues(container);
    var errs = {};
    reqSet(st.input).forEach(function (key) {
      var v = vals[key];
      if (v === undefined || v === '' || (Array.isArray(v) && !v.length)) errs[key] = '该项为必填项';
    });
    applyErrors(container, errs);
    return errs;
  }

  function onDelegate(ev) {
    var t = ev.target;
    var sw = t.closest('.pui-switch');
    if (sw) {
      var on = sw.dataset.val !== 'true';
      sw.dataset.val = on ? 'true' : 'false';
      sw.classList.toggle('on', on);
      return;
    }
    var add = t.closest('[data-pui-add-row]');
    if (add) {
      var key = add.dataset.puiAddRow;
      var st = ev.currentTarget.__puiState;
      var prop = propsOf(st.input)[key] || {};
      var box = add.closest('.pui-subtable').querySelector('.pui-sub-rows');
      var empty = box.querySelector('.sub-empty');
      if (empty) empty.remove();
      var idx = box.querySelectorAll('.pui-subtable-row').length;
      box.insertAdjacentHTML('beforeend', subRowHtml(prop, {}, idx));
      return;
    }
    var del = t.closest('[data-pui-del-row]');
    if (del) {
      var table = del.closest('.pui-subtable');
      var body = table.querySelector('.pui-sub-rows');
      var row = del.closest('.pui-subtable-row');
      if (row) row.remove();
      var left = Array.prototype.slice.call(body.querySelectorAll('.pui-subtable-row'));
      left.forEach(function (tr, i) {
        tr.querySelector('.pui-sub-idx').textContent = '#' + (i + 1);
        tr.querySelector('[data-pui-del-row]').dataset.rowIdx = String(i);
      });
      if (!left.length) body.innerHTML = '<div class="sub-empty pui-empty" style="padding:14px">暂无明细行，点击下方「添加明细行」</div>';
    }
  }

  function onAmountBlur(ev, format) {
    var el = ev.target;
    if (!el.classList || !el.classList.contains('pui-amount-in')) return;
    var raw = el.value.replace(/,/g, '').trim();
    if (raw === '') return;
    el.value = format ? fmtMoney(raw) : raw;
  }

  function mount(container, opts) {
    opts = opts || {};
    if (!container) throw new Error('PUIForm.mount 需要容器元素');
    if (container.__puiDelegate) container.removeEventListener('click', container.__puiDelegate);
    container.__puiDelegate = onDelegate;
    container.addEventListener('click', onDelegate);
    if (!container.__puiBlurBound) {
      container.__puiBlurBound = true;
      container.addEventListener('focusout', function (e) { onAmountBlur(e, true); });
      container.addEventListener('focusin', function (e) { onAmountBlur(e, false); });
    }
    var input = opts.input || { type: 'object', properties: {} };
    var layout = opts.form_layout || opts.formLayout || null;
    var mode = opts.mode === 'readonly' ? 'readonly' : 'edit';
    container.__puiState = { input: input, layout: layout, mode: mode, values: opts.value || {} };
    if (mode === 'readonly') {
      container.innerHTML = readonlyHtml(input, layout, opts.value || {});
    } else {
      var secs = sectionsOf(input, layout);
      var lblLeft = layout && layout.labelPosition === 'left';
      var h = '<div' + (lblLeft ? ' class="pui-form-label-left"' : '') + '>';
      secs.forEach(function (sec) {
        h += '<div class="pui-form-sec">' + (sec.title ? '<div class="pui-form-sec-t">' + esc(sec.title) + '</div>' : '') + '<div class="pui-form-grid">';
        sec.keys.forEach(function (k) { h += editFieldHtml(input, layout, k, opts.value, Boolean(opts.showKey)); });
        h += '</div></div>';
      });
      container.innerHTML = h + '</div>';
      if (opts.errors) applyErrors(container, opts.errors);
    }
    return container;
  }

  var api = { mount: mount, readValues: readValues, applyErrors: applyErrors, validateRequired: validateRequired, defaultWidget: defaultWidget, defaultSpan: defaultSpan };
  global.PUIForm = api;
})(typeof window !== 'undefined' ? window : globalThis);
