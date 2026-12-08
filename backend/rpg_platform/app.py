import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import httpx

from . import __version__
from .config import Settings
from .database import Database
from .domain import CONTRACTS
from .engines import LMStudioProbe, Readiness
from .logging_config import configure_logging
from .library import LibraryError, SQLiteLibrary
from .library_api import router as library_router
from .voice_api import router as voice_router
from .voice_assets import VoiceAssets
from .voice_store import VoiceStore
from .speech import SpeechService
from .conversation_store import ConversationStore
from .workspace_store import WorkspaceStore
from .coordinator import ConversationCoordinator
from .conversation_api import router as conversation_router
from .turn_engines import LocalTranscriber
from .model_providers.router import LanguageModelRouter
from .model_providers.settings import ModelSettings
from .model_providers.api import router as model_router
from .model_providers.readiness import SelectedModelProbe,CatalogueCache
from .knowledge_api import router as knowledge_router
from .maintenance_api import router as maintenance_router
from .table_api import router as table_router
from .speaker_api import router as speaker_router
from .campaign_players import router as campaign_players_router
from .speakers import SpeakerService
from .voice_setup import VoiceSetup


def create_app(settings: Settings | None = None, transport=None, speech_engine=None, language_engine=None, transcriber=None, speaker_engine=None,model_credentials=None) -> FastAPI:
    config = settings or Settings.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger = configure_logging(config.data_dir / "logs")
        for folder in ("assets/portraits", "assets/voice-references", "assets/generated-audio", "backups", "exports"):
            (config.data_dir / folder).mkdir(parents=True, exist_ok=True)
        db = Database(config.data_dir / "platform.sqlite3")
        started = perf_counter()
        try:
            if db.path.exists():
                with db.connect() as existing:
                    old_version=existing.execute('SELECT COALESCE(max(version),0) FROM schema_migrations').fetchone()[0]
                from .database import MIGRATIONS
                if old_version<len(MIGRATIONS):
                    from .portability import Portability
                    backup=await asyncio.to_thread(Portability(SQLiteLibrary(db),config.data_dir).backup)
                    backup_path=config.data_dir/'backups'/f'pre-schema-{old_version}-to-{len(MIGRATIONS)}-{uuid4()}.rpgbackup'
                    backup_path.write_bytes(backup)
                    logger.info('Pre-update database/assets backup saved: %s',backup_path.name)
            await asyncio.to_thread(db.migrate)
            app.state.db = db
            app.state.library = SQLiteLibrary(db)
            app.state.models=ModelSettings(app.state.library,config,model_credentials)
            await asyncio.to_thread(app.state.models.bootstrap)
            await asyncio.to_thread(app.state.models.recover_executions)
            from .campaign_delete import cleanup_files
            try:await asyncio.to_thread(cleanup_files,app.state.library,config.data_dir)
            except Exception:logger.warning('Deferred campaign file cleanup needs attention.',exc_info=True)
            from .acquaintance import AcquaintanceStore
            await asyncio.to_thread(AcquaintanceStore(app.state.library).backfill)
            from .identity_receipt_deletion import minimize_deleted_sources
            await asyncio.to_thread(minimize_deleted_sources,app.state.library)
            app.state.voice_assets = VoiceAssets(app.state.library, config.data_dir)
            app.state.voice_store = VoiceStore(app.state.library, app.state.voice_assets)
            app.state.speakers = SpeakerService(app.state.library, config, engine=speaker_engine)
            app.state.speech = SpeechService(app.state.voice_store, config, engine=speech_engine)
            app.state.voice_setup = VoiceSetup()
            await app.state.speech.start()
            app.state.database_error = None
        except Exception as exc:
            logger.exception("Database initialization failed")
            app.state.database_error = type(exc).__name__
        async with httpx.AsyncClient(timeout=config.probe_timeout, transport=transport, trust_env=False) as client:
            readiness = Readiness(LMStudioProbe(config, client))
            app.state.readiness = readiness
            if not app.state.database_error:
                app.state.conversations=WorkspaceStore(app.state.library,app.state.voice_store,config)
                app.state.conversations.model_settings=app.state.models
                language=language_engine or LanguageModelRouter(config,client,models=app.state.models)
                app.state.coordinator=ConversationCoordinator(app.state.conversations,app.state.speech,language,transcriber or LocalTranscriber(config),config,app.state.speakers)
                readiness.probe=SelectedModelProbe(app.state.models,language)
                app.state.model_catalogue=CatalogueCache(app.state.models,language)
                await app.state.coordinator.start()
            readiness.refresh()
            logger.info("Application started version=%s migration_ms=%.2f", __version__, (perf_counter()-started)*1000)
            try:
                yield
            finally:
                if not app.state.database_error:
                    await app.state.coordinator.close()
                    await app.state.model_catalogue.close()
                    await app.state.models.availability.close()
                    await app.state.voice_setup.close()
                    await app.state.speech.close()
                    await app.state.speakers.close()
                await readiness.close()
                logger.info("Application stopped")
                for handler in list(logger.handlers):
                    handler.close()
                    logger.removeHandler(handler)

    app = FastAPI(title="TableTale", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = config
    app.include_router(library_router)
    app.include_router(voice_router)
    app.include_router(conversation_router)
    app.include_router(knowledge_router)
    app.include_router(maintenance_router)
    app.include_router(table_router)
    app.include_router(speaker_router)
    app.include_router(campaign_players_router)
    app.include_router(model_router)

    from fastapi.exceptions import RequestValidationError
    from fastapi.exception_handlers import request_validation_exception_handler
    @app.exception_handler(RequestValidationError)
    async def validation_error(request,exc):
        if '/model-' in request.url.path:
            return JSONResponse({'detail':[{'loc':e['loc'],'type':e['type'],'msg':'Invalid model configuration.'} for e in exc.errors()]},status_code=422)
        return await request_validation_exception_handler(request,exc)

    @app.exception_handler(LibraryError)
    async def library_error(request: Request, exc: LibraryError):
        return JSONResponse({"detail": exc.detail, "current_version": exc.current_version}, status_code=exc.status)

    @app.middleware("http")
    async def diagnostics(request: Request, call_next):
        import logging
        request_id = str(uuid4())
        start = perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logging.getLogger("rpg_platform.http").exception("Request failed request_id=%s path=%s", request_id, request.url.path)
            return JSONResponse({"detail": "Unexpected local application error. Check diagnostics.", "request_id": request_id}, status_code=500)
        response.headers["X-Request-ID"] = request_id
        logging.getLogger("rpg_platform.http").info("request_id=%s method=%s path=%s status=%s duration_ms=%.2f", request_id, request.method, request.url.path, response.status_code, (perf_counter()-start)*1000)
        return response

    @app.get("/api/health")
    async def health():
        database = {"state": "failed", "detail": app.state.database_error} if app.state.database_error else None
        if database is None:
            try:
                database = await asyncio.to_thread(app.state.db.health)
            except Exception as exc:
                database = {"state": "failed", "detail": type(exc).__name__}
        import os
        return JSONResponse({"application": "rpg-platform", "version": __version__, "milestone": "06", "state": database["state"], "database": database,'process_id':os.getpid(),'instance_id':os.getenv('RPG_INSTANCE_ID')}, status_code=200 if database["state"] == "ready" else 503)

    @app.get("/api/readiness")
    async def readiness():
        if not app.state.database_error:
            if hasattr(app.state.readiness.probe,'fingerprint') and app.state.readiness.checked_selection!=app.state.readiness.probe.fingerprint():app.state.readiness.refresh()
            app.state.readiness.statuses["speech"] = app.state.speech.engine_status()
            from .domain import EngineStatus
            transcriber=app.state.coordinator.transcriber
            app.state.readiness.statuses["transcription"]=EngineStatus(name="transcription",state=transcriber.state,detail=transcriber.detail)
        value=app.state.readiness.snapshot()
        value["conversation_enabled"]=not app.state.database_error and app.state.readiness.statuses["language_model"].state=="ready"
        return value

    @app.post("/api/readiness/refresh", status_code=202)
    async def refresh():
        app.state.readiness.refresh()
        return app.state.readiness.snapshot()

    @app.get("/api/contracts")
    async def contracts():
        return {"protocol_version": 1, "contracts": {model.__name__: model.model_json_schema() for model in CONTRACTS}}

    @app.get("/api/foundation")
    async def foundation():
        return {"milestone": "06", "mode": "local-rpg-workspace", "persistence": "Profiles, voices, conversations, original/reviewed transcripts, attempts, speech chunks, receipts and grounded context recaps are saved locally.",
                "features": {"roster_proof": False, "editor_proof": False, "local_audio_test": True, "character_crud": True, "voice_presets": True, "speech_preview": True, "live_conversation": True,"activation_coordinator":True,"automatic_voice_detection":True,"push_to_talk":True,"transcript_review":True,"barge_in":True,"approved_campaign_memory":True,"portability":True,"diagnostics":True},
                "next": "Future scope: directed NPC scenes and additional engines"}

    if (config.frontend_dir / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=config.frontend_dir / "assets"), name="assets")

    @app.get("/")
    async def index():
        index_path = config.frontend_dir / "index.html"
        if not index_path.is_file():
            return JSONResponse({"detail": "Frontend not built. Run setup.ps1 or npm run build in frontend/."}, status_code=503)
        return FileResponse(index_path, headers={"Cache-Control": "no-store"})

    return app

