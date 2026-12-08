"""Read-only schema-5 -> schema-6 preservation and recovery audit."""
import json
from pathlib import Path
import sqlite3
ROOT=Path(__file__).resolve().parents[1]
def quote(name):return '"'+name.replace('"','""')+'"'
def main():
    before=ROOT/'data/backups/before-milestone-04.sqlite3';after=ROOT/'data/platform.sqlite3';checks={};recovered=[];unexpected=[]
    with sqlite3.connect(before.as_uri()+'?mode=ro',uri=True) as source,sqlite3.connect(after.as_uri()+'?mode=ro',uri=True) as target:
        source.row_factory=target.row_factory=sqlite3.Row
        names=[r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name!='schema_migrations'")]
        for name in names:
            columns=[r[1] for r in source.execute('PRAGMA table_info('+quote(name)+')')];query='SELECT '+','.join(quote(c) for c in columns)+' FROM '+quote(name)+' ORDER BY 1'
            old=[dict(r) for r in source.execute(query)];new={r[columns[0]]:dict(r) for r in target.execute(query)};valid=True
            for row in old:
                current=new.get(row[columns[0]])
                if current is None:unexpected.append({'table':name,'reason':'missing original row'});valid=False;continue
                changed={k for k in columns if row[k]!=current[k]}
                allowed=set()
                if name=='coordinator_state' and current['active_id'] is None:allowed={'active_id'}
                if name=='activations' and row['state']=='ready' and current['state']=='obsolete':allowed={'state','error'}
                if name in {'conversation_turns','speech_jobs'} and row['state'] in {'queued','preparing','transcribing','generating','synthesizing'} and current['state']=='failed':allowed={'state','error','updated_at'}
                if changed-allowed:unexpected.append({'table':name,'fields':sorted(changed-allowed)});valid=False
                elif changed:recovered.append({'table':name,'record_id':str(row[columns[0]]),'fields':sorted(changed)})
            checks[name]=valid
        report={'backup':str(before),'upgraded':str(after),'preserved_tables':checks,'intentional_restart_recovery':recovered,'unexpected_changes':unexpected,'quick_check':target.execute('PRAGMA quick_check').fetchone()[0],'foreign_key_violations':[list(r) for r in target.execute('PRAGMA foreign_key_check')],'schema_version':target.execute('SELECT max(version) FROM schema_migrations').fetchone()[0]}
    assert all(checks.values()) and not unexpected and report['quick_check']=='ok' and not report['foreign_key_violations'] and report['schema_version']==6,report
    (ROOT/'docs/reports/milestone-04-upgrade.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report,indent=2))

if __name__=='__main__':main()
