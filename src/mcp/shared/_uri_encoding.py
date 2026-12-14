"""Percent-encoding shared by URI templates and static resource lookup."""

from urllib.parse import quote

# RFC 3986 reserved characters, kept unencoded by {+var} and {#var}.
RESERVED = ":/?#[]@!$&'()*+,;="


def encode_literal(text: str) -> str:
    """Percent-encode the characters a URI cannot contain (RFC 6570 §3.1), leaving `%` as written."""
    # surrogatepass: text built from an undecodable filename must not raise.
    return quote(text, safe=RESERVED + "%", errors="surrogatepass")
