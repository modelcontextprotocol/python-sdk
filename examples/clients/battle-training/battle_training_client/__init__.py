"""MCP client for battle.training — drive a tank bot through the arena's MCP server."""

from .client import BattleTrainingClient, BattleTrainingError, load_key, save_key

__all__ = ["BattleTrainingClient", "BattleTrainingError", "load_key", "save_key"]
