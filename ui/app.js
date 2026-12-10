/* Customer Storage Grid Analyzer user interface. Plain JavaScript; Plotly for charts; all computation in the Python back end. */
'use strict';
const S = { case: null, summary: null, defaults: null, unit: null, unitDefault: null, map: null, elements: null, lastRun: {} };
const $ = (q, el = document) => el.querySelector(q);
const $$ = (q, el = document) => [...el.querySelectorAll(q)];
const fmt = (v, d = 2) => (v === null || v === undefined || Number.isNaN(v)) ? '–' : (typeof v === 'number' ? (Math.abs(v) >= 1000 ? v.toLocaleString('en-US', { maximumFractionDigits: 0 }) : +v.toFixed(d)) : v);
const pct = (v, d = 1) => (v === null || v === undefined) ? '–' : (100 * v).toFixed(d) + '%';
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const COLORS = ['#BFC7D5', '#22B3CF', '#E8AE23', '#D94773', '#2FBF7A', '#9B7BE0', '#E07A3A', '#4A93E0'];
const DASH = ['solid', 'solid', 'solid', 'solid', 'solid', 'solid', 'solid', 'solid'];

async function api(name, args = {}) {
  const r = await fetch('/api/' + name, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(args) });
  const j = await r.json();
  if (!j.ok) { console.error(j.trace); throw new Error(j.error); }
  return j.data;
}
function toast(msg, ms = 4000) { const t = $('#toast'); t.innerHTML = msg; t.classList.remove('hidden'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.add('hidden'), ms); }

/* ------------------------------------------------------------------ navigation */
function go(page) {
  $$('#topnav [data-page]').forEach(a => a.classList.toggle('active', a.dataset.page === page));
  const lab = $(`#topnav [data-page="${page}"]`); $('#navpage').textContent = lab ? lab.textContent : '';
  if (page === 'about') buildAbout();
  $$('.page').forEach(p => p.classList.toggle('active', p.id === 'page-' + page));
  if (page === 'results') loadResults();
  const pg = $('#page-' + page); if (S.unit && pg) { syncUnit(pg); $$('[data-key^="unit."]', pg).slice(0, 1).forEach(i => i.dispatchEvent(new Event('input'))); }
  if (page === 'finance' && !$('#page-finance').dataset.built) buildFinance();
}
$$('#topnav [data-page]').forEach(a => a.onclick = () => go(a.dataset.page));
$('#topnav [data-act=manual]').onclick = async () => { try { const r = await api('open_manual'); if (r && r.url) window.open(r.url, '_blank'); } catch (e) { toast(esc(e.message)); } };

/* ------------------------------------------------------------------ jobs */
let JOB = null;
function waitJob(info, label) {
  return new Promise((resolve, reject) => {
    JOB = info.id; const bar = $('#jobbar'); bar.classList.remove('hidden'); $('#stReady').textContent = 'Running';
    $('#jobcancel').onclick = async () => { await api('cancel', { job_id: info.id }); };
    const tick = async () => {
      let j; try { j = await api('job', { job_id: info.id }); } catch (e) { reject(e); return; }
      $('#jobtext').textContent = `${label}: ${j.message} (${Math.round(j.elapsed)} s)`;
      $('#jobfill').style.width = (100 * j.progress).toFixed(0) + '%';
      if (j.state === 'done') { bar.classList.add('hidden'); $('#stReady').textContent = `Ready · ${label} done in ${Math.round(j.elapsed)} s`; resolve(j); }
      else if (j.state === 'error') { bar.classList.add('hidden'); $('#stReady').textContent = 'Ready · last run stopped with an error'; reject(new Error(j.error)); }
      else if (j.state === 'cancelled') { bar.classList.add('hidden'); $('#stReady').textContent = 'Ready · cancelled'; reject(new Error('Cancelled')); }
      else setTimeout(tick, 700);
    };
    tick();
  });
}

/* ------------------------------------------------------------------ form helpers */
// spec: [key, label, value, type, extra]; type: num | text | sel | check | date | hidden
function row(key, label, value, type = 'num', extra = {}) {
  const help = extra.help ? `<small>${extra.help}</small>` : '';
  let input;
  if (type === 'sel') input = `<select data-key="${key}" ${extra.num ? 'data-num="1"' : ''}>${extra.options.map(o => `<option value="${esc(o[0])}" ${String(o[0]) === String(value) ? 'selected' : ''}>${esc(o[1])}</option>`).join('')}</select>`;
  else if (type === 'check') input = `<input type="checkbox" data-key="${key}" data-bool="1" ${value ? 'checked' : ''}>`;
  else if (type === 'date') input = `<input type="date" data-key="${key}" data-date="1" value="${value}">`;
  else if (type === 'text') input = `<input type="text" data-key="${key}" value="${esc(value)}" ${extra.list ? `list="${extra.list}"` : ''} placeholder="${esc(extra.ph || '')}">`;
  else input = `<input type="number" data-key="${key}" data-num="1" value="${value}" step="${extra.step || 'any'}" ${extra.min !== undefined ? `min="${extra.min}"` : ''}>`;
  return `<div class="row ${extra.wide ? 'wide' : ''}" ${extra.id ? `id="${extra.id}"` : ''}><label>${label}${help}</label>${input}</div>`;
}
function readForm(el) {
  const out = {};
  $$('[data-key]', el).forEach(i => {
    if (i.closest('.off')) return;
    let v = i.dataset.bool ? i.checked : i.value;
    if (i.dataset.num) v = v === '' ? null : Number(v);
    if (i.dataset.list) v = String(v).split(/[,\s]+/).filter(x => x !== '').map(Number);
    setPath(out, i.dataset.key, v);
  });
  return out;
}
function setPath(o, path, v) { const k = path.split('.'); let d = o; for (const x of k.slice(0, -1)) d = d[x] = d[x] || {}; d[k[k.length - 1]] = v; }
function dateOfDay(day) { const y = S.summary.year || 2017; const d = new Date(Date.UTC(y, 0, 1) + day * 86400000); return d.toISOString().slice(0, 10); }
function dayOfDate(s) { const y = S.summary.year || 2017; return Math.round((Date.parse(s + 'T00:00:00Z') - Date.UTC(y, 0, 1)) / 86400000); }

function unitFields() { return ''; }
function wireUnit() { }
function syncUnit() { }
function readUnit() { return readForm($('#unitForm')).unit || S.unit; }
function buildUnitPanel() {
  const u = S.unit;
  $('#unitForm').innerHTML = `${row('unit.E', 'Energy (kWh)', u.E)}${row('unit.pinv', 'Inverter (kW)', u.pinv)}${row('unit.eta', 'Efficiency', u.eta)}
   ${row('unit.smax', 'Upper SOC', u.smax)}${row('unit.sbk', 'Backup reserve', u.sbk)}${row('unit.hours', 'Discharge block (h)', u.hours)}${row('unit.ch_hours', 'Recharge (h)', u.ch_hours)}`;
  const note = () => { const f = readUnit(); S.unit = f; const p4h = Math.min(f.pinv, f.E * (f.smax - f.sbk) * f.eta / f.hours); const pch = Math.min(f.pinv, f.E * (f.smax - f.sbk) / f.eta / f.ch_hours);
    $('#unitNote').innerHTML = `Sustained discharge <b>${p4h.toFixed(2)} kW</b> for ${f.hours} h, recharge ${pch.toFixed(2)} kW. Every analysis uses this unit.`; };
  $$('#unitForm input').forEach(i => i.addEventListener('input', note)); note();
  $('#unitReset').onclick = () => { S.unit = { ...S.unitDefault }; buildUnitPanel(); };
}

function sweepBlock(kind, options) {
  return `<details><summary>Parameter sweep</summary>
   <div class="row wide"><label>Parameter</label><select data-sweep-path>${options.map(o => `<option value="${o[0]}">${o[1]}</option>`).join('')}</select></div>
   <div class="row wide"><label>Values <small>separated by commas, for example 0.05, 0.10, 0.20</small></label><input type="text" data-sweep-values></div>
   <div class="btns"><button data-sweep-run>Run sweep</button></div>
   <div class="note">Each value is one full run, saved under Saved results. Runs execute one after another.</div></details>`;
}

