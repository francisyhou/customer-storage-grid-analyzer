"""Background jobs. Each analysis runs in its own worker process (fresh OpenDSS state, no shared globals); the worker
sends progress messages through a queue. Jobs run one at a time in submission order."""
import multiprocessing as mp, threading, queue, time, uuid, traceback, json, os
from . import paths, store

_ctx = mp.get_context('spawn')


def _worker(kind, case_id, params, q):
    try:
        from . import case as C
        prog = lambda f, m: q.put(('p', float(f), str(m)))
        c = C.Case(case_id)
        if kind != 'prepare' and not c.ready(): c.prepare(prog)
        if kind == 'prepare': c.prepare(prog); res = dict(ok=True)
        elif kind == 'restoration':
            from . import restore; res = restore.run(c, params, prog)
        elif kind == 'relief':
            from . import relief; res = relief.run(c, params, prog)
        elif kind == 'ride':
            from . import ride; res = ride.run(c, params, prog)
        elif kind == 'verify':
            from . import verify; res = verify.run(c, params, prog)
        elif kind == 'elements':
            from . import netinfo; res = netinfo.elements(c)
        elif kind == 'import':
            from . import importer; res = importer.import_case(params, prog)
        else: raise ValueError('unknown job kind ' + kind)
        q.put(('r', res))
    except Exception as e:
        q.put(('e', f'{type(e).__name__}: {e}', traceback.format_exc()))


class Job:
    def __init__(self, kind, case_id, params, name='', save=True, group=None):
        self.id = uuid.uuid4().hex[:10]; self.kind = kind; self.case_id = case_id; self.params = params; self.name = name
        self.save = save; self.group = group
        self.state = 'queued'; self.progress = 0.0; self.message = 'Waiting'; self.result = None; self.error = None
        self.run_id = None; self.created = time.time(); self.proc = None; self.cancelled = False

    def info(self):
        return dict(id=self.id, kind=self.kind, case=self.case_id, name=self.name, state=self.state, progress=round(self.progress, 3),
                    message=self.message, error=self.error, run_id=self.run_id, group=self.group,
                    elapsed=round(time.time() - self.created, 1))


class Manager:
    def __init__(self):
        self.jobs = {}; self.q = queue.Queue(); self.lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    def submit(self, kind, case_id, params, name='', save=True, group=None, after=None):
        j = Job(kind, case_id, params, name, save, group); j.after = after
        with self.lock: self.jobs[j.id] = j
        self.q.put(j); return j

    def cancel(self, jid):
        j = self.jobs.get(jid)
        if not j: return False
        j.cancelled = True
        if j.proc and j.proc.is_alive(): j.proc.terminate()
        if j.state == 'queued': j.state = 'cancelled'
        return True

    def _loop(self):
        while True:
            j = self.q.get()
            if j.cancelled: j.state = 'cancelled'; continue
            j.state = 'running'; j.message = 'Starting'; j.created = time.time()
            mq = _ctx.Queue(); p = _ctx.Process(target=_worker, args=(j.kind, j.case_id, j.params, mq), daemon=True)
            j.proc = p; p.start()
            while True:
                try: msg = mq.get(timeout=0.5)
                except queue.Empty:
                    if not p.is_alive():
                        if j.cancelled: j.state = 'cancelled'; j.message = 'Cancelled'
                        elif j.state == 'running': j.state = 'error'; j.error = 'The worker stopped without a result.'
                        break
                    continue
                if msg[0] == 'p': j.progress, j.message = msg[1], msg[2]
                elif msg[0] == 'r':
                    j.result = msg[1]; j.progress = 1.0; j.message = 'Done'
                    if j.save and j.kind in ('restoration', 'relief', 'ride'):
                        j.run_id = store.save(j.kind, j.case_id, j.name, j.params, j.result, group=j.group)
                    j.state = 'done'
                    if j.after:
                        try: j.after(j)
                        except Exception: pass
                    break
                elif msg[0] == 'e':
                    j.state = 'error'; j.error = msg[1]; j.trace = msg[2]; break
            p.join(timeout=5)
