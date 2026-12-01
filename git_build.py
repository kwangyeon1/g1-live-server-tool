"""Committed-source build: Git archive and BuildKit secret mounts."""
import csv
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit

from build_output import ROOT, build_log, export_jar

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
    shutil.copyfile(ROOT / "Dockerfile.git", context / "Dockerfile")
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


def build(repo, config_dir, app_config, db_config):
    configs = _config_paths(config_dir, app_config, db_config)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        source, commit = _repository(repo, scratch)
        with build_log(commit) as (run, stream):
            context = scratch / "context"
            context.mkdir()
            prepare_context(context, source, commit, configs)
            options = ["--builder", "default", "--no-cache", "--progress=plain"]
            for key, path in configs.items():
                options.extend(("--secret", _secret(key, path)))
            return export_jar(context, options, run, stream, commit)
