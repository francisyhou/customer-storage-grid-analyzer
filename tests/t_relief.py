import sys, json
sys.path.insert(0, '.')
from dpa import case as C, relief as RL
c = C.Case('sfo_p1u_2017'); r = c.meta['relief']
p = dict(element=r['element'], rating_a=r['rating_a'], watch=r['watch'], feeder=r['feeder'], day=r['day'], share=0.10)
res = RL.run(c, p, lambda f, m: None)
for k, v in res['strategies'].items(): print(k, {a: b for a, b in v.items() if not isinstance(b, list)})
print(res['info']['units'], res['seconds'])
