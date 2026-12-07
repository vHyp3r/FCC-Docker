"""Signed outbound webhooks for key runtime events, delivered by Svix."""

from collections.abc import Mapping
from typing import Protocol

import httpx
from loguru import logger
from svix.api import ApplicationIn, MessageIn, SvixAsync

from free_claude_code.core.json_types import JsonValue

WEBHOOK_APP_UID = "free-claude-code"
"""Stable Svix application uid shared by every FCC instance."""

WEBHOOK_APP_NAME = "Free Claude Code"


class WebhookNotifier(Protocol):
    """Delivery capability for one key runtime event."""

    async def send(
        self,
        event_type: str,
        data: Mapping[str, JsonValue],
        *,
        event_id: str | None = None,
    ) -> bool: ...

    async def aclose(self) -> None: ...


class SvixWebhookNotifier:
    """Deliver Standard Webhooks messages through Svix-owned endpoints."""

    def __init__(
        self,
        api_key: str,
        *,
        app_uid: str = WEBHOOK_APP_UID,
        app_name: str = WEBHOOK_APP_NAME,
    ) -> None:
        self._client = SvixAsync(api_key)
        self._app_uid = app_uid
        self._app = ApplicationIn(name=app_name, uid=app_uid)
        self._closed = False

    async def send(
        self,
        event_type: str,
        data: Mapping[str, JsonValue],
        *,
        event_id: str | None = None,
    ) -> bool:
        """Hand one event to Svix, which signs it and owns retries."""
        if self._closed:
            return False
        # Svix signs with the endpoint secret and retries failed deliveries, so
        # one accepted message is all this process has to guarantee.
        message = MessageIn(
            event_type=event_type,
            event_id=event_id,
            payload=dict(data),
            application=self._app,
        )
        try:
            delivered = await self._client.message.create(self._app_uid, message)
        except Exception as exc:
            logger.bind(
                event="webhook.delivery_failed",
                webhook_event=event_type,
                exc_type=type(exc).__name__,
            ).warning("Could not queue webhook {} with Svix", event_type)
            return False
        logger.bind(
            event="webhook.delivery_queued",
            webhook_event=event_type,
            webhook_message_id=delivered.id,
        ).info("Queued webhook {} with Svix", event_type)
        return True

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        # The SDK exposes no close method; release its shared async transport.
        transport = getattr(self._client, "_httpx_client", None)
        if isinstance(transport, httpx.AsyncClient):
            await transport.aclose()
