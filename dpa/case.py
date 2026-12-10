"""A case = an OpenDSS network + yearly load profiles + customer topology.
Source folder (read only): case.json, opendss/, profiles.npz (data[n_shapes, npts] float32, names[n_shapes]),
topology.json (cust, xf, rows), optional sections.json and extra files.
Working folder (DATA_DIR/work/<id>): a copy of the OpenDSS tree, one binary file per profile for OpenDSS (sng/),
LoadShapes_sng.dss with relative paths, and profiles.f32 (the profile matrix, memory mapped)."""
import os, json, shutil, numpy as np, datetime as dt
from . import paths

PREP_VERSION = 2


def list_cases():
    out = []
    for base, builtin in ((paths.BUILTIN_CASES, True), (paths.USER_CASES, False)):
        if not os.path.isdir(base): continue
        for d in sorted(os.listdir(base)):
            f = os.path.join(base, d, 'case.json')
            if os.path.exists(f):
                c = json.load(open(f))
                out.append(dict(id=c['id'], name=c['name'], description=c.get('description', ''), builtin=builtin,
                                prepared=os.path.exists(os.path.join(paths.WORK, c['id'], 'ready.json'))))
    return out


def case_dir(case_id):
    for base in (paths.BUILTIN_CASES, paths.USER_CASES):
        d = os.path.join(base, case_id)
        if os.path.exists(os.path.join(d, 'case.json')): return d
    raise KeyError(f'case {case_id} not found')


