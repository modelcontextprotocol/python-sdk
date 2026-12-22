from mcp import Method
from mcp.client import ClientExtension, NotificationBinding
from mcp.types import NotificationParams


class Balance(NotificationParams):
    credits: int


LOW_BALANCE = Method("com.example/billing/lowBalance", Balance)


class BalanceWarnings(ClientExtension):
    identifier = "com.example/billing"

    async def show_warning(self, params: Balance) -> None:
        print(f"You have {params.credits} credits left.")

    # Overrides ClientExtension.notifications().
    def notifications(self) -> list[NotificationBinding[Balance]]:
        return [LOW_BALANCE.client_binding(self.show_warning)]
