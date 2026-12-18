from datetime import datetime

from pydantic import Field

from mcp import Method
from mcp.types import RequestParams, Result

EXTENSION_ID = "com.example/editing"


class SaveParams(RequestParams):
    uri: str
    text: str = Field(max_length=100_000)


class SaveResult(Result):
    saved_at: datetime


SAVE = Method("com.example/editing/save", SaveParams, SaveResult)
