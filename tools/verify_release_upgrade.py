"""Read-only preservation audit around the production schema-6 -> 8 update."""
import argparse
import base64
import hashlib
import json
import sqlite3
from rpg_platform.config import ROOT
from rpg_platform.database import MIGRATIONS

def snapshot():
    path=ROOT/'data/platform.sqlite3';tables={}
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name!='schema_migrations'"):
            rows=[list(row) for row in db.execute('SELECT * FROM "'+name.replace('"','""')+'"')]
            encoded=sorted(json.dumps(row,sort_keys=True,default=lambda b:base64.b64encode(b).decode()) for row in rows)
            tables[name]={'rows':len(rows),'sha256':hashlib.sha256(json.dumps(encoded).encode()).hexdigest()}
        migrations=[list(row) for row in db.execute('SELECT version,name,checksum,applied_at FROM schema_migrations ORDER BY version')]
        result={'tables':tables,'migrations':migrations,'quick_check':db.execute('PRAGMA quick_check').fetchone()[0],'foreign_key_violations':list(db.execute('PRAGMA foreign_key_check'))}
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--capture',action='store_true');args=parser.parse_args();path=ROOT/'work/pre-release-fingerprints.json';current=snapshot()
    if args.capture:
        if path.exists():raise SystemExit('Baseline already exists; refusing to overwrite it.')
        path.write_text(json.dumps(current,indent=2),encoding='utf-8');print('PRODUCTION_BASELINE_CAPTURED',len(current['tables']));return
    before=json.loads(path.read_text('utf-8'));preserved={name:current['tables'][name]==value for name,value in before['tables'].items()};assert all(preserved.values()),preserved
    assert current['quick_check']=='ok' and not current['foreign_key_violations']
    assert current['migrations'][:len(before['migrations'])]==before['migrations']
    assert len(current['migrations'])==len(MIGRATIONS)
    report={'preserved_original_tables':preserved,'original_rows':{n:v['rows'] for n,v in before['tables'].items()},'schema_version':len(current['migrations']),'quick_check':current['quick_check'],'foreign_key_violations':[],'pre_update_backups':[p.name for p in (ROOT/'data/backups').glob('pre-schema-6-to-8-*.rpgbackup')]};assert report['pre_update_backups']
    (ROOT/'docs/reports/milestone-06-upgrade.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print('PRODUCTION_UPGRADE_PRESERVED',len(preserved),'tables')
if __name__=='__main__':main()
