# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""No arguments: MCP over stdio. Subcommands: build, start, api, stop."""
import argparse
from functools import partial
import json
from pathlib import Path
import subprocess
import sys

from mcp.server.fastmcp import FastMCP

import git_build as git_backend
from build_output import ROOT, build_log, export_jar
import local_server

MCP = FastMCP("g1build")


@MCP.tool()
def build_g1server(repo: str, config_dir: str | None = None, app_config: str | None = None,
                   db_config: str | None = None, git_build: bool = False, dockerfile: str | None = None) -> dict:
    """Build from a local Docker context, or set git_build=true for a Git HEAD with replacement configs."""
    if git_build:
        if dockerfile is not None:
            raise ValueError("--file is for local builds only; Git mode uses Dockerfile.git.")
        return git_backend.build(repo, config_dir, app_config, db_config)
    if any(v is not None for v in (config_dir, app_config, db_config)):
        raise ValueError("Replacement config options require --git-build. Local mode uses the working directory.")
    if not repo or "://" in repo:
        raise ValueError("Supply a local directory for --repo, or use --git-build for HTTPS repositories.")
    context = Path(repo).resolve()
    if not context.is_dir():
        raise ValueError("The local build context is not a directory.")
    recipe = Path(dockerfile).resolve() if dockerfile is not None else context / "Dockerfile"
    if dockerfile is None and not recipe.exists():
        recipe = ROOT / "Dockerfile"
    if not recipe.is_file():
        raise ValueError("The selected Dockerfile is not a regular file.")
    with build_log() as (run, stream):
        return export_jar(context, ["--file", recipe], run, stream)


def _start(repo, *, caller, session_id=None, not_root=False, **build_options):
    return local_server.start(lambda: build_g1server(repo, **build_options), repo=repo, caller=caller,
                              session_id=session_id, not_root=not_root)


@MCP.tool()
def start_g1server(repo: str, config_dir: str | None = None, app_config: str | None = None,
                   db_config: str | None = None, not_root: bool = False, git_build: bool = False,
                   dockerfile: str | None = None, session_id: str | None = None) -> dict:
    """Build and launch without an HTTP probe. Retain the returned container name for api and stop.
    If known, supply a non-secret client session identifier for the MCP name suffix."""
    return _start(repo, caller="mcp", session_id=session_id, not_root=not_root, config_dir=config_dir,
                  app_config=app_config, db_config=db_config, git_build=git_build, dockerfile=dockerfile)


@MCP.tool()
def call_g1server_api(container: str, path: str) -> dict:
    """Manually GET a path on this named managed container; return the HTTP status, not the body."""
    return local_server.call_api(container, path)


@MCP.tool()
def stop_g1server(container: str) -> dict:
    """Remove only the named container carrying the tool's management label."""
    return local_server.stop(container)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's message can contain raw tokens, including credentialed URLs.
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. Use --help for the expected options.\n")


def _cli():
    parser = _Parser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "start"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("--repo", required=True, help="Local context directory; with --git-build, a worktree or HTTPS URL")
        command.add_argument("--git-build", action="store_true", help="Build committed Git HEAD with replacement configs")
        command.add_argument("-f", "--file", dest="dockerfile", help="Local build recipe (default: repo Dockerfile, then tool Dockerfile)")
        command.add_argument("--config-dir", help="Directory containing application.yml and DatabaseConfig.java")
        command.add_argument("--app-config", help="Path to the private application YAML")
        command.add_argument("--db-config", help="Path to the private Java database config")
        if name == "start":
            command.add_argument("--not-root", action="store_true", help="Run the server as UID/GID 10001 instead of container root")
    api = commands.add_parser("api")
    api.add_argument("--container", required=True, help="Exact container name returned by start")
    api.add_argument("--path", required=True, help="URL-encoded request path, optionally with a query")
    commands.add_parser("stop").add_argument("--container", required=True, help="Exact container name returned by start")
    args = vars(parser.parse_args())
    name = args.pop("command")
    actions = {"build": build_g1server, "start": partial(_start, caller="local"),
               "api": call_g1server_api, "stop": stop_g1server}
    try:
        result = actions[name](**args)
        output = json.dumps(result, ensure_ascii=False, indent=2)
        print(output)
        if name == "start":
            Path(result["log"]).with_name("start.txt").write_text(output + "\n", encoding="utf-8")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    if sys.argv[1:]:
        _cli()
    else:
        MCP.run(transport="stdio")
