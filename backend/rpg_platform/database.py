"""Transactional, checksummed migrations for foundation and persistent library."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from pathlib import Path
import sqlite3
from .model_providers.schema import STATEMENTS as MODEL_PROVIDER_STATEMENTS

@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        return hashlib.sha256("\n".join(self.statements).encode()).hexdigest()


MIGRATIONS = (
    Migration(1, "foundation", (
        "CREATE TABLE app_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        "INSERT INTO app_metadata(key, value) VALUES ('application', 'rpg-platform')",
    )),
    Migration(2, "runtime_settings", (
        "CREATE TABLE runtime_settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)",
    )),
    Migration(3, "persistent_character_library", (
        "CREATE TABLE campaigns (id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)), version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)",
        "CREATE TABLE portraits (id TEXT PRIMARY KEY, png BLOB NOT NULL, created_at TEXT NOT NULL)",
        "CREATE TABLE characters (id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL REFERENCES campaigns(id), name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', tags_json TEXT NOT NULL DEFAULT '[]', favorite INTEGER NOT NULL DEFAULT 0 CHECK(favorite IN (0,1)), archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)), response_overrides_json TEXT NOT NULL DEFAULT '{}', draft_profile TEXT NOT NULL, active_profile_id TEXT NOT NULL, portrait_id TEXT REFERENCES portraits(id), template_id TEXT, template_version INTEGER, version INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, FOREIGN KEY(id,active_profile_id) REFERENCES profile_revisions(character_id,id) DEFERRABLE INITIALLY DEFERRED)",
        "CREATE TABLE profile_revisions (id TEXT PRIMARY KEY, character_id TEXT NOT NULL REFERENCES characters(id), revision INTEGER NOT NULL CHECK(revision>0), text TEXT NOT NULL CHECK(length(trim(text))>0), created_at TEXT NOT NULL, reason TEXT NOT NULL, restored_from TEXT REFERENCES profile_revisions(id), UNIQUE(character_id,revision), UNIQUE(character_id,id))",
        "CREATE INDEX characters_roster ON characters(campaign_id,archived,favorite,name)",
        "CREATE INDEX profiles_character ON profile_revisions(character_id,revision)",
        "CREATE TRIGGER immutable_profile_update BEFORE UPDATE ON profile_revisions BEGIN SELECT RAISE(ABORT, 'Profile revisions are immutable'); END",
        "CREATE TRIGGER immutable_profile_delete BEFORE DELETE ON profile_revisions BEGIN SELECT RAISE(ABORT, 'Profile revisions are immutable'); END",
    )),
    Migration(4, "independent_voices", (
        "CREATE TABLE voice_assets (id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL REFERENCES campaigns(id),name TEXT NOT NULL,original_path TEXT NOT NULL,normalized_path TEXT NOT NULL,original_sha256 TEXT NOT NULL,normalized_sha256 TEXT NOT NULL,source_json TEXT NOT NULL,normalized_json TEXT NOT NULL,created_at TEXT NOT NULL)",
        "CREATE TABLE voice_presets (id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL REFERENCES campaigns(id),name TEXT NOT NULL,active_revision_id TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,FOREIGN KEY(id,active_revision_id) REFERENCES voice_revisions(preset_id,id) DEFERRABLE INITIALLY DEFERRED)",
        "CREATE TABLE voice_revisions (id TEXT PRIMARY KEY,preset_id TEXT NOT NULL REFERENCES voice_presets(id),revision INTEGER NOT NULL,asset_id TEXT NOT NULL REFERENCES voice_assets(id),settings_json TEXT NOT NULL,created_at TEXT NOT NULL,reason TEXT NOT NULL,UNIQUE(preset_id,revision),UNIQUE(preset_id,id))",
        "ALTER TABLE characters ADD COLUMN voice_preset_id TEXT REFERENCES voice_presets(id)",
        "CREATE TABLE speech_jobs (id TEXT PRIMARY KEY,character_id TEXT NOT NULL REFERENCES characters(id),voice_revision_id TEXT NOT NULL REFERENCES voice_revisions(id),state TEXT NOT NULL CHECK(state IN ('queued','preparing','synthesizing','completed','failed','cancelled')),snapshot_json TEXT NOT NULL,artifact_path TEXT,metadata_json TEXT NOT NULL DEFAULT '{}',error TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)",
        "CREATE INDEX voice_assets_campaign ON voice_assets(campaign_id,created_at)",
        "CREATE INDEX voice_presets_campaign ON voice_presets(campaign_id,name)",
        "CREATE INDEX speech_jobs_state ON speech_jobs(state,created_at)",
        "CREATE TRIGGER immutable_voice_update BEFORE UPDATE ON voice_revisions BEGIN SELECT RAISE(ABORT,'Voice revisions are immutable'); END",
        "CREATE TRIGGER immutable_voice_delete BEFORE DELETE ON voice_revisions BEGIN SELECT RAISE(ABORT,'Voice revisions are immutable'); END",
    )),
    Migration(5, "safe_character_switching", (
        "CREATE TABLE conversations (id TEXT PRIMARY KEY,character_id TEXT NOT NULL REFERENCES characters(id),title TEXT NOT NULL,archived INTEGER NOT NULL DEFAULT 0,version INTEGER NOT NULL DEFAULT 1,draft TEXT NOT NULL DEFAULT '',profile_revision_id TEXT REFERENCES profile_revisions(id),voice_revision_id TEXT REFERENCES voice_revisions(id),created_at TEXT NOT NULL,updated_at TEXT NOT NULL)",
        "CREATE TABLE activations (id TEXT PRIMARY KEY,client_id TEXT NOT NULL,command_id TEXT NOT NULL,selection_sequence INTEGER NOT NULL,generation INTEGER NOT NULL,character_id TEXT NOT NULL REFERENCES characters(id),conversation_id TEXT NOT NULL REFERENCES conversations(id),config_json TEXT NOT NULL,state TEXT NOT NULL,error TEXT,created_at TEXT NOT NULL,UNIQUE(client_id,command_id))",
        "CREATE TABLE coordinator_state (id INTEGER PRIMARY KEY CHECK(id=1),generation INTEGER NOT NULL DEFAULT 0,active_id TEXT REFERENCES activations(id))",
        "INSERT INTO coordinator_state(id) VALUES (1)",
        "CREATE TABLE coordinator_clients (id TEXT PRIMARY KEY,selection_sequence INTEGER NOT NULL DEFAULT 0)",
        "CREATE TABLE conversation_turns (id TEXT PRIMARY KEY,client_id TEXT NOT NULL,command_id TEXT NOT NULL,request_hash TEXT NOT NULL,activation_id TEXT NOT NULL REFERENCES activations(id),character_id TEXT NOT NULL REFERENCES characters(id),conversation_id TEXT NOT NULL REFERENCES conversations(id),config_json TEXT NOT NULL,state TEXT NOT NULL,input_kind TEXT NOT NULL,input_path TEXT,user_text TEXT NOT NULL DEFAULT '',assistant_text TEXT NOT NULL DEFAULT '',speech_job_id TEXT REFERENCES speech_jobs(id),audio_json TEXT,error TEXT,played_seconds REAL NOT NULL DEFAULT 0,playback_complete INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(client_id,command_id))",
        "CREATE TABLE coordinator_events (sequence INTEGER PRIMARY KEY AUTOINCREMENT,activation_id TEXT NOT NULL REFERENCES activations(id),character_id TEXT NOT NULL,conversation_id TEXT NOT NULL,turn_id TEXT,kind TEXT NOT NULL,payload_json TEXT NOT NULL,created_at TEXT NOT NULL)",
        "CREATE INDEX conversations_character ON conversations(character_id,archived,updated_at)",
        "CREATE INDEX turns_conversation ON conversation_turns(conversation_id,created_at)",
        "CREATE INDEX events_activation ON coordinator_events(activation_id,sequence)",
        "ALTER TABLE speech_jobs ADD COLUMN priority INTEGER NOT NULL DEFAULT 1",
    )),
    Migration(6, "reliable_conversation_workspace", (
        "ALTER TABLE conversation_turns ADD COLUMN attempt INTEGER NOT NULL DEFAULT 1",
        "ALTER TABLE conversation_turns ADD COLUMN original_transcript TEXT",
        "ALTER TABLE conversation_turns ADD COLUMN context_json TEXT NOT NULL DEFAULT '{}'",
        "CREATE TABLE recordings (id TEXT PRIMARY KEY,client_id TEXT NOT NULL,command_id TEXT NOT NULL,request_hash TEXT NOT NULL,activation_id TEXT NOT NULL REFERENCES activations(id),character_id TEXT NOT NULL,conversation_id TEXT NOT NULL REFERENCES conversations(id),input_path TEXT NOT NULL,state TEXT NOT NULL,original_text TEXT NOT NULL DEFAULT '',review_text TEXT NOT NULL DEFAULT '',error TEXT,turn_id TEXT REFERENCES conversation_turns(id),created_at TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(client_id,command_id))",
        "CREATE TABLE turn_audio_chunks (id TEXT PRIMARY KEY,turn_id TEXT NOT NULL REFERENCES conversation_turns(id),attempt INTEGER NOT NULL,sequence INTEGER NOT NULL,speech_job_id TEXT NOT NULL REFERENCES speech_jobs(id),envelope_json TEXT NOT NULL,played_seconds REAL NOT NULL DEFAULT 0,playback_complete INTEGER NOT NULL DEFAULT 0,UNIQUE(turn_id,attempt,sequence))",
        "CREATE TABLE turn_attempts (id TEXT PRIMARY KEY,turn_id TEXT NOT NULL REFERENCES conversation_turns(id),attempt INTEGER NOT NULL,snapshot_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(turn_id,attempt))",
        "CREATE TABLE turn_retries (client_id TEXT NOT NULL,command_id TEXT NOT NULL,turn_id TEXT NOT NULL REFERENCES conversation_turns(id),expected_attempt INTEGER NOT NULL,PRIMARY KEY(client_id,command_id))",
        "CREATE TABLE conversation_summaries (id TEXT PRIMARY KEY,conversation_id TEXT NOT NULL REFERENCES conversations(id),source_ids_json TEXT NOT NULL,text TEXT NOT NULL,created_at TEXT NOT NULL)",
        "CREATE TABLE interruption_commands (client_id TEXT NOT NULL,command_id TEXT NOT NULL,activation_id TEXT NOT NULL REFERENCES activations(id),PRIMARY KEY(client_id,command_id))",
        "CREATE INDEX recordings_conversation ON recordings(conversation_id,created_at)",
        "CREATE INDEX audio_chunks_turn ON turn_audio_chunks(turn_id,attempt,sequence)",
        "CREATE TRIGGER immutable_attempt_update BEFORE UPDATE ON turn_attempts BEGIN SELECT RAISE(ABORT,'Turn attempts are immutable'); END",
        "CREATE TRIGGER immutable_summary_update BEFORE UPDATE ON conversation_summaries BEGIN SELECT RAISE(ABORT,'Summaries are immutable'); END",
        "INSERT INTO turn_audio_chunks(id,turn_id,attempt,sequence,speech_job_id,envelope_json,played_seconds,playback_complete) SELECT json_extract(audio_json,'$.chunk_id'),id,1,0,speech_job_id,audio_json,played_seconds,playback_complete FROM conversation_turns WHERE audio_json IS NOT NULL AND speech_job_id IS NOT NULL",
    )),
    Migration(7, "approved_campaign_knowledge", (
        "CREATE TABLE campaign_scenes (campaign_id TEXT PRIMARY KEY REFERENCES campaigns(id),position INTEGER NOT NULL DEFAULT 0 CHECK(position>=0),label TEXT NOT NULL DEFAULT 'Before the journey',version INTEGER NOT NULL DEFAULT 1)",
        "CREATE TABLE knowledge_entries (id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL REFERENCES campaigns(id),active_revision_id TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,FOREIGN KEY(id,active_revision_id) REFERENCES knowledge_revisions(entry_id,id) DEFERRABLE INITIALLY DEFERRED)",
        "CREATE TABLE knowledge_revisions (id TEXT PRIMARY KEY,entry_id TEXT NOT NULL REFERENCES knowledge_entries(id),revision INTEGER NOT NULL,title TEXT NOT NULL,text TEXT NOT NULL,kind TEXT NOT NULL,classification TEXT NOT NULL,visibility TEXT NOT NULL,recipients_json TEXT NOT NULL,status TEXT NOT NULL,position INTEGER NOT NULL,source_turn_id TEXT REFERENCES conversation_turns(id),source_role TEXT,source_quote TEXT NOT NULL DEFAULT '',provenance TEXT NOT NULL,change_note TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(entry_id,id),UNIQUE(entry_id,revision))",
        "CREATE INDEX knowledge_campaign ON knowledge_entries(campaign_id)",
        "CREATE TRIGGER immutable_knowledge_update BEFORE UPDATE ON knowledge_revisions BEGIN SELECT RAISE(ABORT,'Knowledge revisions are immutable'); END",
        "CREATE TRIGGER immutable_knowledge_delete BEFORE DELETE ON knowledge_revisions BEGIN SELECT RAISE(ABORT,'Knowledge revisions are immutable'); END",
    )),
    Migration(8, "portable_release_receipts", (
        "CREATE TABLE package_imports (id TEXT PRIMARY KEY,sha256 TEXT NOT NULL,result_json TEXT NOT NULL,created_at TEXT NOT NULL)",
    )),
    Migration(9, "speaker_identity_foundations", (
        "CREATE TABLE campaign_players (id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL REFERENCES campaigns(id),label TEXT NOT NULL,archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)",
        "CREATE TABLE player_characters (id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL REFERENCES campaigns(id),name TEXT NOT NULL,notes TEXT NOT NULL DEFAULT '',archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)",
        "CREATE TABLE table_sessions (id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL REFERENCES campaigns(id),title TEXT NOT NULL,enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)",
        "CREATE TABLE session_castings (id TEXT PRIMARY KEY,session_id TEXT NOT NULL REFERENCES table_sessions(id),player_id TEXT NOT NULL REFERENCES campaign_players(id),player_character_id TEXT REFERENCES player_characters(id),portrayal_id TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('player_character','gm_narration','out_of_character')),version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(session_id,player_id))",
        "CREATE TABLE npc_contacts (id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL REFERENCES campaigns(id),npc_id TEXT NOT NULL REFERENCES characters(id),player_character_id TEXT REFERENCES player_characters(id),guest_id TEXT,public_ref TEXT NOT NULL UNIQUE,accepted_count INTEGER NOT NULL DEFAULT 0,created_at TEXT NOT NULL,CHECK((player_character_id IS NOT NULL AND guest_id IS NULL) OR (player_character_id IS NULL AND guest_id IS NOT NULL)))",
        "CREATE UNIQUE INDEX npc_contacts_pc ON npc_contacts(npc_id,player_character_id) WHERE player_character_id IS NOT NULL",
        "CREATE UNIQUE INDEX npc_contacts_guest ON npc_contacts(npc_id,guest_id) WHERE guest_id IS NOT NULL",
        "ALTER TABLE conversation_turns ADD COLUMN attribution_json TEXT",
        "CREATE INDEX players_campaign ON campaign_players(campaign_id,archived)",
        "CREATE INDEX pcs_campaign ON player_characters(campaign_id,archived)",
        "CREATE INDEX tables_campaign ON table_sessions(campaign_id,updated_at)",
    )),
    Migration(10, "local_speaker_enrollment", (
        "CREATE TABLE speaker_profiles (id TEXT PRIMARY KEY,player_id TEXT NOT NULL UNIQUE REFERENCES campaign_players(id),campaign_id TEXT NOT NULL REFERENCES campaigns(id),active_revision_id TEXT,version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)",
        "CREATE TABLE speaker_enrollments (id TEXT PRIMARY KEY,player_id TEXT NOT NULL REFERENCES campaign_players(id),campaign_id TEXT NOT NULL REFERENCES campaigns(id),model_id TEXT NOT NULL,dimension INTEGER NOT NULL,original_path TEXT NOT NULL,normalized_path TEXT NOT NULL,sha256 TEXT NOT NULL,embedding_json TEXT NOT NULL,quality_json TEXT NOT NULL,sample_tag TEXT NOT NULL CHECK(sample_tag IN ('natural','acting')),state TEXT NOT NULL CHECK(state IN ('pending','confirmed')),created_at TEXT NOT NULL)",
        "CREATE TABLE speaker_profile_revisions (id TEXT PRIMARY KEY,profile_id TEXT NOT NULL REFERENCES speaker_profiles(id),revision INTEGER NOT NULL,model_id TEXT NOT NULL,dimension INTEGER NOT NULL,sample_ids_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(profile_id,revision))",
        "CREATE TABLE speaker_probes (id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL REFERENCES campaigns(id),session_id TEXT NOT NULL REFERENCES table_sessions(id),expected_player_id TEXT REFERENCES campaign_players(id),split TEXT NOT NULL CHECK(split IN ('calibration','held_out')),model_id TEXT NOT NULL,dimension INTEGER NOT NULL,original_path TEXT NOT NULL,normalized_path TEXT NOT NULL,sha256 TEXT NOT NULL,embedding_json TEXT NOT NULL,windows_json TEXT NOT NULL,quality_json TEXT NOT NULL,created_at TEXT NOT NULL)",
        "CREATE TABLE speaker_calibrations (id TEXT PRIMARY KEY,session_id TEXT NOT NULL REFERENCES table_sessions(id),model_id TEXT NOT NULL,profile_set_json TEXT NOT NULL,probe_ids_json TEXT NOT NULL,threshold REAL NOT NULL,margin REAL NOT NULL,metrics_json TEXT NOT NULL,created_at TEXT NOT NULL)",
        "CREATE TABLE speaker_clusters (id TEXT PRIMARY KEY,session_id TEXT NOT NULL REFERENCES table_sessions(id),model_id TEXT NOT NULL,embedding_json TEXT NOT NULL,observations INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)",
        "CREATE INDEX enrollments_player ON speaker_enrollments(player_id,created_at)",
        "CREATE INDEX speaker_probes_session ON speaker_probes(session_id,split,created_at)",
        "CREATE TRIGGER immutable_speaker_revision_update BEFORE UPDATE ON speaker_profile_revisions BEGIN SELECT RAISE(ABORT,'Speaker revisions are immutable'); END",
    )),
    Migration(11, "speaker_capture_decisions", (
        "CREATE TABLE recording_speakers (recording_id TEXT PRIMARY KEY REFERENCES recordings(id),activation_id TEXT NOT NULL REFERENCES activations(id),table_session_id TEXT NOT NULL REFERENCES table_sessions(id),capture_sequence INTEGER NOT NULL,capture_json TEXT NOT NULL,decision_json TEXT NOT NULL DEFAULT '{\"state\":\"pending\"}',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(activation_id,table_session_id,capture_sequence))",
    )),
    Migration(12, "audited_input_corrections", (
        "CREATE TABLE input_corrections (id TEXT PRIMARY KEY,turn_id TEXT NOT NULL REFERENCES conversation_turns(id),client_id TEXT NOT NULL,command_id TEXT NOT NULL,request_hash TEXT NOT NULL,revision INTEGER NOT NULL,expected_attempt INTEGER NOT NULL,before_json TEXT NOT NULL,after_json TEXT NOT NULL,reason TEXT NOT NULL,later_turns TEXT NOT NULL CHECK(later_turns IN ('keep_heard','invalidate_replies')),affected_turn_ids_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(client_id,command_id),UNIQUE(turn_id,revision))",
        "CREATE INDEX corrections_turn ON input_corrections(turn_id,revision)",
        "CREATE TRIGGER immutable_input_correction_update BEFORE UPDATE ON input_corrections BEGIN SELECT RAISE(ABORT,'Input corrections are immutable'); END",
    )),
    Migration(13, "npc_personal_acquaintance", (
        "ALTER TABLE npc_contacts ADD COLUMN perception_key TEXT NOT NULL DEFAULT 'base'",
        "DROP INDEX npc_contacts_pc",
        "DROP INDEX npc_contacts_guest",
        "CREATE UNIQUE INDEX npc_contacts_pc ON npc_contacts(npc_id,player_character_id,perception_key) WHERE player_character_id IS NOT NULL",
        "CREATE UNIQUE INDEX npc_contacts_guest ON npc_contacts(npc_id,guest_id,perception_key) WHERE guest_id IS NOT NULL",
        "CREATE TABLE npc_perception_rules(id TEXT PRIMARY KEY,npc_id TEXT NOT NULL REFERENCES characters(id),session_id TEXT NOT NULL REFERENCES table_sessions(id),subject_key TEXT NOT NULL,perception_key TEXT NOT NULL,description TEXT NOT NULL DEFAULT '',version INTEGER NOT NULL DEFAULT 1,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(npc_id,session_id,subject_key))",
        "CREATE TABLE identity_events(id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL REFERENCES campaigns(id),npc_id TEXT NOT NULL REFERENCES characters(id),contact_id TEXT REFERENCES npc_contacts(id),kind TEXT NOT NULL CHECK(kind IN ('encounter','self_introduction','alias','third_party','gm_prior','suggestion','retcon','amend_name','source_deleted','contact_link','contact_unlink','perception')),position INTEGER NOT NULL CHECK(position>=0),scene_version INTEGER NOT NULL,source_turn_id TEXT,source_revision INTEGER,evidence_json TEXT NOT NULL,receipt_json TEXT NOT NULL,supersedes_id TEXT REFERENCES identity_events(id),event_key TEXT NOT NULL UNIQUE,created_at TEXT NOT NULL)",
        "CREATE INDEX identity_contact ON identity_events(npc_id,contact_id,position,created_at)",
        "CREATE INDEX identity_source ON identity_events(source_turn_id,source_revision)",
        "CREATE TABLE identity_commands(id TEXT PRIMARY KEY,campaign_id TEXT NOT NULL REFERENCES campaigns(id),request_hash TEXT NOT NULL,result_json TEXT NOT NULL,created_at TEXT NOT NULL)",
        "CREATE TRIGGER immutable_identity_event_update BEFORE UPDATE ON identity_events BEGIN SELECT RAISE(ABORT,'NPC identity evidence is append-only'); END",
    )),
    Migration(14, "ordered_input_groups", (
        "CREATE TABLE input_groups(id TEXT PRIMARY KEY,turn_id TEXT NOT NULL UNIQUE REFERENCES conversation_turns(id),character_id TEXT NOT NULL REFERENCES characters(id),conversation_id TEXT NOT NULL REFERENCES conversations(id),activation_id TEXT NOT NULL REFERENCES activations(id),client_id TEXT NOT NULL,command_id TEXT NOT NULL,request_hash TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),source_json TEXT NOT NULL DEFAULT '{}',created_at TEXT NOT NULL,updated_at TEXT NOT NULL,UNIQUE(client_id,command_id))",
        "CREATE TABLE input_group_members(id TEXT PRIMARY KEY,group_id TEXT NOT NULL REFERENCES input_groups(id),revision INTEGER NOT NULL CHECK(revision>=1),position INTEGER NOT NULL CHECK(position>=0),member_key TEXT NOT NULL,source_json TEXT NOT NULL,original_text TEXT NOT NULL,user_text TEXT NOT NULL,attribution_json TEXT,delivery_json TEXT NOT NULL,public_json TEXT NOT NULL,context_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(group_id,revision,position),UNIQUE(group_id,revision,member_key))",
        "CREATE INDEX group_members_order ON input_group_members(group_id,revision,position)",
        "CREATE TRIGGER immutable_group_member_update BEFORE UPDATE ON input_group_members BEGIN SELECT RAISE(ABORT,'Accepted group members are immutable; append a correction revision'); END",
        "CREATE TABLE identity_receipt_redactions(event_id TEXT PRIMARY KEY REFERENCES identity_events(id),source_turn_id TEXT NOT NULL,source_conversation_id TEXT,policy TEXT NOT NULL CHECK(policy IN ('keep','retcon')),original_receipt_sha256 TEXT NOT NULL,minimized_receipt_json TEXT NOT NULL,created_at TEXT NOT NULL)",
        "CREATE TRIGGER immutable_receipt_redaction_update BEFORE UPDATE ON identity_receipt_redactions BEGIN SELECT RAISE(ABORT,'Receipt redaction evidence is immutable'); END",
        "DROP TRIGGER immutable_identity_event_update",
        "CREATE TRIGGER immutable_identity_event_update BEFORE UPDATE ON identity_events WHEN " + " OR ".join('NEW.'+key+' IS NOT OLD.'+key for key in ('id','campaign_id','npc_id','contact_id','kind','position','scene_version','source_turn_id','source_revision','evidence_json','supersedes_id','event_key','created_at')) + " OR NOT EXISTS (SELECT 1 FROM identity_receipt_redactions r WHERE r.event_id=OLD.id AND r.minimized_receipt_json=NEW.receipt_json) BEGIN SELECT RAISE(ABORT,'NPC identity evidence is append-only; only audited source deletion may minimize its receipt'); END",
    )),
    Migration(15, "recording_word_sources", (
        "CREATE TABLE recording_analyses(id TEXT PRIMARY KEY,recording_id TEXT NOT NULL REFERENCES recordings(id),revision INTEGER NOT NULL CHECK(revision>=1),source_sha256 TEXT NOT NULL,normalized_path TEXT,normalized_sha256 TEXT,transcript_json TEXT NOT NULL,diarization_json TEXT NOT NULL,draft_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(recording_id,revision))",
        "CREATE TRIGGER immutable_recording_analysis_update BEFORE UPDATE ON recording_analyses BEGIN SELECT RAISE(ABORT,'Recording analyses are immutable'); END",
        "CREATE TABLE recording_group_sources(recording_id TEXT PRIMARY KEY REFERENCES recordings(id),group_id TEXT NOT NULL REFERENCES input_groups(id),analysis_id TEXT NOT NULL REFERENCES recording_analyses(id),created_at TEXT NOT NULL)",
    )),
    Migration(16, "capture_predecessor_recovery", (
        "CREATE TABLE capture_chains(id TEXT PRIMARY KEY,activation_id TEXT NOT NULL REFERENCES activations(id),character_id TEXT NOT NULL REFERENCES characters(id),conversation_id TEXT NOT NULL REFERENCES conversations(id),table_session_id TEXT NOT NULL REFERENCES table_sessions(id),client_id TEXT NOT NULL,created_at TEXT NOT NULL)",
        "CREATE TABLE capture_chain_links(recording_id TEXT PRIMARY KEY REFERENCES recordings(id),chain_id TEXT NOT NULL REFERENCES capture_chains(id),capture_sequence INTEGER NOT NULL CHECK(capture_sequence>=1),previous_sequence INTEGER,created_at TEXT NOT NULL,CHECK(previous_sequence IS NULL OR (previous_sequence>=1 AND previous_sequence<capture_sequence)),UNIQUE(chain_id,capture_sequence))",
        "CREATE UNIQUE INDEX capture_chain_start ON capture_chain_links(chain_id) WHERE previous_sequence IS NULL",
        "CREATE UNIQUE INDEX capture_chain_step ON capture_chain_links(chain_id,previous_sequence) WHERE previous_sequence IS NOT NULL",
        "CREATE TABLE source_recovery_events(id TEXT PRIMARY KEY,chain_id TEXT REFERENCES capture_chains(id),recording_id TEXT NOT NULL REFERENCES recordings(id),kind TEXT NOT NULL CHECK(kind IN ('gap_acknowledged','late_as_current','legacy_order_confirmed')),sequence INTEGER NOT NULL CHECK(sequence>=1),client_id TEXT NOT NULL,command_id TEXT NOT NULL,request_hash TEXT NOT NULL,reason TEXT NOT NULL,context_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(client_id,command_id))",
        "CREATE TRIGGER immutable_capture_chain_update BEFORE UPDATE ON capture_chains BEGIN SELECT RAISE(ABORT,'Capture chains are immutable'); END",
        "CREATE TRIGGER immutable_capture_link_update BEFORE UPDATE ON capture_chain_links BEGIN SELECT RAISE(ABORT,'Capture predecessors are immutable'); END",
        "CREATE TRIGGER immutable_source_recovery_update BEFORE UPDATE ON source_recovery_events BEGIN SELECT RAISE(ABORT,'Source recovery decisions are immutable'); END",
    )),
    Migration(17, "reply_source_delivery", (
        "CREATE TABLE input_resolution_events(id TEXT PRIMARY KEY,source_turn_id TEXT NOT NULL REFERENCES conversation_turns(id),source_revision INTEGER NOT NULL CHECK(source_revision>=1),kind TEXT NOT NULL CHECK(kind IN ('dismissed','reopened')),client_id TEXT NOT NULL,command_id TEXT NOT NULL,request_hash TEXT NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(client_id,command_id))",
        "CREATE TABLE reply_source_snapshots(id TEXT PRIMARY KEY,reply_turn_id TEXT NOT NULL REFERENCES conversation_turns(id),reply_attempt INTEGER NOT NULL CHECK(reply_attempt>=1),source_turn_id TEXT NOT NULL REFERENCES conversation_turns(id),source_revision INTEGER NOT NULL CHECK(source_revision>=1),source_resolution_id TEXT REFERENCES input_resolution_events(id),source_ordinal INTEGER NOT NULL CHECK(source_ordinal>=0),projection_json TEXT NOT NULL,basis TEXT NOT NULL CHECK(basis IN ('accepted_input','legacy_own_reply')),created_at TEXT NOT NULL,UNIQUE(reply_turn_id,reply_attempt,source_turn_id,source_revision))",
        "CREATE TABLE reply_delivery_events(id TEXT PRIMARY KEY,reply_turn_id TEXT NOT NULL REFERENCES conversation_turns(id),reply_attempt INTEGER NOT NULL CHECK(reply_attempt>=1),kind TEXT NOT NULL CHECK(kind IN ('text_available','speech_heard')),evidence_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(reply_turn_id,reply_attempt,kind))",
        "CREATE TABLE conversation_reply_settings(conversation_id TEXT PRIMARY KEY REFERENCES conversations(id),mode TEXT NOT NULL CHECK(mode IN ('immediate','window','paused')),close_ms INTEGER NOT NULL CHECK(close_ms BETWEEN 0 AND 2500),version INTEGER NOT NULL CHECK(version>=1),updated_at TEXT NOT NULL)",
        "CREATE TABLE turn_reply_controls(turn_id TEXT PRIMARY KEY REFERENCES conversation_turns(id),close_now INTEGER NOT NULL CHECK(close_now IN (0,1)),manual_answer INTEGER NOT NULL DEFAULT 0 CHECK(manual_answer IN (0,1)),created_at TEXT NOT NULL)",
        "CREATE INDEX reply_sources_pending ON reply_source_snapshots(source_turn_id,source_revision,source_resolution_id)",
        "CREATE TRIGGER immutable_input_resolution_update BEFORE UPDATE ON input_resolution_events BEGIN SELECT RAISE(ABORT,'Input resolutions are immutable'); END",
        "CREATE TRIGGER immutable_reply_source_update BEFORE UPDATE ON reply_source_snapshots BEGIN SELECT RAISE(ABORT,'Reply source snapshots are immutable'); END",
        "CREATE TRIGGER immutable_reply_delivery_update BEFORE UPDATE ON reply_delivery_events BEGIN SELECT RAISE(ABORT,'Reply delivery events are immutable'); END",
        "CREATE TRIGGER immutable_turn_reply_controls_update BEFORE UPDATE ON turn_reply_controls BEGIN SELECT RAISE(ABORT,'Accepted reply controls are immutable'); END",
    )),
    Migration(18, "microphone_frame_ownership", (
        "CREATE TABLE microphone_streams(id TEXT PRIMARY KEY,activation_id TEXT NOT NULL REFERENCES activations(id),character_id TEXT NOT NULL REFERENCES characters(id),conversation_id TEXT NOT NULL REFERENCES conversations(id),client_id TEXT NOT NULL,table_session_id TEXT NOT NULL REFERENCES table_sessions(id),sample_rate INTEGER NOT NULL CHECK(sample_rate BETWEEN 8000 AND 96000),created_at TEXT NOT NULL)",
        "CREATE TABLE recording_frame_sources(recording_id TEXT PRIMARY KEY REFERENCES recordings(id),stream_id TEXT NOT NULL REFERENCES microphone_streams(id),start_frame INTEGER NOT NULL CHECK(start_frame>=0),end_frame INTEGER NOT NULL CHECK(end_frame>start_frame),pcm_sha256 TEXT NOT NULL,interrupted INTEGER NOT NULL CHECK(interrupted IN (0,1)),created_at TEXT NOT NULL)",
        "CREATE TABLE frame_review_events(id TEXT PRIMARY KEY,recording_id TEXT NOT NULL REFERENCES recordings(id),analysis_id TEXT REFERENCES recording_analyses(id),client_id TEXT NOT NULL,command_id TEXT NOT NULL,request_hash TEXT NOT NULL,expected_etag TEXT NOT NULL,reason TEXT NOT NULL,evidence_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(client_id,command_id))",
        "CREATE TABLE recording_frame_acceptances(recording_id TEXT PRIMARY KEY REFERENCES recording_frame_sources(recording_id),turn_id TEXT NOT NULL REFERENCES conversation_turns(id),review_event_id TEXT REFERENCES frame_review_events(id),created_at TEXT NOT NULL)",
        "CREATE INDEX recording_frame_intervals ON recording_frame_sources(stream_id,start_frame,end_frame)",
        "CREATE TRIGGER immutable_microphone_stream_update BEFORE UPDATE ON microphone_streams BEGIN SELECT RAISE(ABORT,'Microphone streams are immutable'); END",
        "CREATE TRIGGER immutable_recording_frames_update BEFORE UPDATE ON recording_frame_sources BEGIN SELECT RAISE(ABORT,'Original source frames are immutable'); END",
        "CREATE TRIGGER immutable_frame_review_update BEFORE UPDATE ON frame_review_events BEGIN SELECT RAISE(ABORT,'Frame reviews are immutable'); END",
        "CREATE TRIGGER immutable_frame_acceptance_update BEFORE UPDATE ON recording_frame_acceptances BEGIN SELECT RAISE(ABORT,'Accepted frame ownership is immutable'); END",
    )),
    Migration(19, "accepted_word_boundary_revisions", (
        "CREATE TABLE input_boundary_revisions(id TEXT PRIMARY KEY,group_id TEXT NOT NULL REFERENCES input_groups(id),revision INTEGER NOT NULL CHECK(revision>=2),before_revision INTEGER NOT NULL CHECK(before_revision=revision-1),correction_id TEXT NOT NULL UNIQUE REFERENCES input_corrections(id),mapping_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(group_id,revision))",
        "CREATE TRIGGER immutable_boundary_revision_update BEFORE UPDATE ON input_boundary_revisions BEGIN SELECT RAISE(ABORT,'Accepted boundary revisions are immutable'); END",
    )),
    Migration(20, "linked_overlap_replacements", (
        "CREATE TABLE overlap_replacements(id TEXT PRIMARY KEY,client_id TEXT NOT NULL,command_id TEXT NOT NULL,activation_id TEXT NOT NULL REFERENCES activations(id),conversation_id TEXT NOT NULL REFERENCES conversations(id),request_hash TEXT NOT NULL,original_group_id TEXT NOT NULL REFERENCES input_groups(id),original_revision INTEGER NOT NULL CHECK(original_revision>=1),superseded_revision INTEGER NOT NULL CHECK(superseded_revision=original_revision+1),correction_id TEXT NOT NULL UNIQUE REFERENCES input_corrections(id),replacement_group_id TEXT NOT NULL UNIQUE REFERENCES input_groups(id),mapping_json TEXT NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(client_id,command_id))",
        "CREATE TRIGGER immutable_overlap_replacement_update BEFORE UPDATE ON overlap_replacements BEGIN SELECT RAISE(ABORT,'Linked replacements are immutable'); END",
    )),
    Migration(21, "original_recorder_handoffs", (
        "CREATE TABLE recorder_handoffs(id TEXT PRIMARY KEY,initiating_client_id TEXT NOT NULL,command_id TEXT NOT NULL,source_activation_id TEXT NOT NULL REFERENCES activations(id),recorder_client_id TEXT NOT NULL,result_activation_id TEXT NOT NULL UNIQUE REFERENCES activations(id),character_id TEXT NOT NULL REFERENCES characters(id),conversation_id TEXT NOT NULL REFERENCES conversations(id),request_hash TEXT NOT NULL,expected_etag TEXT NOT NULL,source_snapshot_json TEXT NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(initiating_client_id,command_id))",
        "CREATE TRIGGER immutable_recorder_handoff_update BEFORE UPDATE ON recorder_handoffs BEGIN SELECT RAISE(ABORT,'Recorder handoffs are immutable'); END",
    )),
    Migration(22, "whole_capture_recovery", (
        "CREATE TABLE capture_repair_intents(recording_id TEXT PRIMARY KEY REFERENCES recordings(id),original_recording_id TEXT NOT NULL REFERENCES recordings(id),reason TEXT NOT NULL,created_at TEXT NOT NULL)",
        "CREATE TABLE capture_recovery_reservations(id TEXT PRIMARY KEY,client_id TEXT NOT NULL,command_id TEXT NOT NULL,activation_id TEXT NOT NULL REFERENCES activations(id),conversation_id TEXT NOT NULL REFERENCES conversations(id),original_recording_id TEXT NOT NULL REFERENCES recordings(id),recording_id TEXT NOT NULL REFERENCES recordings(id),request_hash TEXT NOT NULL,expected_etag TEXT NOT NULL,original_snapshot_json TEXT NOT NULL,proposed_group_json TEXT NOT NULL,reason TEXT NOT NULL,supersedes_id TEXT UNIQUE REFERENCES capture_recovery_reservations(id),created_at TEXT NOT NULL,UNIQUE(client_id,command_id))",
        "CREATE TABLE capture_replacements(id TEXT PRIMARY KEY,client_id TEXT NOT NULL,command_id TEXT NOT NULL,activation_id TEXT NOT NULL REFERENCES activations(id),conversation_id TEXT NOT NULL REFERENCES conversations(id),original_recording_id TEXT NOT NULL UNIQUE REFERENCES recordings(id),replacement_group_id TEXT NOT NULL UNIQUE REFERENCES input_groups(id),request_hash TEXT NOT NULL,expected_etag TEXT NOT NULL,original_snapshot_json TEXT NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL,reservation_id TEXT NOT NULL UNIQUE REFERENCES capture_recovery_reservations(id),UNIQUE(client_id,command_id))",
        "CREATE INDEX capture_recovery_by_recording ON capture_recovery_reservations(recording_id,created_at)",
        "CREATE INDEX capture_recovery_by_original ON capture_recovery_reservations(original_recording_id,created_at)",
        "CREATE TRIGGER immutable_capture_repair_update BEFORE UPDATE ON capture_repair_intents BEGIN SELECT RAISE(ABORT,'Capture repair intents are immutable'); END",
        "CREATE TRIGGER immutable_capture_recovery_update BEFORE UPDATE ON capture_recovery_reservations BEGIN SELECT RAISE(ABORT,'Reviewed recovery reservations are immutable'); END",
        "CREATE TRIGGER immutable_capture_replacement_update BEFORE UPDATE ON capture_replacements BEGIN SELECT RAISE(ABORT,'Whole capture replacements are immutable'); END",
    )),
    Migration(23, "campaign_player_workspace", (
        "ALTER TABLE table_sessions ADD COLUMN campaign_workspace INTEGER NOT NULL DEFAULT 0 CHECK(campaign_workspace IN (0,1))",
        "CREATE UNIQUE INDEX one_player_workspace_per_campaign ON table_sessions(campaign_id) WHERE campaign_workspace=1",
    )),
    Migration(24, "campaign_language_and_simple_voices", (
        "ALTER TABLE campaigns ADD COLUMN language TEXT NOT NULL DEFAULT 'en' CHECK(language IN ('en','pt-BR'))",
        "UPDATE campaigns SET language=COALESCE((SELECT json_extract(ch.response_overrides_json,'$.language') FROM characters ch WHERE ch.campaign_id=campaigns.id AND json_extract(ch.response_overrides_json,'$.language') IN ('en','pt-BR') ORDER BY ch.archived,ch.updated_at DESC,ch.id LIMIT 1),(SELECT json_extract(value_json,'$.preferences.language') FROM runtime_settings WHERE key='response_defaults'),'en')",
        "CREATE TABLE voice_revisions_new (id TEXT PRIMARY KEY,preset_id TEXT NOT NULL REFERENCES voice_presets(id),revision INTEGER NOT NULL,asset_id TEXT REFERENCES voice_assets(id),settings_json TEXT NOT NULL,created_at TEXT NOT NULL,reason TEXT NOT NULL,UNIQUE(preset_id,revision),UNIQUE(preset_id,id))",
        "INSERT INTO voice_revisions_new SELECT * FROM voice_revisions",
        "DROP TABLE voice_revisions",
        "ALTER TABLE voice_revisions_new RENAME TO voice_revisions",
        "CREATE TRIGGER immutable_voice_update BEFORE UPDATE ON voice_revisions BEGIN SELECT RAISE(ABORT,'Voice revisions are immutable'); END",
        "CREATE TRIGGER immutable_voice_delete BEFORE DELETE ON voice_revisions BEGIN SELECT RAISE(ABORT,'Voice revisions are immutable'); END",
        "CREATE TABLE speech_jobs_new (id TEXT PRIMARY KEY,character_id TEXT NOT NULL REFERENCES characters(id),voice_revision_id TEXT REFERENCES voice_revisions(id),state TEXT NOT NULL CHECK(state IN ('queued','preparing','synthesizing','completed','failed','cancelled')),snapshot_json TEXT NOT NULL,artifact_path TEXT,metadata_json TEXT NOT NULL DEFAULT '{}',error TEXT,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,priority INTEGER NOT NULL DEFAULT 1)",
        "INSERT INTO speech_jobs_new SELECT * FROM speech_jobs",
        "DROP TABLE speech_jobs",
        "ALTER TABLE speech_jobs_new RENAME TO speech_jobs",
        "CREATE INDEX speech_jobs_state ON speech_jobs(state,created_at)",
    )),
    Migration(25, "permanent_campaign_deletion", (
        "CREATE TABLE campaign_delete_guard (campaign_id TEXT PRIMARY KEY)",
        "CREATE TABLE campaign_file_cleanup (path TEXT PRIMARY KEY,created_at TEXT NOT NULL)",
        "DROP TRIGGER immutable_profile_delete",
        "CREATE TRIGGER immutable_profile_delete BEFORE DELETE ON profile_revisions WHEN NOT EXISTS (SELECT 1 FROM campaign_delete_guard g JOIN characters c ON c.campaign_id=g.campaign_id WHERE c.id=OLD.character_id) BEGIN SELECT RAISE(ABORT,'Profile revisions are immutable'); END",
        "DROP TRIGGER immutable_voice_delete",
        "CREATE TRIGGER immutable_voice_delete BEFORE DELETE ON voice_revisions WHEN NOT EXISTS (SELECT 1 FROM campaign_delete_guard g JOIN voice_presets p ON p.campaign_id=g.campaign_id WHERE p.id=OLD.preset_id) BEGIN SELECT RAISE(ABORT,'Voice revisions are immutable'); END",
        "DROP TRIGGER immutable_knowledge_delete",
        "CREATE TRIGGER immutable_knowledge_delete BEFORE DELETE ON knowledge_revisions WHEN NOT EXISTS (SELECT 1 FROM campaign_delete_guard g JOIN knowledge_entries k ON k.campaign_id=g.campaign_id WHERE k.id=OLD.entry_id) BEGIN SELECT RAISE(ABORT,'Knowledge revisions are immutable'); END",
    )),
    Migration(26, "recording_separated_voice_tracks", (
        "CREATE TABLE recording_voice_tracks (id TEXT PRIMARY KEY,recording_id TEXT NOT NULL REFERENCES recordings(id),analysis_id TEXT NOT NULL REFERENCES recording_analyses(id),overlap_group_id TEXT NOT NULL,channel INTEGER NOT NULL CHECK(channel IN (0,1)),start_sample INTEGER NOT NULL CHECK(start_sample>=0),end_sample INTEGER NOT NULL CHECK(end_sample>start_sample),normalized_path TEXT NOT NULL,sha256 TEXT NOT NULL,model_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(analysis_id,overlap_group_id,channel))",
        "CREATE TRIGGER immutable_recording_track_update BEFORE UPDATE ON recording_voice_tracks BEGIN SELECT RAISE(ABORT,'Separated recording tracks are immutable'); END",
    )),
    Migration(27, "versioned_model_connections", MODEL_PROVIDER_STATEMENTS),
    Migration(28, "npc_voice_expression", (
        "ALTER TABLE characters ADD COLUMN automatic_expression INTEGER NOT NULL DEFAULT 1 CHECK(automatic_expression IN (0,1))",
    )),
)


class Database:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=5000")
            # Always close the handle even if a corrupt DB rejects initialization.
            # Use rollback journaling on the tested Python/SQLite runtime.
            connection.execute("PRAGMA journal_mode=DELETE")
            yield connection
        finally:
            connection.close()

    def migrate(self, migrations=MIGRATIONS) -> int:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if [m.version for m in migrations] != list(range(1, len(migrations) + 1)):
            raise RuntimeError("Migration versions must be consecutive starting at 1.")
        with self.connect() as db:
            # SQLite's supported table rebuild sequence needs FK enforcement
            # disabled outside the transaction. Validate the entire resulting
            # graph before committing; ordinary app connections always use ON.
            rebuild=any(m.name=='campaign_language_and_simple_voices' for m in migrations)
            if rebuild: db.execute('PRAGMA foreign_keys=OFF')
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
                applied = {row["version"]: row for row in db.execute("SELECT * FROM schema_migrations")}
                if applied and max(applied) > len(migrations):
                    raise RuntimeError("Database is newer than this application. Do not downgrade it.")
                if set(applied) != set(range(1, len(applied) + 1)):
                    raise RuntimeError("Database migration history is not consecutive.")
                for migration in migrations:
                    if migration.version in applied:
                        if applied[migration.version]["checksum"] != migration.checksum:
                            raise RuntimeError(f"Applied migration {migration.version} changed.")
                        continue
                    for statement in migration.statements:
                        db.execute(statement)
                    db.execute("INSERT INTO schema_migrations(version,name,checksum) VALUES (?,?,?)",
                               (migration.version, migration.name, migration.checksum))
                if list(db.execute('PRAGMA foreign_key_check')): raise RuntimeError('Migration foreign key validation failed.')
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return len(migrations)

    def health(self) -> dict:
        with self.connect() as db:
            version = db.execute("SELECT COALESCE(MAX(version),0) FROM schema_migrations").fetchone()[0]
            integrity = db.execute("PRAGMA quick_check").fetchone()[0]
            if integrity != "ok":
                raise RuntimeError(f"Database integrity check failed: {integrity}")
            return {"state": "ready", "schema_version": version, "journal_mode": db.execute("PRAGMA journal_mode").fetchone()[0], "sqlite_version": sqlite3.sqlite_version}

