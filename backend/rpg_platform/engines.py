"""Read-only local-engine discovery. Never loads, unloads, or downloads a model."""
import asyncio
import logging
import httpx
from .config import Settings
from .domain import EngineState, EngineStatus

logger = logging.getLogger("rpg_platform.engines")


class LMStudioProbe:
    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client

    async def check(self) -> EngineStatus:
        name = "language_model"
        try:
            response = await self.client.get(self.settings.lm_studio_url + "/api/v1/models")
            if response.status_code == 404:
                return EngineStatus(name=name, state=EngineState.unavailable, detail="LM Studio native model discovery is unavailable; check its installed API version.")
            response.raise_for_status()
            models = response.json()["models"]
            if not isinstance(models, list):
                raise ValueError("models is not a list")
            loaded = [i["id"] for model in models if model.get("type") == "llm"
                      for i in model.get("loaded_instances", [])]
            wanted = self.settings.lm_studio_model
            if wanted and wanted not in loaded:
                return EngineStatus(name=name, state=EngineState.unavailable, detail=f"Load {wanted} in LM Studio. No model was changed.")
            if not loaded:
                return EngineStatus(name=name, state=EngineState.unavailable, detail="LM Studio is reachable, but no language model is loaded.")
            return EngineStatus(name=name, state=EngineState.ready, detail=wanted or loaded[0])
        except (httpx.ConnectError, httpx.TimeoutException):
            return EngineStatus(name=name, state=EngineState.unavailable, detail="LM Studio is offline or timed out. Start its local server.")
        except Exception as exc:
            logger.warning("Model discovery failed: %s", type(exc).__name__)
            return EngineStatus(name=name, state=EngineState.failed, detail=f"Model discovery failed ({type(exc).__name__}). Check LM Studio and retry.")


class Readiness:
    def __init__(self, probe: LMStudioProbe):
        self.probe = probe
        self.statuses = {
            "language_model": EngineStatus(name="language_model", state=EngineState.unavailable, detail="Not checked yet."),
            "transcription": EngineStatus(name="transcription", state=EngineState.unavailable, detail="Adapter contract defined. GPU transcription is connected in milestone 04."),
            "speech": EngineStatus(name="speech", state=EngineState.unavailable, detail="Worker contract defined. Character voices are connected in milestone 02."),
        }
        self.task: asyncio.Task | None = None

    def refresh(self):
        if self.task is None or self.task.done():
            self.checked_selection=self.probe.fingerprint() if hasattr(self.probe,'fingerprint') else None
            self.statuses["language_model"] = EngineStatus(name="language_model", state=EngineState.loading, detail="Checking the selected language model…")
            self.task = asyncio.create_task(self._check())

    async def _check(self):
        try:
            self.statuses["language_model"] = await self.probe.check()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Unexpected readiness failure")
            self.statuses["language_model"] = EngineStatus(name="language_model", state=EngineState.failed, detail="Readiness check failed. Retry.")

    def snapshot(self) -> dict:
        values = list(self.statuses.values())
        states = {s.state for s in values}
        overall = next((state for state in (EngineState.failed, EngineState.loading, EngineState.unavailable) if state in states), EngineState.ready)
        return {"state": overall.value, "engines_ready": all(s.state == EngineState.ready for s in values), "conversation_enabled": False, "engines": [s.model_dump(mode="json") for s in values]}

    async def close(self):
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass

