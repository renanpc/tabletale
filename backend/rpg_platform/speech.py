"""One serialized process, bounded preview queue, durable immutable job snapshots."""
import asyncio
import contextlib
import hashlib
import json
import logging
import os
from pathlib import Path
from time import monotonic

from .domain import EngineStatus
from .library import LibraryError
from .voice_models import SpeechSnapshot
from .config import ROOT
from .voice_catalog import speech_engine

log = logging.getLogger("rpg_platform.speech")

class ProcessSpeechEngine:
    def __init__(self, settings):
        self.settings = settings
        self.process = None
        self.lock = asyncio.Lock()
        self.state = "unavailable"
        self.detail = "Voice model is not loaded. Prepare or test a voice when ready."
        self.metadata = {}
        self.runtime_path = Path(__file__).with_name("speech_runtime.py")
        self.runtime_args = ["--root",str(settings.data_dir),"--device",settings.speech_device,"--cache-entries",str(settings.speech_cache_entries)]
        self.runtime_kind = None
        self.active_job_id = None
        self.cancelled_jobs = set()

    def runtime_for(self, command):
        snapshot = command.get('snapshot', {})
        selected = speech_engine(snapshot.get('settings',{}),snapshot.get('language',command.get('language','en')))
        if selected=='qwen3':
            from .qwen_files import PYTHON,LEGACY_PYTHON
            if self.settings.qwen_backend=='upstream':
                return ('qwen3',LEGACY_PYTHON,Path(__file__).with_name('qwen_legacy_runtime.py'),['--root',str(self.settings.data_dir),'--device',self.settings.speech_device,'--cache-entries',str(self.settings.speech_cache_entries)])
            return ('qwen3',PYTHON,Path(__file__).with_name('qwen_runtime.py'),['--root',str(self.settings.data_dir),'--device',self.settings.speech_device,'--cache-entries',str(self.settings.speech_cache_entries)])
        fast = selected=='kokoro'
        if fast:
            return ('kokoro', ROOT / '.kokoro-venv/Scripts/python.exe', Path(__file__).with_name('kokoro_runtime.py'), ['--root', str(self.settings.data_dir)])
        return ('chatterbox', self.settings.speech_python, self.runtime_path, self.runtime_args)

    def refresh_state(self):
        if self.process is not None and self.process.returncode is not None and self.state!='failed':
            self.state='failed';self.detail=f'Local worker exited (code {self.process.returncode}). Prepare engines again to recover.';self.metadata={}

    async def _execute(self, command, progress, on_piece=None):
        async with self.lock:
            job_id=command.get('snapshot',{}).get('job_id')
            try:
                if job_id in self.cancelled_jobs:return {'done':True,'cancelled':True}
                kind, python, runtime_path, runtime_args = self.runtime_for(command)
                if self.process is not None and self.runtime_kind != kind: await self.stop()
                if self.process is not None and self.process.returncode is not None:await self.stop()
                if self.process is None or self.process.returncode is not None:
                    if not python.is_file():
                        if kind=='qwen3' and self.settings.qwen_backend=='upstream':raise RuntimeError('The retained upstream Qwen environment is missing. Set the Qwen backend to fast and run setup-qwen-tts.ps1.')
                        raise RuntimeError("Speech interpreter not found. Run " + ('setup-qwen-tts.ps1.' if kind=='qwen3' else 'setup-fast-portuguese.ps1.' if kind == 'kokoro' else 'setup-speech.ps1 or set RPG_SPEECH_PYTHON.'))
                    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "PYTHONIOENCODING": "utf-8"}
                    self.process = await asyncio.create_subprocess_exec(
                        str(python), "-u", str(runtime_path), *runtime_args,
                        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env,
                        limit=512*1024, creationflags=0x08000000 if os.name == "nt" else 0)
                    self.runtime_kind = kind
                self.active_job_id=job_id
                self.process.stdin.write((json.dumps(command) + "\n").encode())
                await self.process.stdin.drain()
                async with asyncio.timeout(self.settings.speech_timeout):
                    while True:
                        raw = await self.process.stdout.readline()
                        if not raw:
                            code=await self.process.wait()
                            raise RuntimeError(f"Speech worker exited (code {code}). Prepare it again; check free GPU/system memory and runtime logs if this repeats.")
                        line = raw.decode("utf-8", "replace").strip()
                        # Progress bars may precede protocol lines with carriage returns.
                        if "RPG_SPEECH:" not in line:
                            log.info("worker: %s", line[-1000:])
                            continue
                        event = json.loads(line.split("RPG_SPEECH:", 1)[1])
                        if event.get("error"): raise RuntimeError(event["error"])
                        if event.get('piece') is not None:
                            if on_piece is None:raise RuntimeError('Unexpected streamed speech piece.')
                            await on_piece(event['piece'])
                        if event.get("phase"):
                            self.state = "loading" if event["phase"] == "loading" else "ready"
                            self.detail = event.get("detail", "")
                            await progress(event["phase"])
                        if event.get("done"):
                            self.state = "ready"; self.detail = event.get('detail') or "Local speech model is loaded; previews share one worker."
                            self.metadata = event.get("metadata", {})
                            return event
            except BaseException as exc:
                if isinstance(exc, (TimeoutError, asyncio.CancelledError)) or on_piece is not None:
                    await self.stop()
                self.state = "failed"; self.detail = "Speech worker failed. " + ("Timed out; retry preparation." if isinstance(exc, TimeoutError) else str(exc))
                raise
            finally:
                self.active_job_id=None
                self.cancelled_jobs.discard(job_id)

    async def prepare(self,language='en'):
        async def progress(phase): pass
        return await self._execute({"op": "prepare", "language": language}, progress)

    async def prepare_voice(self, snapshot):
        async def progress(phase): pass
        return await self._execute({'op': 'prepare', 'snapshot': snapshot.model_dump(mode='json')}, progress)

    async def synthesize(self, snapshot, progress):
        return await self._execute({"op": "synthesize", "snapshot": snapshot.model_dump(mode="json")}, progress)

    async def synthesize_stream(self,snapshot,progress,on_piece):
        return await self._execute({'op':'synthesize','stream':True,'snapshot':snapshot.model_dump(mode='json')},progress,on_piece)

    async def cancel_job(self,job_id):
        self.cancelled_jobs.add(job_id)
        if self.runtime_kind=='qwen3' and self.settings.qwen_backend=='fast' and self.active_job_id==job_id and self.process and self.process.returncode is None:
            try:
                self.process.stdin.write((json.dumps({'op':'cancel','job_id':job_id})+'\n').encode());await self.process.stdin.drain()
            except (BrokenPipeError,ConnectionResetError):pass

    async def stop(self):
        if self.process and self.process.returncode is None:
            if os.name == 'nt':
                # Windows venv launchers have a child interpreter. Terminate
                # only this process tree so no orphan keeps CUDA allocated.
                killer = await asyncio.create_subprocess_exec('taskkill.exe', '/PID', str(self.process.pid), '/T', '/F', stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL, creationflags=0x08000000)
                await killer.wait()
            else:
                self.process.terminate()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.process.wait(), 8)
            if self.process.returncode is None:
                self.process.kill(); await self.process.wait()
        if self.process:
            if self.process.stdin:
                self.process.stdin.close()
                with contextlib.suppress(Exception): await self.process.stdin.wait_closed()
            if self.process.stdout:
                with contextlib.suppress(Exception): await self.process.stdout.read()
        self.process = None
        self.runtime_kind = None
        self.state = "unavailable"; self.detail = "Voice model released. Prepare or test to load it again."
        self.metadata = {}
        self.active_job_id=None


