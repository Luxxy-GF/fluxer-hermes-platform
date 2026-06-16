from __future__ import annotations

"""Fluxer platform adapter for Hermes Agent.

This plugin vendors the ``fluxer.py`` source under ``vendor/`` so Hermes can
load it without requiring a published package install.
"""

import asyncio
import logging
import os
import sys
from contextlib import suppress
from pathlib import Path
from typing import Any, Optional

_PLUGIN_DIR = Path(__file__).resolve().parent
_VENDOR_DIR = _PLUGIN_DIR / "vendor"
sys.path.insert(0, str(_VENDOR_DIR))

logger = logging.getLogger(__name__)

try:
    import fluxer

    FLUXER_AVAILABLE = True
except ImportError:  # pragma: no cover - host dependency issue
    fluxer = None  # type: ignore[assignment]
    FLUXER_AVAILABLE = False

from gateway.config import Platform, PlatformConfig
from gateway.platforms.base import (
    BasePlatformAdapter,
    MessageEvent,
    MessageType,
    SendResult,
)


def _platform_id() -> Any:
    """Return the host Platform enum value when Hermes has one for Fluxer."""

    return getattr(Platform, "FLUXER", "fluxer")


def _truthy_env(name: str, *, default: bool = False) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _clean_user_id(entry: str) -> str:
    entry = entry.strip()
    if entry.startswith("<@") and entry.endswith(">"):
        entry = entry.lstrip("<@!").rstrip(">")
    if entry.lower().startswith("user:"):
        entry = entry[5:]
    return entry.strip()


def check_fluxer_requirements() -> bool:
    """Check that the bundled fluxer.py source can be imported."""

    return FLUXER_AVAILABLE


