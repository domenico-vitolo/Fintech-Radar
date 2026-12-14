/* Fintech Radar Overview (UI-UX §3.1). Built from the approved mockup.
   Reads data/updates.json + data/meta.json; filters live in the query string
   (index.html?market=AT&topic=payments), back/forward restores them.
   Numbers use the same definitions as radar/metrics.py. */
(function () {
  'use strict';
  const TYPE_STYLE = {
    product_launch: { cls: 'b-launch', icon: 'rocket', color: '#1D4ED8' },
    ai_feature: { cls: 'b-ai', icon: 'sparkles', color: '#6D28D9' },
    pricing_change: { cls: 'b-price', icon: 'receipt-euro', color: '#B45309' },
    ux_change: { cls: 'b-ux', icon: 'layout-dashboard', color: '#15803D' }
  };
  const MARKETS = { AT: '🇦🇹 Austria', EU: 'EU', UK: 'UK-only' };
  const CATS = { neobank: 'Neobank', broker: 'Neo-broker', platform: 'Digital platform' };
  const AIROLE = { replaces_human: ['Replaces human', 'user-x'], supports_human: ['Supports human', 'users'], self_service: ['Self-service', 'user'] };
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const PAGE = 20;

  let U = [], META = null, CO = {}, FILTERS = [], charts = [], shown = PAGE, sheetWasOpen = false;
  const dash = document.getElementById('dash');
  const live = document.getElementById('live');

  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = d => { const [y, m, day] = d.split('-').map(Number); return `${day} ${MONTHS[m - 1]} ${y}`; };
  const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
  const icons = () => { if (window.lucide) lucide.createIcons({ attrs: { 'stroke-width': 1.75 } }); };
  const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

  // ------------------------------------------------------------------ filters <-> URL
  function readFilters() {
    const p = new URLSearchParams(location.search);
    const f = {};
    for (const [k, , opts] of FILTERS) {
      const allowed = new Set(opts.map(o => o[0]));
      f[k] = (p.get(k) || '').split(',').filter(v => allowed.has(v));
    }
    return f;
  }
  function writeFilters(f) {
    const p = new URLSearchParams();
    for (const [k] of FILTERS) if (f[k].length) p.set(k, f[k].join(','));
    const s = p.toString();
    const url = location.pathname + (s ? '?' + s : '');
    if (url !== location.pathname + location.search) history.pushState(null, '', url);
  }
  function setFilters(f) { shown = PAGE; writeFilters(f); render(f); }
  const noFilters = () => Object.fromEntries(FILTERS.map(([k]) => [k, []]));

  function inScope(u, f) { // company-level filters (also apply to "items checked")
    const c = CO[u.co];
    return (!f.cat.length || f.cat.includes(c.cat)) && (!f.market.length || f.market.includes(c.market)) &&
      (!f.company.length || f.company.includes(u.co));
  }
  function apply(f, ignorePeriod) {
    const pw = f.period.length && !f.period.includes('all')
      ? new Set(f.period.flatMap(p => META.period_weeks[p] || [])) : null;
    return U.filter(u => inScope(u, f) && (!f.type.length || f.type.includes(u.type)) &&
      (!f.topic.length || u.topics.some(t => f.topic.includes(t))) && (ignorePeriod || !pw || pw.has(u.week)));
  }

  // ------------------------------------------------------------------ pieces
  function badge(t) { const s = TYPE_STYLE[t]; return `<span class="badge ${s.cls}"><i data-lucide="${s.icon}" aria-hidden="true"></i>${esc(META.types[t])}</span>`; }
  function aiBadge(r) { if (!r) return ''; const [l, i] = AIROLE[r]; return `<span class="outline"><i data-lucide="${i}" aria-hidden="true"></i>${l}</span>`; }
  function card(u) {
    const c = CO[u.co];
    return `<article class="upd">
 <div class="updtop"><span class="co">${esc(c.name)}</span>${badge(u.type)}${aiBadge(u.ai)}<span class="dt">${fmt(u.date)}</span></div>
 <h3 class="hl">${esc(u.title)}</h3><p class="sm">${esc(u.summary)}</p><button type="button" class="moretxt" hidden>More</button>
 <div class="updbot">${u.topics.map(t => `<span class="chip">${esc(META.topics[t])}</span>`).join('')}<span class="outline">${MARKETS[c.market]}</span>${u.low ? '<span class="lowconf"><i data-lucide="circle-help" aria-hidden="true"></i>Low confidence</span>' : ''}<a class="src" href="${esc(u.url)}" target="_blank" rel="noopener noreferrer" aria-label="Source: ${esc(c.name)}, ${esc(u.title)} (opens in a new tab)">Source ↗</a></div></article>`;
  }
  function tile(label, n, ctx, up) { return `<div class="tile"><div class="l">${label}</div><div class="n">${n}</div><div class="c${up ? ' up' : ''}">${ctx}</div></div>`; }

  // ------------------------------------------------------------------ render
  function render(f) {
    const all = apply(f, true), list = apply(f).sort((a, b) => b.date.localeCompare(a.date) || a.id.localeCompare(b.id));
    const cur = META.current_week, prevW = META.previous_week;
    const wk = all.filter(u => u.week === cur), prev = all.filter(u => u.week === prevW);
    const hasPrev = META.weeks.some(w => w.id === prevW);
    const active = FILTERS.reduce((a, [k]) => a + (f[k].length ? 1 : 0), 0);
    const diff = wk.length - prev.length;
    const since = META.tracked_since;
    const aiTracked = all.filter(u => u.type === 'ai_feature' && (!since || u.week >= since) && u.week <= cur).length;
    const checkedWeek = META.checked[cur] || {};
    const scopeCos = Object.keys(CO).filter(id => inScope({ co: id }, f));
    const checked = scopeCos.reduce((a, id) => a + (checkedWeek[id] || 0), 0);
    const keptScope = U.filter(u => u.week === cur && inScope(u, f)).length;
    const sheetOpen = sheetWasOpen;

    dash.innerHTML = `
 <div class="tiles fade">
  ${tile('Updates this week', wk.length, hasPrev ? `${diff >= 0 ? '+' : ''}${diff} vs last week` : 'first week tracked', hasPrev && diff > 0)}
  ${tile('AI features tracked', aiTracked, META.tracked_since_label ? `since ${META.tracked_since_label}` : '')}
  ${tile('Pricing changes', wk.filter(u => u.type === 'pricing_change').length, 'this week')}
  ${tile('Items checked', checked, `${Math.max(checked - keptScope, 0)} filtered out`)}
 </div>
 <button class="btn filtbtn" id="filtbtn" type="button" aria-expanded="false" aria-controls="filters"><i data-lucide="sliders-horizontal" aria-hidden="true"></i>Filters${active ? ` (${active})` : ''}</button>
 <div class="filters" id="filters" role="group" aria-label="Filters">
  <div class="sheethead"><span>Filters</span><button class="btn" id="sheetx" type="button" aria-label="Close filters"><i data-lucide="x" aria-hidden="true"></i></button></div>
  <span class="lbl"><i data-lucide="filter" aria-hidden="true"></i>Filter</span>
  ${FILTERS.map(([k, l, opts]) => {
    const sel = f[k];
    const sum = sel.length ? (sel.length === 1 ? `${l}: ${opts.find(o => o[0] === sel[0])[1]}` : `${l}: ${sel.length}`) : l;
    return `<details class="dd ${sel.length ? 'active' : ''}" data-k="${k}"><summary aria-label="${esc(l)} filter${sel.length ? `, ${sel.length} selected` : ''}">${esc(sum)} <i data-lucide="chevron-down" aria-hidden="true"></i></summary><div class="ddpanel" role="group" aria-label="${esc(l)}">${opts.map(([v, t]) => `<label><input type="checkbox" value="${esc(v)}" ${sel.includes(v) ? 'checked' : ''}> ${esc(t)}</label>`).join('')}</div></details>`;
  }).join('')}
  ${active ? '<button class="clearlink" type="button" data-clear>Clear filters</button>' : ''}
  <div class="sheetfoot"><button class="btn" type="button" data-clear>Clear all</button><button class="btn primary" type="button" id="sheetok">Show ${plural(list.length, 'update')}</button></div>
 </div>
 <div class="charts">
  <div class="card"><h3 id="ct1">Updates per week by type</h3><div class="chartbox" id="cb1"><canvas id="c1" role="img" aria-labelledby="ct1" aria-describedby="cs1"></canvas></div><p class="chartsum" id="cs1"></p><div class="cardfoot"><button type="button" data-tbl="1" aria-expanded="false">View as table</button></div></div>
  <div class="card"><h3 id="ct2">AI features by company</h3><div class="chartbox" id="cb2"><canvas id="c2" role="img" aria-labelledby="ct2" aria-describedby="cs2"></canvas></div><p class="chartsum" id="cs2"></p><div class="cardfoot"><button type="button" data-tbl="2" aria-expanded="false">View as table</button></div></div>
 </div>
 <div class="feedhead"><h2>Update feed</h2><span class="res">${plural(list.length, 'update')}${active ? ` · ${active} filter${active > 1 ? 's' : ''} active · <button class="clearlink inline" type="button" data-clear>Clear filters</button>` : ''}</span></div>
 <div id="feed">${list.length ? list.slice(0, shown).map(card).join('') : `<div class="empty card"><p>No updates match these filters.</p>${active ? '<button class="btn" type="button" data-clear>Clear filters</button>' : ''}</div>`}</div>
 ${list.length > shown ? '<div class="more"><button class="btn" type="button" id="morebtn">Show more</button></div>' : ''}`;
    dash.setAttribute('aria-busy', 'false');
    live.textContent = plural(list.length, 'update');
    drawCharts(all);
    wire(f);
    icons();
    clampCheck();
    if (sheetOpen) openSheet();
  }

  function drawCharts(all) {
    charts.forEach(c => c.destroy()); charts = [];
    const weeks = META.chart_weeks.map(id => META.weeks.find(w => w.id === id));
    const types = Object.keys(TYPE_STYLE);
    const series = types.map(t => weeks.map(w => all.filter(u => u.week === w.id && u.type === t).length));
    const ai = {}; all.filter(u => u.type === 'ai_feature').forEach(u => { ai[u.co] = (ai[u.co] || 0) + 1; });
    const rows = Object.entries(ai).sort((a, b) => b[1] - a[1] || CO[a[0]].name.localeCompare(CO[b[0]].name));
    const total = weeks.map((w, i) => types.reduce((a, _t, j) => a + series[j][i], 0));

    document.getElementById('cs1').textContent = weeks.length
      ? `${plural(total.reduce((a, b) => a + b, 0), 'update')} over ${plural(weeks.length, 'week')}${weeks.length < 4 ? ' (tracking started ' + weeks[0].short + ')' : ''}.` : '';
    document.getElementById('cs2').textContent = rows.length
      ? `${rows.map(([c, n]) => `${CO[c].name} ${n}`).join(', ')}.` : '';
    window._tbl = {
      1: `<table><caption class="sr">Updates per week by type</caption><thead><tr><th scope="col">Week</th>${types.map(t => `<th scope="col" class="num">${esc(META.types[t])}</th>`).join('')}<th scope="col" class="num">Total</th></tr></thead><tbody>${weeks.map((w, i) => `<tr><td>${w.short} · ${w.label}</td>${series.map(s => `<td class="num">${s[i]}</td>`).join('')}<td class="num">${total[i]}</td></tr>`).join('')}</tbody></table>`,
      2: rows.length ? `<table><caption class="sr">AI features by company</caption><thead><tr><th scope="col">Company</th><th scope="col" class="num">AI features</th></tr></thead><tbody>${rows.map(r => `<tr><td>${esc(CO[r[0]].name)}</td><td class="num">${r[1]}</td></tr>`).join('')}</tbody></table>` : '<p class="chartempty">No AI features tracked yet.</p>'
    };
    if (!rows.length) document.getElementById('cb2').innerHTML = '<p class="chartempty">No AI features tracked yet for this selection.</p>';
    if (!window.Chart) return;
    Chart.defaults.font.family = "'Inter',system-ui,-apple-system,'Segoe UI',sans-serif"; Chart.defaults.color = '#4B5563';
    const anim = reduced() ? false : { duration: 250 };
    charts.push(new Chart(document.getElementById('c1'), {
      type: 'bar',
      data: { labels: weeks.map(w => [w.short, w.label]), datasets: types.map((t, j) => ({ label: META.types[t], data: series[j], backgroundColor: TYPE_STYLE[t].color, borderRadius: 2, maxBarThickness: 48 })) },
      options: { maintainAspectRatio: false, animation: anim, plugins: { legend: { position: 'top', align: 'start', labels: { boxWidth: 10, boxHeight: 10, font: { size: 12 } } }, tooltip: { mode: 'index', callbacks: { footer: items => 'Total: ' + items.reduce((a, i) => a + i.parsed.y, 0) } } }, scales: { x: { stacked: true, grid: { display: false } }, y: { stacked: true, beginAtZero: true, ticks: { precision: 0 }, grid: { color: '#F3F4F6' }, title: { display: true, text: 'Updates' } } } }
    }));
    if (rows.length) charts.push(new Chart(document.getElementById('c2'), {
      type: 'bar',
      data: { labels: rows.map(r => CO[r[0]].name), datasets: [{ label: 'AI features', data: rows.map(r => r[1]), backgroundColor: '#6D28D9', borderRadius: 2, maxBarThickness: 22 }] },
      options: { indexAxis: 'y', maintainAspectRatio: false, animation: anim, plugins: { legend: { display: false } }, scales: { x: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: '#F3F4F6' }, title: { display: true, text: 'AI features' } }, y: { grid: { display: false } } } },
      plugins: [{ id: 'vals', afterDatasetsDraw(ch) { const { ctx } = ch; ctx.save(); ctx.font = "500 12px 'Inter',system-ui,sans-serif"; ctx.fillStyle = '#111827'; ctx.textBaseline = 'middle'; ch.getDatasetMeta(0).data.forEach((b, i) => ctx.fillText(ch.data.datasets[0].data[i], b.x + 6, b.y)); ctx.restore(); } }]
    }));
  }

  function clampCheck() { // "More" only where the 2-line clamp actually cuts text
    dash.querySelectorAll('.upd').forEach(a => {
      const p = a.querySelector('.sm'), b = a.querySelector('.moretxt');
      if (p.scrollHeight > p.clientHeight + 1) {
        b.hidden = false;
        b.addEventListener('click', () => { const o = p.classList.toggle('open'); b.textContent = o ? 'Less' : 'More'; });
      }
    });
  }

  function wire(f) {
    dash.querySelectorAll('details.dd').forEach(d => {
      d.addEventListener('toggle', () => { if (d.open && innerWidth >= 640) dash.querySelectorAll('details.dd').forEach(o => { if (o !== d) o.open = false; }); });
      d.querySelectorAll('input').forEach(i => i.addEventListener('change', () => {
        const k = d.dataset.k;
        const nf = { ...f, [k]: [...d.querySelectorAll('input:checked')].map(x => x.value) };
        sheetWasOpen = document.getElementById('filters').classList.contains('open');
        setFilters(nf);
        const nd = dash.querySelector(`details.dd[data-k="${k}"]`);
        if (nd) { nd.open = true; const inp = nd.querySelector(`input[value="${CSS.escape(i.value)}"]`); if (inp) inp.focus(); }
      }));
    });
    dash.querySelectorAll('[data-clear]').forEach(b => b.addEventListener('click', () => { closeSheet(); setFilters(noFilters()); }));
    const mb = document.getElementById('morebtn');
    if (mb) mb.addEventListener('click', () => {
      const before = shown; shown += PAGE; sheetWasOpen = false; render(f);
      const next = dash.querySelectorAll('#feed .upd')[before]; if (next) { next.setAttribute('tabindex', '-1'); next.focus(); }
    });
    document.getElementById('filtbtn').addEventListener('click', openSheet);
    document.getElementById('sheetx').addEventListener('click', closeSheet);
    document.getElementById('sheetok').addEventListener('click', closeSheet);
    dash.querySelectorAll('[data-tbl]').forEach(b => b.addEventListener('click', () => {
      const box = document.getElementById('cb' + b.dataset.tbl);
      if (box.dataset.t === '1') { sheetWasOpen = false; render(f); const nb = dash.querySelector(`[data-tbl="${b.dataset.tbl}"]`); if (nb) nb.focus(); return; }
      box.dataset.t = '1'; box.classList.add('astable');
      box.innerHTML = `<div class="tablewrap">${window._tbl[b.dataset.tbl]}</div>`;
      b.textContent = 'View as chart'; b.setAttribute('aria-expanded', 'true');
    }));
  }

  function openSheet() {
    const fl = document.getElementById('filters'); if (!fl) return;
    fl.classList.add('open'); document.getElementById('backdrop').classList.add('open');
    const b = document.getElementById('filtbtn'); if (b) b.setAttribute('aria-expanded', 'true');
    sheetWasOpen = true;
  }
  function closeSheet() {
    sheetWasOpen = false;
    const fl = document.getElementById('filters'); if (!fl || !fl.classList.contains('open')) return;
    fl.classList.remove('open'); document.getElementById('backdrop').classList.remove('open');
    const b = document.getElementById('filtbtn'); if (b) { b.setAttribute('aria-expanded', 'false'); b.focus(); }
  }

  // ------------------------------------------------------------------ start
  const backdrop = document.createElement('div');
  backdrop.className = 'backdrop'; backdrop.id = 'backdrop';
  document.body.appendChild(backdrop);
  backdrop.addEventListener('click', closeSheet);
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    const open = dash.querySelector('details.dd[open]');
    if (open) { open.open = false; open.querySelector('summary').focus(); return; }
    closeSheet();
  });
  document.addEventListener('click', e => { if (innerWidth >= 640 && !e.target.closest('details.dd')) dash.querySelectorAll('details.dd[open]').forEach(d => { d.open = false; }); });
  addEventListener('popstate', () => { if (META) { shown = PAGE; sheetWasOpen = false; render(readFilters()); } });

  Promise.all(['data/updates.json', 'data/meta.json'].map(p => fetch(p, { cache: 'no-cache' }).then(r => { if (!r.ok) throw new Error(p + ' ' + r.status); return r.json(); })))
    .then(([updates, meta]) => {
      META = meta; U = updates;
      meta.companies.forEach(c => { CO[c.id] = c; });
      U = U.filter(u => CO[u.co]);
      FILTERS = [
        ['cat', 'Category', Object.entries(CATS)],
        ['market', 'Market', Object.entries(MARKETS)],
        ['type', 'Type', Object.entries(meta.types)],
        ['topic', 'Topic', Object.entries(meta.topics)],
        ['company', 'Company', meta.companies.slice().sort((a, b) => a.name.localeCompare(b.name)).map(c => [c.id, c.name])],
        ['period', 'Period', [['week', 'This week'], ['4w', 'Last 4 weeks'], ['all', 'All']]]
      ];
      if (!meta.current_week) {
        dash.setAttribute('aria-busy', 'false');
        dash.innerHTML = '<div class="empty card"><p>No data yet. The first weekly run fills this page.</p></div>';
        return;
      }
      render(readFilters());
    })
    .catch(() => {
      dash.setAttribute('aria-busy', 'false');
      dash.innerHTML = '<div class="empty card" role="alert"><p>Couldn\'t load the latest data. Refresh the page to try again.</p></div>';
    });
})();
