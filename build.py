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
from mcp.server.fastmcp.exceptions import ToolError

from build_output import ROOT, build_log, export_jar
import local_server


class _BuildMCP(FastMCP):
    async def call_tool(self, name, arguments):
        # Don't let stale clients silently select a different build by sending removed options.
        for tool in await self.list_tools():
            if tool.name == name and arguments.keys() - tool.inputSchema["properties"].keys():
                raise ToolError("Unsupported tool arguments. Refresh the MCP tool schema.")
        return await super().call_tool(name, arguments)


MCP = _BuildMCP("g1build")


@MCP.tool()
def build_g1server(repo: str, dockerfile: str | None = None, overlay_dir: str | None = None) -> dict:
    """Build from a local repo with the bundled Dockerfile, optionally overlaying a directory by relative path."""
    if not repo or "://" in repo:
        raise ValueError("Supply a local directory for --repo.")
    context = Path(repo).resolve()
    if not context.is_dir():
        raise ValueError("The local build context is not a directory.")
    recipe = Path(dockerfile).resolve() if dockerfile is not None else ROOT / "Dockerfile"
    if not recipe.is_file():
        raise ValueError("The selected Dockerfile is not a regular file.")
    overlay = None
    if overlay_dir is not None:
        if not overlay_dir or not (overlay := Path(overlay_dir).resolve()).is_dir():
            raise ValueError("Supply an existing local directory for --overlay-dir.")
    with build_log() as (run, stream):
        return export_jar(context, recipe, run, stream, overlay)


def _start(repo, *, caller, dockerfile=None, overlay_dir=None, session_id=None, not_root=False, profile=None):
    return local_server.start(lambda: build_g1server(repo, dockerfile, overlay_dir), repo=repo, caller=caller,
                              session_id=session_id, not_root=not_root, profile=profile)


@MCP.tool()
def start_g1server(repo: str, not_root: bool = False, dockerfile: str | None = None,
                   session_id: str | None = None, overlay_dir: str | None = None,
                   profile: str | None = None) -> dict:
    """Build and launch without an HTTP probe. Retain the returned container name for api and stop.
    Set profile to override G1_PROFILE for this launch only. When omitted, use G1_PROFILE or local.
    If known, supply a non-secret client session identifier for the MCP name suffix."""
    return _start(repo, caller="mcp", session_id=session_id, not_root=not_root,
                  dockerfile=dockerfile, overlay_dir=overlay_dir, profile=profile)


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
        command.add_argument("--repo", required=True, help="Local directory to use as the Docker build context")
        command.add_argument("-f", "--file", dest="dockerfile", help="Use this Dockerfile instead of the bundled Dockerfile")
        command.add_argument("--overlay-dir", help="Local overrides context; overlay files at matching repo-relative paths during build")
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
