import asyncio
import httpx
import pytest
from rpg_platform.config import Settings
from rpg_platform.domain import EngineState, EngineStatus
from rpg_platform.engines import LMStudioProbe, Readiness


@pytest.mark.parametrize("payload,state", [
    ({"models": [{"type": "llm", "loaded_instances": [{"id": "qwen/qwen3.8-27b"}]}]}, "ready"),
    ({"models": []}, "unavailable"),
    ({"models": [{"type": "llm", "loaded_instances": [{"id": "different-model"}]}]}, "unavailable"),
    ({"unexpected": []}, "failed"),
])
def test_probe_reports_actual_state_without_loading(payload, state):
    requests = []
    def handle(request):
        requests.append(request)
        return httpx.Response(200, json=payload)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await LMStudioProbe(Settings(), client).check()
    assert asyncio.run(run()).state == state
    assert len(requests) == 1 and requests[0].method == "GET"


def test_offline_service_is_unavailable():
    def handle(request): raise httpx.ConnectError("offline", request=request)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            return await LMStudioProbe(Settings(), client).check()
    assert asyncio.run(run()).state == EngineState.unavailable


def test_loading_is_observable_and_refresh_deduplicated():
    async def run():
        release = asyncio.Event()
        class Probe:
            calls = 0
            async def check(self):
                self.calls += 1
                await release.wait()
                return EngineStatus(name="language_model", state="ready", detail="model")
        probe = Probe()
        readiness = Readiness(probe)
        readiness.refresh()
        first_task = readiness.task
        readiness.refresh()
        assert readiness.task is first_task
        assert readiness.statuses["language_model"].state == "loading"
        release.set()
        await first_task
        assert readiness.statuses["language_model"].state == "ready"
        assert probe.calls == 1
        assert readiness.snapshot()["conversation_enabled"] is False
        await readiness.close()
    asyncio.run(run())


@pytest.mark.parametrize("state", list(EngineState))
def test_snapshot_distinguishes_all_four_states(state):
    readiness = Readiness(None)
    readiness.statuses = {"language_model": EngineStatus(name="language_model", state=state, detail="test")}
    assert readiness.snapshot()["state"] == state.value
