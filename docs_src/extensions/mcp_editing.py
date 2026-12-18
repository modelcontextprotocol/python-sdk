from mcp import MCPError, Method
from mcp.server import Extension, MethodBinding, ServerRequestContext
from mcp.types import INVALID_PARAMS, RequestParams, Result


class SaveParams(RequestParams):
    uri: str
    text: str


class SaveResult(Result):
    previous_text: str


SAVE = Method("com.example/editing/save", SaveParams, SaveResult)


class Editing(Extension):
    identifier = "com.example/editing"

    def __init__(self, documents: dict[str, str]) -> None:
        self.documents = documents

    # The handler. It isn't an override, so it can have any name.
    async def handle_save(self, ctx: ServerRequestContext, params: SaveParams) -> SaveResult:
        if params.uri not in self.documents:
            raise MCPError(INVALID_PARAMS, f"{params.uri} is not editable")
        previous_text = self.documents[params.uri]
        self.documents[params.uri] = params.text
        return SaveResult(previous_text=previous_text)

    # Overrides Extension.methods(). The SDK calls it when the server is created.
    def methods(self) -> list[MethodBinding]:
        # When a SAVE request arrives, call self.handle_save.
        return [SAVE.server_binding(self.handle_save)]