class FluxerAdapter(BasePlatformAdapter):
    """Hermes platform adapter backed by fluxer.py.

    The first pass supports text receive/send, user allowlisting, and a home
    channel for notifications. Voice, slash commands, and threaded workflows can
    be layered in later once the Fluxer API surfaces matching primitives.
    """

    MAX_MESSAGE_LENGTH = 2000
    supports_code_blocks = True

    def __init__(self, config: PlatformConfig):
        super().__init__(config, _platform_id())
        self._client: Any = None
        self._client_task: Optional[asyncio.Task] = None
        self._ready_event = asyncio.Event()
        self._allowed_user_ids: set[str] = set()
        self._home_channel_id = os.getenv("FLUXER_HOME_CHANNEL", "").strip()
        self._home_channel_name = os.getenv("FLUXER_HOME_CHANNEL_NAME", "Fluxer").strip()

    async def connect(self) -> bool:
        """Connect to Fluxer and start receiving gateway events."""

        if not FLUXER_AVAILABLE:
            logger.error("[%s] bundled fluxer.py source could not be imported", self.name)
            return False

        token = self.config.token or os.getenv("FLUXER_BOT_TOKEN", "").strip()
        if not token:
            logger.error("[%s] No Fluxer bot token configured", self.name)
            return False

        allowed_env = os.getenv("FLUXER_ALLOWED_USERS", "")
        self._allowed_user_ids = {
            _clean_user_id(uid) for uid in allowed_env.split(",") if uid.strip()
        }

        api_url = os.getenv("FLUXER_API_URL", "").strip() or None
        intents = fluxer.Intents.default()
        self._client = fluxer.Client(intents=intents, api_url=api_url)

        adapter_self = self

        @self._client.event
        async def on_ready() -> None:
            user = getattr(adapter_self._client, "user", None)
            logger.info("[%s] Connected to Fluxer as %s", adapter_self.name, user)
            adapter_self._ready_event.set()

        @self._client.event
        async def on_message(message: Any) -> None:
            await adapter_self._handle_message(message)

        self._ready_event.clear()
        self._client_task = asyncio.create_task(self._client.start(token))
        self._client_task.add_done_callback(self._handle_client_task_done)

        try:
            await asyncio.wait_for(self._ready_event.wait(), timeout=30.0)
        except asyncio.TimeoutError:
            logger.error("[%s] Timed out waiting for Fluxer READY", self.name)
            await self.disconnect()
            return False

        self._running = True
        return True

    async def disconnect(self) -> None:
        """Disconnect from Fluxer and stop the background client task."""

        self._running = False
        if self._client is not None:
            with suppress(Exception):
                await self._client.close()

        if self._client_task is not None:
            self._client_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._client_task
            self._client_task = None

        self._client = None

    def _handle_client_task_done(self, task: asyncio.Task) -> None:
        if not self._running:
            with suppress(asyncio.CancelledError, Exception):
                task.exception()
            return

        try:
            exc = task.exception()
        except asyncio.CancelledError:
            return

        if exc is None:
            message = "Fluxer gateway task exited without an exception"
        else:
            message = f"Fluxer gateway task exited: {exc}"

        logger.error("[%s] %s", self.name, message, exc_info=exc if exc else False)
        if hasattr(self, "_set_fatal_error"):
            self._set_fatal_error("fluxer_gateway_task_exited", message, retryable=True)

    async def _handle_message(self, message: Any) -> None:
        author = getattr(message, "author", None)
        client_user = getattr(self._client, "user", None)

        if client_user is not None and author == client_user:
            return
        if getattr(author, "bot", False):
            return
        if not self._is_allowed_user(str(getattr(author, "id", ""))):
            return

        content = getattr(message, "content", "") or ""
        if not content.strip():
            return

        event = MessageEvent(
            platform=self.name,
            source_id=str(getattr(message, "channel_id", "")),
            message_id=str(getattr(message, "id", "")),
            author_id=str(getattr(author, "id", "")),
            author_name=self._display_name(author),
            content=content,
            message_type=MessageType.TEXT,
            raw=message,
        )

        await self.handle_message(event)

    def _is_allowed_user(self, user_id: str) -> bool:
        if _truthy_env("FLUXER_ALLOW_ALL_USERS"):
            return True
        if not self._allowed_user_ids:
            return True
        return user_id in self._allowed_user_ids

    @staticmethod
    def _display_name(user: Any) -> str:
        for attr in ("display_name", "global_name", "username", "name"):
            value = getattr(user, attr, None)
            if value:
                return str(value)
        user_id = getattr(user, "id", None)
        return str(user_id or "unknown")

    async def send_message(
        self,
        target: str,
        content: str,
        *,
        reply_to: str | None = None,
        **_: Any,
    ) -> SendResult:
        """Send a text response to a Fluxer channel."""

        if self._client is None:
            return SendResult(success=False, error="Fluxer client is not connected")

        try:
            channel = await self._client.fetch_channel(str(target))
            chunks = self._split_message(content)
            sent_ids: list[str] = []

            for chunk in chunks:
                sent = await channel.send(chunk)
                sent_ids.append(str(getattr(sent, "id", "")))

            return SendResult(success=True, message_id=sent_ids[-1] if sent_ids else None)
        except Exception as exc:
            logger.exception("[%s] Failed to send Fluxer message", self.name)
            return SendResult(success=False, error=str(exc))

    async def send_home_message(self, content: str, **kwargs: Any) -> SendResult:
        if not self._home_channel_id:
            return SendResult(success=False, error="FLUXER_HOME_CHANNEL is not configured")
        return await self.send_message(self._home_channel_id, content, **kwargs)

    def _split_message(self, content: str) -> list[str]:
        if len(content) <= self.MAX_MESSAGE_LENGTH:
            return [content]

        chunks: list[str] = []
        remaining = content
        while remaining:
            chunks.append(remaining[: self.MAX_MESSAGE_LENGTH])
            remaining = remaining[self.MAX_MESSAGE_LENGTH :]
        return chunks
