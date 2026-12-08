"""Scoped provider requirements in packages; no machine credential bindings."""
import json
from ..library import identifier,timestamp
from .settings import endpoint_for,Options

TABLES=('model_connections','model_connection_revisions','model_selections','model_executions','model_execution_results')
SNAPSHOT_KEYS={'connection_id','connection_revision_id','provider','mode','endpoint','model','options','selection_id','selection_version','source'}


def export_rows(result,allrows,campaign,chars,turns):
    selections=[dict(r) for r in allrows['model_selections'] if r['scope']=='npc' and r['character_id'] in chars]
    own=next((r for r in allrows['model_selections'] if r['scope']=='campaign' and r['campaign_id']==campaign),None)
    effective=own if own and own['connection_id'] else next((r for r in allrows['model_selections'] if r['scope']=='application'),None)
    if effective:
        # Freeze inherited application defaults into the portable campaign.
        selections.append({**effective,'id':own['id'] if own else identifier(),'scope':'campaign','campaign_id':campaign,'character_id':None,'managed':0})
    result['model_selections']=selections
    result['model_executions']=[r for r in allrows['model_executions'] if r['turn_id'] in turns]
    executions={r['id'] for r in result['model_executions']}
    result['model_execution_results']=[r for r in allrows['model_execution_results'] if r['execution_id'] in executions]
    connections={r['connection_id'] for r in selections if r['connection_id']}
    def visit(value):
        if isinstance(value,dict):
            if value.get('connection_id') and value.get('connection_revision_id'):connections.add(value['connection_id'])
            for v in value.values():visit(v)
        elif isinstance(value,list):
            for v in value:visit(v)
    for values in result.values():
        for row in values:
            for key,value in row.items():
                if key.endswith('_json') and value is not None:visit(json.loads(value))
    result['model_connections']=[r for r in allrows['model_connections'] if r['id'] in connections]
    result['model_connection_revisions']=[r for r in allrows['model_connection_revisions'] if r['connection_id'] in connections]


def validate_rows(rows,portable=True):
    connections={r['id']:r for r in rows['model_connections']};revisions={r['id']:r for r in rows['model_connection_revisions']}
    campaigns={r['id'] for r in rows['campaigns']};characters={r['id'] for r in rows['characters']}
    for row in revisions.values():
        c=connections[row['connection_id']];endpoint_for(c['provider'],c['mode'],row['endpoint'])
    for c in connections.values():
        if revisions[c['active_revision_id']]['connection_id']!=c['id']:raise ValueError('active model connection revision')
    for row in rows['model_selections']:
        if row['scope']=='application':
            if portable:raise ValueError('Portable packages cannot replace application model defaults')
        elif row['scope']=='campaign':
            if row['campaign_id'] not in campaigns:raise ValueError('campaign model scope')
        elif row['scope']=='npc':
            if row['character_id'] not in characters:raise ValueError('NPC model scope')
        else:raise ValueError('model selection scope')
        if row['connection_id'] and row['connection_id'] not in connections:raise ValueError('model selection connection')
        Options.model_validate_json(row['options_json'])
    def snapshot(value,required=False):
        if not isinstance(value,dict):raise ValueError('model snapshot object')
        if not value.get('connection_revision_id'):
            if required:raise ValueError('model snapshot revision is required')
            if set(value)-{'provider','model','endpoint','mode','options'} or value.get('provider')!='lm_studio' or value.get('mode')!='local':raise ValueError('legacy execution selection')
            endpoint_for('lm_studio','local',value['endpoint']);Options.model_validate(value.get('options',{}));return
        if set(value)-SNAPSHOT_KEYS:raise ValueError('model snapshot fields')
        c=connections[value['connection_id']];r=revisions[value['connection_revision_id']]
        if r['connection_id']!=c['id'] or value['provider']!=c['provider'] or value['mode']!=c['mode'] or value['endpoint']!=r['endpoint']:raise ValueError('model snapshot connection')
        if not isinstance(value.get('model'),str) or not value['model'].strip() or len(value['model'])>200:raise ValueError('model ID')
        Options.model_validate(value.get('options',{}))
    def visit(value):
        if isinstance(value,dict):
            if 'model_selection' in value:snapshot(value['model_selection'],required=True)
            for v in value.values():visit(v)
        elif isinstance(value,list):
            for v in value:visit(v)
    for table in ('activations','conversation_turns','turn_attempts','reply_source_snapshots','input_corrections'):
        for row in rows.get(table,[]):
            for key,value in row.items():
                if key.endswith('_json') and value:visit(json.loads(value))
    turns={r['id'] for r in rows['conversation_turns']};executions={r['id'] for r in rows['model_executions']}
    for row in rows['model_executions']:
        if row['turn_id'] not in turns:raise ValueError('model execution owner')
        data=json.loads(row['snapshot_json']);snapshot(data)
        if row['connection_revision_id']!=data.get('connection_revision_id'):raise ValueError('model execution revision')
    for row in rows['model_execution_results']:
        if row['execution_id'] not in executions:raise ValueError('model result owner')
        data=json.loads(row['metadata_json'])
        if set(data)-{'provider','model','finish_reason','usage','request_id','first_text_seconds','total_seconds','error_code','native_timings','model_digest','provenance'}:raise ValueError('model result metadata')
        if data.get('native_timings') is not None:
            metrics=data['native_timings']
            if not isinstance(metrics,dict) or set(metrics)-{'total_seconds','load_seconds','prompt_eval_seconds','eval_seconds'} or any(v is not None and (type(v) not in (int,float) or not 0<=v<86400) for v in metrics.values()):raise ValueError('native model timings')
        if data.get('model_digest') is not None:
            import re
            if not re.fullmatch('[a-fA-F0-9]{64}',data['model_digest']):raise ValueError('model digest')
        if data.get('provenance') is not None and data['provenance'] not in {'local','cloud','unknown'}:raise ValueError('model provenance')


def validate_database(database):
    names=TABLES+('campaigns','characters','conversation_turns','activations','turn_attempts','reply_source_snapshots','input_corrections')
    with database.connect() as db:rows={name:[dict(r) for r in db.execute('SELECT * FROM '+name)] for name in names}
    validate_rows(rows,portable=False)
