# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""No arguments: MCP over stdio. Subcommands: build, start, api, stop."""
import argparse
import csv
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from uuid import uuid4

from mcp.server.fastmcp import FastMCP

import local_server

ROOT = Path(__file__).resolve().parent
MCP = FastMCP("g1build")
CONFIG_USAGE = "Supply either --config-dir or both --app-config and --db-config."


def _config_mode(config_dir, app_config, db_config):
    if config_dir is not None and config_dir != "" and app_config is None and db_config is None:
        return
    if config_dir is None and app_config and db_config:
        return
    raise ValueError(CONFIG_USAGE)


def _config_paths(config_dir, app_config, db_config):
    _config_mode(config_dir, app_config, db_config)
    if config_dir is not None:
        app_config = Path(config_dir) / "application.yml"
        db_config = Path(config_dir) / "DatabaseConfig.java"
    try:
        paths = {"appconfig": Path(app_config).resolve(strict=True),
                 "dbconfig": Path(db_config).resolve(strict=True)}
        if all(path.is_file() for path in paths.values()):
            return paths
    except (OSError, RuntimeError, ValueError):
        pass
    raise ValueError("Both configuration inputs must be existing regular files.")


def _git(*args, timeout=30, failure):
    # Never inherit a different worktree/index or permit a Git URL rewrite to
    # select another transport. Do not echo command lines or Git diagnostics.
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_ALLOW_PROTOCOL="https", GIT_TERMINAL_PROMPT="0")
    try:
        return subprocess.run(
            ["git", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=timeout, check=True, env=env,
        ).stdout
    except (OSError, ValueError, subprocess.SubprocessError):
        raise RuntimeError(failure) from None


def _repository(repo: str, scratch: Path) -> tuple[Path, str]:
    if not repo:
        raise ValueError("Supply a trusted HTTPS URL or a local Git worktree root.")
    if repo.lower().startswith("https://"):
        try:
            url = urlsplit(repo)
            if (not url.hostname or url.username is not None or url.query or url.fragment
                    or any(ord(c) < 33 or ord(c) == 127 for c in repo) or "\\" in repo):
                raise ValueError
            url.port  # Validate the optional port before handing the URL to Git.
        except ValueError:
            raise ValueError("Supply an HTTPS repository URL without embedded credentials, query or fragment.") from None
        source = scratch / "repository.git"
        _git("-c", "http.followRedirects=false", "clone", "--depth=1", "--single-branch",
             "--no-tags", "--bare", "--", "https://" + repo[8:], source, timeout=180,
             failure="HTTPS Git clone failed; check access and the remote default branch.")
    else:
        invalid = "Supply a trusted HTTPS URL or the root directory of a local Git worktree."
        try:
            source = Path(repo).resolve(strict=True)
            if not source.is_dir() or not (source / ".git").exists():
                raise ValueError
            root = _git("-C", source, "rev-parse", "--show-toplevel", failure=invalid)
            if not source.samefile(Path(os.fsdecode(root.removesuffix(b"\n")))):
                raise ValueError
        except (OSError, RuntimeError, ValueError):
            raise ValueError(invalid) from None
    commit = _git("-C", source, "rev-parse", "--verify", "HEAD^{commit}",
                  failure="Repository HEAD does not resolve to a commit.").decode("ascii").strip()
    return source, commit


def prepare_context(context: Path, source: Path, commit: str, configs: dict[str, Path]) -> None:
    shutil.copyfile(ROOT / "Dockerfile", context / "Dockerfile")
    # If custom inputs are themselves tracked in the local repository, they
    # belong only in secret mounts, not in the committed source tar.
    extra = [":(top,exclude,literal)" + path.relative_to(source).as_posix()
             for path in configs.values() if path.is_relative_to(source)]
    _git("-C", source, "archive", "--format=tar", "-o", context / "source.tar",
         commit, "--", ".", ":(exclude)install", ":(exclude)harness-*.zip", ":(exclude)src/test",
         ":(exclude)src/main/resources/application.yml", ":(exclude)src/main/java/org/yht/config/DatabaseConfig.java",
         *extra, timeout=120, failure="Could not archive the selected commit.")


def _secret(key: str, path: Path) -> str:
    # Buildx parses a CSV record, not a shell string; quote the whole src= field.
    record = io.StringIO(newline="")
    csv.writer(record, quoting=csv.QUOTE_ALL, lineterminator="").writerow((f"id={key}", f"src={path}"))
    return record.getvalue()


@MCP.tool()
def build_g1server(repo: str, config_dir: str | None = None, app_config: str | None = None,
                   db_config: str | None = None) -> dict:
    """Build bootJar from trusted HTTPS or local Git HEAD. Supply config_dir or both config file paths."""
    configs = _config_paths(config_dir, app_config, db_config)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            # TemporaryDirectory retries Windows read-only files (including Git objects) on cleanup.
            scratch = Path(tmp)
            source, commit = _repository(repo, scratch)
            run = ROOT / "artifacts" / f"{commit[:12]}-{uuid4().hex}"
            run.mkdir(mode=0o700, parents=True)
            log = run / "build.log"
            context = scratch / "context"
            context.mkdir()
            with log.open("w", encoding="utf-8") as stream:
                stream.write(f"Building commit {commit}\n")
                try:
                    prepare_context(context, source, commit, configs)
                    if not shutil.which("docker"):
                        raise RuntimeError("Docker CLI not found. Install Docker with Linux containers and Buildx.")
                    # Compiler diagnostics may quote configuration. Keep this
                    # stream local; never include it in CLI or MCP responses.
                    stream.flush()
                    result = subprocess.run([
                        *local_server.DOCKER, "buildx", "build", "--builder", "default", "--no-cache", "--progress=plain",
                        *(arg for key, path in configs.items() for arg in ("--secret", _secret(key, path))),
                        "--output", "type=local,dest=jar", context,
                    ], cwd=run, stdin=subprocess.DEVNULL, stdout=stream,
                       stderr=subprocess.STDOUT, timeout=1800)
                    if result.returncode:
                        raise RuntimeError(f"Docker Buildx failed (exit {result.returncode}).")
                    jars = [str(p) for p in (run / "jar").glob("*.jar") if p.is_file() and p.stat().st_size]
                    if len(jars) != 1:
                        raise RuntimeError("Expected exactly one nonempty executable bootJar.")
                except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
                    reason = str(exc) if isinstance(exc, RuntimeError) else "Build process timed out or failed during local I/O."
                    stream.write(reason + "\n")
                    raise RuntimeError(f"{reason}\ncommit={commit}\nLocal build log: {log}") from None
                stream.write("bootJar exported.\n")
    except OSError:
        raise RuntimeError("Unable to create or clean up local build files.") from None
    return {"commit": commit, "jars": jars, "log": str(log)}


@MCP.tool()
def start_g1server(repo: str, config_dir: str | None = None, app_config: str | None = None,
                   db_config: str | None = None, not_root: bool = False) -> dict:
    """Build and start the loopback server as container root; set not_root=true to run as UID/GID 10001."""
    return local_server.start(lambda: build_g1server(repo, config_dir, app_config, db_config), not_root=not_root)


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
        command = commands.add_parser(name, description=CONFIG_USAGE, allow_abbrev=False)
        command.add_argument("--repo", required=True, help="Trusted HTTPS URL or local Git worktree root")
        command.add_argument("--config-dir", help="Directory containing application.yml and DatabaseConfig.java")
        command.add_argument("--app-config", help="Path to the private application YAML")
        command.add_argument("--db-config", help="Path to the private Java database config")
        if name == "start":
            command.add_argument("--not-root", action="store_true", help="Run the server as UID/GID 10001 instead of container root")
    commands.add_parser("api")
    commands.add_parser("stop")
    args = vars(parser.parse_args())
    name = args.pop("command")
    if name in ("build", "start"):
        try:
            _config_mode(args["config_dir"], args["app_config"], args["db_config"])
        except ValueError:
            parser.exit(2, CONFIG_USAGE + "\n")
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
