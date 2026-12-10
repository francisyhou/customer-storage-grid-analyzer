"""Home backup ride-through . During a long outage each home with a unit runs islanded on its own
stored energy. Usable energy u = E x (soc0 - floor) x eta. A home stays powered up to the first 15-minute step at which
its cumulative load (times the load fraction kept) exceeds u. Outage hours avoided are weighted by an event restoration
curve: if a share q(tau) of affected customers is still out at time tau, the outage duration of an affected customer has
the distribution 1 - q, and a home that rides through h hours avoids min(duration, h) hours."""
import time, numpy as np
from . import fleet as FL, hosting, unit as U


def run(case, p, progress):
    t0 = time.time(); unit = U.from_params(p.get('unit', {}))
    H = float(p.get('duration_h', 63.45)); NK = int(np.ceil(H * 4))
    K0 = case.k_local(int(p['day']), float(p['hour'])) if 'k0' not in p else int(p['k0'])
    fl = p.get('fleet', dict(kind='share', share=0.10, seed=20261103))
    rows = hosting.rows_for(case, unit, progress)
    if fl['kind'] == 'case': homes = FL.from_case_file(case, fl['name'], file_order=True)
    elif fl['kind'] == 'all_hostable': homes = FL.hostable(case, rows)[0]
    else: homes = FL.all_feeders(case, rows, float(fl['share']), int(fl.get('seed', 20261103)))
    feeders = p.get('feeders') or []
    if feeders: homes = [i for i in homes if case.cust[i]['feeder'] in feeders]
    homes = [i for i in homes if case.cust[i]['cls'] == 'res']
    if not homes: raise ValueError('no homes with a unit in the selected feeders')
    progress(0.2, f'Loads of {len(homes)} homes over {H:g} h')
    X = case.cust_kw(homes, np.arange(K0, min(K0 + NK, case.npts)))
    if X.shape[1] < NK: raise ValueError('the outage window runs past the end of the profile year')
    cum = np.cumsum(X, 1) * 0.25
    curve = p.get('curve') or case.meta.get('restoration_curve')
    tau = np.array(curve['hours'], float); out = np.minimum.accumulate(np.array(curve['share_out'], float))
    taus = np.linspace(0, H, 2000); dens = np.clip(-np.gradient(np.interp(taus, tau, out), taus), 0, None)
    dens = dens / np.trapezoid(dens, taus) if dens.sum() > 0 else dens
    EXP = float(np.trapezoid(taus * dens, taus))

    def hours(cm, usable):
        ok = cm <= usable[:, None]; return np.where(ok.all(1), H, ok.argmin(1) * 0.25)

    def avoided(h):
        return float(np.mean([np.trapezoid(np.minimum(taus, x) * dens, taus) for x in h]) / EXP) if EXP > 0 else None

    marks = [float(x) for x in p.get('marks_h', [13, 24])]
    soc_mode = p.get('soc', 'fixed'); soc0 = float(p.get('soc0', 0.95))
    if soc_mode == 'pool':
        pool = np.load(case.extra('soc_pool.npz'))['dec_sat_1300']
        socs = np.random.default_rng(int(p.get('soc_seed', 3))).choice(pool, len(homes))
    else: socs = np.full(len(homes), soc0)
    sizes = [dict(label=f'{unit.E:g} kWh unit', E=unit.E)] + [dict(label=f'{float(e):g} kWh battery', E=float(e)) for e in p.get('compare_kwh', [13.5])]
    fracs = [float(x) for x in p.get('load_fractions', [1.0, 0.5])]
    floor = float(p.get('floor', 0.05)); cases = []
    grid = np.arange(0, H + 0.25, 0.25)
    for s in sizes:
        for fr in fracs:
            soc = socs if s['E'] == unit.E else np.full(len(homes), float(p.get('compare_soc', 0.95)))
            u = s['E'] * np.maximum(soc - floor, 0) * unit.eta; h = hours(cum * fr, u)
            r = dict(label=f"{s['label']}, {int(round(fr * 100))}% of load", E=s['E'], load_fraction=fr,
                     through_end=round(float((h >= H).mean()), 3), hours_p10_50_90=[round(float(v), 1) for v in np.percentile(h, [10, 50, 90])],
                     outage_hours_avoided_share=round(avoided(h), 3) if EXP > 0 else None,
                     powered_share_curve=[round(float((h >= g).mean()), 4) for g in grid[::4]])
            for m in marks: r[f'through_{m:g}h'] = round(float((h >= m).mean()), 3)
            cases.append(r)
    res = dict(params=p, cases=cases, info=dict(homes=len(homes), start_label=case.label(K0), duration_h=H, floor=floor,
               soc_mean=round(float(socs.mean()), 3), soc_p10=round(float(np.percentile(socs, 10)), 3), mean_load_kw=round(float(X.mean()), 3),
               event_energy_kwh_p10_50_90=[round(float(v), 1) for v in np.percentile(cum[:, -1], [10, 50, 90])],
               expected_outage_h=round(EXP, 2), curve=dict(hours=list(map(float, tau)), share_out=list(map(float, out))),
               grid_h=[float(g) for g in grid[::4]], marks_h=marks, unit=unit.to_dict()))
    res['seconds'] = round(time.time() - t0, 1)
    return res
