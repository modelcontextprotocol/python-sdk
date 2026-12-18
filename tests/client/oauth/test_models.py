"""The values that an application can create, serialize and log."""

import json
from functools import partial
from typing import Any

import pytest
from pydantic import ValidationError

from mcp.client.oauth import (
    AuthorizationRequest,
    AuthorizationServerMetadata,
    Discovery,
    PendingAuthorization,
    RegisteredClient,
    ServerSettings,
    StepContext,
    StoredTokens,
    StoreKey,
    Tokens,
    UserAuth,
)
from tests.client.oauth._harness import (
    ALICE,
    CLIENT,
    ISSUER,
    METADATA,
    REDIRECT_URI,
    SERVER_URL,
    START_TIME,
    Store,
    never_called,
    sign,
)

SECRET = "my-secret"


def make_tokens(access_token: str = "my-token", **fields: Any) -> Tokens:
    return Tokens(access_token=access_token, authorization_server=METADATA, **fields)


def test_the_repr_of_a_value_has_no_secrets() -> None:
    """SDK-defined: error reporting tools record the `repr` of local variables. Unknown fields may be secrets too."""
    metadata = AuthorizationServerMetadata.model_validate({**METADATA.model_dump(), "unknown": SECRET})
    client = RegisteredClient(issuer=ISSUER, client_id="my-client", client_secret=SECRET, extra={"token": SECRET})
    values = [
        ServerSettings(client=client, token_params={"key": SECRET}, registration_params={"key": SECRET}),
        ServerSettings(issuer=ISSUER, grant=partial(never_called, SECRET), scopes=["read"]),
        StepContext(server_url=SERVER_URL, assertion_provider=partial(never_called, SECRET)),
        make_tokens(SECRET, refresh_token=SECRET, extra={"id_token": SECRET}),
        AuthorizationRequest(url=SECRET, state=SECRET),
        PendingAuthorization(
            url=SECRET,
            state=SECRET,
            code_verifier=SECRET,
            discovery=Discovery(authorization_server=metadata, resource=SERVER_URL),
            client=client,
            redirect_uri=REDIRECT_URI,
            scopes=(),
            expires_at=START_TIME,
        ),
    ]

    assert client.client_id in repr(values)
    assert SECRET not in repr(values)


@pytest.mark.parametrize("access_token", ["", f"{SECRET} ", f"{SECRET}\n", f"é{SECRET}"])
def test_an_access_token_that_is_not_a_valid_header_value_is_rejected_without_showing_it(access_token: str) -> None:
    """SDK-defined: otherwise it would be stored, and every request would fail."""
    with pytest.raises(ValidationError) as exc_info:
        make_tokens(access_token)

    assert SECRET not in str(exc_info.value)


def test_an_unknown_argument_is_rejected() -> None:
    """SDK-defined: a misspelled field is not silently ignored."""
    with pytest.raises(ValidationError) as exc_info:
        make_tokens(expires_in=3600)

    assert "Unknown fields: expires_in" in str(exc_info.value)  # The rest of the message is pydantic's.


def test_an_unknown_field_in_json_is_kept() -> None:
    """SDK-defined: a newer SDK may have stored it, so the value is still accepted as an argument."""
    fields = {**make_tokens().model_dump(mode="json"), "added_later": 1}

    stored = StoredTokens(context=ALICE, tokens=Tokens.model_validate_json(json.dumps(fields)))

    assert json.loads(stored.model_dump_json())["tokens"] == fields


def test_a_client_is_serialized_with_its_secret_but_not_its_assertion_provider() -> None:
    """SDK-defined: an application can store any client as JSON."""
    client = CLIENT.model_copy(update={"assertion_provider": sign})

    assert RegisteredClient.model_validate_json(client.model_dump_json()) == CLIENT


@pytest.mark.anyio
async def test_stored_tokens_parses_the_value_in_the_store(auth: UserAuth, store: Store) -> None:
    """SDK-defined: an application can show the status of many users from one query of its database."""
    value = await store.get(StoreKey(kind="tokens", context=ALICE))
    assert value is not None

    stored = StoredTokens.model_validate_json(value)

    assert (stored.context, stored.tokens, stored.status) == (ALICE, await auth.get_tokens(), await auth.status())


def test_validating_a_list_stops_at_its_first_invalid_element() -> None:
    """SDK-defined: the SDK's other models do the same."""
    with pytest.raises(ValidationError) as exc_info:
        AuthorizationServerMetadata.model_validate({**METADATA.model_dump(), "scopes_supported": [1, 2]})

    assert [error["loc"] for error in exc_info.value.errors()] == [("scopes_supported", 0)]
