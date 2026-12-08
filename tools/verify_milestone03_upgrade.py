"""Read-only comparison of schema-4 backup with upgraded production rows."""
import json
from pathlib import Path
import sqlite3

ROOT=Path(__file__).resolve().parents[1]
def quoted(name):return '"'+name.replace('"','""')+'"'
def main():
    before=ROOT/'data/backups/before-milestone-03.sqlite3';after=ROOT/'data/platform.sqlite3'
    with sqlite3.connect(before.as_uri()+'?mode=ro',uri=True) as source,sqlite3.connect(after.as_uri()+'?mode=ro',uri=True) as target:
        names=[row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name!='schema_migrations'")]
        checks={}
        for name in names:
            columns=[row[1] for row in source.execute('PRAGMA table_info('+quoted(name)+')')]
            query='SELECT '+','.join(quoted(c) for c in columns)+' FROM '+quoted(name)+' ORDER BY 1'
            checks[name]=list(source.execute(query))==list(target.execute(query))
        report={'backup':str(before),'upgraded':str(after),'preserved_tables':checks,'quick_check':target.execute('PRAGMA quick_check').fetchone()[0],'foreign_key_violations':list(target.execute('PRAGMA foreign_key_check')),'schema_version':target.execute('SELECT max(version) FROM schema_migrations').fetchone()[0]}
    assert all(checks.values()) and report['quick_check']=='ok' and not report['foreign_key_violations'] and report['schema_version']==5,report
    output=ROOT/'docs/reports/milestone-03-upgrade.json';output.write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report,indent=2))

if __name__=='__main__':main()
