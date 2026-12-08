"""Campaign-owned player setup. Legacy capture scopes remain private and intact."""
import json
from uuid import UUID
from fastapi import APIRouter,Depends,Request
from pydantic import Field
from .library import LibraryError,identifier,timestamp
from .library_models import Input,Name,Version
from .library_api import library
from .table_store import TableStore
from .speaker_matching import CALIBRATION_PROTOCOL

router=APIRouter(prefix='/api',tags=['Campaign players'])

class CampaignPlayerCreate(Input):
    command_id:UUID
    name:Name
    character_name:str=Field(default='',max_length=120)

class CampaignPlayerEdit(Input):
    name:Name
    character_name:str=Field(default='',max_length=120)
    expected_version:Version
    expected_character_version:Version|None=None
    expected_casting_version:Version
    archived:bool=False

class CampaignPlayers:
    def __init__(self,repo,speakers):self.repo=repo;self.speakers=speakers;self.table=TableStore(repo)

    def context(self,db,campaign):
        return db.execute('SELECT * FROM table_sessions WHERE campaign_id=? AND campaign_workspace=1',(campaign,)).fetchone()

    def ensure(self,campaign):
        with self.repo.transaction() as db:
            self.table.writable(db,campaign)
            current=self.context(db,campaign)
            if not current:
                # Adopt the most recently maintained legacy group, preserving
                # its source IDs, voices, calibration and acquaintance scopes.
                old=db.execute('SELECT * FROM table_sessions WHERE campaign_id=? ORDER BY enabled DESC,updated_at DESC,id LIMIT 1',(campaign,)).fetchone()
                now=timestamp()
                if old:
                    db.execute('UPDATE table_sessions SET campaign_workspace=1,enabled=1,version=version+1,updated_at=? WHERE id=?',(now,old['id']))
                else:
                    db.execute('INSERT INTO table_sessions(id,campaign_id,title,enabled,campaign_workspace,created_at,updated_at) VALUES (?,?,?,1,1,?,?)',(identifier(),campaign,'Campaign players',now,now))
                current=self.context(db,campaign)
            elif not current['enabled']:
                db.execute('UPDATE table_sessions SET enabled=1,version=version+1,updated_at=? WHERE id=?',(timestamp(),current['id']))
            for p in db.execute('SELECT * FROM campaign_players WHERE campaign_id=? AND archived=0',(campaign,)).fetchall():
                if db.execute('SELECT 1 FROM session_castings WHERE session_id=? AND player_id=?',(current['id'],p['id'])).fetchone():continue
                candidates=db.execute('SELECT DISTINCT c.player_character_id,c.role FROM session_castings c JOIN table_sessions s ON s.id=c.session_id LEFT JOIN player_characters pc ON pc.id=c.player_character_id WHERE s.campaign_id=? AND c.player_id=? AND (pc.id IS NULL OR pc.archived=0)',(campaign,p['id'])).fetchall()
                pc,role=(candidates[0]['player_character_id'],candidates[0]['role']) if len(candidates)==1 else (None,'player_character')
                self.insert_casting(db,current['id'],p['id'],pc,role)
        return self.get(campaign)

    @staticmethod
    def insert_casting(db,context,player,pc,role='player_character'):
        now=timestamp();db.execute('INSERT INTO session_castings(id,session_id,player_id,player_character_id,portrayal_id,role,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)',(identifier(),context,player,pc,identifier(),role,now,now))

    def get(self,campaign):
        with self.repo.db.connect() as db:
            self.repo._campaign(db,campaign);context=self.context(db,campaign);players=[]
            for row in db.execute('SELECT * FROM campaign_players WHERE campaign_id=? ORDER BY created_at,id',(campaign,)):
                p=dict(row);cast=db.execute('SELECT * FROM session_castings WHERE session_id=? AND player_id=?',(context['id'],p['id'])).fetchone() if context else None
                pc=db.execute('SELECT * FROM player_characters WHERE id=?',(cast['player_character_id'],)).fetchone() if cast and cast['player_character_id'] else None
                profile=db.execute('SELECT p.*,r.model_id,r.created_at AS published_at FROM speaker_profiles p LEFT JOIN speaker_profile_revisions r ON r.id=p.active_revision_id WHERE p.player_id=?',(p['id'],)).fetchone()
                compatible=bool(profile and profile['active_revision_id'] and profile['model_id']==self.speakers.identity)
                # Pending setup belongs to the player, not a particular browser.
                # Earlier unused drafts must not replace a voice already saved.
                pending=db.execute("SELECT id,quality_json FROM speaker_enrollments WHERE player_id=? AND model_id=? AND state='pending' AND created_at>? ORDER BY created_at DESC,id DESC LIMIT 20",(p['id'],self.speakers.identity,profile['published_at'] if profile and profile['published_at'] else '')).fetchall()
                seconds=sum(json.loads(s['quality_json']).get('voiced_seconds',0) for s in pending)
                players.append({'id':p['id'],'name':p['label'],'archived':bool(p['archived']),'version':p['version'],'character_name':pc['name'] if pc else '', 'character_id':pc['id'] if pc else None,'character_version':pc['version'] if pc else None,'casting_id':cast['id'] if cast else None,'casting_version':cast['version'] if cast else None,'portrayal_id':cast['portrayal_id'] if cast else None,'role':cast['role'] if cast else 'player_character','voice_saved':compatible,'voice_version':profile['version'] if profile else 0,'voice_needs_update':bool(profile and not compatible),'voice_pending_clips':len(pending),'voice_pending_seconds':round(seconds,3),'voice_pending_sample_ids':[s['id'] for s in reversed(pending)]})
            calibrated=False
            if context:
                profiles=self.speakers._profiles(db,context['id']);scope=self.speakers._calibration_scope(db,context['id'],profiles)
                calibrated=any(json.loads(r['metrics_json']).get('protocol_version')==CALIBRATION_PROTOCOL and json.loads(r['profile_set_json'])==scope for r in db.execute('SELECT * FROM speaker_calibrations WHERE session_id=? AND model_id=?',(context['id'],self.speakers.identity)))
            return {'campaign_id':campaign,'language':self.repo._campaign(db,campaign)['language'],'context_id':context['id'] if context else None,'players':players,'voice_check_ready':calibrated,'recognition_ready':bool(context and context['enabled'] and any(p['voice_saved'] and not p['archived'] and p['casting_id'] for p in players)),'runtime':self.speakers.status()}

    def save(self,campaign,body,pid=None):
        with self.repo.transaction() as db:
            self.table.writable(db,campaign);context=self.context(db,campaign)
            if not context:raise LibraryError(409,'Open Players again before saving.')
            name=body.name.strip();character=body.character_name.strip()
            if not name:raise LibraryError(422,'Enter the player’s name.')
            if pid:
                p=self.table.row(db,'campaign_players',pid)
                if p['campaign_id']!=campaign:raise LibraryError(404,'Player not found in this campaign.')
                self.repo._check(p,body.expected_version)
                cast=db.execute('SELECT * FROM session_castings WHERE session_id=? AND player_id=?',(context['id'],pid)).fetchone()
                if not cast:raise LibraryError(409,'Player changed. Reload Players.')
                self.repo._check(dict(cast),body.expected_casting_version)
            else:
                pid=str(body.command_id);p=db.execute('SELECT * FROM campaign_players WHERE id=?',(pid,)).fetchone()
                if p:
                    cast=db.execute('SELECT c.*,pc.name FROM session_castings c LEFT JOIN player_characters pc ON pc.id=c.player_character_id WHERE c.session_id=? AND c.player_id=?',(context['id'],pid)).fetchone()
                    if p['campaign_id']!=campaign or p['label']!=name or (cast['name'] if cast and cast['name'] else '')!=character:raise LibraryError(409,'This saved operation has different player details. Reload Players.')
                    return self.get(campaign)
                now=timestamp();db.execute('INSERT INTO campaign_players(id,campaign_id,label,created_at,updated_at) VALUES (?,?,?,?,?)',(pid,campaign,name,now,now));cast=None
            oldpc=db.execute('SELECT * FROM player_characters WHERE id=?',(cast['player_character_id'],)).fetchone() if cast and cast['player_character_id'] else None
            pcid=oldpc['id'] if oldpc else None;now=timestamp()
            if oldpc:
                if body.expected_character_version!=oldpc['version']:raise LibraryError(409,'Character changed. Reload Players before saving.')
                if character and character!=oldpc['name']:db.execute('UPDATE player_characters SET name=?,version=version+1,updated_at=? WHERE id=?',(character,now,pcid))
                if not character:pcid=None
            elif character:
                pcid=identifier();db.execute('INSERT INTO player_characters(id,campaign_id,name,notes,created_at,updated_at) VALUES (?,?,?,?,?,?)',(pcid,campaign,character,'',now,now))
            if cast:
                if pcid!=cast['player_character_id']:db.execute('UPDATE session_castings SET player_character_id=?,portrayal_id=?,version=version+1,updated_at=? WHERE id=?',(pcid,identifier(),now,cast['id']))
                db.execute('UPDATE campaign_players SET label=?,archived=?,version=version+1,updated_at=? WHERE id=?',(name,int(body.archived),now,pid))
            else:self.insert_casting(db,context['id'],pid,pcid)
        return self.get(campaign)

def workspace(request:Request,repo=Depends(library)):return CampaignPlayers(repo,request.app.state.speakers)

@router.get('/campaigns/{campaign_id}/player-workspace')
def get(campaign_id:UUID,s=Depends(workspace)):return s.get(str(campaign_id))

@router.post('/campaigns/{campaign_id}/player-workspace')
def setup(campaign_id:UUID,s=Depends(workspace)):return s.ensure(str(campaign_id))

@router.post('/campaigns/{campaign_id}/player-workspace/players')
def create(campaign_id:UUID,body:CampaignPlayerCreate,s=Depends(workspace)):return s.save(str(campaign_id),body)

@router.put('/campaigns/{campaign_id}/player-workspace/players/{player_id}')
def edit(campaign_id:UUID,player_id:UUID,body:CampaignPlayerEdit,s=Depends(workspace)):return s.save(str(campaign_id),body,str(player_id))
