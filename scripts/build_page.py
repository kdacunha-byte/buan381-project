"""Bundle the activity into one offline HTML file; no third-party browser code."""
from pathlib import Path
import json, html
ROOT=Path(__file__).resolve().parents[1]
def read(p): return (ROOT/p).read_text()
def script(s): return s.replace('</script','<\\/script')
prose=json.loads(read('content/student-prose.json'))
assert prose['introduction'].strip() and all(prose['parts'][str(i)].strip() for i in range(1,9))
assert all(prose['closing'][key].strip() for key in ('f1','cyber','comparison'))
scripts=''
for name in ('replication.R','replication.py'):
    path=ROOT/'scripts'/name
    code=path.read_text()
    scripts+=f'<details><summary>{name} — full replication source</summary><pre id="source-{name}">{html.escape(code)}</pre></details>'
source=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="description" content="An interactive BUAN/ECON 381 lab comparing predictive models for F1 lap times and phishing URLs."><title>Race pace & phishing risk | Predictive analytics</title><style>{read('src/style.css')}</style></head><body>
<header><div class="eyebrow">BUAN / ECON 381 · Predictive analytics</div><h1>Race pace.<br>Phishing risk.<br>Which model generalizes?</h1><p>Two datasets. Eleven candidate models. Explore the evidence, select with cross-validation, and test whether tuning helps.</p><div class="badges"><span class="badge">1,006 Bahrain race laps</span><span class="badge">2,000 labeled URLs</span><span class="badge">Computed live · Works offline</span></div></header>
<nav aria-label="Activity parts" id="nav"></nav><main id="app"></main><footer><div style="max-width:1200px;margin:auto"><h3>Replication scripts</h3><p>The same rows, folds, feature definitions and penalty scaling are used in JavaScript, R and Python. Source data and run instructions accompany the project.</p>{scripts}<p>Sources: <a href="https://openf1.org/docs/">OpenF1</a> · <a href="https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset">PhiUSIIL / UCI</a>. Attribution and scope details appear in the data cards and codebook.</p></div></footer>
<script type="application/json" id="datasets">{script(read('data/cleaned/embedded.json'))}</script><script type="application/json" id="student-prose">{script(read('content/student-prose.json'))}</script><script id="engine-source">{script(read('src/engine.js'))}</script><script>{script(read('src/app.js'))}</script></body></html>'''
(ROOT/'index.html').write_text(source)
print(f'Built index.html: {len(source.encode()):,} bytes; data, styles, engine, charts and scripts embedded.')