/* ------------------------------------------------------------------ charts */
function plot(el, traces, layout = {}) {
  const base = {
    margin: { l: 62, r: 18, t: 40, b: 52 }, paper_bgcolor: '#1B1E28', plot_bgcolor: '#161922', font: { family: '"Segoe UI", Inter, "Helvetica Neue", Arial, sans-serif', size: 12.5, color: '#AEB6C4' },
    legend: { orientation: 'h', yanchor: 'bottom', y: 1.02, x: 0, font: { size: 12, color: '#AEB6C4' }, bgcolor: 'rgba(0,0,0,0)' },
    xaxis: { gridcolor: '#262B37', zeroline: false, linecolor: '#2D3241', tickfont: { color: '#AEB6C4' } }, yaxis: { gridcolor: '#262B37', zeroline: false, linecolor: '#2D3241', tickfont: { color: '#AEB6C4' } }
  };
  const L = { ...base, ...layout, xaxis: { ...base.xaxis, ...(layout.xaxis || {}) }, yaxis: { ...base.yaxis, ...(layout.yaxis || {}) } };
  if (layout.title && !layout.legend) { L.legend = { ...base.legend, yanchor: 'top', y: -0.22 }; L.margin = { ...base.margin, t: 44, b: 110 }; L.title = { ...layout.title, x: 0.02, xanchor: 'left', font: { size: 14, color: '#D7DDE8' } }; }
  Plotly.newPlot(el, traces, L, { displaylogo: false, responsive: true, toImageButtonOptions: { format: 'png', scale: 2 }, modeBarButtonsToRemove: ['lasso2d', 'select2d'] });
}
function line(x, y, name, i, extra = {}) { return { x, y, name, type: 'scatter', mode: 'lines', line: { color: COLORS[i % COLORS.length], width: 2, dash: DASH[i % DASH.length] }, ...extra }; }

/* ------------------------------------------------------------------ case page */
async function buildCase() {
  const el = $('#page-case'); const cases = await api('cases');
  el.innerHTML = `<p class="lead"><b>Home storage units can do more than serve their own homes.</b> Placed across a distribution network, they lower the load that lines,
  transformers and neighbouring feeders must carry. Customer Storage Grid Analyzer computes how much this changes restoration after a substation outage, the loading of
  a bottleneck, the hours a home stays powered in a long outage, and the cash flow of each unit. Every network result comes from an unbalanced three-phase
  OpenDSS power flow.</p>
  <h2>The four analyses</h2>
  <div class="cards">
   <div class="card"><h4>A1 · Restoration through ties</h4><p>A substation is lost. Dead sections are picked up through normally open ties as long as the neighbour network stays within its limits. Unit discharge makes room for more sections.</p></div>
   <div class="card"><h4>A2 · Bottleneck relief</h4><p>A line or transformer runs above its rating at the feeder peak. A linear program schedules the units so that every phase current stays within the rating.</p></div>
   <div class="card"><h4>A3 · Home backup</h4><p>In a long outage each home runs on its own stored energy. The analysis gives the share of homes still powered at each hour and the outage hours avoided.</p></div>
   <div class="card"><h4>A4 · Revenue and payback</h4><p>Capacity, ancillary-service and emergency revenues, arbitrage and bill savings, less fees, O&amp;M and host payments, give the payback and NPV of one unit.</p></div>
  </div>
  <h2>Case</h2><p class="note">A case is a distribution network (OpenDSS model), a year of 15-minute load profiles for every customer, and the customer and transformer data derived from them.</p>
  <div class="caselist" id="caselist">${cases.map(c => `<div class="casecard ${S.case === c.id ? 'sel' : ''}" data-id="${c.id}"><div class="t">${esc(c.name)}</div>
   <div class="muted">${esc(c.description).slice(0, 220)}</div><div style="margin-top:8px">${c.builtin ? '<span class="tag">built-in</span>' : '<span class="tag">imported</span>'}
   ${c.prepared ? '<span class="tag ok">ready</span>' : '<span class="tag warn">needs preparation (once)</span>'}</div></div>`).join('')}</div>
  <div class="btns"><button id="btnImport">Import a network…</button></div>
  <div id="importPanel"></div><div id="caseDetail"></div>`;
  $$('.casecard', el).forEach(c => c.onclick = () => selectCase(c.dataset.id));
  $('#btnImport').onclick = buildImport;
  if (S.case) renderCaseDetail();
}
async function selectCase(id) {
  S.case = id; S.map = null; S.elements = null;
  S.summary = await api('case_summary', { case_id: id });
  if (!S.summary.ready) {
    try { await waitJob(await api('prepare', { case_id: id }), 'Preparing case (first use only)'); S.summary = await api('case_summary', { case_id: id }); }
    catch (e) { toast('Preparation failed: ' + esc(e.message)); }
  }
  S.defaults = await api('defaults', { case_id: id });
  S.unitDefault = { ...S.defaults.unit }; delete S.unitDefault.p4h; delete S.unitDefault.pch;
  if (!S.unit) S.unit = { ...S.unitDefault };
  $('#stCase').textContent = `${S.summary.name} · ${fmt(S.summary.customers)} customers, ${S.summary.feeders.length} feeders`;
  $('#caseSel').value = id; $('#caseNote').textContent = S.summary.description.slice(0, 160);
  buildUnitPanel();
  ['restoration', 'relief', 'ride'].forEach(p => $('#page-' + p).dataset.built = '');
  $('#page-finance').dataset.built = '';
  buildRestoration(); buildRelief(); buildRide();
  await buildCase();
}
async function renderCaseDetail() {
  const s = S.summary; const el = $('#caseDetail');
  el.innerHTML = `<h2>${esc(s.name)}</h2>
  <div class="kpis">
   <div class="kpi"><div class="v">${fmt(s.customers)}</div><div class="k">customers</div></div>
   <div class="kpi"><div class="v">${fmt(s.residential)}</div><div class="k">residential customers</div></div>
   <div class="kpi"><div class="v">${fmt(s.service_transformers)}</div><div class="k">service transformers</div></div>
   <div class="kpi"><div class="v">${fmt(s.hostable)} <small>${pct(s.hostable_share)}</small></div><div class="k">homes that can host a unit (transformer limits, default unit)</div></div>
   <div class="kpi"><div class="v">${s.feeders.length}</div><div class="k">feeders, ${Object.keys(s.substations || {}).length || '–'} substations</div></div>
  </div>
  <div class="split"><div class="panel"><h3>Feeders</h3><div class="tablewrap"><table class="data"><tr><th>Feeder</th><th>Customers</th><th>Residential</th><th>Commercial</th><th>Connected kW</th><th>Service transformers</th><th>Hostable homes</th><th>Share</th></tr>
  ${s.feeders.map(f => `<tr><td>${esc(f.feeder)}</td><td>${f.customers}</td><td>${f.res}</td><td>${f.com}</td><td>${fmt(f.kw, 0)}</td><td>${f.xf}</td><td>${f.hostable}</td><td>${pct(f.hostable_share)}</td></tr>`).join('')}</table></div>
  <p class="note">A home can host a unit when the service transformer stays within its kVA rating with the units charging at the recharge power from 08:00 to 14:00 and discharging at the sustained power from 14:00 to 19:00, on every day of the year.</p></div>
  <div class="panel"><h3>Network map</h3><div id="caseMap" class="chart tall"></div></div></div>`;
  if (s.id === 'sfo_p1u_2017') {
    el.insertAdjacentHTML('beforeend', `<div class="panel" style="margin-top:14px"><h3>Check against reference values</h3>
     <p class="note">Runs the restoration, Mission-type, bottleneck, home-backup and payback reference cases of the built-in case with this program and compares each number with its stored reference value. About 5 minutes.</p>
     <div class="btns"><button id="btnVerify">Run the check</button></div><div id="verifyOut"></div></div>`);
    $('#btnVerify').onclick = async () => {
      try { const j = await waitJob(await api('verify', { case_id: S.case }), 'Checking against reference values'); const r = j.result;
        $('#verifyOut').innerHTML = `<p><b>${r.all_match ? 'All numbers match the reference values.' : 'Some numbers differ from the reference values.'}</b> Run time ${fmt(r.seconds, 0)} s.</p>
        <table class="data"><tr><th>Case</th><th class="l">Quantity</th><th>Reference</th><th>Computed</th><th>Match</th></tr>${r.rows.map(x => `<tr><td>${esc(x.group)}</td><td class="l">${esc(x.quantity)}</td><td>${fmt(x.reported, 3)}</td><td>${fmt(x.computed, 3)}</td><td>${x.match ? 'yes' : '<span class="err">no</span>'}</td></tr>`).join('')}</table>`;
      } catch (e) { $('#verifyOut').innerHTML = `<p class="err">${esc(e.message)}</p>`; }
    };
  }
  if (!S.map) S.map = await api('map', { case_id: S.case });
  drawMap($('#caseMap'), null);
}
function drawMap(el, layer) {
  const m = S.map; if (!m || !m.has_coords) { el.innerHTML = '<div class="empty">No bus coordinates in this case.</div>'; return; }
  const tr = [{ x: m.lines.x, y: m.lines.y, type: 'scattergl', mode: 'lines', line: { color: '#4A5266', width: 1 }, name: 'lines', hoverinfo: 'skip' },
  { x: m.open_ties.x, y: m.open_ties.y, type: 'scattergl', mode: 'lines', line: { color: '#E8AE23', width: 1.5, dash: 'dot' }, name: 'normally open ties', hoverinfo: 'skip' }];
  if (!layer) {
    Object.entries(m.customers).forEach(([f, v], i) => tr.push({ x: v.x, y: v.y, type: 'scattergl', mode: 'markers', marker: { size: 3, color: COLORS[(i + 1) % COLORS.length] }, name: f.split('--').pop() }));
  } else {
    const pts = (bs) => { const x = [], y = []; for (const b of bs) { const p = m.xy[b]; if (p) { x.push(p[0]); y.push(p[1]); } } return { x, y }; };
    const add = (bs, name, color, size) => { const p = pts(bs); tr.push({ ...p, type: 'scattergl', mode: 'markers', marker: { size, color }, name }); };
    add(layer.receiving, 'receiving feeders', '#4A93E0', 3); add(layer.dead, 'not restored', '#D94773', 3); add(layer.restored, 'restored through ties', '#2FBF7A', 3);
    if (layer.units) add(layer.units, 'units', '#E8AE23', 5);
  }
  plot(el, tr, { margin: { l: 10, r: 10, t: 10, b: 30 }, xaxis: { visible: false }, yaxis: { visible: false, scaleanchor: 'x' }, legend: { orientation: 'h', y: -0.02, yanchor: 'top' }, hovermode: false, plot_bgcolor: '#11131A' });
}

