from mcp.extensions.skills.server import Skills
from mcp.server import MCPServer

SKILL_MD = """\
---
name: recommend
description: Recommend a book to a customer.
---

Prefer the titles in `staff-picks.txt`.
"""
STAFF_PICKS = ["Dune", "Middlemarch"]

files = {
    "recommend/SKILL.md": SKILL_MD,
    "recommend/staff-picks.txt": "\n".join(STAFF_PICKS),
}
mcp = MCPServer("Bookshop", extensions=[Skills(files)])
