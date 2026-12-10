"""Bottleneck relief . A network element (line or transformer) with a current rating carries the load of
the feeder downstream. Units in homes on that feeder change the element's current by discharging or charging.
Strategies on the evaluation day (each verified by a full three-phase OpenDSS power flow at every 15-minute step):
  none          units idle
  tou_x0        cover own load 16:00 to 21:00 local, no export; recharge 21:00 to 03:00
  market_x2     discharge p4h 16:00 to 20:00 local (export allowed); recharge 21:00 to 03:00
  aware_x0/x2   linear program over a window of +-2 days that keeps every phase current of the element at or below
                margin x rating, with the least battery throughput (no export / export allowed).
Per-phase limit: |I_ph| <= margin x rating  <=>  P_ph <= sqrt((margin x rating x V_ph)^2 - Q_ph^2), V_ph = |S_ph| / I_ph
from the power flow without units."""
import time, numpy as np
from . import dssnet, fleet as FL, hosting, unit as U, lp as LP


def run(case, p, progress):
    t0 = time.time(); unit = U.from_params(p.get('unit', {}))
    el = p['element']; rated = float(p['rating_a']); margin = float(p.get('margin', 0.99))
    watch = [el] + [w for w in p.get('watch', []) if w.lower() != el.lower()]
    day = int(p['day']); share = float(p.get('share', 0.10)); seed = int(p.get('seed', 20261103))
    rows = hosting.rows_for(case, unit, progress)
    F = FL.on_feeder(case, rows, p['feeder'], share, seed); N = len(F)
    k0 = case.k_local(day - 2, 0); k1 = case.k_local(day + 2, 0); win = list(range(k0, k1)); jd = case.k_local(day, 0) - k0
    own = case.cust_kw(F, win)
    progress(0.02, f'Compiling the network ({N} units on the feeder)')
    ratings = {el: rated} if p.get('set_rating') else None
    net = dssnet.Net(case, watch, homes=F, ratings=ratings)
    base = net.run(win, progress=lambda f: progress(0.05 + 0.45 * f, 'Power flow without units, 4 days'))
    hl = np.array([case.local_hour(k) for k in win])
    E, SMAX, SBK, ETA, PINV, DT, P4H, PCH = unit.E, unit.smax, unit.sbk, unit.eta, unit.pinv, 0.25, unit.p4h, unit.pch

    def phase_groups(o):
        gr = []
        xph = dssnet.xf_phases(case)
        def pw(i):
            ph = xph.get(case.cust[i]['xf'], [1, 2, 3]) if case.cust[i]['kv'] < 0.2 else [1, 2, 3]
            return {q: 1.0 / len(ph) for q in ph}
        for ph in range(3):
            Pp, Qp, Ip = o['pph'][:, 0, ph], o['qph'][:, 0, ph], o['iph'][:, 0, ph]
            Vp = np.hypot(Pp, Qp) / np.maximum(Ip, 1e-6)
            Pc = np.sqrt(np.maximum((margin * rated * Vp) ** 2 - Qp ** 2, 0))
            mem = [(j, wt) for j, i in enumerate(F) for p_, wt in pw(i).items() if p_ == ph + 1]
            gr.append((mem, Pp, Pc))
        return gr

    def tou_x0():
        e = np.full(N, SMAX * E); net_ = np.zeros((N, len(win))); e0 = e.copy()
        for t_ in range(len(win)):
            h = hl[t_]
            if 16 <= h < 21: d = np.minimum(np.minimum(own[:, t_], PINV), (e - E * SBK) * ETA / DT); e -= d * DT / ETA; net_[:, t_] = -d
            elif h >= 21 or h < 3: c = np.minimum(PCH, (e0 - e) / ETA / DT); e += c * ETA * DT; net_[:, t_] = c
        return net_

    def market_x2():
        e = np.full(N, SMAX * E); net_ = np.zeros((N, len(win))); e0 = e.copy()
        for t_ in range(len(win)):
            h = hl[t_]
            if 16 <= h < 20: d = np.minimum(P4H, (e - E * SBK) * ETA / DT); e -= d * DT / ETA; net_[:, t_] = -d
            elif h >= 21 or h < 3: c = np.minimum(PCH, (e0 - e) / ETA / DT); e += c * ETA * DT; net_[:, t_] = c
        return net_

    strategies = p.get('strategies', ['tou_x0', 'market_x2', 'aware_x0', 'aware_x2'])
    cases = {}
    if N:
        if 'tou_x0' in strategies: cases['tou_x0'] = tou_x0()
        if 'market_x2' in strategies: cases['market_x2'] = market_x2()
        for mode in ('X0', 'X2'):
            if f'aware_{mode.lower()}' in strategies:
                progress(0.52, f'Linear program ({mode}), {N} units x {len(win)} steps')
                sol = LP.solve(own, unit, mode=mode, groups=phase_groups(base))
                cases[f'aware_{mode.lower()}'] = sol['c'] - sol['d']
    dwin = win[jd:jd + 96]

    def summ(o, nk=None):
        pc = o['pct'][:, 0]; ov = np.maximum(o['amps'][:, 0] - rated, 0)
        r = dict(max_loading_pct=round(float(pc.max()), 1), minutes_over_100=int((pc > 100).sum() * 15),
                 overload_amp_h=round(float(ov.sum() * 0.25), 1), max_amps=round(float(o['amps'][:, 0].max()), 1),
                 other_mv_max_pct=round(float(o['mv_other'].max()), 1), other_mv_max_name=o['mv_other_name'][int(np.argmax(o['mv_other']))],
                 lv_max_pct=round(float(o['lv_max'].max()), 1), vmin=round(float(np.nanmin(o['vmin'])), 4), vmax=round(float(np.nanmax(o['vmax'])), 4),
                 peak_mw=round(float(o['p'][:, 0].max() / 1000), 3),
                 loading_pct=[round(float(x), 2) for x in pc], amps=[round(float(x), 1) for x in o['amps'][:, 0]],
                 mw=[round(float(x) / 1000, 4) for x in o['p'][:, 0]])
        if nk is not None:
            r['fleet_discharge_mwh'] = round(float(np.maximum(-nk, 0).sum() * 0.25 / 1000), 3)
            r['fleet_net_mw'] = [round(float(x) / 1000, 4) for x in nk.sum(0)]
        return r
    o0 = {k: (v[jd:jd + 96] if isinstance(v, np.ndarray) else v[jd:jd + 96]) for k, v in base.items()}
    res = dict(params=p, strategies={'none': summ(o0)})
    for j, (c, nk) in enumerate(cases.items()):
        progress(0.6 + 0.38 * j / max(len(cases), 1), f'Power flow with strategy {c}')
        o = net.run(dwin, home_kw=nk[:, jd:jd + 96]); res['strategies'][c] = summ(o, nk[:, jd:jd + 96])
    res['info'] = dict(units=N, feeder=p['feeder'], share=share, rated_amps=rated, day_label=case.label(dwin[0])[:10],
                       hours=[round(case.local_hour(k), 2) for k in dwin], p4h_mw=round(N * P4H / 1000, 3), unit=unit.to_dict(),
                       watch=watch)
    res['seconds'] = round(time.time() - t0, 1)
    return res
