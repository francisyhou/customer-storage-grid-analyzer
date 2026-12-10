"""Build the built-in case folder cases/sfo_p1u_2017 from the v6 validation data package.
usage: python3 packaging/build_builtin_case.py <source data root> <profiles npz>
The source root holds data/, demo/ and results/ of the original study."""
import sys, os, json, pickle, shutil, re, datetime as dt, numpy as np

ROOT, NPZ = sys.argv[1], sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'cases', 'sfo_p1u_2017')
os.makedirs(OUT, exist_ok=True)
OD = ROOT + '/data/scenarios/base_timeseries/opendss'

# 1. OpenDSS tree (without the analysis folder)
dst = os.path.join(OUT, 'opendss')
if os.path.exists(dst): shutil.rmtree(dst)
shutil.copytree(OD, dst, ignore=shutil.ignore_patterns('analysis', '*.png'))

# 2. shape list from LoadShapes_sng.dss (name, kW file, kvar file)
shapes = []
for m in re.finditer(r'New Loadshape\.(\S+).*?mult=\(sngfile=[^)]*?([^/)]+)\.sng\)\s*qmult=\(sngfile=[^)]*?([^/)]+)\.sng\)',
                     open(OD + '/LoadShapes_sng.dss').read()):
    shapes.append(list(m.groups()))
os.remove(os.path.join(dst, 'LoadShapes_sng.dss'))

# 3. profiles
if not os.path.exists(os.path.join(OUT, 'profiles.npz')):
    shutil.copy(NPZ, os.path.join(OUT, 'profiles.npz'))

# 4. topology
T = pickle.load(open(ROOT + '/results/p1u_topology_hosting.pkl', 'rb'))
json.dump(dict(cust=T['cust'], xf=T['xf'], rows=T['rows']), open(os.path.join(OUT, 'topology.json'), 'w'))
shutil.copy(ROOT + '/demo/i3_sections_v5.json', os.path.join(OUT, 'sections.json'))

# 5. Mission-type fleet and the December-Saturday SOC pool of the market dispatch
F = json.load(open(ROOT + '/demo/mx/fleet.json'))
json.dump(F, open(os.path.join(OUT, 'fleet_mx.json'), 'w'))
z = np.load(ROOT + '/demo/M_M4_E2_n208_f20_w10.npz'); e = z['e']; K0 = F['info']['K0']
sats = [d * 96 + 52 for d in range(334, 365) if (dt.date(2017, 1, 1) + dt.timedelta(d)).weekday() == 5]
np.savez_compressed(os.path.join(OUT, 'soc_pool.npz'), dec_sat_1300=np.concatenate([e[:, k] / 79.8 for k in sats]),
                    soc_at_mx_start=np.array([float(np.mean(e[:, K0]) / 79.8)]))

# 6. finance inputs of the validated ledger
L = json.load(open(ROOT + '/demo/M_ledger.json')); DM = json.load(open(ROOT + '/demo/N2_joint.json'))['summary']
fin = dict(arb_e1=L['M4_E1']['energy_net_usd_mean'], arb_e2=L['M4_E2']['energy_net_usd_mean'],
           as_e1=L['M4_E1']['as']['spin_nonspin'],
           as_e2=L['M4_E2']['as']['up_best_of_regup_spin_nonspin'] + L['M4_E2']['as']['regdown'],
           ra_e1_10_11=L['RA']['2026 最终基准 10.11']['E1_usd_mean'], ra_e1_26_26=L['RA']['2024 最终基准 26.26']['E1_usd_mean'],
           bill_b10=DM['saving_joint_usd_B-10']['mean'], bill_b19=DM['saving_joint_usd_B-19']['mean'])
json.dump(fin, open(os.path.join(OUT, 'finance_inputs.json'), 'w'), indent=1)

HS1_CMDS = ['Edit Line.sb8_p1uhs1_1247_403 enabled=no', 'Edit Line.sb8_p1uhs1_1247_95 enabled=no', 'Edit Line.sb8_p1uhs1_1247_96 enabled=no']
HS0_HEADS = ['l(r:p1udt1470-p1uhs0_1247)', 'l(r:p1udt942-p1uhs0_1247)', 'l(r:p1udt104-p1uhs0_1247)',
             'l(r:p1udt1469-p1uhs0_1247)', 'l(r:p1udt1472-p1uhs0_1247)']
case = dict(
    id='sfo_p1u_2017', name='SMART-DS SFO P1U (2017)', builtin=True,
    description='NREL SMART-DS v1.0, San Francisco region P1U: 4 substations (69/12.47 kV), 10 feeders, 8,896 customers, '
                '15-minute load profiles for 2017. Unbalanced three-phase OpenDSS model.',
    opendss='opendss', master='Master_qsts.dss', shapes_file='LoadShapes_sng.dss', shapes=shapes,
    profiles='profiles.npz', npts=35040, dt_h=0.25, year=2017, dst_days=[69, 308], tz='PST (UTC-8), local clock with DST',
    substations={'hs0': [f for f in sorted({c['feeder'] for c in T['cust']}) if f.startswith('p1uhs0')],
                 'hs1': ['p1uhs1_1247--p1udt1324', 'p1uhs1_1247--p1udt716'],
                 'hs2': ['p1uhs2_1247--p1udt813'], 'hs3': ['p1uhs3_1247--p1udt1696', 'p1uhs3_1247--p1udt1824']},
    outages=[
        dict(id='hs1', label='Substation hs1 lost (feeders 1324 and 716)', cmds=HS1_CMDS, area_cmds=HS1_CMDS),
        dict(id='hs0_hs1', label='Substations hs0 and hs1 lost (Mission-type); hs0 waits for repair',
             cmds=HS1_CMDS + [f'Edit Line.{h} enabled=no' for h in HS0_HEADS], area_cmds=HS1_CMDS),
    ],
    events=[dict(label='2017-09-01 16:00 PDT (Friday, hot afternoon)', day=243, hour=16.0),
            dict(label='2017-12-01 13:00 PST (Friday)', day=334, hour=13.0),
            dict(label='2017-12-13 13:00 PST (Wednesday)', day=346, hour=13.0),
            dict(label='2017-12-16 13:00 PST (Saturday, Mission-type case)', day=349, hour=13.0),
            dict(label='2017-12-18 13:00 PST (Monday)', day=351, hour=13.0)],
    fleets=dict(mx_targeted=dict(file='fleet_mx.json', key='targeted', label='Mission-type targeted placement (1,137 homes on hs1 and receiving feeders)'),
                mx_random=dict(file='fleet_mx.json', key='random', label='Mission-type random placement')),
    relief=dict(label='Feeder 813 substation conductor (480 A)', element='Line.sb1_p1uhs2_1247_35', rating_a=480.0,
                watch=['Line.sb1_p1uhs2_1247_35', 'Line.l(r:p1udt813-p1uhs2_1247)', 'Transformer.sb1_p1uhs2_1247_trans_29'],
                feeder='p1udt813', day=243),
    restoration_curve=dict(label='PG&E San Francisco outage of 20 to 23 Dec 2025 (public milestones)',
                           hours=[0, 2.5, 7.7, 8.5, 10.0, 13.0, 18.0, 25.0, 52.0, 63.45],
                           share_out=[1.0, 1.0, 0.754, 0.25, 0.27, 0.20, 0.154, 0.123, 0.029, 0.0]),
    critical=dict(share=0.10, seed=10),
)
json.dump(case, open(os.path.join(OUT, 'case.json'), 'w'), indent=1)
print('built', OUT, 'shapes', len(shapes))
