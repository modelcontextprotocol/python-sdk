from uuid import uuid4

from mcp import Method
from mcp.server import MethodBinding, ResourceProvider, ServerRequestContext
from mcp.types import ReadResourceRequestParams, ReadResourceResult, RequestParams, Result, TextResourceContents


class VersionsParams(RequestParams):
    uri: str


class VersionsResult(Result):
    uris: list[str]


LIST_VERSIONS = Method("com.example/history/list", VersionsParams, VersionsResult)


class History(ResourceProvider):
    identifier = "com.example/history"

    def __init__(self) -> None:
        self.version_uris: dict[str, list[str]] = {}
        self.texts: dict[str, str] = {}

    def record(self, uri: str, text: str) -> None:
        """Keep a version of a resource. The application calls this before it changes one."""
        version_uri = f"history://{uuid4()}"
        self.version_uris.setdefault(uri, []).append(version_uri)
        self.texts[version_uri] = text

    def methods(self) -> list[MethodBinding]:
        return [LIST_VERSIONS.server_binding(self.list_versions)]

    async def list_versions(self, ctx: ServerRequestContext, params: VersionsParams) -> VersionsResult:
        return VersionsResult(uris=self.version_uris.get(params.uri, []))

    async def read_resource(
        self, ctx: ServerRequestContext, params: ReadResourceRequestParams
    ) -> ReadResourceResult | None:
        if params.uri not in self.texts:
            return None
        return ReadResourceResult(contents=[TextResourceContents(uri=params.uri, text=self.texts[params.uri])])
