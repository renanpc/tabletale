"""Frozen short-answer comparison; test labels are report-only, never training."""
import argparse,asyncio,json,shutil
from pathlib import Path
from dataclasses import replace
from time import perf_counter
from rpg_platform.config import Settings
from rpg_platform.database import Database
from rpg_platform.library import SQLiteLibrary
from rpg_platform.speakers import SpeakerService
from rpg_platform.speaker_switch import switch
from rpg_platform.short_answers import bank,identify,bucket_for,scores


async def compare(comparison,output,models):
    comparison=Path(comparison).resolve();output=Path(output).resolve()
    if output.exists():raise ValueError('Choose a new private output directory.')
    output.mkdir(parents=True);original=json.loads((comparison/'report.json').read_text(encoding='utf-8'));report={'scope':'Enrollment-only short references, frozen original audio; test labels are report-only. No live library edits or previous speaker assumption.','models':{}}
    for model in models:
        root=output/model;shutil.copytree(comparison/'library',root)
        settings=replace(Settings.load(),data_dir=root,speaker_model='resnet34');library=SQLiteLibrary(Database(root/'platform.sqlite3'));service=SpeakerService(library,settings)
        try:
            if model!='resnet34':await switch(service,model,service.identity,persist=False)
            with library.db.connect() as db:
                session=db.execute('SELECT id FROM table_sessions LIMIT 1').fetchone()[0];profiles=service._profiles(db,session)
            start=perf_counter();reference=await bank(service,session,profiles);seconds=perf_counter()-start
            if not reference:raise ValueError('No short enrollment reference bank.')
            # Private derived embeddings are retained here for reproducible
            # analysis only. Production keeps this cache in memory, not on disk.
            (output/(model+'-private-reference-bank.json')).write_text(json.dumps(reference),encoding='utf-8')
            rows=[]
            for trial in original['models'][model]['trials']:
                if trial['kind']!='conversation':continue
                with library.db.connect() as db:source=db.execute('SELECT input_path FROM recordings WHERE id=?',(trial['id'],)).fetchone()[0]
                start=perf_counter();raw=await service.engine.embed(root/source,min_voiced_seconds=.35)
                value=await identify(service,session,profiles,raw) if raw.get('eligible') else None
                bucket=bucket_for(raw.get('quality',{}).get('voiced_seconds',0));ranking=scores(raw['embedding'],reference['people'],reference['points'][bucket]['reference_bucket'],support=reference['points'][bucket]['support']) if raw.get('eligible') and bucket in reference['points'] else []
                row={'recording_id':trial['id'],'expected_player_id':trial.get('expected_player_id'),'truth_basis':trial.get('truth_basis'),'voiced_seconds':raw['quality']['voiced_seconds'],'seconds':perf_counter()-start,'bucket':bucket,'matched_player_id':value.get('player_id') if value else None,'ranking':ranking,'score':value.get('score') if value else None,'reason':value.get('reason') if value else raw.get('reason')};rows.append(row)
                if bucket:print(json.dumps({'model':model,'recording':trial['id'][:8],'clear':round(row['voiced_seconds'],2),'bucket':bucket,'matched':value is not None,'best_score':round(ranking[0]['score'],3) if ranking else None,'margin':round(ranking[0]['score']-ranking[1]['score'],3) if len(ranking)>1 else None}),flush=True)
            report['models'][model]={'preparation_seconds':seconds,'points':reference['points'],'trials':rows}
            print(json.dumps({'model':model,'preparation_seconds':round(seconds,2),'points':reference['points']}),flush=True)
        finally:await service.close()
        (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--comparison',required=True,type=Path);parser.add_argument('--output',required=True,type=Path);parser.add_argument('--model',action='append',choices=['resnet34','ecapa']);args=parser.parse_args();asyncio.run(compare(args.comparison,args.output,args.model or ['resnet34','ecapa']))
