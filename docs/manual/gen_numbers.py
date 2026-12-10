"""Write numbers.tex and sweep_table.tex for the manual from the saved runs of the worked examples.
usage: python gen_numbers.py <runs folder>   (the runs folder of the data folder, after the examples of Chapter 5 were run)
Every number quoted in the manual comes from these runs or from dpa.finance."""
import sys, os, json, glob
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
RUNS = sys.argv[1]
metas = [json.load(open(f)) for f in glob.glob(os.path.join(RUNS, '*.meta.json'))]


def run(name_start):
    m = sorted([m for m in metas if m['name'].startswith(name_start)], key=lambda m: -m['created'])
    if not m: raise SystemExit('run not found: ' + name_start)
    return json.load(open(os.path.join(RUNS, m[0]['id'] + '.json'))), m[0]


N = {}
def put(k, v, d=None):
    if isinstance(v, float) and d is not None: v = f'{v:,.{d}f}'
    elif isinstance(v, int): v = f'{v:,}'
    N[k] = str(v).replace('%', r'\%')

# restoration, hs1
r, _ = run('hs1 lost'); a, x = r['modes']['none'], r['modes']['X2']
put('RAdem', a['area_demand_mw'], 2); put('RAnoneMW', a['restored_mw'], 2); put('RAxMW', x['restored_mw'], 2)
put('RAnoneN', a['n_restored']); put('RAxN', x['n_restored']); put('RAarea', a['n_area'])
put('RAgainMW', x['restored_mw'] - a['restored_mw'], 2); put('RAgainPct', r['compare']['restored_mw_gain_pct'], 0)
put('RAcritNone', a['critical_restored_pct'], 1); put('RAcritX', x['critical_restored_pct'], 1)
put('RAcritBkNone', a['critical_with_backup_pct'], 1); put('RAcritBkX', x['critical_with_backup_pct'], 1)
put('RAeensNone', a['eens_mwh'], 2); put('RAeensX', x['eens_mwh'], 2)
put('RAhbNone', a['home_backup_homes']); put('RAhbX', x['home_backup_homes'])
put('RAunits', x['fleet_units']); put('RAunitsArea', x['fleet_units_area']); put('RAunitsRecv', x['fleet_units_receiving'])
put('RApsup', x['support_kw_per_unit'], 2); put('RAcapped', x['units_export_capped'])
put('RAclosedNone', a['n_closed']); put('RAclosedX', x['n_closed']); put('RAadded', r['compare']['customers_added'])
put('RAaddedNoUnit', 100 * r['compare']['added_without_unit_share'], 0); put('RAfleetMW', x['fleet_discharge_mw'], 2)
put('RAratio', (x['restored_mw'] - a['restored_mw']) / x['fleet_discharge_mw'], 2)
put('RAchecks', x['power_flows']); put('RAsec', r['seconds'], 0); put('RAties', r['info']['ties'])
big = max(x['ties'], key=lambda t: t['customers']); put('RAbigTieCust', big['customers']); put('RAbigTieSec', big['sections'])
bign = max(a['ties'], key=lambda t: t['customers']); put('RAbigTieCustNone', bign['customers'])
lim = [l['limit'] for l in x['log'] if l['limit'].startswith('thermal')]
el = lim[0].split(' ')[1] if lim else 'none'; put('RAlimitEl', r'\texttt{' + el.replace('_', r'\_') + '}')
limn = [l['limit'] for l in a['log'] if l['limit'].startswith('thermal')]
put('RAlimitElNone', r'\texttt{' + (limn[0].split(' ')[1] if limn else 'none').replace('_', r'\_') + '}')
# Mission-type
r, _ = run('Mission-type:'); a, x = r['modes']['none'], r['modes']['X2']
put('MXdem', a['area_demand_mw'], 2); put('MXnoneMW', a['restored_mw'], 2); put('MXxMW', x['restored_mw'], 2)
put('MXnoneN', a['n_restored']); put('MXxN', x['n_restored']); put('MXgainPct', r['compare']['restored_mw_gain_pct'], 0)
put('MXcritNone', a['critical_restored_pct'], 1); put('MXcritX', x['critical_restored_pct'], 1); put('MXunits', x['fleet_units'])
put('MXaddedNoUnit', 100 * r['compare']['added_without_unit_share'], 0); put('MXhbX', x['home_backup_homes']); put('MXhbNone', a['home_backup_homes'])
# relief
r, _ = run('Feeder 813'); st = r['strategies']; h = r['info']['hours']
put('RLunits', r['info']['units']); put('RLpfourh', r['info']['p4h_mw'], 2); put('RLrated', r['info']['rated_amps'], 0)
for k, n in (('none', 'RLnone'), ('tou_x0', 'RLtou'), ('market_x2', 'RLmkt'), ('aware_x0', 'RLxz'), ('aware_x2', 'RLxt')):
    put(n + 'Pct', st[k]['max_loading_pct'], 1); put(n + 'Min', st[k]['minutes_over_100']); put(n + 'Ah', st[k]['overload_amp_h'], 1)
    put(n + 'Amps', st[k]['max_amps'], 1); put(n + 'Peak', st[k]['peak_mw'], 2); put(n + 'Vmax', st[k]['vmax'], 3)
    if 'fleet_discharge_mwh' in st[k]: put(n + 'MWh', st[k]['fleet_discharge_mwh'], 2)
