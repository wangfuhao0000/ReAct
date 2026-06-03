import importlib.util
import inspect
import json
import logging
import os
import re
from typing import Callable

from tools.base import HttpToolConfig, ToolDef

logger = logging.getLogger(__name__)


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolDef] = {}
        self._dynamic_names: set[str] = set()
        self._mcp_manager = None
        self._mcp_tool_map: dict[str, tuple[str, str]] = {}

    def set_mcp_manager(self, manager):
        self._mcp_manager = manager

    @property
    def mcp_manager(self):
        return self._mcp_manager

    def register(
        self,
        name: str | None = None,
        description: str | None = None,
        dangerous: bool = False,
    ) -> Callable:
        def decorator(func: Callable) -> Callable:
            tool_name = name or func.__name__
            tool_desc = description or _extract_description(func.__doc__)
            params = _extract_params(func)
            self._tools[tool_name] = ToolDef(
                name=tool_name,
                description=tool_desc,
                func=func,
                parameters=params,
                dangerous=dangerous,
            )
            return func

        return decorator

    def register_http_tool(
        self,
        name: str,
        description: str,
        http_method: str,
        http_url: str,
        parameters: dict,
        http_headers: dict | None = None,
        param_location: str = "query",
        body_template: dict | None = None,
        dangerous: bool = False,
    ) -> bool:
        if name in self._tools:
            logger.warning("Tool '%s' already exists, overwriting", name)

        self._tools[name] = ToolDef(
            name=name,
            description=description,
            func=None,
            parameters=parameters,
            dangerous=dangerous,
            tool_type="http",
            http_config=HttpToolConfig(
                method=http_method.upper(),
                url=http_url,
                headers=http_headers or {},
                param_location=param_location,
                body_template=body_template,
            ),
        )
        self._dynamic_names.add(name)
        return True

    def register_from_dict(self, data: dict) -> bool:
        td = ToolDef.from_dict(data)
        if td.name in self._tools:
            logger.warning("Tool '%s' already exists, overwriting", td.name)
        self._tools[td.name] = td
        if td.tool_type != "function":
            self._dynamic_names.add(td.name)
        return True

    def register_mcp_server(self, server_id: str, command: list[str], env: dict[str, str] | None = None) -> int:
        if self._mcp_manager is None:
            from tools.mcp_client import MCPManager
            self._mcp_manager = MCPManager()

        ok = self._mcp_manager.add_server(server_id, command, env)
        if not ok:
            return 0

        count = 0
        for tool in self._mcp_manager.list_all_tools().get(server_id, []):
            mcp_tool_name = tool.get("name", "")
            reg_name = f"mcp_{server_id}_{mcp_tool_name}"

            input_schema = tool.get("inputSchema", {
                "type": "object",
                "properties": {},
            })

            self._tools[reg_name] = ToolDef(
                name=reg_name,
                description=tool.get("description", ""),
                func=None,
                parameters=input_schema,
                dangerous=False,
                tool_type="mcp",
                mcp_server_id=server_id,
                mcp_tool_name=mcp_tool_name,
            )
            self._mcp_tool_map[reg_name] = (server_id, mcp_tool_name)
            count += 1

        logger.info("Registered %d MCP tools from server '%s'", count, server_id)
        return count

    def unregister_mcp_server(self, server_id: str):
        to_remove = [
            name for name, t in self._tools.items()
            if t.tool_type == "mcp" and t.mcp_server_id == server_id
        ]
        for name in to_remove:
            del self._tools[name]
            self._mcp_tool_map.pop(name, None)
        if self._mcp_manager:
            self._mcp_manager.remove_server(server_id)

    def unregister(self, name: str) -> bool:
        tool = self._tools.get(name)
        if tool is None:
            return False
        if tool.tool_type == "function" and name not in self._dynamic_names:
            return False
        if tool.tool_type == "mcp":
            return False
        del self._tools[name]
        self._dynamic_names.discard(name)
        return True

    def is_dynamic(self, name: str) -> bool:
        return name in self._dynamic_names

    def get(self, name: str) -> ToolDef | None:
        return self._tools.get(name)

    def list_tools(self, include_dangerous: bool = False) -> list[ToolDef]:
        tools = self._tools.values()
        if not include_dangerous:
            tools = [t for t in tools if not t.dangerous]
        return list(tools)

    def get_tools_schema(self, include_dangerous: bool = False) -> list[dict]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters,
            }
            for t in self.list_tools(include_dangerous=include_dangerous)
        ]

    def get_tools_prompt(self, include_dangerous: bool = False) -> str:
        lines = []
        for t in self.list_tools(include_dangerous=include_dangerous):
            param_lines = []
            for pname, pinfo in t.parameters.get("properties", {}).items():
                param_lines.append(f"    - {pname}: {pinfo.get('description', '')}")
            params_str = "\n".join(param_lines) if param_lines else "    (no parameters)"
            lines.append(f"- {t.name}: {t.description}\n  Parameters:\n{params_str}")
        return "\n".join(lines)

    def get_dynamic_tools_data(self) -> list[dict]:
        return [t.to_dict() for t in self._tools.values() if self.is_dynamic(t.name)]

    def execute(self, name: str, params: dict | str) -> str:
        tool = self._tools.get(name)
        if not tool:
            return f"Error: tool '{name}' not found"
        try:
            if isinstance(params, str):
                try:
                    params = json.loads(params)
                except json.JSONDecodeError:
                    params = {"input": params}

            if tool.tool_type == "http" and tool.http_config:
                return _execute_http_tool(tool.http_config, params)
            elif tool.tool_type == "mcp" and self._mcp_manager:
                return self._mcp_manager.call_tool(
                    tool.mcp_server_id,
                    tool.mcp_tool_name,
                    params,
                )
            elif tool.func:
                return str(tool.func(**params))
            else:
                return f"Error: tool '{name}' has no executable handler"
        except Exception as e:
            logger.exception("Error executing tool '%s'", name)
            return f"Error executing tool '{name}': {e}"

    def load_plugins(self, plugin_dir: str):
        if not os.path.isdir(plugin_dir):
            return
        for filename in sorted(os.listdir(plugin_dir)):
            if filename.startswith("_") or not filename.endswith(".py"):
                continue
            filepath = os.path.join(plugin_dir, filename)
            mod_name = filename[:-3]
            spec = importlib.util.spec_from_file_location(
                f"tools.plugins.{mod_name}", filepath
            )
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)


