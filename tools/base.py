from dataclasses import dataclass, field
from typing import Any, Callable

HTTP_METHODS = {"GET", "POST", "PUT", "DELETE", "PATCH"}


@dataclass
class HttpToolConfig:
    method: str = "GET"
    url: str = ""
    headers: dict = field(default_factory=dict)
    param_location: str = "query"
    body_template: dict | None = None


@dataclass
class ToolDef:
    name: str
    description: str
    func: Callable | None = None
    parameters: dict = field(default_factory=dict)
    dangerous: bool = False
    tool_type: str = "function"
    http_config: HttpToolConfig | None = None
    mcp_server_id: str | None = None
    mcp_tool_name: str | None = None

    def to_dict(self) -> dict:
        result = {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "dangerous": self.dangerous,
            "tool_type": self.tool_type,
        }
        if self.http_config:
            result["http"] = {
                "method": self.http_config.method,
                "url": self.http_config.url,
                "headers": self.http_config.headers,
                "param_location": self.http_config.param_location,
                "body_template": self.http_config.body_template,
            }
        if self.mcp_server_id:
            result["mcp_server_id"] = self.mcp_server_id
        if self.mcp_tool_name:
            result["mcp_tool_name"] = self.mcp_tool_name
        return result

    @classmethod
    def from_dict(cls, data: dict) -> "ToolDef":
        http_data = data.get("http")
        return cls(
            name=data["name"],
            description=data["description"],
            func=None,
            parameters=data.get("parameters", {}),
            dangerous=data.get("dangerous", False),
            tool_type=data.get("tool_type", "function"),
            http_config=(
                HttpToolConfig(
                    method=http_data.get("method", "GET").upper(),
                    url=http_data.get("url", ""),
                    headers=http_data.get("headers", {}),
                    param_location=http_data.get("param_location", "query"),
                    body_template=http_data.get("body_template"),
                )
                if http_data
                else None
            ),
            mcp_server_id=data.get("mcp_server_id"),
            mcp_tool_name=data.get("mcp_tool_name"),
        )
