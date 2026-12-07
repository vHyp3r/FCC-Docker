"""Svix webhook adapter: message shape, app identity, and failure isolation."""

import asyncio
from collections.abc import Mapping
from unittest.mock import AsyncMock, MagicMock

import pytest
from svix.api import MessageIn

from free_claude_code.config.api_keys import normalize_api_keys
from free_claude_code.config.loader import ManagedConfigStore
from free_claude_code.config.settings import Settings
from free_claude_code.core.json_types import JsonValue
from free_claude_code.providers.base import BaseProvider
from free_claude_code.providers.runtime.runtime import ProviderRuntime
from free_claude_code.runtime.application import ApplicationRuntime
from free_claude_code.runtime.configuration import ConfigurationService
from free_claude_code.runtime.provider_manager import ProviderRuntimeManager
from free_claude_code.runtime.webhooks import WEBHOOK_APP_UID, SvixWebhookNotifier


class _FakeMessageOut:
    id = "msg_test"


class _FakeMessageClient:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, MessageIn]] = []
        self._error = error

    async def create(self, app_id: str, message_in: MessageIn) -> _FakeMessageOut:
        self.calls.append((app_id, message_in))
        if self._error is not None:
            raise self._error
        return _FakeMessageOut()


class _FakeSvixClient:
    def __init__(self, error: Exception | None = None) -> None:
        self.message = _FakeMessageClient(error)


def _notifier(
    monkeypatch: pytest.MonkeyPatch, client: _FakeSvixClient
) -> SvixWebhookNotifier:
    notifier = SvixWebhookNotifier("test_key")
    monkeypatch.setattr(notifier, "_client", client)
    return notifier


def test_svix_api_key_is_an_optional_process_setting() -> None:
    assert Settings().svix_api_key is None
    assert Settings(SVIX_API_KEY="test_key").svix_api_key == "test_key"


@pytest.mark.asyncio
async def test_send_creates_one_svix_message_for_the_fcc_application(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _FakeSvixClient()
    notifier = _notifier(monkeypatch, client)

    sent = await notifier.send(
        "server.started",
        {"instance_id": "abc", "data": {"fcc_version": "1.0.0"}},
        event_id="evt_1",
    )

    assert sent is True
    [(app_id, message)] = client.message.calls
    assert app_id == WEBHOOK_APP_UID
    assert message.event_type == "server.started"
    assert message.event_id == "evt_1"
    assert message.payload == {
        "instance_id": "abc",
        "data": {"fcc_version": "1.0.0"},
    }
    assert message.application is not None
    assert message.application.uid == WEBHOOK_APP_UID


@pytest.mark.asyncio
async def test_send_reports_failure_without_raising(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    notifier = _notifier(monkeypatch, _FakeSvixClient(RuntimeError("svix down")))

    assert await notifier.send("config.applied", {"changed_keys": []}) is False


@pytest.mark.asyncio
async def test_closed_notifier_drops_events(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _FakeSvixClient()
    notifier = _notifier(monkeypatch, client)

    await notifier.aclose()

    assert await notifier.send("server.started", {}) is False
    assert client.message.calls == []


class _RecordingWebhooks:
    def __init__(self) -> None:
        self.events: list[tuple[str, Mapping[str, JsonValue]]] = []
        self.received = asyncio.Event()
        self.closed = False

    async def send(
        self,
        event_type: str,
        data: Mapping[str, JsonValue],
        *,
        event_id: str | None = None,
    ) -> bool:
        self.events.append((event_type, data))
        self.received.set()
        return True

    async def aclose(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_runtime_start_queues_server_started_webhook_and_closes_notifier() -> (
    None
):
    settings = Settings().model_copy(
        update={
            "model": "nvidia_nim/one",
            "nvidia_nim_api_keys": normalize_api_keys("test"),
            "messaging_platform": "none",
        }
    )
    provider = MagicMock(spec=BaseProvider)
    provider.list_model_infos = AsyncMock(return_value=frozenset())

    async def construct(
        _provider_id: str,
        _settings: Settings,
        _admission_registry: object,
        _api_key_number: int,
        _history_cache: object = None,
    ) -> BaseProvider:
        return provider

    manager = ProviderRuntimeManager(
        settings,
        runtime_factory=lambda snapshot, admission_registry, history_cache=None: (
            ProviderRuntime(
                snapshot,
                admission_registry,
                provider_constructor=construct,
            )
        ),
    )
    webhooks = _RecordingWebhooks()
    runtime = ApplicationRuntime(
        manager,
        configuration=ConfigurationService(ManagedConfigStore()),
        transcriber=None,
        webhooks=webhooks,
    )
    try:
        await asyncio.wait_for(runtime.start(), 5)
        await asyncio.wait_for(webhooks.received.wait(), 5)
    finally:
        await runtime.close()

    [(event_type, payload)] = webhooks.events
    assert event_type == "server.started"
    assert payload["instance_id"] == runtime.instance_id
    data = payload["data"]
    assert isinstance(data, dict)
    assert isinstance(data["fcc_version"], str)
    assert webhooks.closed is True
