"""Substation-outage restoration with customer storage support. The tie-breaking order is fixed, so the built-in case
reproduces the reference results.

Physical setting. A substation (or several) is lost. Its feeders go dead. Normally open tie switches connect dead
sections to neighbouring live feeders. Closing ties and section switches picks up dead sections through the neighbours,
up to the point where a line, transformer or voltage limit of the neighbour network is reached. Customer units on the
receiving feeders and on picked-up sections can discharge, which lowers the net load the neighbour network carries, so
more sections can be picked up.

Method. Switch-section graph: buses joined by closed non-switch lines and transformers form one section; switch lines
are edges between sections. Each external tie grows a region of dead sections in breadth-first order; in each round
a binary search finds the largest number of new sections for which an unbalanced three-phase OpenDSS power flow at
every step of the outage window stays within thermal limits (no new overload above 100 % beyond the pre-outage
loading + 1 point) and voltage limits [vmin, vmax]. Up to four rounds over all ties.

Unit behaviour during the outage. Mode 'none': units idle. Mode 'X0': pre-event schedule only (cover own load
16:00 to 21:00 local). Mode 'X2': coordinated support; every unit on a dead feeder that is picked up or on a receiving
feeder discharges p_s = min(p4h, E (soc0 - sbk) eta / duration), limited by own load + site export cap. Site export
caps come from screening: units behind a service transformer whose secondary overloads or whose customers see
over-voltage have their cap halved until no violation remains. Optional discharge envelope: at every service
transformer and phase (or every section) the units' total discharge stays at or below alpha x the load there."""
import os, re, glob, json, time, collections, numpy as np, networkx as nx
import opendssdirect as dss
from . import dssnet, fleet as FL, hosting, unit as U

VMIN_DEF, VMAX_DEF = 0.917, 1.058
VFLOAT = 2.0   # node voltages above 2 pu come from buses with no enabled connection (numerical value of a floating node), not from a power flow


def b(s): return s.split('.')[0].lower()


def bus_v():
    out = {}
    for n, v in zip(dss.Circuit.AllNodeNames(), dss.Circuit.AllBusMagPu()):
        bb = n.split('.')[0]; out[bb] = max(out.get(bb, 0), v)
    return out


def all_lines(case):
    L = []; i = dss.Lines.First()
    while i:
        nm = dss.Lines.Name(); dss.Circuit.SetActiveElement('Line.' + nm)
        L.append(dict(name=nm, b1=b(dss.Lines.Bus1()), b2=b(dss.Lines.Bus2()), switch=bool(dss.Lines.IsSwitch()), enabled=bool(dss.CktElement.Enabled())))
        i = dss.Lines.Next()
    have = {l['name'].lower() for l in L}
    for f in sorted(glob.glob(case.od + '/**/Lines.dss', recursive=True)):
        for line in open(f):
            if line.startswith('New Line') and re.search(r'enabled=(n|false)', line, re.I):
                nm = re.search(r'New Line\.(\S+)', line).group(1).lower()
                if nm in have: continue
                L.append(dict(name=nm, b1=b(re.search(r'bus1=(\S+)', line).group(1)), b2=b(re.search(r'bus2=(\S+)', line).group(1)),
                              switch=bool(re.search(r'switch=y', line, re.I)), enabled=False)); have.add(nm)
    return L


def outage_lines(cmds):
    return {m.group(1).lower() for c in cmds for m in [re.search(r'Line\.(\S+)\s+enabled=no', c, re.I)] if m}


def _energized(L0, off_lines):
    """buses connected to a voltage source through enabled lines and enabled transformers (current OpenDSS state for
    transformers; lines from the normal states in L0 minus off_lines)"""
    G = nx.Graph()
    for l in L0:
        if l['enabled'] and l['name'].lower() not in off_lines: G.add_edge(l['b1'], l['b2'])
    i = dss.Transformers.First()
    while i:
        dss.Circuit.SetActiveElement('Transformer.' + dss.Transformers.Name())
        if dss.CktElement.Enabled():
            bs = [b(x) for x in dss.CktElement.BusNames()]
            for x in bs[1:]: G.add_edge(bs[0], x)
        i = dss.Transformers.Next()
    src = set(); i = dss.Vsources.First()
    while i:
        dss.Circuit.SetActiveElement('Vsource.' + dss.Vsources.Name()); src.add(b(dss.CktElement.BusNames()[0])); i = dss.Vsources.Next()
    out = set()
    for s_ in src:
        if s_ in G and s_ not in out: out |= nx.node_connected_component(G, s_)
    return out


