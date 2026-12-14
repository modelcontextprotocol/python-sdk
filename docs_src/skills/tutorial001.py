from pathlib import Path

from mcp.extensions.skills.server import Skills
from mcp.server import MCPServer

mcp = MCPServer("Bookshop", extensions=[Skills(Path(__file__).parent / "skills")])
