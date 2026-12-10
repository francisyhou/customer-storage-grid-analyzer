"""Local HTTP server: serves the user interface (ui/) and a JSON API at /api/<method>. Binds to 127.0.0.1 only."""
import json, os, threading, mimetypes, traceback, subprocess, sys, time
mimetypes.add_type('image/svg+xml', '.svg'); mimetypes.add_type('application/javascript', '.js')
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from . import paths, store, jobs, case as C

MGR = None
SWEEPS = {}


def _case(cid): return C.Case(cid)


class API:
    def version(self): return dict(version=paths.VERSION, data_dir=paths.DATA_DIR)

    def cases(self): return C.list_cases()

    def case_summary(self, case_id): return _case(case_id).summary()

    def prepare(self, case_id): return MGR.submit('prepare', case_id, {}, save=False).info()

    def map(self, case_id):
        from . import netinfo; return netinfo.map_data(_case(case_id))

    def elements(self, case_id):
        c = _case(case_id); f = os.path.join(c.work, 'elements.json')
        if os.path.exists(f): return dict(ready=True, elements=json.load(open(f)))
        j = MGR.submit('elements', case_id, {}, save=False); return dict(ready=False, job=j.info())

    def defaults(self, case_id):
        from . import unit as U
        c = _case(case_id); s = c.summary()
        return dict(unit=U.Unit().to_dict(), events=s['events'], outages=s['outages'], fleets=s['fleets'], relief=s['relief'],
                    curve=s['restoration_curve'], feeders=[f['feeder'] for f in s['feeders']])

    def run(self, kind, case_id, params, name=''):
        return MGR.submit(kind, case_id, params, name=name).info()

    def job(self, job_id):
        j = MGR.jobs.get(job_id)
        if not j: return None
        d = j.info()
        if j.state == 'done' and j.kind in ('elements', 'import', 'prepare', 'verify'): d['result'] = j.result
        return d

    def jobs(self): return [j.info() for j in sorted(MGR.jobs.values(), key=lambda j: -j.created)][:50]

    def cancel(self, job_id): return MGR.cancel(job_id)

    def runs(self): return store.list_runs()

    def run_get(self, run_id): return store.get(run_id)

    def run_delete(self, run_id): store.delete(run_id); return True

    def run_rename(self, run_id, name): store.rename(run_id, name); return True

    def export(self, run_id): return dict(folder=store.export(run_id))

    def open_folder(self, path):
        if sys.platform == 'darwin': subprocess.Popen(['open', path])
        elif os.name == 'nt': os.startfile(path)
        else: subprocess.Popen(['xdg-open', path])
        return True

    def finance(self, case_id, params, save=False, name=''):
        from . import finance as Fn
        c = _case(case_id) if case_id else None
        r = Fn.run(c, params)
        if save: r['run_id'] = store.save('finance', case_id, name, params, r)
        return r

    def finance_presets(self, case_id, ra_price=10.11, p4h=14.364):
        from . import finance as Fn
        return dict(general=Fn.DEFAULTS, scenarios=Fn.presets(_case(case_id), float(ra_price), float(p4h)))

    def sweep(self, kind, case_id, params, path, values, name=''):
        """one run per value of params[path] (dotted path); returns the sweep id"""
        sid = 'sw' + str(int(time.time() * 1000))[-8:]
        SWEEPS[sid] = dict(id=sid, kind=kind, path=path, values=values, jobs=[], name=name)
        for v in values:
            p = json.loads(json.dumps(params)); d = p; keys = path.split('.')
            for k in keys[:-1]: d = d.setdefault(k, {})
            d[keys[-1]] = v
            j = MGR.submit(kind, case_id, p, name=f'{name or kind} [{path}={v}]', group=sid)
            SWEEPS[sid]['jobs'].append(j.id)
        return SWEEPS[sid]

    def sweep_status(self, sweep_id):
        s = SWEEPS.get(sweep_id)
        if not s: return None
        js = [MGR.jobs[j].info() for j in s['jobs']]
        res = []
        for v, j in zip(s['values'], js):
            r = store.get(j['run_id']) if j['run_id'] else None
            res.append(dict(value=v, state=j['state'], progress=j['progress'], message=j['message'], error=j['error'], run_id=j['run_id'],
                            summary=r['meta']['summary'] if r else None))
        return dict(s, items=res)

    def verify(self, case_id): return MGR.submit('verify', case_id, {}, save=False).info()

    def import_case(self, params): return MGR.submit('import', None, params, save=False).info()

    def delete_case(self, case_id):
        import shutil
        d = os.path.join(paths.USER_CASES, case_id)
        if os.path.isdir(d): shutil.rmtree(d)
        w = os.path.join(paths.WORK, case_id)
        if os.path.isdir(w): shutil.rmtree(w)
        return True

    def open_manual(self):
        f = os.path.join(paths.UI_DIR, 'manual.pdf')
        if not os.path.exists(f): raise FileNotFoundError('the manual is not bundled with this build')
        if WINDOW[0] is not None: self.open_folder(f); return dict(url=None)
        return dict(url='/manual.pdf')

    def pick_folder(self):
        return _dialog('folder')

    def pick_file(self, kind='csv'):
        return _dialog('file', kind)


WINDOW = [None]


def _clean(o):
    import math
    if isinstance(o, float): return o if math.isfinite(o) else None
    if isinstance(o, dict): return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [_clean(v) for v in o]
    if hasattr(o, 'item'): return _clean(o.item())
    return o


def _dialog(what, kind=None):
    """native file dialog when running in the desktop window; None otherwise (the user types the path)"""
    w = WINDOW[0]
    if w is None: return None
    import webview
    if what == 'folder': r = w.create_file_dialog(webview.FOLDER_DIALOG)
    else:
        ft = ('CSV files (*.csv)', 'All files (*.*)') if kind == 'csv' else ('OpenDSS files (*.dss)', 'All files (*.*)')
        r = w.create_file_dialog(webview.OPEN_DIALOG, file_types=ft)
    return r[0] if r else None


class Handler(BaseHTTPRequestHandler):
    api = API()

    def log_message(self, *a): pass

    def _send(self, code, body, ctype='application/json'):
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        p = self.path.split('?')[0]
        if p == '/': p = '/index.html'
        f = os.path.normpath(os.path.join(paths.UI_DIR, p.lstrip('/')))
        if not f.startswith(os.path.normpath(paths.UI_DIR)) or not os.path.isfile(f): return self._send(404, b'not found', 'text/plain')
        self._send(200, open(f, 'rb').read(), mimetypes.guess_type(f)[0] or 'application/octet-stream')

    def do_POST(self):
        if not self.path.startswith('/api/'): return self._send(404, b'{}')
        name = self.path[5:]
        try:
            n = int(self.headers.get('Content-Length', 0)); args = json.loads(self.rfile.read(n) or b'{}')
            fn = getattr(self.api, name, None)
            if fn is None or name.startswith('_'): raise AttributeError('unknown method ' + name)
            out = fn(**args); body = json.dumps(dict(ok=True, data=_clean(out)), allow_nan=False, default=str).encode()
        except Exception as e:
            body = json.dumps(dict(ok=False, error=f'{type(e).__name__}: {e}', trace=traceback.format_exc())).encode()
        self._send(200, body)


def start(port=0):
    global MGR
    MGR = jobs.Manager()
    srv = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]
