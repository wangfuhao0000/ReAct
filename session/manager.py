import json
import logging

import redis

import config

logger = logging.getLogger(__name__)

TOOLS_KEY = "react:dynamic_tools"


class SessionManager:
    def __init__(self, redis_url: str = config.REDIS_URL, ttl: int = config.SESSION_TTL):
        self.redis = redis.from_url(redis_url)
        self.ttl = ttl

    def _key(self, session_id: str) -> str:
        return f"react:session:{session_id}"

    def get_history(self, session_id: str) -> list[dict]:
        data = self.redis.get(self._key(session_id))
        if data:
            return json.loads(data)
        return []

    def append_message(self, session_id: str, message: dict):
        history = self.get_history(session_id)
        history.append(message)
        self.redis.setex(
            self._key(session_id),
            self.ttl,
            json.dumps(history, ensure_ascii=False),
        )

    def clear_session(self, session_id: str):
        self.redis.delete(self._key(session_id))

    def save_dynamic_tools(self, tools_data: list[dict]):
        self.redis.set(TOOLS_KEY, json.dumps(tools_data, ensure_ascii=False))

    def load_dynamic_tools(self) -> list[dict]:
        data = self.redis.get(TOOLS_KEY)
        if data:
            return json.loads(data)
        return []

    def health_check(self) -> bool:
        try:
            self.redis.ping()
            return True
        except Exception:
            return False


_session_manager: SessionManager | None = None


def get_session_manager() -> SessionManager:
    global _session_manager
    if _session_manager is None:
        _session_manager = SessionManager()
    return _session_manager
