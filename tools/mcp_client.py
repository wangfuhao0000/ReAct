import json
import logging
import subprocess
import threading
import time
import uuid
from typing import Any

logger = logging.getLogger(__name__)


class MCPClient:
    def __init__(
        self,
        server_id: str,
        command: list[str],
        env: dict[str, str] | None = None,
        timeout: int = 30,
    ):
        self.server_id = server_id
        self.command = command
        self.env = env
        self.timeout = timeout
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._request_id = 0
        self._tools: list[dict] = []
        self._initialized = False

    def connect(self) -> bool:
        try:
            merged_env = {}
            merged_env.update(self._process_env())
            if self.env:
                merged_env.update(self.env)

            self._process = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=merged_env,
                bufsize=0,
            )
            self._drain_stderr_background()
            self._initialize()
            self._discover_tools()
            self._initialized = True
            logger.info(
                "MCP server '%s' connected with %d tools",
                self.server_id,
                len(self._tools),
            )
            return True
        except Exception as e:
            logger.error("Failed to connect MCP server '%s': %s", self.server_id, e)
            self.disconnect()
            return False

    def disconnect(self):
        self._initialized = False
        self._tools = []
        if self._process:
            try:
                self._process.stdin.close()
                self._process.stdout.close()
            except Exception:
                pass
            try:
                self._process.terminate()
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait(timeout=5)
            except Exception:
                pass
            self._process = None

    def is_connected(self) -> bool:
        return self._initialized and self._process is not None and self._process.poll() is None

    def list_tools(self) -> list[dict]:
        return list(self._tools)

    def call_tool(self, tool_name: str, arguments: dict) -> str:
        if not self.is_connected():
            return f"Error: MCP server '{self.server_id}' is not connected"
        try:
            result = self._send_request("tools/call", {
                "name": tool_name,
                "arguments": arguments,
            })
            return self._extract_result(result)
        except Exception as e:
            logger.exception("Error calling MCP tool '%s' on '%s'", tool_name, self.server_id)
            return f"Error calling tool '{tool_name}': {e}"

    def _initialize(self):
        result = self._send_request("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {
                "name": "react-agent",
                "version": "1.0.0",
            },
        })
        logger.debug("MCP '%s' initialize response: %s", self.server_id, result)
        self._send_notification("initialized", {})

    def _discover_tools(self):
        result = self._send_request("tools/list", {})
        self._tools = result.get("tools", [])

    def _send_request(self, method: str, params: dict) -> dict:
        with self._lock:
            self._request_id += 1
            req_id = self._request_id
        request = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params,
        }
        return self._send_and_receive(request)

    def _send_notification(self, method: str, params: dict):
        notification = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
        }
        self._send_raw(notification)

    def _send_raw(self, message: dict):
        data = json.dumps(message, ensure_ascii=False) + "\n"
        try:
            self._process.stdin.write(data.encode("utf-8"))
            self._process.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            raise ConnectionError(f"MCP server '{self.server_id}' disconnected") from e

    def _send_and_receive(self, request: dict, timeout_override: int | None = None) -> dict:
        self._send_raw(request)
        timeout = timeout_override or self.timeout
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            line = self._read_line(deadline - time.monotonic())
            if line is None:
                raise TimeoutError(f"MCP server '{self.server_id}' request timed out")
            if not line.strip():
                continue
            try:
                response = json.loads(line)
            except json.JSONDecodeError:
                logger.warning("MCP '%s' non-JSON line: %s", self.server_id, line[:200])
                continue
            if response.get("id") == request.get("id"):
                if "error" in response:
                    raise RuntimeError(
                        f"MCP error: {response['error'].get('message', 'unknown')}"
                    )
                return response.get("result", {})
        raise TimeoutError(f"MCP server '{self.server_id}' request timed out")

    def _read_line(self, timeout: float) -> str | None:
        import select
        ready, _, _ = select.select([self._process.stdout], [], [], max(timeout, 0.01))
        if not ready:
            return None
        line = self._process.stdout.readline()
        if not line:
            return None
        return line.decode("utf-8", errors="replace").rstrip("\n")

    def _drain_stderr_background(self):
        def _reader():
            try:
                while self._process and self._process.poll() is None:
                    line = self._process.stderr.readline()
                    if not line:
                        break
                    text = line.decode("utf-8", errors="replace").strip()
                    if text:
                        logger.debug("MCP '%s' stderr: %s", self.server_id, text)
            except Exception:
                pass

        t = threading.Thread(target=_reader, daemon=True)
        t.start()

    @staticmethod
    def _extract_result(result: dict) -> str:
        content = result.get("content", [])
        text_parts = []
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text":
                    text_parts.append(str(item.get("text", "")))
                elif item.get("type") == "resource":
                    text_parts.append(json.dumps(item.get("resource", {}), ensure_ascii=False))
                else:
                    text_parts.append(json.dumps(item, ensure_ascii=False))
            elif isinstance(item, str):
                text_parts.append(item)
        if not text_parts:
            text_parts.append(json.dumps(result, ensure_ascii=False))
        return "\n".join(text_parts)

    @staticmethod
    def _process_env() -> dict:
        import os
        return dict(os.environ)


class MCPManager:
    def __init__(self):
        self._clients: dict[str, MCPClient] = {}

    def add_server(self, server_id: str, command: list[str], env: dict[str, str] | None = None) -> bool:
        if server_id in self._clients:
            logger.warning("MCP server '%s' already registered, reconnecting", server_id)
            self.remove_server(server_id)
        client = MCPClient(server_id=server_id, command=command, env=env)
        if client.connect():
            self._clients[server_id] = client
            return True
        return False

    def remove_server(self, server_id: str):
        client = self._clients.pop(server_id, None)
        if client:
            client.disconnect()

    def get_client(self, server_id: str) -> MCPClient | None:
        return self._clients.get(server_id)

    def list_all_tools(self) -> dict[str, list[dict]]:
        result = {}
        for sid, client in self._clients.items():
            if client.is_connected():
                result[sid] = client.list_tools()
        return result

    def call_tool(self, server_id: str, tool_name: str, arguments: dict) -> str:
        client = self._clients.get(server_id)
        if not client:
            return f"Error: MCP server '{server_id}' not found"
        return client.call_tool(tool_name, arguments)

    def disconnect_all(self):
        for sid in list(self._clients.keys()):
            self.remove_server(sid)

    @property
    def server_ids(self) -> list[str]:
        return [sid for sid, c in self._clients.items() if c.is_connected()]
