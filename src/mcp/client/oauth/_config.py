"""The configuration that all `UserAuth` objects of one `OAuthApp` share."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace

import httpx2

from mcp.client.oauth._concurrency import TaskLocks
from mcp.client.oauth._errors import OAuthUnavailableError, wrap_errors
from mcp.client.oauth._models import AssertionProvider, AuthContext
from mcp.client.oauth._settings import ServerSettings, ServerSettingsLookup, StepContext
from mcp.client.oauth._step_runner import StepRunner
from mcp.client.oauth._steps import OAuthSteps
from mcp.client.oauth._stores import OAuthStore
from mcp.client.oauth._token_manager import GrantTokenManager, TokenManager, UserTokenManager


@dataclass(frozen=True, kw_only=True)
class AppConfig:
    client_name: str
    client_metadata_url: str | None
    assertion_provider: AssertionProvider | None
    http_client_factory: Callable[[], httpx2.AsyncClient] | None
    default_settings: ServerSettings
    server_settings: Mapping[str, ServerSettings] | ServerSettingsLookup
    steps: OAuthSteps
    store: OAuthStore
    locks: TaskLocks = field(default_factory=TaskLocks)

    async def settings(self, context: AuthContext) -> ServerSettings:
        if callable(self.server_settings):
            with wrap_errors("server_settings", OAuthUnavailableError, "server_settings_failed"):
                settings = await self.server_settings(context)
        else:
            settings = self.server_settings.get(context.server_url)
        if settings is None:
            return self.default_settings
        return replace(
            settings,
            redirect_uri=settings.redirect_uri or self.default_settings.redirect_uri,
            registration_params={**self.default_settings.registration_params, **settings.registration_params},
        )

    def manager(self, context: AuthContext, settings: ServerSettings) -> TokenManager:
        ctx = StepContext(
            **vars(context),
            settings=settings,
            client_name=self.client_name,
            client_metadata_url=self.client_metadata_url,
            assertion_provider=self.assertion_provider,
            http_client_factory=self.http_client_factory,
        )
        runner = StepRunner(self.steps, ctx)
        if settings.grant:
            return GrantTokenManager(context, runner, self.store, self.locks, settings.grant)
        return UserTokenManager(context, runner, self.store, self.locks)
