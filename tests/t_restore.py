import sys, json, time
sys.path.insert(0, '.')
from dpa import case as C, restore as R
c = C.Case('sfo_p1u_2017')
p = json.loads(sys.argv[1])
res = R.run(c, p, lambda f, m: None)
for m, ev in res['modes'].items():
    print(m, {k: ev[k] for k in ('n_area','n_restored','area_demand_mw','restored_mw','critical_restored_pct','critical_with_backup_pct','home_backup_homes','eens_mwh','fleet_units','support_kw_per_unit','units_export_capped','power_flows')})
print(res.get('compare'), res['info'], res['seconds'])
json.dump(res, open(sys.argv[2], 'w'))