class Case:
    def __init__(self, case_id):
        self.src = case_dir(case_id)
        self.meta = json.load(open(os.path.join(self.src, 'case.json')))
        self.id = self.meta['id']
        self.work = os.path.join(paths.WORK, self.id)
        self.od = os.path.join(self.work, 'opendss')
        T = json.load(open(os.path.join(self.src, 'topology.json')))
        self.cust, self.xf, self.rows = T['cust'], T['xf'], T['rows']
        self.hrows = {r['xf']: r for r in self.rows}
        self.npts = int(self.meta['npts']); self.dt = float(self.meta['dt_h'])
        self.dst = self.meta.get('dst_days')
        self._prof = None; self._pidx = None

    # ---------------------------------------------------------------- preparation
    def ready(self):
        f = os.path.join(self.work, 'ready.json')
        return os.path.exists(f) and json.load(open(f)).get('v') == PREP_VERSION

    def prepare(self, progress=lambda f, m: None):
        if self.ready(): return
        progress(0.01, 'Copying the OpenDSS model')
        if os.path.exists(self.work): shutil.rmtree(self.work)
        shutil.copytree(os.path.join(self.src, self.meta['opendss']), self.od)
        progress(0.05, 'Reading load profiles')
        with np.load(self._profiles_file()) as z:          # closed at once (Windows cannot delete an open file)
            data = z['data']; names = [str(n).replace('.csv', '') for n in z['names']]
        mm = np.lib.format.open_memmap(os.path.join(self.work, 'profiles.npy'), mode='w+', dtype=np.float32, shape=data.shape)
        mm[:] = data; mm.flush(); del mm
        json.dump(names, open(os.path.join(self.work, 'profile_names.json'), 'w'))
        os.makedirs(os.path.join(self.od, 'sng'), exist_ok=True)
        idx = {n: i for i, n in enumerate(names)}
        lines = []; S = self.meta['shapes']
        for j, sh in enumerate(S):
            name, pf, qf = sh[:3]; actual = ' useactual=yes' if len(sh) > 3 and sh[3] else ''
            for f in (pf, qf):
                p = os.path.join(self.od, 'sng', f + '.sng')
                if not os.path.exists(p): data[idx[f]].astype(np.float32).tofile(p)
            lines.append(f'New Loadshape.{name} npts={self.npts} interval={self.dt} mult=(sngfile=sng/{pf}.sng) qmult=(sngfile=sng/{qf}.sng){actual}')
            if j % 100 == 0: progress(0.1 + 0.85 * j / len(S), f'Writing profile files {j}/{len(S)}')
        open(os.path.join(self.od, self.meta['shapes_file']), 'w').write('\n'.join(lines) + '\n')
        json.dump(dict(v=PREP_VERSION), open(os.path.join(self.work, 'ready.json'), 'w'))
        jf = os.path.join(self.work, 'profiles_joined.npz')
        if os.path.exists(jf): os.remove(jf)
        progress(1.0, 'Case ready')

    def _profiles_file(self):
        """the profile archive; a large archive may be stored in parts (profiles_parts/profiles.npz.partNN)"""
        f = os.path.join(self.src, self.meta['profiles'])
        if os.path.exists(f): return f
        parts = os.path.join(self.src, 'profiles_parts')
        if not os.path.isdir(parts): raise FileNotFoundError(f)
        os.makedirs(self.work, exist_ok=True); out = os.path.join(self.work, 'profiles_joined.npz')
        with open(out, 'wb') as w:
            for p in sorted(x for x in os.listdir(parts) if '.part' in x):
                with open(os.path.join(parts, p), 'rb') as r: shutil.copyfileobj(r, w)
        return out

    # ---------------------------------------------------------------- profiles
    @property
    def prof(self):
        if self._prof is None:
            self._prof = np.load(os.path.join(self.work, 'profiles.npy'), mmap_mode='r')
            self._pidx = {n: i for i, n in enumerate(json.load(open(os.path.join(self.work, 'profile_names.json'))))}
        return self._prof

    @property
    def pidx(self):
        self.prof; return self._pidx

    def cust_p(self, i, k):
        c = self.cust[i]; return c['kw'] * float(self.prof[self.pidx[c['shape']], k])

    def cust_kw(self, idx, ks):
        ks = np.asarray(ks)
        return np.array([self.cust[i]['kw'] * self.prof[self.pidx[self.cust[i]['shape']], ks].astype(float) for i in idx]).reshape(len(idx), len(ks))

    def cust_kvar(self, idx, ks):
        ks = np.asarray(ks)
        return np.array([self.cust[i]['kvar'] * self.prof[self.pidx[self.cust[i]['shape'].replace('_kw_', '_kvar_')], ks].astype(float)
                         for i in idx]).reshape(len(idx), len(ks))

    # ---------------------------------------------------------------- time axis (standard time; local clock with DST)
    def is_dst(self, day):
        return bool(self.dst) and self.dst[0] <= day < self.dst[1]

    def local_hour(self, k):
        d = k // 96; return ((k % 96) / 4.0 + (1 if self.is_dst(d) else 0)) % 24

    def k_local(self, day, hour):
        return day * 96 + int(round((hour - (1 if self.is_dst(day) else 0)) * 4))

    def label(self, k):
        t = dt.datetime(int(self.meta.get('year', 2017)), 1, 1) + dt.timedelta(hours=k * self.dt)
        if self.is_dst(k // 96): t += dt.timedelta(hours=1)
        return t.strftime('%Y-%m-%d %H:%M')

    # ---------------------------------------------------------------- summary
    def feeders(self):
        return sorted({c['feeder'] for c in self.cust})

    def summary(self):
        import collections
        fd = collections.OrderedDict()
        for f in self.feeders(): fd[f] = dict(feeder=f, customers=0, res=0, com=0, kw=0.0, xf=0, hostable=0)
        for c in self.cust:
            r = fd[c['feeder']]; r['customers'] += 1; r[c['cls']] = r.get(c['cls'], 0) + 1; r['kw'] += c['kw']
        for r in self.rows:
            if r['feeder'] in fd:
                fd[r['feeder']]['xf'] += 1; fd[r['feeder']]['hostable'] += min(r['m_ch_slow'], r['m_ex_4h'], r['n_res'])
        for r in fd.values(): r['kw'] = round(r['kw'], 1); r['hostable_share'] = round(r['hostable'] / r['res'], 3) if r['res'] else 0
        nres = sum(r['res'] for r in fd.values()); nh = sum(r['hostable'] for r in fd.values())
        return dict(id=self.id, name=self.meta['name'], description=self.meta.get('description', ''),
                    customers=len(self.cust), residential=nres, commercial=len(self.cust) - nres,
                    service_transformers=len(self.rows), hostable=nh, hostable_share=round(nh / nres, 4) if nres else 0,
                    substations=self.meta.get('substations', {}), feeders=list(fd.values()), npts=self.npts, dt_h=self.dt,
                    year=self.meta.get('year'), outages=self.meta.get('outages', []), events=self.meta.get('events', []),
                    fleets={k: v['label'] for k, v in self.meta.get('fleets', {}).items()}, relief=self.meta.get('relief'),
                    restoration_curve=self.meta.get('restoration_curve'), ready=self.ready(),
                    unit_hosting=self.meta.get('unit_hosting', dict(E=79.8, smax=0.95, sbk=0.20, eta=0.96)))

    def extra(self, name):
        return os.path.join(self.src, name)
