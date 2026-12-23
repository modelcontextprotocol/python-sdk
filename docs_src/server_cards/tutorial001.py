from mcp.server.experimental.ai_catalog import ai_catalog_route, server_card_entry
from mcp.server.experimental.server_card import build_server_card, server_card_route
from mcp.server.lowlevel import Server
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.experimental.ai_catalog import AICatalog

server = Server(
    "dice-roller",
    version="1.0.0",
    title="Dice Roller",
    description="Rolls dice for tabletop games.",
    website_url="https://dice.example.com",
)

endpoint_url = "https://dice.example.com/mcp"
card = build_server_card(server, name="com.example/dice-roller", url=endpoint_url)
catalog = AICatalog(spec_version="1.0", entries=[server_card_entry(card, f"{endpoint_url}/server-card")])

# Allow the advertised host without disabling DNS rebinding protection.
security = TransportSecuritySettings(
    allowed_hosts=["dice.example.com", "dice.example.com:*"],
    allowed_origins=["https://dice.example.com"],
)
app = server.streamable_http_app(transport_security=security)
app.router.routes[0:0] = [server_card_route(card, path="/mcp/server-card"), ai_catalog_route(catalog)]
