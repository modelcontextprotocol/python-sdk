from pathlib import Path

from mcp.extensions.skills.catalog import SkillCatalog
from mcp.extensions.skills.server import Skills
from mcp.extensions.skills.types import GetSkillParams, GetSkillResult, ListSkillsParams, ListSkillsResult
from mcp.server import MCPServer, ServerRequestContext
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver.exceptions import ResourceNotFoundError

EVERYONE = SkillCatalog(Path(__file__).parent / "skills")
STAFF = SkillCatalog(EVERYONE, Path(__file__).parent / "staff-skills")


def catalog() -> SkillCatalog:
    token = get_access_token()
    return STAFF if token and "staff" in token.scopes else EVERYONE


async def list_skills(ctx: ServerRequestContext, params: ListSkillsParams) -> ListSkillsResult:
    return await catalog().list_skills(ctx, params)


async def get_skill(ctx: ServerRequestContext, params: GetSkillParams) -> GetSkillResult:
    return await catalog().get_skill(ctx, params)


mcp = MCPServer("Bookshop", extensions=[Skills(list_skills=list_skills, get_skill=get_skill)])


@mcp.resource("skill://{+path}", mime_type="text/markdown")
def skill_file(path: str) -> str | bytes:
    files = catalog().files
    if path not in files:
        raise ResourceNotFoundError(f"Unknown file: {path}")
    return files[path]
