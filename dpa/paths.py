"""Application folders.
- APP_DIR: program files (read only when packaged). Holds ui/ and cases/ (built-in cases).
- DATA_DIR: per-user folder for prepared cases, imported cases, saved runs and logs.
  macOS: ~/Library/Application Support/CustomerStorageGridAnalyzer; Windows: %LOCALAPPDATA%/CustomerStorageGridAnalyzer;
  Linux: ~/.local/share/CustomerStorageGridAnalyzer. The environment variable DPA_DATA_DIR overrides it."""
import os, sys

VERSION = '1.1.2'

if getattr(sys, 'frozen', False):
    APP_DIR = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _data_dir():
    if os.environ.get('DPA_DATA_DIR'): return os.environ['DPA_DATA_DIR']
    new = _platform_dir('CustomerStorageGridAnalyzer')
    old = _platform_dir('DuoPowerAnalyzer')  # folder of version 1.1.0 and earlier
    if not os.path.exists(new) and os.path.isdir(old):
        try: os.rename(old, new)
        except OSError: return old
    return new


def _platform_dir(name):
    home = os.path.expanduser('~')
    if sys.platform == 'darwin': return os.path.join(home, 'Library', 'Application Support', name)
    if os.name == 'nt': return os.path.join(os.environ.get('LOCALAPPDATA', home), name)
    return os.path.join(home, '.local', 'share', name)


DATA_DIR = _data_dir()
BUILTIN_CASES = os.path.join(APP_DIR, 'cases')
USER_CASES = os.path.join(DATA_DIR, 'cases')        # imported cases (source form)
WORK = os.path.join(DATA_DIR, 'work')               # prepared working copies (OpenDSS tree, binary profiles)
RUNS = os.path.join(DATA_DIR, 'runs')               # saved results
UI_DIR = os.path.join(APP_DIR, 'ui')
for d in (DATA_DIR, USER_CASES, WORK, RUNS): os.makedirs(d, exist_ok=True)
