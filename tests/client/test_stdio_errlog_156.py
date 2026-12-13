# -*- coding: utf-8 -*-
"""Regression test for #156: errlog without a file descriptor (Jupyter/Colab)."""

import io
import sys

import pytest

from mcp import StdioServerParameters
from mcp.client.stdio import _errlog_has_fileno, stdio_client


def test_errlog_without_fileno_is_detected() -> None:
    assert not _errlog_has_fileno(io.StringIO())


@pytest.mark.anyio
async def test_stderr_is_forwarded_when_errlog_has_no_fileno() -> None:
    errlog = io.StringIO()
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-c",
            "import sys,time;sys.stderr.write('server stderr line\\n');sys.stderr.flush();time.sleep(0.5)",
        ],
    )

    async with stdio_client(params, errlog=errlog) as (_read, _write):
        pass

    assert "server stderr line" in errlog.getvalue()
