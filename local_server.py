"""Run named JAR containers; manual HTTP requests stay on the selected loopback port."""
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException
import os
from pathlib import Path
import re
import subprocess
from uuid import uuid4

MANAGED = "omp.g1server.managed=true"
DOCKER = ["docker", "--host", "npipe:////./pipe/docker_engine" if os.name == "nt" else "unix:///var/run/docker.sock"]


def engine(*args, timeout=30):
    result = subprocess.run([*DOCKER, *args], stdin=subprocess.DEVNULL, capture_output=True,
                            encoding="utf-8", errors="replace", timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"Docker {args[0]}: {result.stderr.strip()}")
    return result.stdout.strip()


def _slug(value):
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:64].rstrip("-")


def _container_name(repo, caller, session_id):
    prefix = _slug(Path(repo).resolve().name) or "repo"
    if caller == "local":
        suffix = "local-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    else:
        session = _slug(session_id or "")
        suffix = "mcp-" + session if session else "mcp"
    return f"{prefix}-{suffix}-{uuid4().hex[:12]}"


def _managed_id(container):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", container):
        raise ValueError("Supply the container name returned by start.")
    return engine("ps", "-aq", "--no-trunc", "--filter", f"name=^/{re.escape(container)}$",
                  "--filter", f"label={MANAGED}")


def _port(cid):
    if engine("inspect", "-f", "{{.HostConfig.NetworkMode}}", cid) == "host":
        raise RuntimeError("HTTP request not sent: host networking has no published port. Use the application's HTTP port directly.")
    binding = engine("port", cid, "8080/tcp")
    match = re.fullmatch(r"127\.0\.0\.1:(\d+)", binding)
    if not match:
        raise RuntimeError("No loopback HTTP port is published for this container.")
    return int(match[1])


def call_api(container, path):
    if (not path.startswith("/") or path.startswith("//") or "\\" in path or "#" in path
            or not path.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in path)):
        raise ValueError("Supply a URL-encoded path beginning with / and optional query, not a full URL.")
    cid = _managed_id(container)
    if not cid:
        raise ValueError("No managed container with that name.")
    port = _port(cid)
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        return {"container": container, "url": f"http://127.0.0.1:{port}{path}", "status": response.status}
    except (OSError, HTTPException):
        raise RuntimeError("No HTTP response from the specified container. It has not been stopped.") from None
    finally:
        conn.close()


def stop(container):
    cid = _managed_id(container)
    if cid:
        engine("rm", "-f", cid)
    return {"stopped": bool(cid), "container": container}


def port_args(port=None):
    if port == "host":
        return ("--network", "host")
    if port is not None and (type(port) is not int or not 1 <= port <= 65535):
        raise ValueError("port must be 'host' or an integer between 1 and 65535.")
    return ("-p", f"127.0.0.1:{port if port is not None else ''}:8080")


def start(build, *, repo, caller, session_id=None, not_root=False, profile=None, as_image=False, port=None):
    networking = port_args(port)
    if not as_image:
        if profile is None:
            profile = os.environ.get("G1_PROFILE", "local")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", profile):
            raise ValueError("Invalid local profile name.")
    result = build()
    name = _container_name(repo, caller, session_id)
    if as_image:
        command = ("--pull=never", result["image"])
    else:
        jar = result["jars"][0]
        command = ("--workdir", "/tmp", "-v", f"{jar}:/opt/g1server.jar:ro",
                   "eclipse-temurin:11-jre", "java", f"-Dspring.profiles.active={profile}",
                   "-jar", "/opt/g1server.jar", "--server.address=0.0.0.0",
                   "--server.ssl.enabled=false", "--server.servlet.context-path=/")
    cid = engine("run", "-d", "--name", name, "--label", MANAGED,
                 "--user", "10001:10001" if not_root else "0:0",
                 "--cap-drop=ALL", "--security-opt=no-new-privileges", *networking,
                 *command, timeout=240)
    # Docker state is a snapshot, not an HTTP or application readiness check.
    try:
        state = engine("inspect", "-f", "{{.State.Status}}", cid)
        base_url = f"http://127.0.0.1:{'<서버설정포트>' if port == 'host' else _port(cid)}" if state == "running" else None
    except RuntimeError as exc:
        raise RuntimeError(f"Container {name} was created. Inspect it with docker inspect {name}. {exc}") from None
    return {**result, "container": name, "state": state, "base_url": base_url}
