"""Offline package/backup CLI for recovery without the web application."""
import argparse
import json
from pathlib import Path
from .config import Settings
from .database import Database,MIGRATIONS
from .library import SQLiteLibrary
from .portability import Portability,digest

def main():
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='action',required=True)
    for action in ('backup','export'):
        item=sub.add_parser(action);item.add_argument('--output',type=Path,required=True)
        if action=='export':item.add_argument('--campaign',required=True);item.add_argument('--character')
    restore=sub.add_parser('restore');restore.add_argument('package',type=Path);restore.add_argument('--destination',type=Path,required=True)
    preview=sub.add_parser('preview');preview.add_argument('package',type=Path)
    apply=sub.add_parser('import');apply.add_argument('package',type=Path);apply.add_argument('--expected-sha256',required=True)
    args=parser.parse_args()
    if args.action=='restore':print(json.dumps(Portability.restore(args.package.read_bytes(),args.destination)));return
    settings=Settings.load();database=Database(settings.data_dir/'platform.sqlite3');service=Portability(SQLiteLibrary(database),settings.data_dir)
    if args.action=='backup':raw=service.backup()
    else:
        if database.health()['schema_version']!=len(MIGRATIONS):raise SystemExit('Start the matching application to complete its backed-up migration first.')
        if args.action=='export':raw=service.export(args.campaign,args.character)
        elif args.action=='preview':print(json.dumps(service.preview(args.package.read_bytes()),indent=2));return
        else:print(json.dumps(service.apply_import(args.package.read_bytes(),args.expected_sha256)));return
    if args.output.exists():raise SystemExit('Output already exists. Choose a new filename.')
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_bytes(raw);print(json.dumps({'path':str(args.output.resolve()),'bytes':len(raw),'sha256':digest(raw)}))
if __name__=='__main__':main()
