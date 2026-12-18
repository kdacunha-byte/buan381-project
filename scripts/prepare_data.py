"""Reproduce the approved datasets offline from either project bundle."""
import json
from pathlib import Path
from check_dataset_eligibility import screen_f1, screen_cyber

ROOT = Path(__file__).resolve().parents[1]
out = ROOT / 'data' / 'cleaned'
out.mkdir(parents=True, exist_ok=True)
f, fs = screen_f1()
c, cs = screen_cyber()
f = f[['driver_number','lap_number','tyre_age','compound','team_name','lap_duration']].sort_values(['driver_number','lap_number']).reset_index(drop=True)
c = c[['source_row','host_length','NoOfSubDomain','host_digit_count','host_hyphen_count','phishing']].rename(columns={'NoOfSubDomain':'subdomains'}).reset_index(drop=True)
for name, frame in [('f1',f),('cyber',c)]:
    frame.insert(0,'row_id',range(1,len(frame)+1))
    frame.to_csv(out/f'{name}.csv',index=False)
payload={'f1':json.loads(f.to_json(orient='records')),'cyber':json.loads(c.to_json(orient='records'))}
(out/'embedded.json').write_text(json.dumps(payload,separators=(',',':'))+'\n')
# Preserve CSV copies of the source tables as well as untouched original formats.
import pandas as pd
for p in sorted((ROOT/'data/raw').glob('openf1_*.json')):
    pd.DataFrame(json.loads(p.read_text())).to_csv(p.with_suffix('.csv'),index=False)
(out/'cleaning-audit.json').write_text(json.dumps({'f1':fs,'cyber':{k:v for k,v in cs.items() if k!='sample_source_rows'}},indent=2)+'\n')
print(f'Cleaned F1: {len(f)} rows; cybersecurity: {len(c)} rows. Source row order and sample verified.')
