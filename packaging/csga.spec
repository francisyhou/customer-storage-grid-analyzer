# PyInstaller spec for Customer Storage Grid Analyzer (macOS .app and Windows folder build)
import os, sys
from PyInstaller.utils.hooks import collect_all, collect_submodules
ROOT = os.path.abspath(os.path.join(SPECPATH, '..'))
datas = [(os.path.join(ROOT, 'ui'), 'ui'), (os.path.join(ROOT, 'cases'), 'cases')]
binaries = []; hidden = collect_submodules('dpa') + collect_submodules('scipy.optimize')
for pkg in ('opendssdirect', 'dss', 'dss_python_backend', 'webview'):
    try:
        d, b, h = collect_all(pkg); datas += d; binaries += b; hidden += h
    except Exception as e:
        print('collect_all failed for', pkg, e)
a = Analysis([os.path.join(ROOT, 'app', 'main.py')], pathex=[ROOT], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=['tkinter', 'matplotlib', 'pandas', 'IPython', 'PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'pkg_resources', 'setuptools'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='CustomerStorageGridAnalyzer', console=False, debug=False, strip=False, upx=False,
          icon=os.path.join(ROOT, 'packaging', 'icon.icns' if sys.platform == 'darwin' else 'icon.ico') if os.path.exists(os.path.join(ROOT, 'packaging', 'icon.ico')) else None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='CustomerStorageGridAnalyzer')
if sys.platform == 'darwin':
    app = BUNDLE(coll, name='Customer Storage Grid Analyzer.app', bundle_identifier='edu.vt.customer-storage-grid-analyzer',
                 icon=os.path.join(ROOT, 'packaging', 'icon.icns') if os.path.exists(os.path.join(ROOT, 'packaging', 'icon.icns')) else None,
                 info_plist={'CFBundleShortVersionString': '1.0.0', 'NSHighResolutionCapable': True})
