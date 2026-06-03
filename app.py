import logging
import uuid
from datetime import datetime, timezone
from typing import Generator

from flask import Flask, Response, jsonify, request, stream_with_context

import config
from agent.core import Agent
from llm.factory import create_llm
from session.manager import get_session_manager
from stream.sse import format_sse, sse_done, sse_error
from tools.builtin import calculator     # noqa: F401
from tools.builtin import http_request   # noqa: F401
from tools.builtin import web_search     # noqa: F401
from tools.builtin import weather        # noqa: F401
from tools.builtin import json_tool      # noqa: F401
from tools.builtin import python_repl    # noqa: F401
from tools.registry import get_registry

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)

llm = create_llm(config.LLM_TYPE, config.LLM_CONFIG[config.LLM_TYPE])
registry = get_registry()
registry.load_plugins(config.TOOL_PLUGIN_DIR)
session_mgr = get_session_manager()


def _restore_dynamic_tools():
    tools_data = session_mgr.load_dynamic_tools()
    for td in tools_data:
        try:
            registry.register_from_dict(td)
            logger.info("Restored dynamic tool: %s (type=%s)", td["name"], td.get("tool_type"))
        except Exception as e:
            logger.warning("Failed to restore dynamic tool: %s", e)


def _persist_dynamic_tools():
    session_mgr.save_dynamic_tools(registry.get_dynamic_tools_data())


def _init_mcp_servers():
    for server_id, server_cfg in config.MCP_SERVERS.items():
        try:
            command = server_cfg.get("command", [])
            env = server_cfg.get("env")
            count = registry.register_mcp_server(server_id, command, env)
            logger.info(
                "MCP server '%s' initialized with %d tools", server_id, count
            )
        except Exception as e:
            logger.warning("Failed to initialize MCP server '%s': %s", server_id, e)


_restore_dynamic_tools()
_init_mcp_servers()


agent = Agent(
    llm=llm,
    registry=registry,
    max_steps=config.MAX_STEPS,
    dangerous_tools=config.DANGEROUS_TOOLS_ENABLED,
)


@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "request body must be JSON"}), 400

    message = data.get("message", "").strip()
    if not message:
        return jsonify({"error": "message is required"}), 400

    session_id = data.get("session_id", str(uuid.uuid4()))
    history = session_mgr.get_history(session_id)

    session_mgr.append_message(
        session_id,
        {"role": "user", "content": message, "timestamp": _now_iso()},
    )

    def generate() -> Generator[str, None, None]:
        try:
            full_response = ""
            for event in agent.run(message, history):
                event_type = event.get("type", "")
                if event_type == "thought_delta":
                    yield format_sse("thought", event["content"])
                elif event_type == "action":
                    yield format_sse("action", {
                        "tool": event["tool"],
                        "input": event["input"],
                    })
                elif event_type == "observation":
                    yield format_sse("observation", {"result": event["content"]})
                elif event_type == "final_answer":
                    yield format_sse("final_answer", event["content"])
                    full_response = event["content"]
                elif event_type == "error":
                    yield format_sse("error", {"message": event["content"]})

            if full_response:
                session_mgr.append_message(
                    session_id,
                    {"role": "assistant", "content": full_response, "timestamp": _now_iso()},
                )
            yield sse_done()
        except Exception as e:
            logger.exception("Error in chat stream")
            yield sse_error(str(e))

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Session-Id": session_id,
        },
    )


@app.route("/history/<session_id>", methods=["GET"])
def get_history(session_id: str):
    history = session_mgr.get_history(session_id)
    return jsonify({"session_id": session_id, "history": history})


@app.route("/session/<session_id>", methods=["DELETE"])
def delete_session(session_id: str):
    session_mgr.clear_session(session_id)
    return jsonify({"message": "session cleared", "session_id": session_id})


@app.route("/tools", methods=["GET"])
def list_tools():
    all_tools = registry.list_tools(include_dangerous=True)
    tools_data = []
    for t in all_tools:
        d = t.to_dict()
        d["dynamic"] = registry.is_dynamic(t.name)
        tools_data.append(d)
    return jsonify({"tools": tools_data})


