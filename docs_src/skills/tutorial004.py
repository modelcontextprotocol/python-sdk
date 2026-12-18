from pathlib import Path

from mcp.extensions.skills.catalog import SkillCatalog
from mcp.extensions.skills.server import Skills
from mcp.server import MCPServer, ServerRequestContext
from mcp.server.auth.middleware.auth_context import get_access_token

EVERYONE = SkillCatalog(Path(__file__).parent / "skills")
STAFF = SkillCatalog(EVERYONE, Path(__file__).parent / "staff-skills")


async def get_catalog(ctx: ServerRequestContext) -> SkillCatalog:
    token = get_access_token()
    return STAFF if token and "staff" in token.scopes else EVERYONE


mcp = MCPServer("Bookshop", extensions=[Skills(get_catalog=get_catalog)])
