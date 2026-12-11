def token_request_headers() -> dict[str, str]:
    """Return the headers every token request starts with, before client authentication is added."""
    return {
        "Content-Type": "application/x-www-form-urlencoded",
        # RFC 6749 section 5.1 specifies JSON, but some servers (GitHub) answer form-encoded unless asked.
        "Accept": "application/json",
    }