@app.route("/tools", methods=["POST"])
def register_tool():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "request body must be JSON"}), 400

    name = data.get("name", "").strip()
    tool_type = data.get("type", "http")

    if tool_type == "mcp":
        server_id = data.get("server_id", "").strip()
        command = data.get("command", [])
        env = data.get("env")
        if not server_id:
            return jsonify({"error": "server_id is required"}), 400
        if not command:
            return jsonify({"error": "command is required"}), 400
        try:
            count = registry.register_mcp_server(server_id, command, env)
            return jsonify({
                "message": f"MCP server '{server_id}' registered",
                "tools_count": count,
            })
        except Exception as e:
            logger.exception("Failed to register MCP server")
            return jsonify({"error": str(e)}), 500

    description = data.get("description", "").strip()
    if not name:
        return jsonify({"error": "name is required"}), 400
    if not description:
        return jsonify({"error": "description is required"}), 400

    try:
        if tool_type == "http":
            http_config = data.get("http", {})
            registry.register_http_tool(
                name=name,
                description=description,
                http_method=http_config.get("method", "GET"),
                http_url=http_config.get("url", ""),
                parameters=data.get("parameters", {"type": "object", "properties": {}, "required": []}),
                http_headers=http_config.get("headers"),
                param_location=http_config.get("param_location", "query"),
                body_template=http_config.get("body_template"),
                dangerous=data.get("dangerous", False),
            )
        else:
            return jsonify({"error": f"unsupported tool type: {tool_type}"}), 400

        _persist_dynamic_tools()
        logger.info("Registered dynamic tool: %s", name)
        return jsonify({"message": "tool registered", "name": name})

    except Exception as e:
        logger.exception("Failed to register tool")
        return jsonify({"error": str(e)}), 500


@app.route("/tools/<name>", methods=["DELETE"])
def unregister_tool(name: str):
    if registry.unregister(name):
        _persist_dynamic_tools()
        logger.info("Unregistered tool: %s", name)
        return jsonify({"message": "tool unregistered", "name": name})
    return jsonify({"error": "tool not found or cannot be removed"}), 404


@app.route("/mcp/servers", methods=["GET"])
def list_mcp_servers():
    manager = registry.mcp_manager
    servers = []
    if manager:
        all_tools = manager.list_all_tools()
        for sid in manager.server_ids:
            servers.append({
                "server_id": sid,
                "connected": True,
                "tools_count": len(all_tools.get(sid, [])),
                "tools": all_tools.get(sid, []),
            })
    return jsonify({"mcp_servers": servers})


@app.route("/mcp/servers", methods=["POST"])
def add_mcp_server():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "request body must be JSON"}), 400

    server_id = data.get("server_id", "").strip()
    command = data.get("command", [])
    env = data.get("env")

    if not server_id:
        return jsonify({"error": "server_id is required"}), 400
    if not command:
        return jsonify({"error": "command is required"}), 400

    try:
        count = registry.register_mcp_server(server_id, command, env)
        return jsonify({
            "message": f"MCP server '{server_id}' registered",
            "tools_count": count,
        })
    except Exception as e:
        logger.exception("Failed to add MCP server")
        return jsonify({"error": str(e)}), 500


@app.route("/mcp/servers/<server_id>", methods=["DELETE"])
def remove_mcp_server(server_id: str):
    try:
        registry.unregister_mcp_server(server_id)
        return jsonify({"message": f"MCP server '{server_id}' removed"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/health", methods=["GET"])
def health():
    redis_ok = session_mgr.health_check()
    mcp_servers = len(registry.mcp_manager.server_ids) if registry.mcp_manager else 0
    return jsonify({
        "status": "ok",
        "llm_type": config.LLM_TYPE,
        "llm_model": config.LLM_CONFIG[config.LLM_TYPE]["model"],
        "redis": redis_ok,
        "tools_count": len(registry.list_tools()),
        "dynamic_tools_count": len(registry.get_dynamic_tools_data()),
        "mcp_servers": mcp_servers,
    })


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=config.FLASK_DEBUG)
