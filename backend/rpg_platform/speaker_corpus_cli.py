"""Local private speaker-evaluation commands; no application database mutation."""
import argparse
import asyncio
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
from uuid import uuid4

from .config import ROOT,Settings
from .library import LibraryError
from .portability import MAX_PACKAGE,unpack
from .speaker_corpus import Annotation,add_recording,load_corpus,prepare_package
from .speaker_corpus_runner import evaluate_corpus


def output_path(value,prefix):
    path=Path(value).resolve() if value else ROOT/'work'/(prefix+uuid4().hex)
    data=Settings.load().data_dir.resolve()
    if path==data or path.is_relative_to(data):raise ValueError('Choose a new private work directory outside the live application data directory.')
    return path


def main(argv=None):
    parser=argparse.ArgumentParser(description='Private local speaker corpus preparation and frozen held-out evaluation. No NPC/LLM/TTS calls.')
    commands=parser.add_subparsers(dest='command',required=True)
    inspect=commands.add_parser('inspect');inspect.add_argument('package',type=Path)
    prepare=commands.add_parser('prepare');prepare.add_argument('package',type=Path);prepare.add_argument('--session');prepare.add_argument('--output',type=Path)
    check=commands.add_parser('check');check.add_argument('corpus',type=Path)
    add=commands.add_parser('add');add.add_argument('corpus',type=Path);add.add_argument('audio',type=Path);add.add_argument('--split',choices=('calibration','held_out'),default='held_out');truth=add.add_mutually_exclusive_group(required=True);truth.add_argument('--known');truth.add_argument('--negative',choices=('guest','mixed','npc_playback'));add.add_argument('--physical-speaker');add.add_argument('--language',choices=('en','pt-BR','mixed','unknown'),default='unknown');add.add_argument('--style',choices=('natural','acting','stress','unknown'),default='unknown');add.add_argument('--condition',default='unknown');add.add_argument('--sitting',default='');add.add_argument('--source-group',default='')
    run=commands.add_parser('run');run.add_argument('corpus',type=Path);run.add_argument('--output',type=Path);run.add_argument('--model',action='append',choices=('resnet34','campp','ecapa'));run.add_argument('--threads',type=int,choices=range(1,9))
    args=parser.parse_args(argv)
    try:
        if args.command in {'prepare','inspect'}:
            if args.package.stat().st_size>MAX_PACKAGE:raise ValueError('Package exceeds 512 MiB.')
            raw=args.package.read_bytes()
            if args.command=='inspect':
                manifest,files=unpack(raw)
                if manifest.get('kind')!='campaign' or 'records.json' not in files:raise ValueError('Inspect a campaign package, not a backup/character export.')
                rows=json.loads(files['records.json']);result={'kind':manifest['kind'],'includes_biometrics':manifest.get('includes_biometrics',False),'table_sessions':[{'id':s['id'],'title':s['title']} for s in rows.get('table_sessions',[])],'scope':'Package manifest/file hashes verified. Full record/relationship validation happens during prepare.'}
            else:result=prepare_package(raw,output_path(args.output,'speaker-corpus-'),args.session)
        elif args.command=='add':
            if args.audio.stat().st_size>8*1024*1024:raise ValueError('Raw evaluation audio exceeds 8 MiB.')
            output_path(args.corpus.parent,'unused-')
            result=add_recording(args.corpus,args.audio.read_bytes(),split=args.split,truth_kind='known' if args.known else args.negative,expected_speaker_id=args.known,physical_speaker_id=args.physical_speaker,annotations=Annotation(language=args.language,style=args.style,condition=args.condition,sitting=args.sitting,source_group=args.source_group))
        elif args.command=='check':
            corpus,inputs,manifest_hash,_=load_corpus(args.corpus)
            result={'manifest_sha256':manifest_hash,'recordings':len(inputs),'enrolled_speakers':len(corpus.enrolled_speakers),'splits':dict(Counter(r.split for r in corpus.recordings)),'unknown_language':sum(r.annotations.language=='unknown' for r in corpus.recordings),'unknown_style':sum(r.annotations.style=='unknown' for r in corpus.recordings),'unknown_condition':sum(r.annotations.condition=='unknown' for r in corpus.recordings),'full_feature_qualified':False}
        else:
            path=output_path(args.output,'speaker-evaluation-');settings=Settings.load()
            if args.threads:settings=replace(settings,speaker_threads=args.threads)
            report=asyncio.run(evaluate_corpus(args.corpus,path,args.model or ('resnet34','campp'),settings=settings))
            result={'status':report['status'],'report_json':str(path/'report.json'),'report_markdown':str(path/'report.md'),'models':{key:value['status'] for key,value in report['models'].items()},'full_feature_qualified':False}
            print(json.dumps(result,indent=2));return 0 if report['status']=='completed_with_scores' else 2
        print(json.dumps(result,indent=2));return 0
    except (ValueError,OSError,RuntimeError,LibraryError,KeyError,TypeError) as exc:
        print(json.dumps({'error':str(exc),'full_feature_qualified':False},indent=2));return 2


if __name__=='__main__':raise SystemExit(main())
