"""Read-only snapshot of the actual library; restore/migrate in a new work folder."""
import hashlib
import io
import json
import sqlite3
from uuid import uuid4
import zipfile

from rpg_platform.config import ROOT,Settings
from rpg_platform.database import Database
from rpg_platform.library import SQLiteLibrary
from rpg_platform.portability import Portability


def snapshot(path):
    with sqlite3.connect(path) as db:
        tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name!='schema_migrations' ORDER BY name")]
        return {t:{'columns':[r[1] for r in db.execute('PRAGMA table_info('+t+')')],
                   'rows':sorted([tuple(v.hex() if isinstance(v,bytes) else v for v in row) for row in db.execute('SELECT * FROM '+t)],key=repr)} for t in tables}


def main():
    settings=Settings.load();root=ROOT/'work'/('input-group-migration-'+uuid4().hex);root.mkdir()
    raw=Portability(SQLiteLibrary(Database(settings.data_dir/'platform.sqlite3')),settings.data_dir).backup()
    backup=root/'pre-group-deployment.rpgbackup';backup.write_bytes(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:(root/'original.sqlite3').write_bytes(archive.read('platform.sqlite3'))
    before=snapshot(root/'original.sqlite3');result=Portability.restore(raw,root/'restored');after=snapshot(root/'restored/platform.sqlite3')
    assert all(value==after[table] for table,value in before.items()),'An original row or column changed.'
    with Database(root/'restored/platform.sqlite3').connect() as db:assert not db.execute('PRAGMA foreign_key_check').fetchall()
    report={'passed':True,'schema_version':result['schema_version'],'all_original_tables_rows_and_columns_preserved':True,'original_counts':{t:len(v['rows']) for t,v in before.items()},'backup_sha256':hashlib.sha256(raw).hexdigest(),'backup':str(backup)}
    (root/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(root,flush=True)


if __name__=='__main__':main()
