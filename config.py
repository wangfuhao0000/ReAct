import os


LLM_TYPE = os.getenv("LLM_TYPE", "openai")

LLM_CONFIG = {
    "openai": {
        "model": os.getenv("OPENAI_MODEL", "gpt-4o"),
        "api_key": os.getenv("OPENAI_API_KEY", ""),
        "base_url": os.getenv("OPENAI_BASE_URL", None),
    },
    "claude": {
        "model": os.getenv("CLAUDE_MODEL", "claude-3-opus-20240229"),
        "api_key": os.getenv("CLAUDE_API_KEY", ""),
    },
    "ollama": {
        "model": os.getenv("OLLAMA_MODEL", "llama3"),
        "base_url": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
    },
}

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
SESSION_TTL = int(os.getenv("SESSION_TTL", "3600"))

MAX_STEPS = int(os.getenv("MAX_STEPS", "10"))

TOOL_PLUGIN_DIR = os.path.join(os.path.dirname(__file__), "tools", "plugins")

DANGEROUS_TOOLS_ENABLED = os.getenv("DANGEROUS_TOOLS_ENABLED", "false").lower() == "true"

FLASK_DEBUG = os.getenv("FLASK_DEBUG", "false").lower() == "true"

MCP_SERVERS = {}
_mcp_env = os.getenv("MCP_SERVERS", "")
if _mcp_env:
    import json as _json
    try:
        MCP_SERVERS = _json.loads(_mcp_env)
    except _json.JSONDecodeError:
        pass