class SpeechService:
    def __init__(self, store, settings, engine=None):
        self.store, self.settings = store, settings
        self.engine = engine or ProcessSpeechEngine(settings)
        self.queue = asyncio.PriorityQueue(maxsize=settings.speech_queue_limit)
        self.serial = 0
        self.scope_current = lambda snapshot: True
        self.task = None
        self.preparation = None
        self.running = None
        self.submit_lock = asyncio.Lock()
        self.closing = False
        self.piece_callbacks = {}

    async def start(self):
        await asyncio.to_thread(self.store.recover_jobs)
        self.task = asyncio.create_task(self._run())

    def status(self):
        if hasattr(self.engine,'refresh_state'):self.engine.refresh_state()
        kind=getattr(self.engine,'runtime_kind',None)
        from .qwen_files import PYTHON,LEGACY_PYTHON
        qwen_python=LEGACY_PYTHON if self.settings.qwen_backend=='upstream' else PYTHON
        return {"state": self.engine.state, "detail": self.engine.detail, "running_job": self.running,
                "queued": self.queue.qsize(), "queue_limit": self.settings.speech_queue_limit,
                "metadata": self.engine.metadata, "runtime": str(qwen_python if kind=='qwen3' else ROOT / '.kokoro-venv/Scripts/python.exe' if kind == 'kokoro' else self.settings.speech_python),
                "device": self.engine.metadata.get('device', self.settings.speech_device)}

    def engine_status(self):
        status = self.status()
        return EngineStatus(name="speech", state=status["state"], detail=status["detail"])

    async def prepare(self,language='en',voice=None):
        snapshot = SpeechSnapshot.model_validate(voice).model_copy(update={'language': language}) if voice else None
        key = (language, snapshot.model_dump_json() if snapshot else None)
        if self.preparation and not self.preparation.done() and getattr(self,'preparation_key',None)!=key:
            await self.preparation
        if not self.preparation or self.preparation.done():
            self.preparation_language=language
            self.preparation_key=key
            self.engine.state = "loading"; self.engine.detail = "Preparing the local voice model; first load may take around a minute."
            async def run():
                try:
                    if snapshot is not None and hasattr(self.engine, 'prepare_voice'): await self.engine.prepare_voice(snapshot)
                    else: await self.engine.prepare(language)
                except Exception:
                    log.exception("Speech preparation failed")
            self.preparation = asyncio.create_task(run())
        return self.status()

    async def submit(self, character_id, request):
        async with self.submit_lock:
            if self.closing: raise LibraryError(503, "The speech worker is shutting down.")
            if self.queue.full(): raise LibraryError(429, "The speech preview queue is full. Wait for a preview to finish.")
            snapshot = await asyncio.to_thread(self.store.snapshot, character_id, request.expected_character_version, str(request.voice_revision_id), request.text)
            await asyncio.to_thread(self.store.insert_job, snapshot)
            self.serial += 1
            self.queue.put_nowait((1, self.serial, snapshot))
            return self.store.job(str(snapshot.job_id))

    async def submit_draft(self,character_id,request):
        async with self.submit_lock:
            if self.closing:raise LibraryError(503,'The speech worker is shutting down.')
            if self.queue.full():raise LibraryError(429,'The speech preview queue is full. Wait for a preview to finish.')
            snapshot=await asyncio.to_thread(self.store.draft_snapshot,character_id,request)
            from .voice_expression import supported
            flag=request.automatic_expression
            if flag is None:flag=self.store.library.get(character_id)['automatic_expression']
            if flag and supported(self.settings,snapshot.model_dump(mode='json')):
                from .voice_models import SpeechExpression
                snapshot=snapshot.model_copy(update={'expression':SpeechExpression(tone='curious' if '?' in snapshot.text else 'warm',source='preview')})
            await asyncio.to_thread(self.store.insert_job,snapshot)
            self.serial+=1;self.queue.put_nowait((1,self.serial,snapshot))
            return self.store.job(str(snapshot.job_id))

    async def submit_active(self, snapshot, on_piece=None):
        async with self.submit_lock:
            if self.closing: raise LibraryError(503,"Speech worker is shutting down.")
            if self.queue.full():
                pending=[]
                while not self.queue.empty():
                    item=self.queue.get_nowait(); self.queue.task_done(); pending.append(item)
                previews=[item for item in pending if item[0]>0]
                if previews:
                    victim=previews[-1]; pending.remove(victim)
                    self.store.cancel(str(victim[2].job_id))
                for item in pending: self.queue.put_nowait(item)
                if self.queue.full(): raise LibraryError(429,"Active speech queue is full. Retry after the current turn.")
            if not self.scope_current(snapshot): raise LibraryError(409,"The speech activation is obsolete.")
            self.store.insert_job(snapshot)
            with self.store.library.transaction() as db: db.execute("UPDATE speech_jobs SET priority=0 WHERE id=?",(str(snapshot.job_id),))
            self.serial += 1; self.queue.put_nowait((0,self.serial,snapshot))
            if on_piece:self.piece_callbacks[str(snapshot.job_id)]=on_piece
            return self.store.job(str(snapshot.job_id))

    async def discard_obsolete(self):
        ids=[]
        with self.store.library.db.connect() as db:
            rows=list(db.execute("SELECT id,snapshot_json FROM speech_jobs WHERE state IN ('queued','preparing','synthesizing')"))
        for row in rows:
            snapshot=SpeechSnapshot.model_validate_json(row[1])
            if snapshot.context and not self.scope_current(snapshot): ids.append(row[0])
        for job_id in ids: await self.cancel(job_id)

    async def _run(self):
        while True:
            _, _, snapshot = await self.queue.get()
            job_id = str(snapshot.job_id)
            try:
                if not self.scope_current(snapshot): self.store.cancel(job_id)
                if self.store.job(job_id)["state"] == "cancelled": continue
                self.running = job_id
                await asyncio.to_thread(self.store.update_job, job_id, "preparing")
                async def progress(phase):
                    state = "synthesizing" if phase == "synthesizing" else "preparing"
                    await asyncio.to_thread(self.store.update_job, job_id, state)
                start = monotonic()
                count=0;first_audio=None
                async def piece(value):
                    nonlocal count,first_audio
                    if value.get('index')!=count:raise RuntimeError('Streamed audio arrived out of order.')
                    count+=1
                    if not self.scope_current(snapshot):await self.cancel(job_id)
                    derived=await asyncio.to_thread(self.store.stream_piece,snapshot,value)
                    if derived is not None:
                        if first_audio is None:first_audio=monotonic()-start
                        await self.piece_callbacks[job_id](derived)
                streaming=self.settings.qwen_backend=='fast' and job_id in self.piece_callbacks and speech_engine(snapshot.settings.model_dump(mode='json'),snapshot.language)=='qwen3' and hasattr(self.engine,'synthesize_stream')
                result = await self.engine.synthesize_stream(snapshot,progress,piece) if streaming else await self.engine.synthesize(snapshot, progress)
                if result.get('cancelled'):
                    self.store.cancel(job_id)
                    continue
                artifact = result["artifact"]
                path = (self.settings.data_dir / artifact).resolve()
                if not path.is_relative_to(self.settings.data_dir / "assets" / "generated-audio") or not path.is_file():
                    raise RuntimeError("Worker returned an invalid audio artifact.")
                metadata = {**result.get("metadata", {}), "elapsed_seconds": monotonic()-start, 'artifact_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
                if streaming:metadata.update(stream_piece_count=count,first_audio_seconds=first_audio)
                if not self.scope_current(snapshot): self.store.cancel(job_id)
                if self.store.job(job_id)["state"] == "cancelled":
                    path.unlink(missing_ok=True)  # derived, obsolete preview only
                else:
                    await asyncio.to_thread(self.store.update_job, job_id, "completed", artifact=artifact, metadata=metadata)
                    if self.store.job(job_id)["state"] == "cancelled": path.unlink(missing_ok=True)
            except asyncio.CancelledError:
                await asyncio.to_thread(self.store.update_job, job_id, "failed", error="Speech service stopped. Test voice again.")
                raise
            except Exception as exc:
                log.exception("Preview failed job=%s", job_id)
                await asyncio.to_thread(self.store.update_job, job_id, "failed", error='Local speech timed out. Prepare the voice model again and retry.' if isinstance(exc,TimeoutError) else str(exc) or type(exc).__name__)
            finally:
                self.piece_callbacks.pop(job_id,None)
                if hasattr(self.engine,'cancelled_jobs'):self.engine.cancelled_jobs.discard(job_id)
                self.running = None; self.queue.task_done()

    async def release(self):
        async with self.submit_lock:
            if self.running or not self.queue.empty() or (self.preparation and not self.preparation.done()):
                raise LibraryError(409, "Wait for preparation and queued previews to finish before releasing the model.")
            await self.engine.stop()
            return self.status()

    async def cancel(self, job_id):
        async with self.submit_lock:
            result = await asyncio.to_thread(self.store.cancel, job_id)
            if self.running==job_id and hasattr(self.engine,'cancel_job'):await self.engine.cancel_job(job_id)
            pending = []
            while not self.queue.empty():
                item = self.queue.get_nowait(); self.queue.task_done()
                if self.store.job(str(item[2].job_id))["state"] != "cancelled": pending.append(item)
                else:self.piece_callbacks.pop(str(item[2].job_id),None)
            for item in pending: self.queue.put_nowait(item)
            return result

    async def close(self):
        self.closing = True
        if self.preparation:
            self.preparation.cancel()
            with contextlib.suppress(asyncio.CancelledError): await self.preparation
        if self.task:
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError): await self.task
        await self.engine.stop()
        await asyncio.to_thread(self.store.recover_jobs)