/* ------------------------------------------------------------------ import */
function buildImport() {
  const el = $('#importPanel');
  el.innerHTML = `<div class="panel" style="margin-top:14px;max-width:820px"><h3>Import an OpenDSS network</h3>
  <div class="form" id="impForm">
   ${row('name', 'Case name', '', 'text', { wide: true, ph: 'for example: Utility feeder 12' })}
   <div class="row wide"><label>OpenDSS model folder</label><div style="display:flex;gap:6px"><input type="text" data-key="folder" placeholder="/Users/…/my_feeder"><button class="small" id="pickFolder">Browse…</button></div></div>
   ${row('master', 'Master file inside the folder', 'Master.dss', 'text', { wide: true })}
   ${row('profiles', 'Load profiles', 'opendss', 'sel', { wide: true, options: [['opendss', 'From the yearly load shapes in the OpenDSS model'], ['csv', 'From a CSV file (one column per load or per load shape)']] })}
   <div class="row wide" id="csvRow"><label>CSV file <small>first row: load names or load-shape names; one row per time step; values are multipliers of the load kW</small></label><div style="display:flex;gap:6px"><input type="text" data-key="csv" placeholder="/Users/…/profiles.csv"><button class="small" id="pickCsv">Browse…</button></div></div>
   ${row('step_min', 'Time step of the profiles (minutes)', 15, 'sel', { num: true, options: [[15, '15'], [30, '30'], [60, '60']] })}
   ${row('year', 'Year of the profiles', 2017)}
   ${row('res_rule', 'Residential customers', 'auto', 'sel', { wide: true, options: [['auto', 'Automatic: name contains "res", or single-phase below 1 kV and at most 25 kW'], ['all', 'All loads below 1 kV'], ['name', 'Only loads whose name or load shape contains "res"']] })}
  </div>
  <div class="btns"><button class="primary" id="impGo">Import</button></div>
  <p class="note">The import compiles the model in OpenDSS, builds one customer per load, finds the service transformer of each customer, finds substation transformers (one outage option each), converts the profiles to 15 minutes, and computes hosting limits. Restoration needs normally open tie switches in the model (lines with switch=yes and enabled=no).</p>
  <div id="impMsg"></div></div>`;
  $('#pickFolder').onclick = async () => { const r = await api('pick_folder'); if (r) $('[data-key=folder]', el).value = r; else toast('Type the folder path in the box.'); };
  $('#pickCsv').onclick = async () => { const r = await api('pick_file', { kind: 'csv' }); if (r) $('[data-key=csv]', el).value = r; else toast('Type the file path in the box.'); };
  $('#impGo').onclick = async () => {
    const p = readForm($('#impForm'));
    if (!p.name || !p.folder) { toast('Give a case name and the model folder.'); return; }
    try { const j = await waitJob(await api('import_case', { params: p }), 'Importing'); toast('Imported: ' + esc(j.result.name)); await buildCase(); selectCase(j.result.id); }
    catch (e) { $('#impMsg').innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  };
}

/* ------------------------------------------------------------------ restoration */
function eventOptions() { return (S.defaults.events || []).map((e, i) => [i, e.label]).concat([['custom', 'Custom date and hour']]); }
function buildRestoration() {
  const el = $('#page-restoration'); const d = S.defaults; const ev = d.events[0] || { day: 0, hour: 12 };
  const fleets = [['share', 'Share of residential homes on every feeder']].concat(Object.entries(d.fleets).map(([k, v]) => ['case:' + k, v]));
  el.innerHTML = `<h1>Substation outage restoration</h1>
  <p class="lead">One or more substations are lost. Dead sections are picked up through normally open ties from neighbouring feeders, section by section, as long as a three-phase power flow at every step of the outage window shows no new overload and no voltage outside the limits. Units on the receiving feeders and on picked-up sections can discharge to make room for more sections. The run compares the selected modes.</p>
  <div class="cols"><div><div class="panel form" id="rsForm">
   ${row('name', 'Run name', '', 'text', { wide: true, ph: 'optional' })}
   ${row('outage', 'Outage', d.outages[0]?.id, 'sel', { wide: true, options: d.outages.map(o => [o.id, o.label]) })}
   ${row('event', 'Start time', 0, 'sel', { wide: true, options: eventOptions() })}
   <div id="rsCustom" class="off">${row('date', 'Date', dateOfDay(ev.day), 'date')}${row('hour', 'Local hour', ev.hour, 'num', { step: 0.25 })}</div>
   ${row('hours', 'Outage window (h)', 2, 'num', { help: 'every step in the window is checked' })}
   ${row('step', 'Check every n-th 15-min step', 1, 'num', { step: 1, min: 1 })}
   <div class="row wide"><label>Modes</label><div class="checks">
     <label><input type="checkbox" data-mode="none" checked>no units</label><label><input type="checkbox" data-mode="X0">own load only</label><label><input type="checkbox" data-mode="X2" checked>coordinated support</label></div></div>
   <fieldset><legend>Fleet</legend>
    ${row('fleetkind', 'Placement', 'share', 'sel', { wide: true, options: fleets })}
    <div id="rsShare">${row('fleet.share', 'Share of residential homes', 0.10, 'num', { step: 0.01 })}${row('fleet.seed', 'Random seed', 20261103, 'num', { step: 1 })}</div>
    ${row('soc0', 'State of charge at the start', 0.95, 'num', { step: 0.01 })}
    ${row('backup_floor', 'Home backup floor (for homes not picked up)', 0.10, 'num', { step: 0.01 })}
    ${row('offline', 'Share of units offline (no communication)', 0, 'num', { step: 0.01 })}
    ${row('offline_seed', 'Seed for offline units', 1, 'num', { step: 1 })}
   </fieldset>
   <details><summary>Network and control settings</summary>
    ${row('support', 'Unit dispatch with coordinated support', 'best', 'sel', { wide: true, options: [['best', 'Best of three rules: full support, within local load, idle (recommended)'], ['fixed', 'Full support only (reference cases)']] })}
    ${row('screen', 'Export screening', 'neighbour', 'sel', { wide: true, options: [['neighbour', 'Own and neighbour customer voltages (recommended)'], ['own', 'Own bus only']] })}
    ${row('envelope', 'Discharge envelope', 'none', 'sel', { wide: true, options: [['none', 'None'], ['xf', 'Each service transformer and phase'], ['section', 'Each switch section']] })}
    ${row('alpha', 'Envelope factor alpha (share of local load)', 0.95, 'num', { step: 0.01 })}
    ${row('profile', 'Shape the support to the area load (energy-limited)', false, 'check')}
    ${row('lm', 'Load multiplier', 1.0, 'num', { step: 0.01 })}
    ${row('vmin', 'Lower voltage limit (pu)', 0.917, 'num', { step: 0.001 })}${row('vmax', 'Upper voltage limit (pu)', 1.058, 'num', { step: 0.001 })}
    ${row('rounds', 'Growth rounds', 4, 'num', { step: 1 })}
    ${row('crit_share', 'Critical-load share (random proxy)', 0.10, 'num', { step: 0.01 })}
   </details>
   ${unitFields()}
   <div class="btns"><button class="primary" id="rsRun">Run</button><button id="rsReset">Reset to defaults</button></div>
   ${sweepBlock('restoration', [['fleet.share', 'Fleet share'], ['soc0', 'State of charge at the start'], ['hours', 'Outage window (h)'], ['offline', 'Share offline'], ['lm', 'Load multiplier'], ['alpha', 'Envelope factor'], ['unit.E', 'Unit energy (kWh)'], ['unit.sbk', 'Backup reserve']])}
   <p class="note">A run with two modes takes about 1 to 2 minutes on the built-in case.</p>
  </div></div><div id="rsOut"><div class="empty">Set the inputs and press Run. Results of a finished run appear here.</div></div></div>`;
  const f = $('#rsForm');
  const evSel = $('[data-key=event]', f), cust = $('#rsCustom');
  evSel.onchange = () => { const on = evSel.value === 'custom'; cust.classList.toggle('off', !on); cust.style.display = on ? '' : 'none'; };
  cust.style.display = 'none'; if (!(S.defaults.events || []).length) { evSel.value = 'custom'; evSel.onchange(); }
  const fk = $('[data-key=fleetkind]', f); fk.onchange = () => { $('#rsShare').style.display = fk.value === 'share' ? '' : 'none'; $('#rsShare').classList.toggle('off', fk.value !== 'share'); };
  wireUnit(f);
  $('#rsReset').onclick = () => { buildRestoration(); };
  $('#rsRun').onclick = () => runAnalysis('restoration', restorationParams(), $('#rsOut'));
  $('[data-sweep-run]', f).onclick = () => runSweep('restoration', restorationParams(), f, $('#rsOut'));
}
function restorationParams() {
  const f = $('#rsForm'); const v = readForm(f); const d = S.defaults;
  const p = { outage: v.outage, hours: v.hours, step: v.step, soc0: v.soc0, backup_floor: v.backup_floor, offline: v.offline, offline_seed: v.offline_seed,
    screen: v.screen, support: v.support, envelope: v.envelope, alpha: v.alpha, profile: v.profile, lm: v.lm, vmin: v.vmin, vmax: v.vmax, rounds: v.rounds, crit_share: v.crit_share, unit: readUnit() };
  if (v.event === 'custom') { p.day = dayOfDate(v.date); p.hour = v.hour; } else { const e = d.events[+v.event]; p.day = e.day; p.hour = e.hour; }
  p.modes = $$('[data-mode]', f).filter(c => c.checked).map(c => c.dataset.mode);
  p.fleet = v.fleetkind === 'share' ? { kind: 'share', share: v.fleet.share, seed: v.fleet.seed } : { kind: 'case', name: v.fleetkind.slice(5) };
  p._name = v.name; return p;
}
function renderRestoration(el, r, meta) {
  const modes = Object.keys(r.modes); const M = r.modes; const lab = { none: 'No units', X0: 'Own load only', X2: 'Coordinated support' };
  const c = r.compare; const a = M.none, x = M.X2;
  let kp = '';
  if (a && x) kp = `<div class="kpis">
   <div class="kpi"><div class="v">${fmt(a.restored_mw)} → ${fmt(x.restored_mw)} <small>MW</small></div><div class="k">load restored through ties (mean over the window), ${c.restored_mw_gain_pct >= 0 ? '+' : ''}${fmt(c.restored_mw_gain_pct, 1)}%</div></div>
   <div class="kpi"><div class="v">${fmt(a.n_restored)} → ${fmt(x.n_restored)}</div><div class="k">customers restored of ${fmt(a.n_area)} in the outage area</div></div>
   <div class="kpi"><div class="v">${fmt(a.critical_restored_pct, 1)} → ${fmt(x.critical_restored_pct, 1)} <small>%</small></div><div class="k">critical load restored (random ${pct(r.params.crit_share ?? 0.1, 0)} of customers as proxy)</div></div>
   <div class="kpi"><div class="v">${c.added_without_unit_share === null ? '–' : pct(c.added_without_unit_share, 0)}</div><div class="k">of the added customers have no unit</div></div>
   <div class="kpi"><div class="v">${fmt(a.area_demand_mw)} <small>MW</small></div><div class="k">demand of the outage area</div></div></div>`;
  const keys = [['area_demand_mw', 'Outage-area demand (MW)'], ['restored_mw', 'Restored through ties (MW)'], ['restored_share', 'Restored share of area energy', 'pct'], ['n_restored', 'Customers restored'],
  ['critical_restored_pct', 'Critical load restored (%)'], ['critical_with_backup_pct', 'Critical load served incl. home backup (%)'], ['eens_mwh', 'Energy not served in the window (MWh)'],
  ['home_backup_homes', 'Homes on own unit (not picked up)'], ['home_backup_served_mwh', 'Energy served by home backup (MWh)'], ['eens_after_home_backup_mwh', 'Not served after home backup (MWh)'],
  ['fleet_units', 'Units in the fleet'], ['fleet_units_area', 'Units in the outage area'], ['fleet_units_receiving', 'Units on receiving feeders'], ['support_kw_per_unit', 'Support power per unit (kW)'],
  ['fleet_discharge_mw', 'Mean fleet discharge (MW)'], ['units_export_capped', 'Units with a reduced export cap'], ['n_closed', 'Switches closed'], ['power_flows', 'Candidate plans checked']];
  const tbl = `<table class="data"><tr><th>Quantity</th>${modes.map(m => `<th>${lab[m]}</th>`).join('')}</tr>${keys.map(k => `<tr><td>${k[1]}</td>${modes.map(m => `<td>${k[2] === 'pct' ? pct(M[m][k[0]]) : fmt(M[m][k[0]])}</td>`).join('')}</tr>`).join('')}</table>`;
  el.innerHTML = `<div class="panel"><h2 style="margin-top:0">${esc(meta?.name || 'Restoration')}</h2><div class="muted">Start ${esc(r.info.start_label)}, ${fmt(r.params.hours)} h window. Outage-area feeders: ${r.info.area_feeders.map(esc).join(', ')}. Receiving feeders: ${r.info.receiving_feeders.map(esc).join(', ')}. ${r.info.ties} external ties. Run time ${fmt(r.seconds, 0)} s.</div>
   ${kp}${x && x.dispatch_used ? `<div class="verdict-ok">Coordinated support uses: <b>${esc(x.dispatch_used)}</b>.${r.info.dispatch_trials ? ' Rules tried: ' + r.info.dispatch_trials.map(t => `${esc(t.rule)} ${fmt(t.restored_mw)} MW`).join(' · ') + '.' : ''}</div>` : ''}
   <div class="split"><div>${tbl}</div><div><div id="rsChart" class="chart"></div></div></div></div>
   <div class="panel"><div class="tabs" id="rsTabs">${modes.map((m, i) => `<a data-m="${m}" class="${i === modes.length - 1 ? 'active' : ''}">${lab[m]}</a>`).join('')}</div><div id="rsMode"></div></div>
   <div class="btns">${meta?.id ? `<button data-export="${meta.id}">Export CSV and JSON</button>` : ''}</div>`;
  const tr = [line(a ? a.time_labels : M[modes[0]].time_labels, M[modes[0]].area_mw_series, 'Outage-area demand', 0, { line: { color: '#6E7889', width: 1.5, dash: 'dot' } })];
  modes.forEach((m, i) => tr.push(line(M[m].time_labels, M[m].restored_mw_series, 'Restored, ' + lab[m], i + 1)));
  if (x) tr.push(line(x.time_labels, x.fleet_mw_series, 'Unit discharge, ' + lab.X2, 4, { line: { color: '#E8AE23', width: 1.5, dash: 'dash' } }));
  plot($('#rsChart'), tr, { yaxis: { title: 'MW', rangemode: 'tozero' }, title: { text: 'Load restored over the window', font: { size: 13 } } });
  const show = m => {
    $$('#rsTabs a').forEach(t => t.classList.toggle('active', t.dataset.m === m)); const v = M[m];
    $('#rsMode').innerHTML = `<div><div><h3>Ties</h3><table class="data"><tr><th>Tie switch</th><th>Receiving feeder</th><th>Sections</th><th>Customers</th></tr>
     ${v.ties.map(t => `<tr><td>${esc(t.sw1)}</td><td>${esc((t.live_feeder || '').split('--').pop())}</td><td>${t.sections}</td><td>${t.customers}</td></tr>`).join('')}</table>
     <h3>Growth log</h3><div class="tablewrap" style="max-height:260px"><table class="data"><tr><th>Round</th><th>Tie</th><th>Added</th><th>Total</th><th class="l">What stopped growth</th></tr>
     ${v.log.map(l => `<tr><td>${l.round}</td><td class="l">${esc(l.tie)}</td><td>${l.added}</td><td>${l.total}</td><td class="l">${esc(l.limit)}</td></tr>`).join('')}</table></div>
     <p class="note">Most frequent limits: ${v.fail_reasons.map(f => esc(f[0]) + ' (' + f[1] + ')').join('; ') || 'none'}.</p></div>
     <div><h3>Map</h3><p class="note">Green: restored through ties. Red: still dead. Blue: receiving feeders. Yellow dotted: normally open ties.</p><div id="rsMap" class="chart" style="height:760px"></div></div></div>`;
    const go_ = async () => { if (!S.map) S.map = await api('map', { case_id: S.case }); drawMap($('#rsMap'), v.map); };
    go_();
  };
  $$('#rsTabs a').forEach(t => t.onclick = () => show(t.dataset.m)); show(modes[modes.length - 1]);
  wireExport(el);
}

/* ------------------------------------------------------------------ bottleneck relief */
function buildRelief() {
  const el = $('#page-relief'); const d = S.defaults; const r = d.relief || {};
  el.innerHTML = `<h1>Bottleneck relief</h1>
  <p class="lead">A line or transformer near its current rating limits how much load a feeder can carry. Units in homes on the feeder can lower the peak current. The run compares fixed schedules with a schedule from a linear program that keeps every phase current of the element at or below the margin times the rating. Every schedule is checked by a three-phase power flow over the day.</p>
  <div class="cols"><div><div class="panel form" id="rlForm">
   ${row('name', 'Run name', '', 'text', { wide: true, ph: 'optional' })}
   ${row('element', 'Element', r.element || '', 'text', { wide: true, list: 'elList', help: r.label ? 'preset: ' + r.label : 'type a line or transformer name, for example Line.xyz' })}
   <datalist id="elList"></datalist>
   ${row('rating_a', 'Rating (A)', r.rating_a || 400)}
   ${row('set_rating', 'Write this rating into the model', false, 'check', { help: 'otherwise the model rating is used for loading %' })}
   ${row('watch_txt', 'Other elements to record (comma separated)', (r.watch || []).slice(1).join(', '), 'text', { wide: true })}
   ${row('feeder', 'Feeder whose homes host units', d.feeders.find(f => r.feeder && f.endsWith(r.feeder)) || d.feeders[0], 'sel', { wide: true, options: d.feeders.map(f => [f, f]) })}
   ${row('share', 'Share of residential homes with a unit', 0.10, 'num', { step: 0.01 })}
   ${row('seed', 'Random seed', 20261103, 'num', { step: 1 })}
   ${row('date', 'Day', dateOfDay(r.day ?? 200), 'date')}
   ${row('margin', 'Margin (share of rating the program aims for)', 0.99, 'num', { step: 0.01 })}
   <div class="row wide"><label>Schedules</label><div class="checks">
    <label><input type="checkbox" data-st="tou_x0" checked>own load 16–21 h</label><label><input type="checkbox" data-st="market_x2" checked>market block 16–20 h</label>
    <label><input type="checkbox" data-st="aware_x0" checked>program, no export</label><label><input type="checkbox" data-st="aware_x2" checked>program, export</label></div></div>
   ${unitFields()}
   <div class="btns"><button class="primary" id="rlRun">Run</button><button id="rlReset">Reset to defaults</button><button id="rlEl">Load element list</button></div>
   ${sweepBlock('relief', [['share', 'Share of homes'], ['rating_a', 'Rating (A)'], ['unit.E', 'Unit energy (kWh)']])}
   <p class="note">About 1 to 2 minutes on the built-in case (4 days of power flow plus one day per schedule).</p>
  </div></div><div id="rlOut"><div class="empty">Results appear here.</div></div></div>`;
  const f = $('#rlForm'); wireUnit(f);
  $('#rlReset').onclick = () => buildRelief();
  $('#rlEl').onclick = loadElements;
  $('#rlRun').onclick = () => runAnalysis('relief', reliefParams(), $('#rlOut'));
  $('[data-sweep-run]', f).onclick = () => runSweep('relief', reliefParams(), f, $('#rlOut'));
}
async function loadElements() {
  try {
    let r = await api('elements', { case_id: S.case });
    if (!r.ready) { const j = await waitJob(r.job, 'Reading elements'); r = { elements: j.result }; }
    S.elements = r.elements; $('#elList').innerHTML = r.elements.map(e => `<option value="${esc(e.name)}">${e.normamps} A</option>`).join('');
    toast(`${r.elements.length} elements loaded. Start typing in the Element box.`);
    const inp = $('[data-key=element]'); inp.onchange = () => { const e = S.elements.find(x => x.name.toLowerCase() === inp.value.toLowerCase()); if (e && e.normamps) $('[data-key=rating_a]').value = e.normamps; };
  } catch (e) { toast(esc(e.message)); }
}
function reliefParams() {
  const f = $('#rlForm'); const v = readForm(f);
  return { element: v.element, rating_a: v.rating_a, set_rating: v.set_rating, watch: [v.element].concat(v.watch_txt.split(',').map(s => s.trim()).filter(Boolean)),
    feeder: v.feeder, share: v.share, seed: v.seed, day: dayOfDate(v.date), margin: v.margin, unit: readUnit(),
    strategies: $$('[data-st]', f).filter(c => c.checked).map(c => c.dataset.st), _name: v.name };
}
function renderRelief(el, r, meta) {
  const st = r.strategies; const names = { none: 'No units', tou_x0: 'Own load 16–21 h', market_x2: 'Market block 16–20 h', aware_x0: 'Program, no export', aware_x2: 'Program, export' };
  const ks = Object.keys(st);
  const keys = [['max_loading_pct', 'Highest loading (%)'], ['max_amps', 'Highest current (A)'], ['minutes_over_100', 'Minutes above 100%'], ['overload_amp_h', 'Overload (A·h)'], ['peak_mw', 'Peak power (MW)'],
  ['fleet_discharge_mwh', 'Unit discharge (MWh)'], ['vmin', 'Lowest voltage (pu)'], ['vmax', 'Highest voltage (pu)'], ['other_mv_max_pct', 'Highest other MV loading (%)'], ['lv_max_pct', 'Highest LV loading (%)']];
  el.innerHTML = `<div class="panel"><h2 style="margin-top:0">${esc(meta?.name || 'Bottleneck relief')}</h2><div class="muted">${esc(r.params.element)} rated ${fmt(r.info.rated_amps)} A, ${esc(r.info.day_label)}. ${r.info.units} units on ${esc(r.info.feeder)} (${pct(r.info.share, 0)} of homes), ${fmt(r.info.p4h_mw)} MW sustained discharge. Run time ${fmt(r.seconds, 0)} s.</div>
   <div class="kpis"><div class="kpi"><div class="v">${fmt(st.none.max_loading_pct, 1)}%</div><div class="k">highest loading without units</div></div>
   ${ks.filter(k => k !== 'none').map(k => `<div class="kpi"><div class="v">${fmt(st[k].max_loading_pct, 1)}%</div><div class="k">${names[k]}, ${st[k].minutes_over_100} min above 100%</div></div>`).join('')}</div>
   <table class="data"><tr><th>Quantity</th>${ks.map(k => `<th>${names[k]}</th>`).join('')}</tr>${keys.map(k => `<tr><td>${k[1]}</td>${ks.map(s => `<td>${fmt(st[s][k[0]], 3)}</td>`).join('')}</tr>`).join('')}</table>
   <div class="split" style="margin-top:12px"><div id="rlC1" class="chart"></div><div id="rlC2" class="chart"></div></div></div>
   <div class="btns">${meta?.id ? `<button data-export="${meta.id}">Export CSV and JSON</button>` : ''}</div>`;
  const h = r.info.hours;
  plot($('#rlC1'), ks.map((k, i) => line(h, st[k].loading_pct, names[k], i)).concat([line([0, 24], [100, 100], 'Rating', 7, { line: { color: '#BE3C30', width: 1.2, dash: 'dot' } })]),
    { xaxis: { title: 'Local hour', range: [0, 24], dtick: 3 }, yaxis: { title: 'Loading (%)' }, title: { text: 'Element loading', font: { size: 13 } } });
  plot($('#rlC2'), ks.filter(k => st[k].fleet_net_mw).map((k, i) => line(h, st[k].fleet_net_mw, names[k], i + 1)),
    { xaxis: { title: 'Local hour', range: [0, 24], dtick: 3 }, yaxis: { title: 'MW (+ charge, − discharge)' }, title: { text: 'Net unit power', font: { size: 13 } } });
  wireExport(el);
}

/* ------------------------------------------------------------------ home backup */
function buildRide() {
  const el = $('#page-ride'); const d = S.defaults; const ev = d.events.find(e => /Mission/.test(e.label)) || d.events[0] || { day: 0, hour: 12 };
  const fleets = [['share', 'Share of residential homes on every feeder'], ['all_hostable', 'Every home that can host a unit']].concat(Object.entries(d.fleets).map(([k, v]) => ['case:' + k, v]));
  const cv = d.curve || { hours: [0, 24], share_out: [1, 0] };
  el.innerHTML = `<h1>Home backup during a long outage</h1>
  <p class="lead">Each home with a unit runs on its own stored energy until the energy above the floor is used up. The result is the share of homes still powered after a given number of hours, and the share of outage hours avoided when outage durations follow an event restoration curve.</p>
  <div class="cols"><div><div class="panel form" id="rdForm">
   ${row('name', 'Run name', '', 'text', { wide: true, ph: 'optional' })}
   ${row('date', 'Outage start date', dateOfDay(ev.day), 'date')}${row('hour', 'Local hour', ev.hour, 'num', { step: 0.25 })}
   ${row('duration_h', 'Outage duration (h)', 63.45, 'num', { step: 0.25 })}
   ${row('fleetkind', 'Homes with a unit', Object.keys(d.fleets).length ? 'case:' + Object.keys(d.fleets)[0] : 'share', 'sel', { wide: true, options: fleets })}
   <div id="rdShare">${row('fleet.share', 'Share of residential homes', 0.10, 'num', { step: 0.01 })}${row('fleet.seed', 'Random seed', 20261103, 'num', { step: 1 })}</div>
   <div class="row wide"><label>Feeders in the outage <small>none ticked means all feeders</small></label><div class="checks" id="rdFeeders">${d.feeders.map(f => `<label><input type="checkbox" value="${esc(f)}" ${/hs1_/.test(f) ? 'checked' : ''}>${esc(f.split('--').pop())}</label>`).join('')}</div></div>
   ${row('soc', 'State of charge at the start', 'fixed', 'sel', { wide: true, options: [['fixed', 'Same value for every home'], ['pool', 'Spread from the market dispatch (December Saturdays 13:00)']] })}
   ${row('soc0', 'State of charge (fixed)', 0.95, 'num', { step: 0.01 })}
   ${row('floor', 'Discharge floor in backup mode', 0.05, 'num', { step: 0.01 })}
   ${row('lf', 'Share of home load kept (comma separated)', '1, 0.5', 'text')}
   ${row('cmp', 'Compare with battery sizes (kWh)', '13.5', 'text')}
   ${row('marks', 'Report hours (comma separated)', '13, 24', 'text')}
   <details><summary>Event restoration curve</summary><p class="note">Share of affected customers still out at each hour. ${esc(cv.label || '')}</p>
    <table class="data edit" id="rdCurve"><tr><th>Hours</th><th>Share still out</th></tr>${cv.hours.map((h, i) => `<tr><td><input value="${h}"></td><td><input value="${cv.share_out[i]}"></td></tr>`).join('')}</table>
    <div class="btns"><button class="small" id="rdAddRow">Add row</button></div></details>
   ${unitFields()}
   <div class="btns"><button class="primary" id="rdRun">Run</button><button id="rdReset">Reset to defaults</button></div>
   ${sweepBlock('ride', [['duration_h', 'Outage duration (h)'], ['floor', 'Discharge floor'], ['soc0', 'State of charge'], ['unit.E', 'Unit energy (kWh)']])}
  </div></div><div id="rdOut"><div class="empty">Results appear here.</div></div></div>`;
  const f = $('#rdForm'); wireUnit(f);
  const fk = $('[data-key=fleetkind]', f); const sync = () => { $('#rdShare').style.display = fk.value === 'share' ? '' : 'none'; $('#rdShare').classList.toggle('off', fk.value !== 'share'); }; fk.onchange = sync; sync();
  $('#rdAddRow').onclick = e => { e.preventDefault(); $('#rdCurve').insertAdjacentHTML('beforeend', '<tr><td><input value=""></td><td><input value=""></td></tr>'); };
  $('#rdReset').onclick = () => buildRide();
  $('#rdRun').onclick = () => runAnalysis('ride', rideParams(), $('#rdOut'));
  $('[data-sweep-run]', f).onclick = () => runSweep('ride', rideParams(), f, $('#rdOut'));
}
function rideParams() {
  const f = $('#rdForm'); const v = readForm(f); const nums = s => String(s).split(/[,\s]+/).filter(Boolean).map(Number);
  const rows = $$('#rdCurve tr', f).slice(1).map(tr => $$('input', tr).map(i => i.value.trim())).filter(r => r[0] !== '' && r[1] !== '');
  const p = { day: dayOfDate(v.date), hour: v.hour, duration_h: v.duration_h, soc: v.soc, soc0: v.soc0, floor: v.floor, load_fractions: nums(v.lf), compare_kwh: nums(v.cmp), marks_h: nums(v.marks), unit: readUnit(),
    feeders: $$('#rdFeeders input', f).filter(c => c.checked).map(c => c.value), curve: { hours: rows.map(r => +r[0]), share_out: rows.map(r => +r[1]) }, _name: v.name };
  p.fleet = v.fleetkind === 'share' ? { kind: 'share', share: v.fleet.share, seed: v.fleet.seed } : v.fleetkind === 'all_hostable' ? { kind: 'all_hostable' } : { kind: 'case', name: v.fleetkind.slice(5) };
  return p;
}
function renderRide(el, r, meta) {
  const I = r.info; const c0 = r.cases[0]; const mk = I.marks_h;
  el.innerHTML = `<div class="panel"><h2 style="margin-top:0">${esc(meta?.name || 'Home backup')}</h2><div class="muted">${I.homes} homes, outage from ${esc(I.start_label)} for ${fmt(I.duration_h)} h. Mean home load ${fmt(I.mean_load_kw, 2)} kW. Floor ${pct(I.floor, 0)}. Starting state of charge: mean ${fmt(I.soc_mean, 3)}, 10th percentile ${fmt(I.soc_p10, 3)}. Expected outage duration from the curve ${fmt(I.expected_outage_h)} h.</div>
   <div class="kpis">${mk.map(m => `<div class="kpi"><div class="v">${pct(c0['through_' + m + 'h'], 0)}</div><div class="k">of homes powered at ${m} h (${esc(c0.label)})</div></div>`).join('')}
    <div class="kpi"><div class="v">${pct(c0.through_end, 0)}</div><div class="k">powered for the whole ${fmt(I.duration_h)} h</div></div>
    <div class="kpi"><div class="v">${pct(c0.outage_hours_avoided_share, 0)}</div><div class="k">of outage hours avoided (weighted by the curve)</div></div></div>
   <table class="data"><tr><th>Case</th>${mk.map(m => `<th>Powered at ${m} h</th>`).join('')}<th>Whole outage</th><th>Hours p10 / p50 / p90</th><th>Outage hours avoided</th></tr>
   ${r.cases.map(c => `<tr><td>${esc(c.label)}</td>${mk.map(m => `<td>${pct(c['through_' + m + 'h'], 1)}</td>`).join('')}<td>${pct(c.through_end, 1)}</td><td>${c.hours_p10_50_90.join(' / ')}</td><td>${pct(c.outage_hours_avoided_share, 1)}</td></tr>`).join('')}</table>
   <div class="split" style="margin-top:12px"><div id="rdC1" class="chart"></div><div id="rdC2" class="chart"></div></div></div>
   <div class="btns">${meta?.id ? `<button data-export="${meta.id}">Export CSV and JSON</button>` : ''}</div>`;
  plot($('#rdC1'), r.cases.map((c, i) => line(I.grid_h, c.powered_share_curve, c.label, i)), { xaxis: { title: 'Hours from the start of the outage' }, yaxis: { title: 'Share of homes powered', range: [0, 1.02], tickformat: '.0%' }, title: { text: 'Homes still powered', font: { size: 13 } } });
  plot($('#rdC2'), [line(I.curve.hours, I.curve.share_out, 'Share of affected customers still out', 0, { mode: 'lines+markers' })], { xaxis: { title: 'Hours' }, yaxis: { title: 'Share still out', tickformat: '.0%', range: [0, 1.02] }, title: { text: 'Event restoration curve', font: { size: 13 } } });
  wireExport(el);
}

/* ------------------------------------------------------------------ finance */
async function buildFinance(ra = 10.11) {
  const el = $('#page-finance'); el.dataset.built = '1';
  const P = await api('finance_presets', { case_id: S.case, ra_price: ra, p4h: unitP4h() }); const g = P.general;
  el.innerHTML = `<h1>Revenue and payback per unit</h1>
  <p class="lead">Annual cash flow per unit: market revenue (resource adequacy, ancillary services, emergency load reduction) less the scheduling-coordinator fee and reserve, plus energy arbitrage and bill savings, less O&amp;M and the host payment. Every input can be changed. Arbitrage, ancillary-service and bill-saving values of the built-in case come from the validated dispatch runs.</p>
  <div class="cols"><div><div class="panel form" id="fnForm">
   ${row('ra', 'RA price preset (USD/kW-month)', ra, 'sel', { wide: true, num: true, options: [[10.11, '10.11 (2026 benchmark)'], [26.26, '26.26 (2024 benchmark)']] })}
   ${row('general.cost', 'Installed cost per unit (USD)', g.cost)}${row('general.itc', 'Investment tax credit (share)', g.itc)}
   ${row('general.om_rate', 'O&M per year (share of cost)', g.om_rate)}${row('general.host', 'Host payment (USD per year)', g.host)}
   ${row('general.sc', 'Scheduling-coordinator fee (share of market revenue)', g.sc)}${row('general.reserve', 'Non-availability reserve (share)', g.reserve)}
   ${row('general.rate', 'Discount rate', g.rate)}${row('general.years', 'Horizon (years)', g.years)}
   ${row('general.rate2', 'Second NPV: discount rate', g.rate2)}${row('general.years2', 'Second NPV: horizon (years)', g.years2)}
   ${row('general.nodes', 'Fleet size for totals (units)', g.nodes)}
   <div class="btns"><button class="primary" id="fnRun">Calculate</button><button id="fnSave">Save result</button><button id="fnReset">Reset to defaults</button></div>
   <p class="note">Changing the RA preset reloads the scenario table.</p></div></div>
   <div><div class="panel"><h3>Scenarios (editable)</h3><div class="tablewrap" style="max-height:none"><table class="data edit" id="fnTab"><tr><th>Scenario</th><th>Qualifying kW</th><th>RA USD/kW-mo</th><th>AS USD/yr</th><th>ELRP USD/kWh</th><th>ELRP h/yr</th><th>Arbitrage USD/yr</th><th>Bill savings USD/yr</th></tr>
   ${P.scenarios.map(s => `<tr data-key="${s.key}" data-rausd="${s.ra_usd ?? ''}"><td><input class="lbl" value="${esc(s.label)}"></td><td><input value="${+(+s.qc_kw).toFixed(3)}"></td><td><input value="${s.ra_price}"></td><td><input value="${s.as_usd ?? 0}"></td><td><input value="${s.elrp_usd_kwh ?? 0}"></td><td><input value="${s.elrp_hours ?? 0}"></td><td><input value="${s.arb_usd ?? 0}"></td><td><input value="${+(+(s.bill_usd ?? 0)).toFixed(1)}"></td></tr>`).join('')}</table></div>
   <p class="note">First row: RA revenue under current counting rules comes from the reference ledger; edit its RA price to replace it with qualifying kW × price.</p></div>
   <div id="fnOut"></div></div></div>`;
  const f = $('#fnForm');
  $('[data-key=ra]', f).onchange = e => buildFinance(+e.target.value);
  $('#fnReset').onclick = () => buildFinance(10.11);
  $('#fnTab').addEventListener('input', e => { const tr = e.target.closest('tr'); if (tr && e.target.closest('td') === tr.children[2]) tr.dataset.rausd = ''; });
  $('#fnRun').onclick = () => calcFinance(false); $('#fnSave').onclick = () => calcFinance(true);
  calcFinance(false);
}
function unitP4h() { const u = S.unit || {}; return Math.min(u.pinv ?? 24, (u.E ?? 79.8) * ((u.smax ?? .95) - (u.sbk ?? .2)) * (u.eta ?? .96) / (u.hours ?? 4)); }
async function calcFinance(save) {
  const v = readForm($('#fnForm'));
  const sc = $$('#fnTab tr').slice(1).map(tr => { const i = $$('input', tr).map(x => x.value); const s = { key: tr.dataset.key, label: i[0], qc_kw: +i[1], ra_price: +i[2], as_usd: +i[3], elrp_usd_kwh: +i[4], elrp_hours: +i[5], elrp_kw: +i[1], arb_usd: +i[6], bill_usd: +i[7] }; if (tr.dataset.rausd) s.ra_usd = +tr.dataset.rausd; if (s.key && s.key.startsWith('res_e2_as_elrp')) s.elrp_kw = unitP4h(); return s; });
  const r = await api('finance', { case_id: S.case, params: { general: v.general, scenarios: sc }, save, name: save ? `Finance, RA ${v.ra}` : '' });
  renderFinance($('#fnOut'), r); if (save) toast('Saved under Saved results.');
}
function renderFinance(el, r) {
  const yrs = x => x === null ? '–' : fmt(x, 1);
  el.innerHTML = `<div class="panel" style="margin-top:14px"><h3>Results per unit</h3><div class="tablewrap" style="max-height:none"><table class="data"><tr><th>Scenario</th><th>Market gross</th><th>Net cash flow / yr</th><th>Simple payback</th><th>with ITC</th><th>Discounted payback with ITC</th><th>NPV</th><th>NPV with ITC</th><th>Second NPV with ITC</th><th>Break-even RA price</th><th>with ITC</th><th>Fleet cash flow (M USD/yr)</th></tr>
  ${r.rows.map(x => `<tr><td>${esc(x.label)}</td><td>${fmt(x.market_gross, 0)}</td><td>${fmt(x.cfads, 0)}</td><td>${yrs(x.simple_payback)}</td><td>${yrs(x.simple_payback_itc)}</td><td>${x.disc_payback_itc ?? 'beyond horizon'}</td><td>${fmt(x.npv, 0)}</td><td>${fmt(x.npv_itc, 0)}</td><td>${fmt(x.npv2_itc, 0)}</td><td>${fmt(x.breakeven_ra)}</td><td>${fmt(x.breakeven_ra_itc)}</td><td>${fmt(x.fleet_cfads_musd, 1)}</td></tr>`).join('')}</table></div>
  <p class="note">Payback in years. Break-even RA price: the price at which the NPV over the horizon is zero. Fleet cash flow uses the fleet size above.</p>
  <div id="fnChart" class="chart"></div></div>`;
  const sw = r.sweep; const keys = Object.keys(sw.simple_payback_itc); const lab = Object.fromEntries(r.rows.map(x => [x.key, x.label]));
  plot($('#fnChart'), keys.map((k, i) => line(sw.ra_price, sw.simple_payback_itc[k].map(v => v === null || v > 40 ? null : v), lab[k] || k, i)),
    { xaxis: { title: 'RA price (USD/kW-month)' }, yaxis: { title: 'Simple payback with ITC (years)', range: [0, 30] }, title: { text: 'Payback against RA price', font: { size: 13 } }, legend: { orientation: 'v', x: 1.02, y: 1 }, margin: { r: 260 } });
}

/* ------------------------------------------------------------------ running */
const RENDER = { restoration: renderRestoration, relief: renderRelief, ride: renderRide };
const LABEL = { restoration: 'Restoration', relief: 'Bottleneck relief', ride: 'Home backup', finance: 'Revenue and payback' };
async function runAnalysis(kind, params, out) {
  const name = params._name || ''; delete params._name;
  try {
    out.innerHTML = '<div class="empty">Running… progress is shown at the bottom of the window.</div>';
    const j = await waitJob(await api('run', { kind, case_id: S.case, params, name }), LABEL[kind]);
    const r = await api('run_get', { run_id: j.run_id }); RENDER[kind](out, r.result, r.meta);
  } catch (e) { out.innerHTML = `<div class="panel"><p class="err">${esc(e.message)}</p></div>`; }
}
async function runSweep(kind, params, form, out) {
  const path = $('[data-sweep-path]', form).value; const vals = $('[data-sweep-values]', form).value.split(/[,\s]+/).filter(Boolean).map(Number);
  if (!vals.length) { toast('Enter the values to sweep.'); return; }
  const name = params._name || LABEL[kind]; delete params._name;
  const sw = await api('sweep', { kind, case_id: S.case, params, path, values: vals, name });
  const poll = async () => {
    const s = await api('sweep_status', { sweep_id: sw.id }); renderSweep(out, s);
    const busy = s.items.some(i => i.state === 'queued' || i.state === 'running');
    const cur = s.items.find(i => i.state === 'running'); const bar = $('#jobbar');
    if (busy) { bar.classList.remove('hidden'); const done = s.items.filter(i => i.state === 'done').length; $('#jobtext').textContent = `Sweep ${done}/${s.items.length}: ${cur ? cur.message : 'waiting'}`; $('#jobfill').style.width = (100 * (done + (cur ? cur.progress : 0)) / s.items.length) + '%'; $('#jobcancel').onclick = async () => { for (const j of s.jobs) await api('cancel', { job_id: j }); }; setTimeout(poll, 1500); }
    else bar.classList.add('hidden');
  };
  poll();
}
function renderSweep(out, s) {
  const keys = [...new Set(s.items.flatMap(i => i.summary ? Object.keys(i.summary).filter(k => typeof i.summary[k] === 'number') : []))];
  out.innerHTML = `<div class="panel"><h2 style="margin-top:0">Sweep: ${esc(s.path)}</h2>
   <table class="data"><tr><th>${esc(s.path)}</th><th>State</th>${keys.map(k => `<th>${esc(k)}</th>`).join('')}</tr>
   ${s.items.map(i => `<tr><td>${i.value}</td><td>${i.state === 'error' ? `<span class="err">${esc(i.error)}</span>` : i.state}</td>${keys.map(k => `<td>${i.summary ? fmt(i.summary[k], 3) : ''}</td>`).join('')}</tr>`).join('')}</table>
   ${keys.length ? `<div class="row" style="margin-top:10px;max-width:420px"><label>Chart</label><select id="swKey">${keys.map(k => `<option>${esc(k)}</option>`).join('')}</select></div><div id="swChart" class="chart"></div>` : ''}</div>`;
  if (keys.length) {
    const draw = () => { const k = $('#swKey').value; const it = s.items.filter(i => i.summary); plot($('#swChart'), [line(it.map(i => i.value), it.map(i => i.summary[k]), k, 1, { mode: 'lines+markers' })], { xaxis: { title: s.path }, yaxis: { title: k } }); };
    const sel = $('#swKey'); const pref = keys.find(k => /X2_restored_mw|aware_x2_max_pct|through_24h/.test(k)); if (pref) sel.value = pref; sel.onchange = draw; draw();
  }
}
function wireExport(el) {
  $$('[data-export]', el).forEach(b => b.onclick = async () => { const r = await api('export', { run_id: b.dataset.export }); toast(`Saved to ${esc(r.folder)} <button class="small" id="openF">Open folder</button>`, 8000); $('#openF').onclick = () => api('open_folder', { path: r.folder }); });
}

/* ------------------------------------------------------------------ saved results */
async function loadResults() {
  const el = $('#page-results'); const runs = await api('runs');
  el.innerHTML = `<h1>Saved results</h1><p class="lead">Every finished run is saved. Open a run to see it in full, tick two or more runs of the same kind to compare them, or export a run as CSV and JSON files.</p>
  ${runs.length ? `<div class="btns" style="margin-bottom:10px"><button id="cmpBtn">Compare ticked runs</button></div>
  <div class="tablewrap" style="max-height:480px"><table class="data"><tr><th></th><th class="l">Name</th><th class="l">Kind</th><th class="l">Case</th><th class="l">Saved</th><th class="l">Key numbers</th><th></th></tr>
  ${runs.map(m => `<tr><td><input type="checkbox" data-cmp="${m.id}" data-kind="${m.kind}"></td><td class="l">${esc(m.name)}</td><td class="l">${LABEL[m.kind] || m.kind}</td><td class="l">${esc(m.case)}</td><td class="l">${new Date(m.created * 1000).toLocaleString()}</td>
   <td class="l" style="white-space:normal;max-width:420px">${Object.entries(m.summary || {}).slice(0, 6).map(([k, v]) => `${esc(k)} ${fmt(v)}`).join(' · ')}</td>
   <td><button class="small" data-open="${m.id}">Open</button> <button class="small" data-exp="${m.id}">Export</button> <button class="small" data-ren="${m.id}">Rename</button> <button class="small" data-del="${m.id}">Delete</button></td></tr>`).join('')}</table></div>` : '<div class="empty">No saved runs yet.</div>'}
  <div id="resOut" style="margin-top:16px"></div>`;
  $$('[data-open]', el).forEach(b => b.onclick = async () => { const r = await api('run_get', { run_id: b.dataset.open }); const k = r.meta.kind; const o = $('#resOut');
    if (k === 'finance') renderFinance(o, r.result); else RENDER[k](o, r.result, r.meta); o.scrollIntoView({ behavior: 'smooth' }); });
  $$('[data-exp]', el).forEach(b => b.onclick = async () => { const r = await api('export', { run_id: b.dataset.exp }); toast(`Saved to ${esc(r.folder)} <button class="small" id="openF">Open folder</button>`, 8000); $('#openF').onclick = () => api('open_folder', { path: r.folder }); });
  $$('[data-del]', el).forEach(b => b.onclick = async () => { if (confirm('Delete this saved run?')) { await api('run_delete', { run_id: b.dataset.del }); loadResults(); } });
  $$('[data-ren]', el).forEach(b => b.onclick = async () => { const n = prompt('New name'); if (n) { await api('run_rename', { run_id: b.dataset.ren, name: n }); loadResults(); } });
  const cb = $('#cmpBtn'); if (cb) cb.onclick = compareRuns;
}
async function compareRuns() {
  const ids = $$('[data-cmp]').filter(c => c.checked); if (ids.length < 2) { toast('Tick at least two runs.'); return; }
  const kinds = new Set(ids.map(c => c.dataset.kind)); if (kinds.size > 1) { toast('Compare runs of the same kind.'); return; }
  const kind = [...kinds][0]; const rs = await Promise.all(ids.map(c => api('run_get', { run_id: c.dataset.cmp })));
  const o = $('#resOut'); const keys = [...new Set(rs.flatMap(r => Object.keys(r.meta.summary || {})))];
  o.innerHTML = `<div class="panel"><h2 style="margin-top:0">Comparison</h2><div class="tablewrap" style="max-height:none"><table class="data"><tr><th>Quantity</th>${rs.map(r => `<th>${esc(r.meta.name)}</th>`).join('')}</tr>
   ${keys.map(k => `<tr><td>${esc(k)}</td>${rs.map(r => `<td>${fmt((r.meta.summary || {})[k], 3)}</td>`).join('')}</tr>`).join('')}</table></div><div id="cmpChart" class="chart"></div>
   <h3>Inputs that differ</h3><div id="cmpDiff"></div></div>`;
  const tr = [];
  if (kind === 'restoration') rs.forEach((r, i) => { const m = r.result.modes.X2 || Object.values(r.result.modes).pop(); tr.push(line(m.time_labels.map((_, j) => j * 0.25 * (r.result.params.step || 1)), m.restored_mw_series, r.meta.name, i)); });
  if (kind === 'relief') rs.forEach((r, i) => { const s = r.result.strategies; const k = s.aware_x2 ? 'aware_x2' : Object.keys(s).pop(); tr.push(line(r.result.info.hours, s[k].loading_pct, r.meta.name + ' (' + k + ')', i)); });
  if (kind === 'ride') rs.forEach((r, i) => tr.push(line(r.result.info.grid_h, r.result.cases[0].powered_share_curve, r.meta.name, i)));
  if (kind === 'finance') rs.forEach((r, i) => tr.push({ x: r.result.rows.map(x => x.label), y: r.result.rows.map(x => x.simple_payback_itc), type: 'bar', name: r.meta.name, marker: { color: COLORS[i % 8] } }));
  if (tr.length) plot($('#cmpChart'), tr, { xaxis: { title: kind === 'restoration' ? 'Hours into the outage' : kind === 'relief' ? 'Local hour' : kind === 'ride' ? 'Hours' : '' }, yaxis: { title: kind === 'restoration' ? 'Restored MW (coordinated support)' : kind === 'relief' ? 'Loading (%)' : kind === 'ride' ? 'Share of homes powered' : 'Payback with ITC (years)' } });
  const flat = (o, p = '', out = {}) => { for (const [k, v] of Object.entries(o || {})) { if (v && typeof v === 'object' && !Array.isArray(v)) flat(v, p + k + '.', out); else out[p + k] = JSON.stringify(v); } return out; };
  const F = rs.map(r => flat(r.result.params)); const all = [...new Set(F.flatMap(Object.keys))].filter(k => new Set(F.map(f => f[k])).size > 1);
  $('#cmpDiff').innerHTML = all.length ? `<table class="data"><tr><th>Input</th>${rs.map(r => `<th>${esc(r.meta.name)}</th>`).join('')}</tr>${all.map(k => `<tr><td>${esc(k)}</td>${F.map(f => `<td>${esc(f[k] ?? '')}</td>`).join('')}</tr>`).join('')}</table>` : '<p class="note">Same inputs.</p>';
}

/* ------------------------------------------------------------------ about */
async function buildAbout() {
  const v = await api('version');
  $('#page-about').innerHTML = `<h1>About</h1><div class="panel" style="max-width:900px">
   <p><b>Customer Storage Grid Analyzer</b> version ${esc(v.version)}. Restoration, relief and home backup with customer storage in distribution grids.</p>
   <p>Author: Dr. Francis Yunhe Hou, Bradley Department of Electrical and Computer Engineering, Virginia Tech.<br>
   Contact: fyhou@vt.edu, yunhe.hou@gmail.com<br>Web: https://ece.vt.edu/people/profile/francis-hou.html, https://francisyhou.github.io</p>
   <p>Engines: OpenDSS (unbalanced three-phase power flow, through OpenDSSDirect.py), HiGHS (linear programs, through SciPy), networkx, Plotly.
   Built-in data: NREL SMART-DS v1.0, San Francisco region P1U, 2017.</p>
   <p class="note">Portions of this software were developed with the assistance of an AI-based programming tool (Anthropic Claude). All AI-generated code has been reviewed and tested against the validation results.</p>
   <p class="note">Data folder: ${esc(v.data_dir)}</p>
   <p class="note">&copy; 2026 Dr. Francis Yunhe Hou. Customer Storage Grid Analyzer is a trademark of Francis Yunhe Hou. Free for noncommercial use under the PolyForm Strict License 1.0.0. Commercial use requires a written license from the author.</p></div>`;
}

/* ------------------------------------------------------------------ start */
(async function init() {
  const v = await api('version'); $$('.ver').forEach(x => x.textContent = v.version);
  const cl = await api('cases'); $('#caseSel').innerHTML = cl.map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join('');
  $('#caseSel').onchange = e => selectCase(e.target.value);
  const cases = await api('cases');
  await buildCase();
  if (cases.length) await selectCase(cases[0].id);
})().catch(e => toast('Start-up error: ' + esc(e.message), 15000));
