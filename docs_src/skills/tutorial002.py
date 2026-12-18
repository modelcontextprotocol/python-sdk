import json
from typing import Literal

from pydantic import BaseModel

from mcp.extensions.skills.server import SkillDefinition, Skills
from mcp.server import MCPServer


class Book(BaseModel):
    isbn: str
    title: str
    format: Literal["hardback", "paperback"]
    price_cents: int


stock_import = SkillDefinition(
    name="stock-import",
    description="Convert a supplier's price list into the shop's import file.",
    instructions="""
        1. Read the supplier's price list.
        2. Write `stock.jsonl` with one book per line.
        3. Check that each line matches `book.schema.json`.
    """,
    files={"book.schema.json": json.dumps(Book.model_json_schema())},
)

mcp = MCPServer("Bookshop", extensions=[Skills(stock_import)])
