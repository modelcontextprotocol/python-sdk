"""Build the documentation site, or serve it while you edit."""

import argparse
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

import uvicorn

from docs_site.build import Builder
from docs_site.config import ENGLISH, ROOT, Config, load_config, load_registry
from docs_site.model import BuildError
from docs_site.reference import load_inventories
from docs_site.serve import DevServer


def _warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def _revision(root: Path) -> str:
    """The commit that source links point to, so that their line numbers stay correct."""
    if not (root / ".git").exists():
        return "main"
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, encoding="utf-8").strip()


def _external_links(root: Path, config: Config) -> dict[str, str]:
    """The URLs of names in other projects' docs. Outside CI, a failed download is only a warning."""
    external: dict[str, str] = {}
    for url in config.reference.inventories:
        try:
            external = load_inventories([url], root / ".cache" / "docs") | external
        except BuildError as exc:
            if os.environ.get("CI") == "true":
                raise
            _warn(str(exc))
    return external


def create_builder(root: Path, codes: Sequence[str] | None) -> Builder:
    """A builder for English and the languages in `codes`, or for every language."""
    config, languages = load_config(root), load_registry(root).languages
    if unknown := set(codes or ()) - {language.code for language in [ENGLISH, *languages]}:
        raise BuildError(f"unknown language: {', '.join(sorted(unknown))}")
    chosen = [language for language in languages if codes is None or language.code in codes]
    return Builder(root, config, chosen, revision=_revision(root), external=_external_links(root, config), warn=_warn)


def _write(files: Mapping[str, bytes], out: Path, root: Path) -> None:
    if any(out.glob("*")):
        if out != root / "site" and not (out / "assets" / "search-api.json").exists():
            raise BuildError(f"{out} is not empty and is not an earlier build")
        shutil.rmtree(out)
    for url, content in files.items():
        file = out / url.removeprefix("/")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(prog="python -m docs_site", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="write the site to a directory")
    build.add_argument("--lang", nargs="+", metavar="CODE", help="languages to build besides English (default: all)")
    build.add_argument("--out", type=Path, default=root / "site", help="the directory to replace (default: site)")
    serve = commands.add_parser("serve", help="serve the site, and reload it when a file changes")
    serve.add_argument("--lang", nargs="+", metavar="CODE", default=[], help="languages to serve besides English")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    if args.command == "serve":
        server = DevServer(root, lambda: create_builder(root, args.lang))
        uvicorn.run(server.app, host=args.host, port=args.port, access_log=False)
        return 0
    try:
        files = create_builder(root, args.lang).build()
        _write(files, args.out, root)
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {len(files)} files to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
