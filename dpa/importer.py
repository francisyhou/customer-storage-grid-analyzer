"""Import an OpenDSS network as a new case.
1. Copy the model folder into the user case folder and compile the master file in OpenDSS.
2. One customer per enabled Load: bus, kW, kvar, kV, phases, load shape.
3. Profiles: the yearly (or daily) load shapes of the model, or a CSV file whose columns are load names or load-shape
   names. Values are multipliers of the load kW. Converted to 15-minute steps over 365 days (35,040 steps).
4. Service transformers: transformers with a winding at or below 1 kV. Each customer is assigned to the service
   transformer whose low-voltage network contains its bus.
5. Substation transformers: a winding at or above 25 kV and another between 1 and 35 kV. Each one gives an outage option
   (transformer disabled). Customers are grouped by the substation transformer that feeds them ("feeder").
6. Hosting limits per service transformer for the default unit.
The model needs normally open tie switches (Line ... switch=yes enabled=no) for restoration through ties."""
import os, re, json, shutil, time, collections, numpy as np, networkx as nx
import opendssdirect as dss
from . import paths, hosting, unit as U

NPTS = 35040


def _b(s): return s.split('.')[0].lower()


def _to15(v, interval_h):
    """resample a series with step interval_h (hours) to 15 minutes over one year"""
    v = np.asarray(v, float)
    if v.size == 0: return np.ones(NPTS)
    if abs(interval_h - 0.25) < 1e-9: out = v
    elif interval_h > 0.25:
        r = interval_h / 0.25
        if abs(r - round(r)) > 1e-6: raise ValueError(f'unsupported profile interval {interval_h} h')
        out = np.repeat(v, int(round(r)))
    else:
        r = 0.25 / interval_h
        if abs(r - round(r)) > 1e-6: raise ValueError(f'unsupported profile interval {interval_h} h')
        r = int(round(r)); n = v.size // r * r; out = v[:n].reshape(-1, r).mean(1)
    if out.size < NPTS: out = np.tile(out, int(np.ceil(NPTS / out.size)))
    return out[:NPTS]


def _slug(s): return re.sub(r'[^a-z0-9]+', '_', s.lower()).strip('_')[:40] or 'case'


def import_case(p, progress=lambda f, m: None):
    name = p['name'].strip(); folder = os.path.expanduser(p['folder'].strip()); master = p.get('master', 'Master.dss').strip()
    if not os.path.isdir(folder): raise ValueError(f'folder not found: {folder}')
    if not os.path.exists(os.path.join(folder, master)): raise ValueError(f'master file not found in the folder: {master}')
    cid = _slug(name) + '_' + time.strftime('%m%d%H%M')
    dest = os.path.join(paths.USER_CASES, cid); od = os.path.join(dest, 'opendss')
    progress(0.02, 'Copying the model')
    shutil.copytree(folder, od)
    try:
        return _import(p, name, cid, dest, od, master, progress)
    except Exception:
        shutil.rmtree(dest, ignore_errors=True); raise


