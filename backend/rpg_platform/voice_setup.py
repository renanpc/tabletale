"""One fixed, owned and cancellable one-time Qwen installer; never runs client code."""
import asyncio
import contextlib
import os
from .config import ROOT
from .qwen_files import ready

class VoiceSetup:
    def __init__(self):self.task=None;self.process=None;self.state='missing';self.detail='Download the local model once to use it.'

    def status(self):
        installed=ready()
        state=self.state if self.state=='installing' else 'ready' if installed else 'missing' if self.state=='ready' else self.state
        detail='Ready on this computer.' if installed and self.state!='installing' else 'Model files are missing. Run setup again.' if not installed and self.state=='ready' else self.detail
        return {'state':state,
                'ready':installed,'detail':detail}

    async def start(self):
        if self.task and not self.task.done():return self.status()
        if ready():return self.status()
        self.state='installing';self.detail='Setting up Qwen locally. Downloading may take several minutes.'
        self.task=asyncio.create_task(self._run())
        return self.status()

    async def _run(self):
        log=ROOT/'work/qwen-setup.log';log.parent.mkdir(exist_ok=True)
        try:
            with log.open('wb') as output:
                self.process=await asyncio.create_subprocess_exec('powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'setup-qwen-tts.ps1'),
                    cwd=ROOT,stdout=output,stderr=asyncio.subprocess.STDOUT,creationflags=0x08000000 if os.name=='nt' else 0)
                code=await self.process.wait()
            if code or not ready():raise RuntimeError('Setup did not finish. Check the internet connection and free disk space, then retry. Details: work/qwen-setup.log.')
            self.state='ready';self.detail='Ready on this computer.'
        except asyncio.CancelledError:raise
        except Exception as exc:self.state='failed';self.detail=str(exc)
        finally:self.process=None

    async def cancel(self):
        if self.process and self.process.returncode is None:
            process=self.process
            if os.name=='nt':
                killer=await asyncio.create_subprocess_exec('taskkill.exe','/PID',str(process.pid),'/T','/F',stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL,creationflags=0x08000000)
                await killer.wait()
            else:process.terminate()
            await process.wait()
        if self.task and not self.task.done():
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):await self.task
        if self.state=='installing':self.state='missing';self.detail='Setup stopped. You can retry whenever you like.'
        return self.status()

    async def close(self):await self.cancel()