def build_graph(case, area_cmds, all_cmds, k):
    """section graph, section status under the restoration-area outage, external ties"""
    dssnet.compile_net(case); L0 = all_lines(case)
    dssnet.goto(k); dss.Solution.Solve(); v_base = bus_v()
    for c in area_cmds: dss.Text.Command(c)
    dss.Solution.Solve(); v_out = bus_v()
    extra = [c for c in all_cmds if c not in area_cmds]
    for c in extra: dss.Text.Command(c)
    dss.Solution.Solve(); v_all = bus_v()
    # energized buses by topology (a de-energized island can show non-zero numerical voltages in OpenDSS)
    topo_all = _energized(L0, outage_lines(all_cmds))
    for c in extra: dss.Text.Command(c.replace('enabled=no', 'enabled=yes'))
    topo_out = _energized(L0, outage_lines(area_cmds))
    for c in area_cmds: dss.Text.Command(c.replace('enabled=no', 'enabled=yes'))
    topo_base = _energized(L0, set())
    live_base = {x for x, v in v_base.items() if v > 0.3 and x in topo_base}
    dead = {x for x in live_base if v_out.get(x, 0) < 0.1 or x not in topo_out}
    dead_all = {x for x in live_base if v_all.get(x, 0) < 0.1 or x not in topo_all}
    live_out = {x for x, v in v_out.items() if v > 0.3 and x in topo_out}
    for c in area_cmds: dss.Text.Command(c)
    out_l = outage_lines(area_cmds)
    Ug = nx.Graph(); allb = {x for l in L0 for x in (l['b1'], l['b2'])}; Ug.add_nodes_from(sorted(allb))
    for l in L0:
        if not l['switch'] and l['enabled'] and l['name'].lower() not in out_l: Ug.add_edge(l['b1'], l['b2'])
    i = dss.Transformers.First()
    while i:
        dss.Circuit.SetActiveElement('Transformer.' + dss.Transformers.Name()); bs = [b(x) for x in dss.CktElement.BusNames()]
        if dss.CktElement.Enabled():
            for x in bs[1:]: Ug.add_edge(bs[0], x)
        i = dss.Transformers.Next()
    CC = sorted((sorted(cc) for cc in nx.connected_components(Ug)), key=lambda m: m[0])
    lab = list(range(len(CC)))
    sf = case.extra('sections.json')
    if os.path.exists(sf):
        NUM = json.load(open(sf))['sections']
        if len(NUM) == len(CC) and all(m[0] in NUM for m in CC): lab = [NUM[m[0]] for m in CC]
    comp = {}
    for ci, cc in sorted(zip(lab, CC)):
        for x in cc: comp[x] = ci
    S = nx.MultiGraph()
    for l in L0:
        if not l['switch']: continue
        a, c = comp[l['b1']], comp[l['b2']]
        if a == c: continue
        S.add_edge(a, c, name=l['name'], enabled=l['enabled'])
    members = collections.defaultdict(list)
    for x, ci in comp.items(): members[ci].append(x)
    st = {}
    for ci, mem in sorted(members.items()):
        if any(x in dead for x in mem): st[ci] = 'dead'
        elif any(x in live_out for x in mem): st[ci] = 'live'
        else: st[ci] = 'idle'
    ext = []
    for u, w, data in S.edges(data=True):
        for a, c in ((u, w), (w, u)):
            if st.get(a) == 'dead' and st.get(c) == 'idle':
                for _, z, d2 in S.edges(c, data=True):
                    if st.get(z) == 'live': ext.append(dict(dead_sec=a, mid_sec=c, live_sec=z, sw1=data['name'], sw2=d2['name']))
            if st.get(a) == 'dead' and st.get(c) == 'live':
                ext.append(dict(dead_sec=a, mid_sec=None, live_sec=c, sw1=data['name'], sw2=None))
    ext = [e for e in ext if e['sw1'].lower() not in out_l and (e['sw2'] or '').lower() not in out_l]
    dead_all_secs = {comp[x] for x in dead_all if x in comp}
    return dict(L0=L0, comp=comp, members=dict(members), st=st, S=S, ext=ext, dead_all_secs=dead_all_secs)


