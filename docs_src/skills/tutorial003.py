from pathlib import Path

from mcp.extensions.skills.catalog import SkillCatalog
from mcp.extensions.skills.server import Skills
from mcp.server import Server

catalog = SkillCatalog(Path(__file__).parent / "skills")

server = Server(
    "Bookshop",
    on_list_resources=catalog.list_resources,
    on_read_resource=catalog.read_resource,
)

skills = Skills(catalog)
server.extensions[skills.identifier] = skills.settings()
for binding in skills.methods():
    server.add_request_handler(binding.method, binding.params_type, binding.handler)
