"""Smoke test of a running Customer Storage Grid Analyzer (source or packaged): prepares the built-in case and runs a home-backup and
a restoration case through the HTTP API, then checks two reference numbers.
usage: python tests/smoke_api.py <port>"""
import sys, json, time, urllib.request

PORT = int(sys.argv[1])


def api(_method, **args):
    for _ in range(60):
        try:
            r = urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{PORT}/api/{_method}', data=json.dumps(args).encode(),
                                                              headers={'Content-Type': 'application/json'}), timeout=30)
            d = json.loads(r.read())
            if not d['ok']: raise RuntimeError(d['error'])
            return d['data']
        except urllib.error.URLError:
            time.sleep(2)
    raise RuntimeError('server not reachable')


def wait(job):
    for _ in range(600):
        j = api('job', job_id=job['id'])
        if j['state'] in ('done', 'error'):
            if j['state'] == 'error': raise RuntimeError(j['error'])
            return j
        time.sleep(2)
    raise RuntimeError('timeout')


print(api('version'))
wait(api('prepare', case_id='sfo_p1u_2017'))
j = wait(api('run', kind='ride', case_id='sfo_p1u_2017', name='smoke ride',
             params=dict(day=349, hour=13, fleet=dict(kind='case', name='mx_targeted'), feeders=['p1uhs1_1247--p1udt1324', 'p1uhs1_1247--p1udt716'], floor=0.05)))
r = api('run_get', run_id=j['run_id'])['result']['cases'][0]; print('ride', r['through_13h'], r['through_24h'], r['through_end'])
assert abs(r['through_24h'] - 0.884) < 1e-6
j = wait(api('run', kind='restoration', case_id='sfo_p1u_2017', name='smoke restoration', params=dict(outage='hs1', day=353, hour=13, hours=2, modes=['X2'])))
r = api('run_get', run_id=j['run_id'])['result']['modes']['X2']; print('restoration', r['restored_mw'], r['n_restored'])
assert abs(r['restored_mw'] - 6.26) < 1e-6 and r['n_restored'] == 2281
print('SMOKE TEST PASSED')
