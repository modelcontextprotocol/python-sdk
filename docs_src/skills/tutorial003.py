from pathlib import Path

from mcp.extensions.skills.server import Skills
from mcp.server import Server, apply_extensions

server = Server("Bookshop")
apply_extensions(server, [Skills(Path(__file__).parent / "skills")])