class Restoration:
    def __init__(self, case, p, progress=lambda f, m: None):
        self.case = case; self.p = p; self.progress = progress
        self.unit = U.from_params(p.get('unit', {}))
        self.E = self.unit.E; self.P4H = self.unit.p4h; self.PINV = self.unit.pinv; self.ETA = self.unit.eta; self.SBK = self.unit.sbk
        self.VMIN = p.get('vmin', VMIN_DEF); self.VMAX = p.get('vmax', VMAX_DEF)
        o = next(x for x in case.meta['outages'] if x['id'] == p['outage']) if isinstance(p['outage'], str) else p['outage']
        self.cmds = list(o['cmds']); self.area_cmds = list(o.get('area_cmds', o['cmds']))
        self.kstart = case.k_local(int(p['day']), float(p['hour'])) if 'kstart' not in p else int(p['kstart'])
        progress(0.01, 'Building the switch-section graph')
        g = build_graph(case, self.area_cmds, self.cmds, self.kstart)
        self.L0, self.comp, self.S, self.st, self.members = g['L0'], g['comp'], g['S'], g['st'], g['members']
        self.dead_all_secs = g['dead_all_secs']
        cust = case.cust
        dead_secs = {s for s, v in self.st.items() if v == 'dead'}; idle_secs = {s for s, v in self.st.items() if v == 'idle'}
        # idle sections (de-energized before and after the outage, such as the middle of a two-switch tie) belong to the
        # outage area only when a chain of idle sections links them to a dead section through switches
        reach = set(); q = collections.deque(dead_secs)
        while q:
            u = q.popleft()
            for _, v, _d in self.S.edges(u, data=True):
                if v in idle_secs and v not in reach: reach.add(v); q.append(v)
        self.area_secs = dead_secs | reach
        self.AREA = {c['feeder'] for c in cust if self.comp.get(c['bus']) in dead_secs}
        self.ext = g['ext']
        for e in self.ext:
            e['live_feeder'] = next((c['feeder'] for c in cust if self.comp.get(c['bus']) == e['live_sec']), None)
        self.RECV = {e['live_feeder'] for e in self.ext if e['live_feeder']} - self.AREA
        self.SW = [(u, v, d['name']) for u, v, d in self.S.edges(data=True) if u in self.area_secs or v in self.area_secs]
        # fleet
        rows = hosting.rows_for(case, self.unit, progress)
        fl = p.get('fleet', dict(kind='share', share=0.10, seed=20261103))
        if fl['kind'] == 'case': self.FLEET = FL.from_case_file(case, fl['name'])
        elif fl['kind'] == 'list': self.FLEET = sorted(int(i) for i in fl['ids'])
        else: self.FLEET = FL.all_feeders(case, rows, float(fl['share']), int(fl.get('seed', 20261103)), fl.get('shares'))
        crit = case.meta.get('critical', dict(share=0.10, seed=10))
        self.area_ids = [i for i, c in enumerate(cust) if c['feeder'] in self.AREA]
        self.CRIT = set(np.random.default_rng(int(p.get('crit_seed', crit['seed']))).choice(
            self.area_ids, int(round(float(p.get('crit_share', crit['share'])) * len(self.area_ids))), replace=False).tolist())
        self.OFFLINE = set()
        if p.get('offline', 0) > 0:
            rng = np.random.default_rng(int(p.get('offline_seed', 1)))
            self.OFFLINE.update(rng.choice(self.FLEET, int(round(p['offline'] * len(self.FLEET))), replace=False).tolist())
        if p.get('drop_tie'): self.ext = [e for e in self.ext if e['sw1'] != p['drop_tie']]
        self.PSUP = self.P4H; self.PSUP_T = {}; self.LM = float(p.get('lm', 1.0)); self.ENER = set(); self.EXPCAP = {}
        self.env = p.get('envelope', 'none')        # none | section | xf
        self.alpha = float(p.get('alpha', 0.95)); self.screen = p.get('screen', 'neighbour')   # neighbour | own
        self._cache = {}; self._KEY = {}; self.XF_UNITS = {}; self.XF_CUST = {}; self.SEC_UNITS = {}; self.SEC_CUST = {}
        self.FAIL = collections.Counter(); self.nchecks = 0

    # ------------------------------------------------------------------ unit power
    def cust_p(self, i, k): return self.case.cust_p(i, k)

    def _xf_key(self, j):
        if j not in self._KEY:
            c = self.case.cust[j]; dss.Circuit.SetActiveElement('Load.' + c['id']); bn = dss.CktElement.BusNames()[0]
            self._KEY[j] = (c['xf'] or c['bus'], tuple(sorted(x for x in bn.split('.')[1:] if x != '0')))
        return self._KEY[j]

    def _build_env(self):
        cust = self.case.cust
        if self.env == 'xf' and not self.XF_UNITS:
            for i in self.FLEET: self.XF_UNITS.setdefault(self._xf_key(i), []).append(i)
            keys0 = {kk[0] for kk in self.XF_UNITS}
            for j, c in enumerate(cust):
                if (c['xf'] or c['bus']) in keys0:
                    kk = self._xf_key(j)
                    if kk in self.XF_UNITS: self.XF_CUST.setdefault(kk, []).append(j)
        if self.env == 'section' and not self.SEC_UNITS:
            for i in self.FLEET: self.SEC_UNITS.setdefault(self.comp.get(cust[i]['bus']), []).append(i)
            for j, c in enumerate(cust):
                s_ = self.comp.get(c['bus'])
                if s_ in self.SEC_UNITS: self.SEC_CUST.setdefault(s_, []).append(j)

    def env_cap(self, i, k):
        self._build_env()
        if self.env == 'xf':
            kk = self._xf_key(i)
            if (kk, k) not in self._cache:
                n = sum(1 for u in self.XF_UNITS[kk] if u not in self.OFFLINE)
                self._cache[(kk, k)] = self.alpha * sum(self.cust_p(j, k) for j in self.XF_CUST[kk]) / max(n, 1)
            return self._cache[(kk, k)]
        s_ = self.comp.get(self.case.cust[i]['bus'])
        if (s_, k) not in self._cache:
            n = sum(1 for u in self.SEC_UNITS[s_] if u not in self.OFFLINE)
            self._cache[(s_, k)] = self.alpha * sum(self.cust_p(j, k) for j in self.SEC_CUST[s_]) / max(n, 1)
        return self._cache[(s_, k)]

    def bess_kw(self, i, k, mode):
        c = self.case.cust[i]
        if mode == 'none': return 0.0
        if self.comp.get(c['bus']) in self.dead_all_secs and self.comp.get(c['bus']) not in self.ENER: return 0.0
        own = min(self.cust_p(i, k), self.PINV)
        tou = -own if 16 <= self.case.local_hour(k) < 21 else 0.0
        if mode == 'X0' or c['feeder'] not in (self.AREA | self.RECV): return tou
        if i in self.OFFLINE: return 0.0
        ps = self.PSUP_T.get(k, self.PSUP)
        v = -min(ps, own + self.EXPCAP.get(i, ps)) / self.LM
        if mode == 'X2' and v < 0 and self.env != 'none': v = -min(-v, self.env_cap(i, k) / self.LM)
        return v

    # ------------------------------------------------------------------ network state
    def apply_switches(self, closed):
        for u, v, name in self.SW: dss.Text.Command(f'Edit Line.{name} enabled={"yes" if name in closed else "no"}')

    def setup(self, window, mode):
        dssnet.compile_net(self.case)
        if self.LM != 1.0: dss.Text.Command(f'Set loadmult={self.LM}')
        names = {name for _, _, name in self.SW}
        for name in names: dss.Text.Command(f'Edit Line.{name} enabled=yes')
        dss.Text.Command('Calcvoltagebases')
        for l in self.L0:
            if l['name'] in names: dss.Text.Command(f"Edit Line.{l['name']} enabled={'yes' if l['enabled'] else 'no'}")
        dssnet.add_unit_loads(self.case, self.FLEET, prefix='bess')
        base = []
        for k in window:
            dssnet.goto(k); dss.Solution.Solve(); base.append(np.nan_to_num(np.array(dss.PDElements.AllPctNorm(False))))
        base = np.array(base)
        if mode == 'X2':
            self.progress(0.08, 'Screening site export limits')
            if self.screen == 'neighbour': self.screen_nb(window, base)
            else: self.screen_own(window, base)
        for i in self.FLEET: dss.Loads.Name(f'bess_{i}'); dss.Loads.kW(0)
        for cmd in self.cmds: dss.Text.Command(cmd)
        # section of every circuit node: voltage limits are checked only on nodes of live sections and of the sections
        # the candidate plan energizes (nodes of de-energized islands carry no meaningful voltage)
        self.live_secs = {s_ for s_, v in self.st.items() if v == 'live'} - self.dead_all_secs
        return base

    def _set_units(self, k, mode):
        for i in self.FLEET: dss.Loads.Name(f'bess_{i}'); dss.Loads.kW(self.bess_kw(i, k, mode))

    def screen_own(self, window, base, max_iter=8):
        names = list(dss.PDElements.AllNames()); by_xf = collections.defaultdict(list)
        for i in self.FLEET: by_xf[self.case.cust[i]['xf']].append(i)
        for it in range(max_iter):
            hit = set()
            for j, k in enumerate(window):
                dssnet.goto(k); self._set_units(k, 'X2'); dss.Solution.Solve()
                a = np.nan_to_num(np.array(dss.PDElements.AllPctNorm(False)))
                for bi in np.where((a > 100.0) & (a > base[j] + 1.0))[0]:
                    hit |= self._xf_from_lv(names[bi], by_xf)
                hv_bus = {bn.split('.')[0] for bn, vv in zip(dss.Circuit.AllNodeNames(), dss.Circuit.AllBusMagPu()) if self.VMAX < vv < VFLOAT}
                for i in self.FLEET:
                    if self.case.cust[i]['bus'] in hv_bus and self.case.cust[i]['xf']: hit.add(self.case.cust[i]['xf'])
            if not hit: return it
            for x in hit:
                for i in by_xf[x]: self.EXPCAP[i] = self.EXPCAP.get(i, self.P4H) * 0.5 if self.EXPCAP.get(i, self.P4H) > 0.5 else 0.0
        return max_iter

    def _xf_from_lv(self, el_name, by_xf):
        """service transformers whose secondary network contains the overloaded element (SMART-DS naming: the LV
        network of transformer tr(r:<hv>-<hv>lv) carries <hv>lv in its element names)"""
        m = re.search(r'(p1udt\d+)lv', el_name.lower())
        if m:
            return {x for x in by_xf if x and x.lower().startswith(f'tr(r:{m.group(1)}-')}
        if el_name.lower().startswith('transformer.'):
            nm = el_name.split('.', 1)[1].lower()
            return {x for x in by_xf if x and x.lower() == nm}
        return set()

    def screen_nb(self, window, base, max_iter=10):
        by_xf = collections.defaultdict(list)
        for i in self.FLEET: by_xf[self.case.cust[i]['xf']].append(i)
        names = list(dss.PDElements.AllNames())
        XF_OF_BUS = {}; FEEDER_OF_BUS = {}
        for c in self.case.cust:
            if c['xf']: XF_OF_BUS.setdefault(c['bus'], c['xf'])
            FEEDER_OF_BUS.setdefault(c['bus'], c['feeder'])
        saved = set(self.ENER); self.ENER.update({self.comp.get(self.case.cust[i]['bus']) for i in self.FLEET})
        try: n1 = self._screen_loop(window, base, by_xf, names, max_iter, XF_OF_BUS, FEEDER_OF_BUS)
        finally: self.ENER.clear(); self.ENER.update(saved)
        for cmd in self.cmds: dss.Text.Command(cmd)
        try: n2 = self._screen_loop(window, base, by_xf, names, max_iter, XF_OF_BUS, FEEDER_OF_BUS)
        finally:
            for cmd in self.cmds: dss.Text.Command(cmd.replace('enabled=no', 'enabled=yes'))
        return n1 + n2

    def _screen_loop(self, window, base, by_xf, names, max_iter, XF_OF_BUS, FEEDER_OF_BUS):
        cust = self.case.cust
        for it in range(max_iter):
            hit = set()
            for j, k in enumerate(window):
                dssnet.goto(k); self._set_units(k, 'X2'); dss.Solution.Solve()
                arr = np.nan_to_num(np.array(dss.PDElements.AllPctNorm(False)))
                for bi in np.where((arr > 100.0) & (arr > base[j] + 1.0))[0]: hit |= self._xf_from_lv(names[bi], by_xf)
                for bn, vv in zip(dss.Circuit.AllNodeNames(), dss.Circuit.AllBusMagPu()):
                    if self.VMAX < vv < VFLOAT:
                        bb = bn.split('.')[0]; x = XF_OF_BUS.get(bb)
                        if x in by_xf: hit.add(x); continue
                        sec = self.comp.get(bb); xs = {cust[i]['xf'] for i in self.FLEET if self.comp.get(cust[i]['bus']) == sec}
                        if not xs:
                            f_ = FEEDER_OF_BUS.get(bb); xs = {cust[i]['xf'] for i in self.FLEET if cust[i]['feeder'] == f_} if f_ else set()
                        hit |= xs
            if not hit: return it
            for x in hit:
                for i in by_xf[x]: self.EXPCAP[i] = self.EXPCAP.get(i, self.P4H) * 0.5 if self.EXPCAP.get(i, self.P4H) > 0.5 else 0.0
        return max_iter

    def check(self, closed, window, base, mode, secs=None):
        """plan check. With coordinated support and adaptive dispatch (default), a plan that fails with every unit at its
        support power is checked again with the discharge held within the load behind each service transformer and phase,
        and then with the units idle. A plan passes if one of these dispatches passes, so support never restores less
        than idle units would on the same plan. Fixed dispatch (the reference setting) checks only full support."""
        if mode != 'X2' or self.p.get('support') != 'percheck':
            ok, why = self._check_once(closed, window, base, mode, secs)
            if ok: self.last_level = self.env if mode == 'X2' else mode
            return ok, why
        levels = [self.env] + (['xf'] if self.env != 'xf' else []) + ['idle']
        first = None
        for lv in levels:
            saved = self.env
            try:
                if lv == 'idle': ok, why = self._check_once(closed, window, base, 'none', secs)
                else: self.env = lv; ok, why = self._check_once(closed, window, base, mode, secs)
            finally:
                self.env = saved
            if ok: self.last_level = lv; return True, 'ok'
            first = first or why
        return False, first

    def _check_once(self, closed, window, base, mode, secs=None):
        self.nchecks += 1
        self.ENER.clear(); self.ENER.update(secs or set()); self.apply_switches(closed); nmask = np.zeros(0, bool)
        for j, k in enumerate(window):
            dssnet.goto(k); self._set_units(k, mode); dss.Solution.Solve()
            if not dss.Solution.Converged():
                dss.Text.Command('Set controlmode=off'); dssnet.goto(k); dss.Solution.Solve(); dss.Text.Command('Set controlmode=static')
                if not dss.Solution.Converged(): self.FAIL['no convergence'] += 1; return False, 'nonconv'
            v = np.array(dss.Circuit.AllBusMagPu()); m = (v > 0.3) & (v < VFLOAT)
            if self.p.get('energized_only', True):
                if j == 0 or len(nmask) != len(v):
                    ns = np.array([self.comp.get(n.split('.')[0].lower(), -1) for n in dss.Circuit.AllNodeNames()])
                    nmask = np.isin(ns, list(self.live_secs | set(secs or ()) | {-1}))
                m &= nmask
            vv = v[m]
            if vv.min() < self.VMIN or vv.max() > self.VMAX:
                self.FAIL['voltage'] += 1; return False, f'V {vv.min():.3f}/{vv.max():.3f}'
            a = np.nan_to_num(np.array(dss.PDElements.AllPctNorm(False)))
            bad = (a > 100.0) & (a > base[j] + 1.0)
            if bad.any():
                el = dss.PDElements.AllNames()[int(np.argmax(np.where(bad, a, 0)))]
                self.FAIL['thermal ' + el] += 1
                return False, 'thermal ' + el + f' {a[bad].max():.0f}%'
        return True, 'ok'

    def support_profile(self, window, energy_kwh):
        ids = [i for i, c in enumerate(self.case.cust) if c['feeder'] in (self.AREA | self.RECV)]
        need = np.array([sum(self.cust_p(i, k) for i in ids) for k in window]); dt = 0.25 * (window[1] - window[0]) if len(window) > 1 else 0.25
        P4H = self.P4H
        def shape(th):
            c = P4H / max(need.max() - th, 1e-9); return np.minimum(P4H, c * np.maximum(0, need - th))
        if P4H * len(window) * dt <= energy_kwh: return {k: P4H for k in window}
        lo, hi = need.min() - 10 * (need.max() - need.min()), need.max()
        for _ in range(60):
            mid = (lo + hi) / 2
            if shape(mid).sum() * dt > energy_kwh: lo = mid
            else: hi = mid
        return {k: float(v) for k, v in zip(window, shape(hi))}

    # ------------------------------------------------------------------ region growth
    def solve(self, mode):
        p = self.p; hours = float(p.get('hours', 2.0)); step = int(p.get('step', 1)); soc0 = float(p.get('soc0', 0.95))
        self.PSUP = max(0.0, min(self.P4H, self.E * (soc0 - self.SBK) * self.ETA / hours)); self.PSUP_T = {}
        window = list(range(self.kstart, self.kstart + int(hours * 4), step))
        if p.get('profile') and mode == 'X2':
            self.PSUP_T.update(self.support_profile(list(range(self.kstart, self.kstart + int(hours * 4))), self.E * max(0, soc0 - self.SBK) * self.ETA))
        self.progress(0.05, 'Pre-outage power flow')
        base = self.setup(window, mode); log = []
        S, area_secs, ext = self.S, self.area_secs, self.ext
        owner = {}; q = collections.deque()
        for ti, e in enumerate(ext): owner[e['dead_sec']] = ti; q.append(e['dead_sec'])
        while q:
            u = q.popleft()
            for _, v, d in S.edges(u, data=True):
                if v in area_secs and v not in owner: owner[v] = owner[u]; q.append(v)
        starts = {e['dead_sec'] for e in ext}; RND = [0]
        regs = [dict(secs=set(), closed=set(), tie={e['sw1']} | ({e['sw2']} if e['sw2'] else set()), start=e['dead_sec']) for e in ext]

        def union_closed(extra=None):
            cl = set()
            for ti, r in enumerate(regs): cl |= extra[1] if extra and ti == extra[0] else r['closed']
            return cl

        def union_secs(extra=None):
            ss = set()
            for ti, r in enumerate(regs): ss |= extra[1] if extra and ti == extra[0] else r['secs']
            return ss

        def frontier_order(ti):
            r = regs[ti]; held = set().union(*[x['secs'] for j, x in enumerate(regs) if j != ti]) | (starts - {r['start']})
            if RND[0] == 0: held |= {x for x, o in owner.items() if o != ti}
            src = r['secs'] if r['secs'] else {r['start']}
            if not r['secs'] and r['start'] in held: return [], {}
            parent = {x: None for x in src}; qq = collections.deque(src); order = [] if r['secs'] else [r['start']]
            while qq:
                u = qq.popleft()
                for _, v, d in S.edges(u, data=True):
                    if v in parent or v not in area_secs or v in held: continue
                    parent[v] = (u, d['name']); order.append(v); qq.append(v)
            return order, parent

        def cand(ti, order, parent, k):
            r = regs[ti]; secs = set(r['secs']) | set(order[:k]); cl = set(r['closed']) | (r['tie'] if k > 0 else set())
            for x in order[:k]:
                if parent.get(x): cl.add(parent[x][1])
            return secs, cl

        nrounds = int(p.get('rounds', 4))
        for rnd in range(nrounds):
            RND[0] = rnd; grew = False
            for ti, e in enumerate(ext):
                self.progress(0.12 + 0.8 * (rnd * len(ext) + ti) / (nrounds * max(len(ext), 1)), f'{mode}: round {rnd + 1}, tie {ti + 1} of {len(ext)}')
                order, parent = frontier_order(ti)
                if not order: continue
                secs1, cl1 = cand(ti, order, parent, 1)
                ok, why = self.check(union_closed((ti, cl1)), window, base, mode, union_secs((ti, secs1)))
                if not ok:
                    if rnd == 0: log.append(dict(tie=e['sw1'], live_feeder=e['live_feeder'], round=rnd + 1, added=0, total=0, limit=why))
                    continue
                lo, hi = 1, len(order); why_hi = None
                while hi - lo > max(1, len(order) // 100):
                    mid = (lo + hi) // 2; sc, cc = cand(ti, order, parent, mid)
                    ok, why = self.check(union_closed((ti, cc)), window, base, mode, union_secs((ti, sc)))
                    if ok: lo = mid
                    else: hi = mid; why_hi = why
                sc, cc = cand(ti, order, parent, lo); regs[ti]['secs'] = sc; regs[ti]['closed'] = cc; grew = True
                log.append(dict(tie=e['sw1'], live_feeder=e['live_feeder'], round=rnd + 1, added=lo, total=len(sc), limit=why_hi or 'all frontier sections added'))
            if not grew: break
        closed = union_closed(); taken = set().union(*[r['secs'] for r in regs]) if regs else set()
        self.last_level = self.env if mode == 'X2' else mode
        if mode == 'X2' and self.p.get('support') == 'percheck' and taken:
            self.check(closed, window, base, mode, taken)               # which dispatch carries the final plan
        self.apply_switches(closed)
        tie_of = {}
        for ti, r in enumerate(regs):
            for s_ in r['secs']: tie_of[s_] = ti
        return dict(closed=sorted(closed), taken=sorted(taken), log=log, window=window, base=base, tie_of=tie_of, level=self.last_level)

    # ------------------------------------------------------------------ results
    def evaluate(self, sol, mode):
        cust = self.case.cust; window = sol['window']; taken = set(sol['taken'])
        ids = self.area_ids
        fleet_set = set(self.FLEET)
        dem = np.array([[self.cust_p(i, k) for k in window] for i in ids])
        rmask = np.array([self.comp.get(cust[i]['bus']) in taken for i in ids]); fmask = np.array([i in fleet_set for i in ids])
        cmask = np.array([i in self.CRIT for i in ids])
        dt = 0.25 * (window[1] - window[0]) if len(window) > 1 else 0.25
        soc0 = float(self.p.get('soc0', 0.95)); floor = float(self.p.get('backup_floor', 0.10))
        cap = self.E * max(0.0, soc0 - floor) * self.ETA
        hb = [i for i in ids if i in fleet_set and self.comp.get(cust[i]['bus']) not in taken]
        served = 0.0; full = 0
        for i in hb:
            d_ = np.array([self.cust_p(i, k) for k in window]); cum = np.cumsum(d_ * dt)
            served += float(np.minimum(cum, cap)[-1]); full += int(cum[-1] <= cap)
        self.ENER.clear(); self.ENER.update(taken)
        lvl = sol.get('level', mode); saved_env = self.env
        if mode == 'X2' and lvl in ('none', 'xf', 'section'): self.env = lvl
        unit_mode = 'none' if lvl == 'idle' else mode
        unit_kw = np.array([[self.bess_kw(i, k, unit_mode) for k in window] for i in self.FLEET]) if self.FLEET else np.zeros((0, len(window)))
        self.env = saved_env
        cs = lambda m: round(float(100 * dem[m & cmask].sum() / dem[cmask].sum()), 1) if cmask.any() else None
        out = dict(mode=mode, hours=len(window) * dt, n_area=len(ids), n_restored=int(rmask.sum()),
                   area_demand_mw=round(float(dem.sum(0).mean() / 1000), 3), restored_mw=round(float(dem[rmask].sum(0).mean() / 1000), 3),
                   restored_share=round(float(dem[rmask].sum() / dem.sum()), 4) if dem.size else 0,
                   eens_mwh=round(float(dem[~rmask].sum() * dt / 1000), 3),
                   home_backup_homes=len(hb), home_backup_mw=round(float(dem[(~rmask) & fmask].sum(0).mean() / 1000), 3),
                   home_backup_served_mwh=round(served / 1000, 3), home_backup_full_window=full,
                   eens_after_home_backup_mwh=round(float(dem[~rmask].sum() * dt / 1000) - served / 1000, 3),
                   critical_restored_pct=cs(rmask), critical_with_backup_pct=cs(rmask | fmask),
                   dispatch_used={'none': 'full support', 'xf': 'within the load of each service transformer and phase', 'section': 'within the load of each section', 'idle': 'units idle (support did not pass)'}.get(lvl, lvl) if mode == 'X2' else None,
                   fleet_units=len(self.FLEET), fleet_units_area=int(fmask.sum()),
                   fleet_units_receiving=sum(1 for i in self.FLEET if cust[i]['feeder'] in self.RECV),
                   support_kw_per_unit=round(self.PSUP, 2), units_export_capped=sum(1 for v in self.EXPCAP.values() if v < self.P4H),
                   fleet_discharge_mw=round(float(np.maximum(-unit_kw, 0).sum(0).mean() / 1000), 3),
                   restored_mw_series=[round(float(x) / 1000, 4) for x in dem[rmask].sum(0)],
                   area_mw_series=[round(float(x) / 1000, 4) for x in dem.sum(0)],
                   fleet_mw_series=[round(float(x) / 1000, 4) for x in np.maximum(-unit_kw, 0).sum(0)],
                   time_labels=[self.case.label(k) for k in window], n_closed=len(sol['closed']), power_flows=self.nchecks,
                   fail_reasons=self.FAIL.most_common(6), log=sol['log'],
                   restored_ids=[int(i) for i, m in zip(ids, rmask) if m], fleet_ids=[int(i) for i in self.FLEET],
                   closed=sol['closed'], taken=sol['taken'],
                   ties=[dict(sw1=e['sw1'], sw2=e['sw2'], live_feeder=e['live_feeder'],
                              sections=sum(1 for s_, t in sol['tie_of'].items() if t == ti),
                              customers=sum(1 for i in ids if sol['tie_of'].get(self.comp.get(cust[i]['bus'])) == ti)) for ti, e in enumerate(self.ext)])
        return out


def json_key(p):
    return json.dumps(p, sort_keys=True, default=str)


def map_layer(case, R, taken):
    """bus groups for the network map"""
    taken = set(taken)
    dead = [b_ for s_, mem in R.members.items() if R.st.get(s_) in ('dead', 'idle') and s_ not in taken for b_ in mem]
    rest = [b_ for s_ in taken for b_ in R.members.get(s_, [])]
    recv = sorted({c['bus'] for c in case.cust if c['feeder'] in R.RECV})
    return dict(dead=dead, restored=rest, receiving=recv)


def run(case, p, progress):
    """p: outage, day, hour, hours, step, soc0, unit{}, fleet{}, envelope, alpha, screen, offline, lm, profile, modes[],
    support ('best', default: coordinated support takes the best of three dispatch rules; 'fixed': full support only,
    as in the reference cases)"""
    t0 = time.time(); res = dict(params=p, modes={})
    modes = p.get('modes', ['none', 'X2'])
    best = p.get('support', 'best') == 'best'
    jobs = []
    for mode in modes:
        if mode == 'X2' and best:
            env = p.get('envelope', 'none')
            jobs += [('X2', dict(p, envelope=env), 'full support' if env == 'none' else 'full support within the envelope')]
            if env != 'xf': jobs.append(('X2', dict(p, envelope='xf'), 'support within the load of each service transformer and phase'))
            jobs.append(('none', p, 'units idle'))
        else:
            jobs.append((mode, p, None))
    trials = []; done = {}
    for j, (mode, pp, rule) in enumerate(jobs):
        sub = lambda f, m, j=j: progress((j + f) / len(jobs), m)
        key = (mode, json_key(pp))
        if key in done: ev, R = done[key]
        else:
            R = Restoration(case, pp, sub)
            sol = R.solve(mode); ev = R.evaluate(sol, mode); ev['map'] = map_layer(case, R, sol['taken'])
            done[key] = (ev, R)
        if rule is None: res['modes'][mode] = ev
        else: trials.append((rule, ev))
        res['info'] = dict(area_feeders=sorted(R.AREA), receiving_feeders=sorted(R.RECV), ties=len(R.ext),
                           kstart=R.kstart, start_label=case.label(R.kstart), unit=R.unit.to_dict(),
                           area_sections=len(R.area_secs), critical_customers=len(R.CRIT))
    if trials:
        rule, ev = max(trials, key=lambda t: (t[1]['restored_mw'], -['units idle' in t[0]][0]))
        ev = dict(ev); ev['mode'] = 'X2'; ev['dispatch_used'] = rule
        res['modes']['X2'] = ev
        res['info']['dispatch_trials'] = [dict(rule=r, restored_mw=e['restored_mw'], customers=e['n_restored']) for r, e in trials]
        if 'none' in modes and 'none' not in res['modes']:
            res['modes']['none'] = next(e for r, e in trials if r == 'units idle')
        res['modes'] = {m: res['modes'][m] for m in modes if m in res['modes']}
    if 'none' in res['modes'] and 'X2' in res['modes']:
        a, x = res['modes']['none'], res['modes']['X2']
        added = sorted(set(x['restored_ids']) - set(a['restored_ids'])); fl = set(x['fleet_ids'])
        res['compare'] = dict(restored_mw_gain=round(x['restored_mw'] - a['restored_mw'], 3),
                              restored_mw_gain_pct=round(100 * (x['restored_mw'] / a['restored_mw'] - 1), 1) if a['restored_mw'] else None,
                              customers_added=x['n_restored'] - a['n_restored'], added_ids=len(added),
                              added_without_unit_share=round(sum(1 for i in added if i not in fl) / len(added), 3) if added else None)
    res['seconds'] = round(time.time() - t0, 1)
    return res