over = [hh for hh, p in zip(h, st['none']['loading_pct']) if p > 100]
fmt = lambda t: f'{int(t):02d}:{int(round((t % 1) * 60)):02d}'
put('RLovStart', fmt(min(over))); put('RLovEnd', fmt(max(over) + 0.25))
ipk = max(range(len(h)), key=lambda j: st['none']['loading_pct'][j]); put('RLpeakTime', fmt(h[ipk]))
put('RLenergyRatio', st['market_x2']['fleet_discharge_mwh'] / st['aware_x2']['fleet_discharge_mwh'], 1)
# home backup
r, _ = run('Mission-type homes'); I = r['info']; c = r['cases']
put('RDhomes', I['homes']); put('RDload', I['mean_load_kw'], 2); put('RDexp', I['expected_outage_h'], 1)
put('RDsocMean', I['soc_mean'], 2); put('RDsocTen', I['soc_p10'], 2); put('RDeFifty', I['event_energy_kwh_p10_50_90'][1], 0)
put('RDeTen', I['event_energy_kwh_p10_50_90'][0], 0); put('RDeNinety', I['event_energy_kwh_p10_50_90'][2], 0)
def case(E, fr): return next(z for z in c if abs(z['E'] - E) < 1e-6 and abs(z['load_fraction'] - fr) < 1e-6)
for E, fr, n in ((79.8, 1.0, 'RDu'), (79.8, 0.5, 'RDuh'), (13.5, 1.0, 'RDs'), (13.5, 0.5, 'RDsh')):
    z = case(E, fr); put(n + 'Thirteen', 100 * z['through_13h'], 1); put(n + 'TwentyFour', 100 * z['through_24h'], 1)
    put(n + 'End', 100 * z['through_end'], 1); put(n + 'Avoid', 100 * z['outage_hours_avoided_share'], 1)
    put(n + 'Med', z['hours_p10_50_90'][1], 1); put(n + 'Ten', z['hours_p10_50_90'][0], 1)
# finance (RA 10.11, Phase 2 cost)
from dpa import case as C, finance as F
fr = {x['key']: x for x in F.run(C.Case('sfo_p1u_2017'), dict(ra_price=10.11))['rows']}
for k, n in (('res_e2', 'FNetwo'), ('res_e2_as', 'FNas'), ('res_e2_as_elrp_hi', 'FNelrp'), ('ci', 'FNci'), ('ci_b19', 'FNbnine'), ('company', 'FNco'), ('res_e1', 'FNeone')):
    put(n + 'CF', fr[k]['cfads'], 0); put(n + 'Gross', fr[k]['market_gross'], 0)
    put(n + 'PB', fr[k]['simple_payback'] if fr[k]['simple_payback'] else 0, 1); put(n + 'PBitc', fr[k]['simple_payback_itc'] if fr[k]['simple_payback_itc'] else 0, 1)
    put(n + 'BE', fr[k]['breakeven_ra'], 2); put(n + 'BEitc', fr[k]['breakeven_ra_itc'], 2)
# sweep
rows = sorted([m for m in metas if m['name'].startswith('Fleet share sweep')], key=lambda m: float(m['name'].split('=')[-1].rstrip(']')))
lines = []
for m in rows:
    rr = json.load(open(os.path.join(RUNS, m['id'] + '.json'))); xx = rr['modes']['X2']
    s = float(m['name'].split('=')[-1].rstrip(']'))
    tr = {t['rule']: t['restored_mw'] for t in rr['info'].get('dispatch_trials', [])}
    full = tr.get('full support'); env = tr.get('support within the load of each service transformer and phase')
    used = {'full support': 'full', 'units idle': 'idle'}.get(xx.get('dispatch_used'), 'local load')
    used = 'no units' if xx['fleet_units'] == 0 else used
    lines.append(f"{100 * s:.0f}\\% & {xx['fleet_units']:,} & {full:.2f} & {env:.2f} & {xx['restored_mw']:.2f} & {used} & {xx['n_restored']:,} & {xx['critical_restored_pct']:.1f} \\\\")
open('sweep_table.tex', 'w').write('\n'.join(lines) + '\n')
with open('numbers.tex', 'w') as f:
    f.write('% generated by gen_numbers.py from the saved runs of the worked examples\n')
    for k, v in N.items(): f.write(f'\\newcommand{{\\{k}}}{{{v}}}\n')
print(len(N), 'numbers;', len(lines), 'sweep rows')