_global_registry = ToolRegistry()


def tool(
    name: str | None = None,
    description: str | None = None,
    dangerous: bool = False,
) -> Callable:
    return _global_registry.register(name=name, description=description, dangerous=dangerous)


def get_registry() -> ToolRegistry:
    return _global_registry


def _execute_http_tool(http_config: HttpToolConfig, params: dict) -> str:
    import urllib.request
    import urllib.error

    url = http_config.url
    method = http_config.method

    if http_config.param_location == "path":
        for key, value in params.items():
            url = url.replace(f"{{{key}}}", str(value))

    if http_config.param_location == "query" and params:
        import urllib.parse
        query = urllib.parse.urlencode(params)
        url = f"{url}?{query}" if "?" not in url else f"{url}&{query}"

    body = None
    if http_config.param_location == "body":
        body = json.dumps(params).encode("utf-8")
    elif method in ("POST", "PUT", "PATCH") and http_config.body_template:
        resolved_body = dict(http_config.body_template)
        for key in resolved_body:
            if isinstance(resolved_body[key], str) and resolved_body[key].startswith("{") and resolved_body[key].endswith("}"):
                param_key = resolved_body[key][1:-1]
                resolved_body[key] = params.get(param_key, resolved_body[key])
        body = json.dumps(resolved_body).encode("utf-8")

    headers = {}
    for key, value in http_config.headers.items():
        resolved = value
        for pk, pv in params.items():
            resolved = resolved.replace(f"{{{pk}}}", str(pv))
        headers[key] = resolved
    if body:
        headers.setdefault("Content-Type", "application/json")

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            content = resp.read().decode("utf-8", errors="replace")
            if len(content) > 8000:
                content = content[:8000] + "\n... (truncated)"
            return content
    except urllib.error.HTTPError as e:
        body_text = e.read().decode("utf-8", errors="replace")[:2000]
        return f"HTTP Error {e.code}: {body_text}"
    except Exception as e:
        return f"Error: {e}"


def _extract_description(doc: str | None) -> str:
    if not doc:
        return ""
    lines = doc.strip().split("\n")
    first_line = lines[0].strip()
    return first_line


def _extract_params(func: Callable) -> dict:
    sig = inspect.signature(func)
    props = {}
    required = []
    doc = func.__doc__ or ""

    for pname, param in sig.parameters.items():
        if pname in ("self", "cls"):
            continue
        param_type = "string"
        if param.annotation is not inspect.Parameter.empty:
            origin = getattr(param.annotation, "__origin__", None)
            if origin is not None:
                param_type = _python_type_to_json_type(origin)
            elif isinstance(param.annotation, type):
                param_type = _python_type_to_json_type(param.annotation)
        param_desc = _extract_param_description(doc, pname)
        props[pname] = {"type": param_type}
        if param_desc:
            props[pname]["description"] = param_desc
        if param.default is inspect.Parameter.empty:
            required.append(pname)

    schema = {
        "type": "object",
        "properties": props,
    }
    if required:
        schema["required"] = required
    return schema


def _python_type_to_json_type(py_type) -> str:
    mapping = {
        str: "string",
        int: "integer",
        float: "number",
        bool: "boolean",
        list: "array",
        dict: "object",
    }
    return mapping.get(py_type, "string")


def _extract_param_description(doc: str, param_name: str) -> str:
    pattern = rf"{param_name}\s*:\s*(.+?)(?:\n|$)"
    match = re.search(pattern, doc)
    if match:
        return match.group(1).strip()
    pattern2 = rf"{param_name}\s*\([^)]+\)\s*:\s*(.+?)(?:\n|$)"
    match = re.search(pattern2, doc)
    if match:
        return match.group(1).strip()
    return ""
