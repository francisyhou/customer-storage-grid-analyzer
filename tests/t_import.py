import sys, json, time
sys.path.insert(0, '.')
from dpa import importer
t = time.time()
r = importer.import_case(json.loads(sys.argv[1]), lambda f, m: print(round(f, 2), m) if int(f * 100) % 10 == 0 else None)
print(r, round(time.time() - t))
