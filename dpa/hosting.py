"""Hosting limit per service transformer: the largest number of units m such that
(1) slow charging at pch from 08:00 to 14:00 keeps |S| <= rating, and (2) discharging at p4h from 14:00 to 19:00 keeps
|S| <= rating, over the whole year (hours on the standard-time axis of the profiles).
The rows of the case file hold the limits for the case's default unit. For another unit the limits are recomputed
once and cached in the working folder."""
import os, json, collections, numpy as np
from . import unit as U


def _host(PL, QL, S, p, mask, sign):
    PLm = PL[mask]; QLm = QL[mask]
    if sign > 0 and np.max(np.hypot(PLm, QLm)) > S: return 0
    lo, hi = 0, 200
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if np.max(np.hypot(PLm + sign * mid * p, QLm)) <= S: lo = mid
        else: hi = mid - 1
    return lo


def rows_for(case, unit, progress=lambda f, m: None):
    base = case.meta.get('unit_hosting', dict(E=79.8, smax=0.95, sbk=0.20, eta=0.96))
    du = U.Unit(E=base['E'], smax=base['smax'], sbk=base['sbk'], eta=base['eta'])
    if abs(du.p4h - unit.p4h) < 1e-9 and abs(du.pch - unit.pch) < 1e-9: return case.rows
    f = os.path.join(case.work, f'hosting_{unit.key()}.json')
    if os.path.exists(f): return json.load(open(f))
    progress(0.0, 'Recomputing hosting limits for this unit')
    mem = collections.defaultdict(list)
    for i, c in enumerate(case.cust):
        if c['xf']: mem[c['xf']].append(i)
    hr = (np.arange(case.npts) % 96) / 4.0; wch = (hr >= 8) & (hr < 14); wdis = (hr >= 14) & (hr < 19)
    rows = []; old = case.hrows
    for j, (n, ids) in enumerate(mem.items()):
        PL = sum(case.cust[i]['kw'] * case.prof[case.pidx[case.cust[i]['shape']]].astype(float) for i in ids)
        QL = sum(case.cust[i]['kvar'] * case.prof[case.pidx[case.cust[i]['shape'].replace('_kw_', '_kvar_')]].astype(float) for i in ids)
        S = case.xf[n]['kva']; r = dict(old[n]) if n in old else dict(xf=n, feeder=case.xf[n]['feeder'], kva=S, n_cust=len(ids),
                                                                        n_res=sum(case.cust[i]['cls'] == 'res' for i in ids))
        r['m_ch_slow'] = _host(PL, QL, S, unit.pch, wch, +1); r['m_ex_4h'] = _host(PL, QL, S, unit.p4h, wdis, -1)
        rows.append(r)
        if j % 100 == 0: progress(j / len(mem), f'Hosting limits {j}/{len(mem)} transformers')
    json.dump(rows, open(f, 'w'))
    return rows
