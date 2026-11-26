"""PostgreSQL'da saqlanadigan FSM storage — deploy/restartdan keyin ham jarayon yo'qolmaydi."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey

from ..db import Database


class PostgresStorage(BaseStorage):
    def __init__(self, database: Database) -> None:
        self.db = database

    @staticmethod
    def _key(key: StorageKey) -> str:
        parts = [str(key.bot_id), str(key.chat_id), str(key.user_id)]
        if key.thread_id:
            parts.append(f"t{key.thread_id}")
        if key.business_connection_id:
            parts.append(f"b{key.business_connection_id}")
        if getattr(key, "is_guest", False):
            parts.append("guest")
        if key.destiny != "default":
            parts.append(key.destiny)
        return ":".join(parts)

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        value = state.state if isinstance(state, State) else state
        await self.db.fsm_set_state(self._key(key), value)

    async def get_state(self, key: StorageKey) -> str | None:
        state, _ = await self.db.fsm_get(self._key(key))
        return state

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        await self.db.fsm_set_data(self._key(key), dict(data))

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        _, data = await self.db.fsm_get(self._key(key))
        return data

    async def close(self) -> None:  # pool db.close() orqali yopiladi
        return None
