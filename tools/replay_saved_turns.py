"""Frozen chat-path replay: stored ASR/segmentation, real local voice models."""
import argparse,asyncio,copy,json,shutil
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from rpg_platform.config import Settings
from rpg_platform.database import Database
from rpg_platform.library import SQLiteLibrary
from rpg_platform.recording_analysis import RecordingAnalysis
from rpg_platform.speakers import SpeakerService
from rpg_platform.speaker_switch import switch


async def replay(comparison,destination):
    comparison=Path(comparison).resolve();destination=Path(destination).resolve()
    if destination.exists():raise ValueError('Choose a new private replay directory.')
    destination.mkdir(parents=True)
    reference=json.loads((comparison/'report.json').read_text(encoding='utf-8'))
    labels={r['id']:r for r in reference['models']['resnet34']['trials']}
    report={'scope':'Isolated full chat analysis, stored ASR/diarization and real CPU matching. No live library edits, LLM or TTS.','new_separation_tested':False,'models':{}}
    class NoSeparation:
        async def separate(self,*args):raise RuntimeError('Stored overlap remains held; no new separation requested by this replay.')
        async def stop(self):pass
    for model in ('resnet34','ecapa'):
        root=destination/model;shutil.copytree(comparison/'library',root)
        settings=replace(Settings.load(),data_dir=root,speaker_model='resnet34')
        library=SQLiteLibrary(Database(root/'platform.sqlite3'));service=SpeakerService(library,settings)
        service.separation=NoSeparation()
        try:
            if model!='resnet34':await switch(service,model,service.identity,persist=False)
            with library.db.connect() as db:
                originals=[dict(r) for r in db.execute('SELECT r.*,a.transcript_json,a.diarization_json,a.draft_json FROM recordings r JOIN recording_analyses a ON a.id=(SELECT id FROM recording_analyses WHERE recording_id=r.id ORDER BY revision DESC LIMIT 1) ORDER BY r.created_at')]
            results=[]
            for row in originals:
                transcript=json.loads(row['transcript_json']);timeline=json.loads(row['diarization_json']);old=json.loads(row['draft_json'])
                class Transcription:
                    async def transcribe_detailed(self,*args):return copy.deepcopy(transcript)
                async def segmentation(*args):return copy.deepcopy(timeline)
                service.segment_capture=segmentation
                with library.transaction() as db:
                    db.execute("UPDATE recordings SET state='queued',turn_id=NULL WHERE id=?",(row['id'],))
                    s=db.execute('SELECT * FROM recording_speakers WHERE recording_id=?',(row['id'],)).fetchone()
                if not s:continue
                capture={**row,'speaker':{'capture':json.loads(s['capture_json']),'decision':json.loads(s['decision_json'])}}
                outcome=await RecordingAnalysis(SimpleNamespace(library=library,settings=service.settings)).run(capture,'en',Transcription(),service)
                if not outcome:raise AssertionError('No replay analysis')
                draft=outcome['draft'];ids=[w for t in draft['utterances'] for w in t['word_ids']]
                assert ids==list(range(len(outcome['transcript']['words'])))
                verified=all(service.validate_decision(t['decision']) for t in draft['utterances'] if t['decision']['state']=='matched')
                assert verified
                value={'recording_id':row['id'],'text':transcript['text'],'old_automatic':old.get('automatic_acceptance'),'new_automatic':draft['automatic_acceptance'],'old_pieces':len(old['utterances']),'new_pieces':len(draft['utterances']),'review_cards':len(draft['review_turns']),'all_words_retained':True,'valid_decisions':True,'expected_player_id':labels.get(row['id'],{}).get('expected_player_id'),'truth_basis':labels.get(row['id'],{}).get('truth_basis'),'decisions':[{'state':t['decision']['state'],'player_id':t['decision'].get('player_id'),'score':t['decision'].get('score'),'reason':t['decision'].get('reason'),'method':t['decision'].get('context_evidence',{}).get('method'),'checks':len(t['decision'].get('context_evidence',{}).get('checks',[]))} for t in draft['utterances']]}
                results.append(value)
                print(json.dumps({'model':model,'recording':row['id'][:8],'old_auto':value['old_automatic'],'new_auto':value['new_automatic'],'new_pieces':value['new_pieces'],'method':value['decisions'][0].get('method')}),flush=True)
            report['models'][model]=results
        finally:await service.close()
        (destination/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--comparison',required=True,type=Path);parser.add_argument('--output',required=True,type=Path);args=parser.parse_args();asyncio.run(replay(args.comparison,args.output))
