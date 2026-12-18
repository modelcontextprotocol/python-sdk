"""Example showing image handling with MCPServer."""

import io

from PIL import Image as PILImage

from mcp.server.mcpserver import Image, MCPServer

mcp = MCPServer("Image Example")


@mcp.tool()
def create_thumbnail(image_path: str) -> Image:
    """Create a thumbnail from an image"""
    img = PILImage.open(image_path)
    img.thumbnail((100, 100))
    if img.mode == "CMYK":  # PNG allows neither CMYK pixels nor a CMYK profile
        img = img.convert("RGB")
        img.info.pop("icc_profile", None)
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return Image(data=buffer.getvalue(), format="png")
