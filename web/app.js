/* Fintech Radar Overview (UI-UX §3.1, redesign of 15 Dec 2026).
   Reads data/updates.json + data/meta.json and renders the sticky filter bar, the filter sheet,
   the update feed (grouped by week) and the side charts. Filters live in the query string
   (index.html?market=AT&topic=payments); back/forward restores them.
   No inline styles or handlers (CSP): sizes are set through the CSSOM. */
(function () {
  'use strict';
  const TYPE_STYLE = {
    product_launch: { cls: 'launch', icon: 'rocket' },
    ai_feature: { cls: 'ai', icon: 'sparkles' },
    pricing_change: { cls: 'price', icon: 'receipt-euro' },
    ux_change: { cls: 'ux', icon: 'layout-dashboard' }
  };
  const MARKETS = { AT: 'Austria', EU: 'EU', UK: 'UK only' };
  const MARKET_BADGE = { AT: 'Available in Austria', EU: 'EU', UK: 'UK only' };
  const CATS = { neobank: 'Neobank', broker: 'Neo-broker', platform: 'Digital platform' };
  const CAT_GROUPS = { neobank: 'Neobanks', broker: 'Neo-brokers', platform: 'Platforms' };
  const PERIODS = [['week', 'This week'], ['4w', '4 weeks'], ['all', 'All']];
  const AIROLE = { replaces_human: ['Replaces human', 'user-x'], supports_human: ['Supports human', 'users'], self_service: ['Self-service', 'user'] };
  const PRICE = { up: '↑ Increase', down: '↓ Decrease', new: 'New', removed: 'Removed' };
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const PAGE = 20;
  const SHEET_KEYS = ['type', 'cat', 'market', 'topic', 'company'];

  let U = [], META = null, CO = {}, FILTERS = [], F = null, shown = PAGE, tableOpen = false;
  const dash = document.getElementById('dash');
  const live = document.getElementById('live');
  const $ = s => dash.querySelector(s);

  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (d, year) => { const [y, m, day] = d.split('-').map(Number); return `${day} ${MONTHS[m - 1]}${year ? ' ' + y : ''}`; };
  const icons = () => { if (window.lucide) lucide.createIcons({ attrs: { 'stroke-width': 1.75 } }); };
  const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;
  const weekOf = id => META.weeks.find(w => w.id === id) || { id, short: 'W' + id.slice(-2), label: '' };

  // ------------------------------------------------------------------ filters <-> URL
  function readFilters() {
    const p = new URLSearchParams(location.search);
    const f = {};
    for (const [k, , opts] of FILTERS) {
      const allowed = new Set(opts.map(o => o[0]));
      f[k] = (p.get(k) || '').split(',').filter(v => allowed.has(v));
    }
    if (f.period.length > 1) f.period = [f.period[0]];
    return f;
  }
  function writeFilters(f) {
    const p = new URLSearchParams();
    for (const [k] of FILTERS) if (f[k].length) p.set(k, f[k].join(','));
    const s = p.toString();
    const url = location.pathname + (s ? '?' + s : '');
    if (url !== location.pathname + location.search) history.pushState(null, '', url);
  }
  function setFilters(f) { shown = PAGE; F = f; writeFilters(f); update(); }
  const noFilters = () => Object.fromEntries(FILTERS.map(([k]) => [k, []]));
  const toggle = (arr, v) => arr.includes(v) ? arr.filter(x => x !== v) : [...arr, v];
  const activeCount = f => FILTERS.reduce((a, [k]) => a + f[k].filter(v => !(k === 'period' && v === 'all')).length, 0);
  const label = (k, v) => (FILTERS.find(x => x[0] === k)[2].find(o => o[0] === v) || [v, v])[1];

  function inScope(id, f) { // company-level filters
    const c = CO[id];
    return (!f.cat.length || f.cat.includes(c.cat)) && (!f.market.length || f.market.includes(c.market)) &&
      (!f.company.length || f.company.includes(id));
  }
  function apply(f, ignorePeriod) {
    const per = f.period[0];
    const pw = per && per !== 'all' ? new Set(META.period_weeks[per] || []) : null;
    return U.filter(u => inScope(u.co, f) && (!f.type.length || f.type.includes(u.type)) &&
      (!f.topic.length || u.topics.some(t => f.topic.includes(t))) && (ignorePeriod || !pw || pw.has(u.week)));
  }

  // ------------------------------------------------------------------ shell (rendered once)
  function shell() {
    const typeChips = Object.keys(TYPE_STYLE).map(t => `<button type="button" class="chip t-${TYPE_STYLE[t].cls}" data-type="${t}" aria-pressed="false"><i data-lucide="${TYPE_STYLE[t].icon}" aria-hidden="true"></i>${esc(META.types[t])}</button>`).join('');
    const groups = SHEET_KEYS.map(k => {
      const [, l, opts] = FILTERS.find(x => x[0] === k);
      const search = k === 'company' ? `<label class="search"><span class="sr">Search companies</span><i data-lucide="search" aria-hidden="true"></i><input type="search" id="cosearch" placeholder="Search companies" autocomplete="off"></label>` : '';
      return `<fieldset class="fgroup" data-k="${k}"><legend>${esc(l)}</legend>${search}<div class="opts">${opts.map(([v, t]) => `<label class="opt"><input type="checkbox" data-k="${k}" value="${esc(v)}"><span>${esc(t)}</span></label>`).join('')}</div></fieldset>`;
    }).join('');
    dash.innerHTML = `
 <div class="fbar" role="region" aria-label="Filters">
  <div class="fbarin">
   <button type="button" class="chip filtbtn" id="filtbtn" aria-haspopup="dialog" aria-controls="sheet"><i data-lucide="sliders-horizontal" aria-hidden="true"></i>Filters<span class="fcount" id="fcount" hidden></span></button>
   <div class="seg" role="group" aria-label="Period">${PERIODS.map(([v, l]) => `<button type="button" data-period="${v}" aria-pressed="false">${l}</button>`).join('')}</div>
   <span class="sep" aria-hidden="true"></span>
   ${typeChips}
   <span class="sep" aria-hidden="true"></span>
   <button type="button" class="chip" data-at aria-pressed="false">Available in Austria</button>
  </div>
 </div>
 <div class="body">
  <section aria-labelledby="feed-h">
   <div class="feedhead"><h2 id="feed-h" tabindex="-1">Update feed</h2><p class="result" id="result"></p></div>
   <div class="actives" id="actives"></div>
   <div id="feed"></div>
   <div class="more" id="more"></div>
  </section>
  <div class="side">
   <section class="panel" aria-labelledby="wk-h">
    <h2 id="wk-h">Updates per week by type</h2>
    <p class="sub" id="wk-sum"></p>
    <ul class="legend" aria-hidden="true">${Object.keys(TYPE_STYLE).map(t => `<li><span class="sw s-${TYPE_STYLE[t].cls}"></span>${esc(META.types[t])}</li>`).join('')}</ul>
    <div id="wkchart" aria-hidden="true"></div>
    <button class="tbtn" type="button" id="wk-tbtn" aria-expanded="false" aria-controls="wk-t"><i data-lucide="table-2" aria-hidden="true"></i><span>View as table</span></button>
    <div class="tablewrap" id="wk-t" hidden></div>
   </section>
   <section class="panel" aria-labelledby="co-h">
    <h2 id="co-h">Activity by company</h2>
    <p class="sub">Updates in the last 4 weeks. Every company is checked every week; a grey cell means nothing customer-facing shipped. Select a name to filter.</p>
    <div class="tablewrap"><table class="grid16" id="grid16"></table></div>
   </section>
  </div>
 </div>
 <dialog class="sheet" id="sheet" aria-labelledby="sheet-h">
  <div class="sheethead"><h2 id="sheet-h">Filters</h2><button type="button" class="btn icon" id="sheetx" aria-label="Close filters"><i data-lucide="x" aria-hidden="true"></i></button></div>
  <div class="sheetbody">${groups}</div>
  <div class="sheetfoot"><button type="button" class="btn" id="sheetclear">Clear all</button><button type="button" class="btn primary" id="sheetok">Show updates</button></div>
 </dialog>`;
    wireShell();
  }

  function wireShell() {
    const sheet = $('#sheet'), fb = $('#filtbtn');
    fb.addEventListener('click', () => {
      if (typeof sheet.showModal === 'function') sheet.showModal(); else sheet.setAttribute('open', '');
      const first = sheet.querySelector('input'); if (first) first.focus();
    });
    const close = () => { if (sheet.open) sheet.close(); };
    $('#sheetx').addEventListener('click', close);
    $('#sheetok').addEventListener('click', close);
    sheet.addEventListener('close', () => fb.focus());
    sheet.addEventListener('click', e => { if (e.target === sheet) close(); }); // backdrop
    $('#sheetclear').addEventListener('click', () => setFilters({ ...noFilters(), period: F.period }));
    sheet.querySelectorAll('input[type=checkbox]').forEach(i => i.addEventListener('change', () => {
      setFilters({ ...F, [i.dataset.k]: toggle(F[i.dataset.k], i.value) });
    }));
    $('#cosearch').addEventListener('input', e => {
      const q = e.target.value.trim().toLowerCase();
      sheet.querySelectorAll('.fgroup[data-k=company] .opt').forEach(o => { o.hidden = q && !o.textContent.toLowerCase().includes(q); });
    });
    dash.querySelectorAll('[data-period]').forEach(b => b.addEventListener('click', () => {
      setFilters({ ...F, period: b.dataset.period === 'all' ? [] : [b.dataset.period] });
    }));
    dash.querySelectorAll('.fbar [data-type]').forEach(b => b.addEventListener('click', () => setFilters({ ...F, type: toggle(F.type, b.dataset.type) })));
    $('[data-at]').addEventListener('click', () => setFilters({ ...F, market: F.market.length === 1 && F.market[0] === 'AT' ? [] : ['AT'] }));
    $('#wk-tbtn').addEventListener('click', () => { tableOpen = !tableOpen; showTable(); });
    // delegated: active-filter chips, clear buttons, company links, "Show more"
    dash.addEventListener('click', e => {
      const rm = e.target.closest('[data-rm]');
      if (rm) { const [k, v] = rm.dataset.rm.split(':'); setFilters({ ...F, [k]: F[k].filter(x => x !== v) }); $('#feed-h').focus(); return; }
      if (e.target.closest('[data-clear]')) { setFilters(noFilters()); $('#feed-h').focus(); return; }
      const co = e.target.closest('a[data-co]');
      if (co && !e.metaKey && !e.ctrlKey && !e.shiftKey) {
        e.preventDefault();
        setFilters({ ...F, company: F.company.length === 1 && F.company[0] === co.dataset.co ? [] : [co.dataset.co] });
        $('#feed-h').focus(); $('#feed-h').scrollIntoView({ block: 'start' });
        return;
      }
      if (e.target.closest('#morebtn')) {
        const before = shown; shown += PAGE; renderFeed(apply(F));
        const next = dash.querySelectorAll('#feed .card')[before];
        if (next) { next.setAttribute('tabindex', '-1'); next.focus(); }
      }
    });
  }

  // ------------------------------------------------------------------ update (every filter change)
  function update() {
    const f = F, list = apply(f).sort((a, b) => b.date.localeCompare(a.date) || a.id.localeCompare(b.id));
    const n = activeCount(f);
    const sheetN = SHEET_KEYS.reduce((a, k) => a + f[k].length, 0);
    // bar
    const fc = $('#fcount'); fc.hidden = !sheetN; fc.textContent = sheetN;
    $('#filtbtn').setAttribute('aria-label', sheetN ? `Filters, ${sheetN} selected` : 'Filters');
    dash.querySelectorAll('[data-period]').forEach(b => b.setAttribute('aria-pressed', String((f.period[0] || 'all') === b.dataset.period)));
    dash.querySelectorAll('.fbar [data-type]').forEach(b => b.setAttribute('aria-pressed', String(f.type.includes(b.dataset.type))));
    $('[data-at]').setAttribute('aria-pressed', String(f.market.length === 1 && f.market[0] === 'AT'));
    // sheet
    dash.querySelectorAll('#sheet input[type=checkbox]').forEach(i => { i.checked = f[i.dataset.k].includes(i.value); });
    $('#sheetok').textContent = `Show ${plural(list.length, 'update')}`;
    // result line + removable chips (UI-UX §3.1: active filters as accent chips with ✕)
    $('#result').innerHTML = `<span class="num">${plural(list.length, 'update')}</span>${n ? ` · ${n} filter${n > 1 ? 's' : ''} active · <button type="button" class="linkbtn" data-clear>Clear filters</button>` : ''}`;
    const chips = [];
    for (const [k] of FILTERS) for (const v of f[k]) if (k !== 'period') chips.push(`<button type="button" class="achip" data-rm="${k}:${esc(v)}"><span class="sr">Remove filter: </span>${esc(label(k, v))}<i data-lucide="x" aria-hidden="true"></i></button>`);
    $('#actives').innerHTML = chips.join('');
    $('#actives').hidden = !chips.length;
    live.textContent = plural(list.length, 'update');
    renderFeed(list);
    renderSide(f);
    dash.setAttribute('aria-busy', 'false');
    icons();
  }

  function badge(t) { const s = TYPE_STYLE[t]; return `<span class="badge b-${s.cls}"><i data-lucide="${s.icon}" aria-hidden="true"></i>${esc(META.types[t])}</span>`; }
  function card(u) {
    const c = CO[u.co];
    const ai = u.ai ? `<span class="outline"><i data-lucide="${AIROLE[u.ai][1]}" aria-hidden="true"></i>${AIROLE[u.ai][0]}</span>` : '';
    const price = u.price ? `<span class="outline">${PRICE[u.price]}</span>` : '';
    return `<li class="card"><p class="date"><time datetime="${u.date}">${fmt(u.date)}</time></p><div class="cbody">
 <p class="co">${esc(c.name)}<span class="d2" aria-hidden="true">· ${fmt(u.date)}</span>${badge(u.type)}${ai}${price}</p>
 <h4>${esc(u.title)}</h4><p class="sum">${esc(u.summary)}</p>
 <p class="foot">${u.topics.map(t => `<span class="topic">${esc(META.topics[t])}</span>`).join('')}<span class="mkt">${MARKET_BADGE[c.market] || esc(c.market)}</span>${u.low ? '<span class="lowconf"><i data-lucide="circle-help" aria-hidden="true"></i>Low confidence</span>' : ''}<a class="src" href="${esc(u.url)}" target="_blank" rel="noopener noreferrer">Source<span class="sr">: ${esc(c.name)}, ${esc(u.title)} (opens in a new tab)</span><i data-lucide="arrow-up-right" aria-hidden="true"></i></a></p></div></li>`;
  }
  function renderFeed(list) {
    const page = list.slice(0, shown);
    let h = '';
    if (!list.length) h = `<div class="empty"><p>No updates match these filters.</p><button class="btn" type="button" data-clear>Clear filters</button></div>`;
    const weeks = [...new Set(page.map(u => u.week))];
    for (const w of weeks) {
      const it = page.filter(u => u.week === w), all = list.filter(u => u.week === w).length, wk = weekOf(w);
      const num = META.reports && META.reports[w];
      h += `<section class="week" aria-labelledby="w-${w}"><h3 id="w-${w}"><span class="num">${wk.short}</span> <span class="wl">${esc(wk.label)} · ${plural(all, 'update')}</span>${num ? `<a href="reports/${w}.html">Report #${num}<span class="sr"> for ${wk.short}</span> <i data-lucide="arrow-right" aria-hidden="true"></i></a>` : ''}</h3><ul class="cards">${it.map(card).join('')}</ul></section>`;
    }
    $('#feed').innerHTML = h;
    $('#more').innerHTML = list.length > shown ? `<button class="btn" type="button" id="morebtn">Show ${Math.min(PAGE, list.length - shown)} more</button>` : '';
    icons();
  }

  function renderSide(f) {
    const all = apply(f, true), types = Object.keys(TYPE_STYLE);
    const weeks = META.chart_weeks.map(weekOf);
    const per = weeks.map(w => types.map(t => all.filter(u => u.week === w.id && u.type === t).length));
    const tot = per.map(r => r.reduce((a, b) => a + b, 0));
    const max = Math.max(1, ...tot);
    const chart = $('#wkchart');
    chart.innerHTML = `<div class="bars">${weeks.map((w, i) => `<div class="bar">${types.map((t, j) => per[i][j] ? `<span class="seg2 s-${TYPE_STYLE[t].cls}" data-h="${per[i][j] / max}"></span>` : '').join('')}<span class="tot num" data-h="${tot[i] / max}">${tot[i]}</span></div>`).join('')}</div><div class="xl">${weeks.map(w => `<span><b>${w.short}</b>${esc(w.label)}</span>`).join('')}</div>`;
    chart.querySelector('.bars').style.gridTemplateColumns = `repeat(${weeks.length}, minmax(0, 1fr))`;
    chart.querySelector('.xl').style.gridTemplateColumns = `repeat(${weeks.length}, minmax(0, 1fr))`;
    chart.querySelectorAll('.seg2').forEach(s => { s.style.height = (s.dataset.h * 100) + '%'; });
    chart.querySelectorAll('.tot').forEach(s => { s.style.bottom = `calc(${s.dataset.h * 100}% + 4px)`; });
    const sum = tot.reduce((a, b) => a + b, 0), launches = per.reduce((a, r) => a + r[0], 0);
    $('#wk-sum').textContent = weeks.length ? `${plural(sum, 'update')} over ${plural(weeks.length, 'week')}${sum ? `; ${launches} of them product launches` : ''}.` : 'No weeks tracked yet.';
    $('#wk-t').innerHTML = `<table class="dt"><caption class="sr">Updates per week by type</caption><thead><tr><th scope="col">Week</th>${types.map(t => `<th scope="col" class="num">${esc(META.types[t])}</th>`).join('')}<th scope="col" class="num">Total</th></tr></thead><tbody>${weeks.map((w, i) => `<tr><th scope="row">${w.short} · ${esc(w.label)}</th>${per[i].map(c => `<td class="num">${c}</td>`).join('')}<td class="num">${tot[i]}</td></tr>`).join('')}</tbody></table>`;
    showTable();

    // activity grid: companies in scope x last 4 tracked weeks (type and topic filters apply)
    const last = META.weeks.slice(-4);
    let g = `<caption class="sr">Updates per company in the last 4 weeks</caption><thead><tr><td></td>${last.map(w => `<th scope="col">${w.short}</th>`).join('')}</tr></thead><tbody>`;
    let rows = 0;
    for (const cat of Object.keys(CAT_GROUPS)) {
      const cos = META.companies.filter(c => c.cat === cat && inScope(c.id, f));
      if (!cos.length) continue;
      g += `<tr class="cat"><th colspan="${last.length + 1}" scope="colgroup">${CAT_GROUPS[cat]}</th></tr>`;
      for (const c of cos) {
        rows++;
        const on = f.company.length === 1 && f.company[0] === c.id;
        g += `<tr><th scope="row"><a href="?company=${c.id}" data-co="${c.id}"${on ? ' aria-current="true"' : ''}>${esc(c.name)}</a></th>${last.map(w => {
          const n = all.filter(u => u.co === c.id && u.week === w.id).length;
          return `<td class="${n ? 'l' + Math.min(n, 3) : 'z'}">${n ? n : '<span aria-hidden="true">·</span>'}<span class="sr">${n ? '' : '0'} update${n === 1 ? '' : 's'}</span></td>`;
        }).join('')}</tr>`;
      }
    }
    if (!rows) g += `<tr><td colspan="${last.length + 1}" class="none">No companies match these filters.</td></tr>`;
    $('#grid16').innerHTML = g + '</tbody>';
  }
  function showTable() {
    const b = $('#wk-tbtn'), t = $('#wk-t');
    t.hidden = !tableOpen; $('#wkchart').hidden = tableOpen;
    b.setAttribute('aria-expanded', String(tableOpen));
    b.querySelector('span').textContent = tableOpen ? 'View as chart' : 'View as table';
  }

  // ------------------------------------------------------------------ start
  addEventListener('popstate', () => { if (META) { shown = PAGE; F = readFilters(); update(); } });

  Promise.all(['data/updates.json', 'data/meta.json'].map(p => fetch(p, { cache: 'no-cache' }).then(r => { if (!r.ok) throw new Error(p + ' ' + r.status); return r.json(); })))
    .then(([updates, meta]) => {
      META = meta;
      meta.companies.forEach(c => { CO[c.id] = c; });
      U = updates.filter(u => CO[u.co]);
      FILTERS = [
        ['cat', 'Category', Object.entries(CATS)],
        ['market', 'Market', Object.entries(MARKETS)],
        ['type', 'Type', Object.entries(meta.types)],
        ['topic', 'Topic', Object.entries(meta.topics)],
        ['company', 'Company', meta.companies.slice().sort((a, b) => a.name.localeCompare(b.name)).map(c => [c.id, c.name])],
        ['period', 'Period', PERIODS]
      ];
      if (!meta.current_week) {
        dash.setAttribute('aria-busy', 'false');
        dash.innerHTML = '<div class="empty panel"><p>No data yet. The first weekly run fills this page.</p></div>';
        return;
      }
      shell();
      F = readFilters();
      update();
    })
    .catch(() => {
      dash.setAttribute('aria-busy', 'false');
      dash.innerHTML = '<div class="empty panel" role="alert"><p>Couldn\'t load the latest data. Refresh the page to try again.</p></div>';
    });
})();
