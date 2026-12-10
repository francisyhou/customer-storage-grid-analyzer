"""Rerun the reference cases of the built-in case. Each check runs the same code path as the
user interface and compares with the stored reference value."""
import time
from . import restore, relief, ride, finance


def run(case, p, progress):
    if case.id != 'sfo_p1u_2017': raise ValueError('the verification applies to the built-in SFO P1U case')
    rows = []; t0 = time.time()
    def add(group, what, got, ref, tol=0.0005):
        ok = got is not None and abs(got - ref) <= tol * max(1, abs(ref))
        rows.append(dict(group=group, quantity=what, reported=ref, computed=got, match=bool(ok)))
    sub = lambda a, b: (lambda f, m: progress(a + (b - a) * f, m))
    r = restore.run(case, dict(outage='hs1', day=353, hour=13, hours=2, modes=['none', 'X2'], screen='own', support='fixed'), sub(0.0, 0.3))
    a, x = r['modes']['none'], r['modes']['X2']
    G = 'Restoration, hs1 lost, 2017-12-20 13:00, 10% of homes'
    add(G, 'restored MW, no units', a['restored_mw'], 3.937); add(G, 'restored MW, coordinated support', x['restored_mw'], 6.26)
    add(G, 'customers restored, no units', a['n_restored'], 1378); add(G, 'customers restored, coordinated support', x['n_restored'], 2281)
    add(G, 'critical load restored %, coordinated support', x['critical_restored_pct'], 53.7)
    add(G, 'share of added customers without a unit', r['compare']['added_without_unit_share'], 0.93, tol=0.01)
    r = restore.run(case, dict(outage='hs0_hs1', day=349, hour=13, hours=2, modes=['none', 'X2'], screen='neighbour', envelope='xf', support='fixed',
                               fleet=dict(kind='case', name='mx_targeted')), sub(0.3, 0.6))
    a, x = r['modes']['none'], r['modes']['X2']
    G = 'Mission-type case, hs0 and hs1 lost, transformer-phase envelope'
    add(G, 'restored MW, no units', a['restored_mw'], 4.071); add(G, 'restored MW, coordinated support', x['restored_mw'], 6.612)
    add(G, 'critical load restored %, no units', a['critical_restored_pct'], 35.1); add(G, 'critical load restored %, coordinated support', x['critical_restored_pct'], 60.5)
    rl = case.meta['relief']
    r = relief.run(case, dict(element=rl['element'], rating_a=rl['rating_a'], watch=rl['watch'], feeder=rl['feeder'], day=rl['day'], share=0.10), sub(0.6, 0.9))
    st = r['strategies']; G = 'Bottleneck relief, feeder 813 conductor, 2017-09-01, 10% of homes'
    add(G, 'highest loading %, no units', st['none']['max_loading_pct'], 106.0); add(G, 'highest loading %, market block', st['market_x2']['max_loading_pct'], 105.7)
    add(G, 'highest loading %, program with export', st['aware_x2']['max_loading_pct'], 98.9); add(G, 'unit discharge MWh, program with export', st['aware_x2']['fleet_discharge_mwh'], 1.419)
    G = 'Home backup, Mission-type homes on hs1, 63.45 h from 2017-12-16 13:00'
    base = dict(day=349, hour=13, fleet=dict(kind='case', name='mx_targeted'), feeders=case.meta['substations']['hs1'], floor=0.05, compare_kwh=[], load_fractions=[1.0])
    r = ride.run(case, dict(base, soc='fixed'), sub(0.9, 0.95)); c = r['cases'][0]
    add(G, 'powered at 13 h (SOC 0.95)', c['through_13h'], 0.945); add(G, 'powered at 24 h (SOC 0.95)', c['through_24h'], 0.884); add(G, 'powered for 63.45 h (SOC 0.95)', c['through_end'], 0.644)
    r = ride.run(case, dict(base, soc='pool'), sub(0.95, 0.98)); c = r['cases'][0]
    add(G, 'powered at 13 h (dispatch SOC spread)', c['through_13h'], 0.931); add(G, 'powered at 24 h (dispatch SOC spread)', c['through_24h'], 0.865); add(G, 'powered for 63.45 h (dispatch SOC spread)', c['through_end'], 0.561)
    r = finance.run(case, dict(ra_price=10.11)); F = {x['key']: x for x in r['rows']}; G = 'Revenue and payback, RA 10.11, Phase 2 cost'
    add(G, 'net cash flow, home storage-type + AS (USD/yr)', F['res_e2_as']['cfads'], 1228.0, tol=0.001); add(G, 'company base case net cash flow (USD/yr)', F['company']['cfads'], 4773.3, tol=0.001)
    add(G, 'break-even RA price, home storage-type', F['res_e2']['breakeven_ra'], 17.72, tol=0.001)
    progress(1.0, 'Done')
    return dict(rows=rows, all_match=all(r_['match'] for r_ in rows), seconds=round(time.time() - t0, 1))
