# Customer Storage Grid Analyzer

Desktop program that computes what a fleet of home storage units does for a distribution network. Every network result comes from an unbalanced three-phase OpenDSS power flow.

Analyses: substation-outage restoration through ties, bottleneck relief, home backup during long outages, revenue and payback. Built-in case: NREL SMART-DS SFO P1U (2017). Other OpenDSS networks can be imported.

- Installers: see Releases (macOS Apple silicon `.dmg`, Windows `.zip`), built by `.github/workflows/build.yml`.
- Manual: PDF in the app (Help > User manual) and at [ui/manual.pdf](ui/manual.pdf). LaTeX source in docs/manual. Build it with three runs of xelatex after `python3 docs/manual/gen_numbers.py <runs folder>`.
- Run from source (Python 3.13): `pip install -r requirements.txt` then `python app/main.py`.

## Layout

| Path | Content |
|---|---|
| `app/main.py` | entry point: local server and desktop window |
| `dpa/` | computation (case, restoration, bottleneck relief, home backup, finance, import, verification) and the local API |
| `ui/` | interface (HTML, JavaScript, Plotly) |
| `cases/sfo_p1u_2017/` | built-in case; the load profiles are stored in 45 MB parts under `profiles_parts/` |
| `packaging/` | PyInstaller spec and the script that built the built-in case from the v6 validation data |
| `tests/` | smoke test through the API and engine tests |

The Case page has a button that reruns the built-in reference cases and compares 23 numbers with stored reference values.
