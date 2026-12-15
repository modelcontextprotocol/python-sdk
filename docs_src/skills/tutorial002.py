import json
from typing import Literal

from pydantic import BaseModel

from mcp.extensions.skills.server import Skills
from mcp.server import MCPServer


class Book(BaseModel):
    isbn: str
    title: str
    format: Literal["hardback", "paperback"]
    price_cents: int


SKILL_MD = """\
---
name: stock-import
description: Convert a supplier's price list into the shop's import file.
---

Write `stock.jsonl` with one book per line. Each line must match `book.schema.json`.
"""

files = {
    "stock-import/SKILL.md": SKILL_MD,
    "stock-import/book.schema.json": json.dumps(Book.model_json_schema()),
}
mcp = MCPServer("Bookshop", extensions=[Skills(files)])