def _import(p, name, cid, dest, od, master, progress):
    progress(0.05, 'Compiling the model in OpenDSS')
    os.chdir(od); dss.Text.Command('Clear'); dss.Text.Command(f'Compile "{master}"')
    if dss.Circuit.NumBuses() == 0: raise ValueError('the model compiled to an empty circuit: ' + dss.Text.Result())
    # loads
    loads = []; i = dss.Loads.First()
    while i:
        nm = dss.Loads.Name(); dss.Circuit.SetActiveElement('Load.' + nm)
        if dss.CktElement.Enabled():
            loads.append(dict(name=nm, bus=_b(dss.CktElement.BusNames()[0]), kw=dss.Loads.kW(), kvar=dss.Loads.kvar(), kv=dss.Loads.kV(),
                              phases=dss.CktElement.NumPhases(), yearly=dss.Loads.Yearly(), daily=dss.Loads.Daily()))
        i = dss.Loads.Next()
    if not loads: raise ValueError('no loads in the model')
    progress(0.15, f'{len(loads)} loads; reading profiles')
    # profiles
    shapes = {}
    def shape_series(sn):
        if sn in shapes: return shapes[sn]
        dss.LoadShape.Name(sn)
        if dss.LoadShape.Name().lower() != sn.lower(): shapes[sn] = None; return None
        iv = dss.LoadShape.HrInterval()
        if not iv: iv = dss.LoadShape.MinInterval() / 60 if dss.LoadShape.MinInterval() else 0
        if not iv: raise ValueError(f'load shape {sn} has no fixed interval (time arrays are not supported)')
        pm = np.array(dss.LoadShape.PMult()); qm = np.array(dss.LoadShape.QMult())
        if qm.size != pm.size or not np.any(qm): qm = pm
        shapes[sn] = (_to15(pm, iv), _to15(qm, iv), bool(dss.LoadShape.UseActual())); return shapes[sn]
    csvmap = {}
    if p.get('profiles') == 'csv':
        f = os.path.expanduser(p['csv'])
        if not os.path.exists(f): raise ValueError('CSV file not found: ' + f)
        head = open(f).readline().strip().split(',')
        arr = np.genfromtxt(f, delimiter=',', skip_header=1, dtype=float)
        if arr.ndim == 1: arr = arr[:, None]
        iv = float(p.get('step_min', 15)) / 60
        for j, h in enumerate(head):
            h = h.strip().strip('"').lower()
            if h and h not in ('time', 'timestamp', 'datetime', 'date', 'hour', 'step'):
                col = arr[:, j]; col = col[~np.isnan(col)]; csvmap[h] = _to15(col, iv)
        if not csvmap: raise ValueError('no profile columns in the CSV file')
    rows_p, rows_q, names = [], [], []; key_of = {}; cust = []; group = {}
    for L in loads:
        key = None; actual = False
        if csvmap:
            for k in (L['name'].lower(), (L['yearly'] or '').lower(), (L['daily'] or '').lower()):
                if k in csvmap: key = 'csv:' + k; ser = (csvmap[k], csvmap[k], False); break
        if key is None:
            for sn in (L['yearly'], L['daily']):
                if sn:
                    s = shape_series(sn)
                    if s is not None: key = 'dss:' + sn.lower(); ser = s; break
        if key is None: key = 'flat'; ser = (np.ones(NPTS), np.ones(NPTS), False)
        if key not in key_of:
            j = len(key_of); key_of[key] = (j, ser[2])
            rows_p.append(ser[0].astype(np.float32)); rows_q.append(ser[1].astype(np.float32)); names += [f'dpa_kw_{j}', f'dpa_kvar_{j}']
        j, actual = key_of[key]
        # loads that differ only by a trailing _<digit> on the same bus with the same profile are one customer
        # (for example the two halves of a split-phase home)
        gk = (L['bus'], j, re.sub(r'_\d+$', '', L['name'].lower()))
        if gk in group and not actual:
            c = cust[group[gk]]; c['kw'] += L['kw']; c['kvar'] += L['kvar']; c['loads'].append(L['name']); continue
        group[gk] = len(cust)
        cust.append(dict(id=L['name'], feeder=None, bus=L['bus'], kw=1.0 if actual else L['kw'], kvar=1.0 if actual else L['kvar'],
                         shape=f'dpa_kw_{j}', kv=L['kv'], phases=L['phases'], xf=None, cls=None, loads=[L['name']], _src=L))
    data = np.empty((2 * len(rows_p), NPTS), np.float32)
    data[0::2] = np.array(rows_p); data[1::2] = np.array(rows_q)
    # topology
    progress(0.35, 'Building the network graph')
    G = nx.Graph(); i = dss.Lines.First()
    while i:
        dss.Circuit.SetActiveElement('Line.' + dss.Lines.Name())
        if dss.CktElement.Enabled(): G.add_edge(_b(dss.Lines.Bus1()), _b(dss.Lines.Bus2()))
        i = dss.Lines.Next()
    xf = {}; i = dss.Transformers.First()
    while i:
        nm = dss.Transformers.Name(); dss.Circuit.SetActiveElement('Transformer.' + nm)
        bs = [_b(x) for x in dss.CktElement.BusNames()]; kvs = []
        for w in range(1, dss.Transformers.NumWindings() + 1):
            dss.Transformers.Wdg(w); kvs.append(dss.Transformers.kV())
        dss.Transformers.Wdg(1); kva = dss.Transformers.kVA()
        xf[nm] = dict(buses=bs, kvs=kvs, kva=kva)
        i = dss.Transformers.Next()
    svc = {n: x for n, x in xf.items() if min(x['kvs']) <= 1.0}
    sub = {n: x for n, x in xf.items() if max(x['kvs']) >= 25 and any(1.0 < k <= 35 for k in x['kvs'])}
    for n, x in xf.items():
        if n not in svc and n not in sub:
            for y in x['buses'][1:]: G.add_edge(x['buses'][0], y)
    hv = {x['buses'][0] for x in svc.values()}; bus2xf = {}
    for n, x in svc.items():
        lv = [b for b, k in zip(x['buses'], x['kvs']) if k <= 1.0]; seen = set(lv); st = list(lv)
        while st:
            u = st.pop(); bus2xf.setdefault(u, n)
            for v in (G.neighbors(u) if u in G else []):
                if v not in seen and v not in hv: seen.add(v); st.append(v)
    bus2feeder = {}
    for n, x in sorted(sub.items()):
        lv = [b for b, k in zip(x['buses'], x['kvs']) if 1.0 < k <= 35]; seen = set(lv); st = list(lv)
        while st:
            u = st.pop(); bus2feeder.setdefault(u, n)
            for v in (G.neighbors(u) if u in G else []):
                if v not in seen: seen.add(v); st.append(v)
    rule = p.get('res_rule', 'auto')
    named = any(re.search(r'res|com', (L['name'] + (L['yearly'] or '') + (L['daily'] or '')).lower()) for c in cust for L in [c['_src']])
    for c in cust:
        L = c.pop('_src'); c['xf'] = bus2xf.get(c['bus'])
        mvbus = svc[c['xf']]['buses'][0] if c['xf'] else c['bus']
        c['feeder'] = bus2feeder.get(mvbus) or bus2feeder.get(c['bus']) or 'main'
        has_res = 'res' in L['name'].lower() or 'res' in (L['yearly'] or '').lower() or 'res' in (L['daily'] or '').lower()
        if rule == 'auto' and named: c['cls'] = 'res' if has_res else 'com'
        elif rule == 'name': c['cls'] = 'res' if has_res else 'com'
        elif rule == 'all': c['cls'] = 'res' if L['kv'] < 1.0 else 'com'
        else: c['cls'] = 'res' if has_res or (L['kv'] < 1.0 and L['phases'] <= 2 and L['kw'] <= 25) else 'com'
    xfj = {n: dict(feeder=None, hv=x['buses'][0], lv=sorted(set(x['buses'][1:])), kva=x['kva'], kv_lv=min(x['kvs'])) for n, x in svc.items()}
    for c in cust:
        if c['xf'] and xfj[c['xf']]['feeder'] is None: xfj[c['xf']]['feeder'] = c['feeder']
    progress(0.45, 'Hosting limits per service transformer')
    unit = U.Unit(); mem = collections.defaultdict(list)
    for k, c in enumerate(cust):
        if c['xf']: mem[c['xf']].append(k)
    hr = (np.arange(NPTS) % 96) / 4.0; wch = (hr >= 8) & (hr < 14); wdis = (hr >= 14) & (hr < 19)
    rowsH = []; idx = {n: k for k, n in enumerate(names)}
    for j, (n, ids) in enumerate(mem.items()):
        PL = sum(cust[k]['kw'] * data[idx[cust[k]['shape']]].astype(float) for k in ids)
        QL = sum(cust[k]['kvar'] * data[idx[cust[k]['shape'].replace('_kw_', '_kvar_')]].astype(float) for k in ids)
        S = xfj[n]['kva']
        rowsH.append(dict(xf=n, feeder=xfj[n]['feeder'], kva=S, n_cust=len(ids), n_res=sum(cust[k]['cls'] == 'res' for k in ids),
                          m_ch_slow=hosting._host(PL, QL, S, unit.pch, wch, +1), m_ex_4h=hosting._host(PL, QL, S, unit.p4h, wdis, -1)))
        if j % 50 == 0: progress(0.45 + 0.4 * j / max(len(mem), 1), f'Hosting limits {j}/{len(mem)}')
    # master for the app: the original master without solve/export/plot commands, then the app load shapes
    out = []
    for l in open(os.path.join(od, master)).read().split('\n'):
        s = l.strip().lower()
        if s.startswith(('solve', 'export', 'plot', 'show', 'new monitor', 'new energymeter')): continue
        out.append(l)
    shapes_list = [[f'dpa_shape_{j}', f'dpa_kw_{j}', f'dpa_kvar_{j}', bool(a)] for (j, a) in sorted(key_of.values())]
    assign = [f'Edit Load.{ld} yearly=dpa_shape_{c["shape"].split("_")[-1]}' for c in cust for ld in c['loads']]
    open(os.path.join(od, 'LoadAssign_dpa.dss'), 'w').write('\n'.join(assign) + '\n')
    out += ['Redirect LoadShapes_dpa.dss', 'Redirect LoadAssign_dpa.dss']
    open(os.path.join(od, 'Master_dpa.dss'), 'w').write('\n'.join(out) + '\n')
    progress(0.9, 'Writing the case')
    np.savez_compressed(os.path.join(dest, 'profiles.npz'), data=data, names=np.array(names))
    json.dump(dict(cust=cust, xf=xfj, rows=rowsH), open(os.path.join(dest, 'topology.json'), 'w'))
    feeders = sorted({c['feeder'] for c in cust})
    # outage of a substation transformer: open every line at its low-voltage terminal (the transformer stays in the
    # model, so its terminal bus is not left floating); a transformer with no such line is disabled instead
    lv_lines = collections.defaultdict(list); i = dss.Lines.First()
    while i:
        nm = dss.Lines.Name(); dss.Circuit.SetActiveElement('Line.' + nm)
        if dss.CktElement.Enabled():
            for bb in (_b(dss.Lines.Bus1()), _b(dss.Lines.Bus2())): lv_lines[bb].append(nm)
        i = dss.Lines.Next()
    outages = []
    for j, n in enumerate(sorted(sub)):
        lvb = [bb for bb, k in zip(sub[n]['buses'], sub[n]['kvs']) if 1.0 < k <= 35]
        ls = sorted({l for bb in lvb for l in lv_lines.get(bb, [])})
        cmds = [f'Edit Line.{l} enabled=no' for l in ls] or [f'Edit Transformer.{n} enabled=no']
        outages.append(dict(id=f'sub{j}', label=f'Substation transformer {n} lost ({sum(1 for c in cust if c["feeder"] == n)} customers)', cmds=cmds))
    ntie = sum(1 for f in _line_files(od) for l in open(f) if l.lower().startswith('new line') and re.search(r'enabled=(n|false)', l, re.I))
    meta = dict(id=cid, name=name, builtin=False, opendss='opendss', master='Master_dpa.dss', shapes_file='LoadShapes_dpa.dss', shapes=shapes_list,
                profiles='profiles.npz', npts=NPTS, dt_h=0.25, year=int(p.get('year', 2017)), dst_days=None,
                description=f'Imported from {p["folder"]} ({master}). {len(cust)} loads, {len(svc)} service transformers, {len(sub)} substation transformers, '
                            f'{ntie} normally open lines. Profiles: {"CSV " + os.path.basename(p["csv"]) if csvmap else "OpenDSS load shapes"}.',
                substations={n: [n] for n in sorted(sub)}, outages=outages, events=[], fleets={}, relief=None,
                restoration_curve=dict(label='PG&E San Francisco outage of 20 to 23 Dec 2025 (public milestones)',
                                       hours=[0, 2.5, 7.7, 8.5, 10.0, 13.0, 18.0, 25.0, 52.0, 63.45],
                                       share_out=[1.0, 1.0, 0.754, 0.25, 0.27, 0.20, 0.154, 0.123, 0.029, 0.0]),
                critical=dict(share=0.10, seed=10), feeders=feeders)
    json.dump(meta, open(os.path.join(dest, 'case.json'), 'w'), indent=1)
    progress(1.0, 'Imported')
    return dict(id=cid, name=name, customers=len(cust), service_transformers=len(svc), substations=len(sub), normally_open_lines=ntie,
                residential=sum(c['cls'] == 'res' for c in cust), profiles=len(rows_p))


def _line_files(od):
    import glob
    return glob.glob(od + '/**/*.dss', recursive=True)
