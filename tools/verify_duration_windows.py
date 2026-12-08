"""Frozen chat-path replay against saved manual source-word assignments."""
import argparse,asyncio,copy,importlib.util,json,shutil,sqlite3,sys,tempfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from rpg_platform.config import Settings,ROOT
from rpg_platform.database import Database
from rpg_platform.library import SQLiteLibrary


def freeze(actual,destination):
    destination.mkdir()
    with sqlite3.connect('file:'+(actual.data_dir/'platform.sqlite3').as_posix()+'?mode=ro',uri=True) as source,sqlite3.connect(destination/'platform.sqlite3') as target:source.backup(target)
    for folder in ('speaker-enrollment','speaker-probes','input-audio'):
        path=actual.data_dir/'assets'/folder
        if path.exists():shutil.copytree(path,destination/'assets'/folder)


async def main(args):
    # Override only the changed Python modules for an apples-to-apples baseline.
    # All model paths, data, settings and other runtime adapters stay identical.
    if args.implementation_dir:
        for name in ('short_answers','complete_turns','speakers','recording_analysis'):
            key='rpg_platform.'+name
            spec=importlib.util.spec_from_file_location(key,args.implementation_dir/(name+'.py'))
            module=importlib.util.module_from_spec(spec);sys.modules[key]=module;spec.loader.exec_module(module)
    from rpg_platform.speakers import SpeakerService
    from rpg_platform.speaker_switch import switch
    from rpg_platform.recording_analysis import RecordingAnalysis
    actual=Settings.load();folder=Path(tempfile.mkdtemp(prefix='duration-window-'+args.label+'-',dir=ROOT/'work'))
    frozen=args.frozen_dir
    if frozen is None:frozen=folder/'frozen';freeze(actual,frozen)
    (ROOT/'work/duration-window-replay-current.txt').write_text(str(folder),encoding='utf-8')
    report={'scope':'Stored ASR/segmentation and real CPU identity models. Manual labels are evaluation only; fitting uses enrollment/calibration only. No live library/settings changes.','implementation':str(args.implementation_dir or ROOT/'backend/rpg_platform'),'frozen_data':str(frozen),'models':{},'guest_recordings_available':0}
    for model in ('resnet34','ecapa'):
        root=folder/model;shutil.copytree(frozen,root);settings=replace(actual,data_dir=root,settings_path=root/'settings.toml',speaker_model='resnet34');library=SQLiteLibrary(Database(root/'platform.sqlite3'));service=SpeakerService(library,settings)
        class NoSeparation:
            async def separate(self,*args):raise RuntimeError('Frozen overlap remains under review; separation is outside this check.')
            async def stop(self):pass
        service.separation=NoSeparation()
        try:
            if model!='resnet34':await switch(service,model,service.identity,persist=False)
            with library.db.connect() as db:
                originals=[dict(r) for r in db.execute('SELECT r.*,a.transcript_json,a.diarization_json,a.draft_json FROM recordings r JOIN recording_analyses a ON a.id=(SELECT id FROM recording_analyses WHERE recording_id=r.id ORDER BY revision DESC LIMIT 1) ORDER BY r.created_at')]
                truths={};labels={r['id']:r['label'] for r in db.execute('SELECT id,label FROM campaign_players')}
                for member in db.execute('SELECT m.* FROM input_group_members m WHERE m.revision=(SELECT max(x.revision) FROM input_group_members x WHERE x.group_id=m.group_id) ORDER BY m.created_at'):
                    source=json.loads(member['source_json'] or '{}');attribution=json.loads(member['attribution_json'] or '{}')
                    if attribution.get('method') not in {'manual','manual_capture'}:continue
                    for part in source.get('contributions',[]):
                        evidence=part.get('source') or {};rid=evidence.get('recording_id');selection=part.get('attribution') or attribution.get('selection') or {}
                        casting=db.execute('SELECT player_id FROM session_castings WHERE id=?',(selection.get('casting_id'),)).fetchone()
                        player=casting[0] if casting else attribution.get('private',{}).get('player_id')
                        if rid and player:
                            for wid in evidence.get('word_ids',[]):truths.setdefault(rid,{})[wid]=player
                for row in originals:
                    if row['id'] not in truths and row.get('turn_id'):
                        turn=db.execute('SELECT attribution_json FROM conversation_turns WHERE id=?',(row['turn_id'],)).fetchone();attribution=json.loads(turn[0] or '{}') if turn else {}
                        if attribution.get('method') in {'manual','manual_capture'} and attribution.get('private',{}).get('player_id'):
                            truths[row['id']]={w['word_id']:attribution['private']['player_id'] for w in json.loads(row['transcript_json'])['words']}
                report['guest_recordings_available']=db.execute('SELECT count(*) FROM speaker_probes WHERE expected_player_id IS NULL').fetchone()[0]
            outcomes=[]
            for row in originals:
                transcript=json.loads(row['transcript_json']);timeline=json.loads(row['diarization_json']);old=json.loads(row['draft_json'])
                class Transcription:
                    async def transcribe_detailed(self,*args):return copy.deepcopy(transcript)
                async def segmentation(*args):return copy.deepcopy(timeline)
                service.segment_capture=segmentation
                with library.transaction() as db:
                    db.execute("UPDATE recordings SET state='queued',turn_id=NULL WHERE id=?",(row['id'],));speaker=db.execute('SELECT * FROM recording_speakers WHERE recording_id=?',(row['id'],)).fetchone()
                if not speaker:continue
                capture={**row,'speaker':{'capture':json.loads(speaker['capture_json']),'decision':json.loads(speaker['decision_json'])}}
                outcome=await RecordingAnalysis(SimpleNamespace(library=library,settings=service.settings)).run(capture,'en',Transcription(),service);draft=outcome['draft']
                assert [wid for u in draft['utterances'] for wid in u['word_ids']]==list(range(len(transcript['words'])))
                decisions=[];wrong=[];evaluated=0
                for u in draft['utterances']:
                    d=u['decision'];known={truths.get(row['id'],{}).get(w) for w in u['word_ids']};known.discard(None)
                    fully_labelled=all(w in truths.get(row['id'],{}) for w in u['word_ids'])
                    if d['state']=='matched':
                        assert service.validate_decision(d)
                        if fully_labelled:evaluated+=1
                        if known and (known!={d['player_id']}):wrong.append({'text':u['text'],'predicted':d['player_id'],'expected':sorted(known)})
                    decisions.append({'state':d['state'],'player':labels.get(d.get('player_id')),'known_labels':[labels.get(p) for p in known],'fully_labelled':fully_labelled,'transcript_review':u.get('transcript_review_required'),'method':d.get('context_evidence',{}).get('window_validation'),'checks':len(d.get('context_evidence',{}).get('checks',[]))})
                value={'recording_id':row['id'],'text':row['original_text'],'old_automatic':old.get('automatic_acceptance'),'new_automatic':draft['automatic_acceptance'],'recognition_enabled':bool(capture['speaker']['capture'].get('detect_speakers')),'overlap':bool(timeline.get('overlap_spans')),'all_words_retained':True,'labelled_matched_turns':evaluated,'wrong_assignments':wrong,'decisions':decisions}
                outcomes.append(value)
                print(json.dumps({'model':model,'recording':row['id'][:8],'automatic':value['new_automatic'],'wrong':len(wrong),'players':[d['player'] for d in decisions],'known':[d['known_labels'] for d in decisions]}),flush=True)
            report['models'][model]={'recordings':outcomes,'summary':{'count':len(outcomes),'automatic':sum(r['new_automatic'] for r in outcomes),'labelled_matched_turns':sum(r['labelled_matched_turns'] for r in outcomes),'wrong_assignments':sum(len(r['wrong_assignments']) for r in outcomes),'overlap_recordings':sum(r['overlap'] for r in outcomes)}}
        finally:await service.close()
        (folder/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    assert not any(v['summary']['wrong_assignments'] for v in report['models'].values()),'A saved manual label disagrees with recognition; inspect the private report before deployment.'
    print('DURATION_WINDOW_REPLAY_COMPLETE',folder,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--implementation-dir',type=Path,help='Optional baseline rpg_platform module directory; no installed files are changed.')
    parser.add_argument('--frozen-dir',type=Path,help='Reuse an existing frozen library for a paired comparison.')
    parser.add_argument('--label',default='replay',choices=['replay','baseline'])
    asyncio.run(main(parser.parse_args()))
