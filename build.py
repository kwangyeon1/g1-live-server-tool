# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""No arguments: MCP over stdio. Subcommands: build, start, api, stop."""
import argparse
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


@MCP.tool()
def start_g1server(repo: str, config_dir: str | None = None, app_config: str | None = None,
                   db_config: str | None = None, not_root: bool = False, git_build: bool = False,
                   dockerfile: str | None = None) -> dict:
    """Build in the selected mode, start on loopback, and call the public key API."""
    return local_server.start(lambda: build_g1server(repo, config_dir, app_config, db_config, git_build, dockerfile),
                              not_root=not_root)


@MCP.tool()
def call_g1server_api() -> dict:
    """Call the running local g1server public key endpoint; return the actual HTTP status and public fields."""
    return local_server.call_api()


@MCP.tool()
def stop_g1server() -> dict:
    """Stop and remove only the g1server container belonging to this workspace."""
    return local_server.stop()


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
    commands.add_parser("api")
    commands.add_parser("stop")
    args = vars(parser.parse_args())
    name = args.pop("command")
    actions = {"build": build_g1server, "start": start_g1server, "api": call_g1server_api, "stop": stop_g1server}
    try:
        print(json.dumps(actions[name](**args), ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    if sys.argv[1:]:
        _cli()
    else:
        MCP.run(transport="stdio")
