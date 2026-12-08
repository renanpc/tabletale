"""Exercise permanent deletion against an isolated copy of the real library."""
import json,shutil,sqlite3,tempfile
from pathlib import Path
from rpg_platform.config import Settings,ROOT
from rpg_platform.database import Database
from rpg_platform.library import SQLiteLibrary
from rpg_platform.library_models import CampaignDelete
from rpg_platform.campaign_delete import all_rows,scope,paths_in,preview,delete

def main():
    settings=Settings.load();folder=Path(tempfile.mkdtemp(prefix='campaign-deletion-copy-',dir=ROOT/'work'));root=folder/'data';root.mkdir()
    with sqlite3.connect((settings.data_dir/'platform.sqlite3').as_uri()+'?mode=ro',uri=True) as source,sqlite3.connect(root/'platform.sqlite3') as target:source.backup(target)
    shutil.copytree(settings.data_dir/'assets',root/'assets')
    db=Database(root/'platform.sqlite3');db.migrate();library=SQLiteLibrary(db);checks=[]
    for campaign in library.campaigns():
        with db.connect() as conn:
            chosen,retained=scope(conn,campaign['id']);retained_paths=paths_in(retained,root.resolve())
        impact=preview(library,root,campaign['id']);body=CampaignDelete(expected_version=impact['expected_version'],expected_etag=impact['expected_etag'],confirm_name=impact['name'])
        result=delete(library,root,campaign['id'],body);assert result['deleted'] and not result['cleanup_pending']
        with db.connect() as conn:
            current=all_rows(conn);assert not conn.execute('PRAGMA foreign_key_check').fetchall()
            for table,values in retained.items():assert current[table]==values,table
        for path in retained_paths:
            if (settings.data_dir/path).is_file():assert (root/path).is_file(),path
        checks.append({'campaign_id':campaign['id'],'counts':impact['counts'],'unshared_files':impact['files'],'retained_other_campaign_rows_unchanged':True})
    assert library.campaigns()==[]
    report={'passed':True,'folder':str(folder),'scope':'Disposable database and assets copy only; original library was opened read-only.','schema_version':25,'checks':checks}
    (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');(ROOT/'work/campaign-deletion-copy-current.txt').write_text(str(folder),encoding='utf-8');print('ISOLATED_CAMPAIGN_DELETION_PASSED',len(checks),folder)

if __name__=='__main__':main()
