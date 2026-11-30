"""Run the executable JAR on the local Docker engine; never accept arbitrary URLs."""
import hashlib
from http.client import HTTPConnection, RemoteDisconnected
import json
import os
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parent
OWNER = hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]
NAME = f"g1server-local-{OWNER}"
OWNER_LABEL = "omp.g1server.owner"
TENANT_LABEL = "omp.g1server.tenant"
DOCKER = ["docker", "--host", "npipe:////./pipe/docker_engine" if os.name == "nt" else "unix:///var/run/docker.sock"]


def engine(*args, timeout=30):
    result = subprocess.run([*DOCKER, *args], stdin=subprocess.DEVNULL, capture_output=True,
                            encoding="utf-8", errors="replace", timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"Docker {args[0]}: {result.stderr.strip()}")
    return result.stdout.strip()


def owned_id():
    # Filter by workspace ownership as well as the exact name. Never stop by name alone.
    return engine("ps", "-aq", "--no-trunc", "--filter", f"name=^/{NAME}$", "--filter", f"label={OWNER_LABEL}={OWNER}")


def api(container):
    bindings = engine("port", container, "8080/tcp")
    match = re.fullmatch(r"127\.0\.0\.1:(\d+)", bindings)
    if not match:
        raise RuntimeError("The container has no loopback-only HTTP port.")
    tenant = engine("inspect", "-f", '{{index .Config.Labels "' + TENANT_LABEL + '"}}', container)
    path = f"/{tenant}/security/getPublicKeys"
    host_port = int(match[1]); base = f"http://127.0.0.1:{host_port}"
    conn = HTTPConnection("127.0.0.1", host_port, timeout=5)
    try:
        conn.request("GET", path, headers={"Accept": "application/json"})
        response = conn.getresponse()
        if response.status != 200 or response.getheader("Content-Type", "").split(";")[0].lower() != "application/json":
            raise RuntimeError(f"GET {path}: HTTP {response.status}; expected application/json. Check local tenant/profile/security configuration.")
        body = json.loads(response.read(8192))
        fields = ("publicKeyModulus", "publicKeyExponent")
        if not isinstance(body, dict) or not all(isinstance(body.get(k), str) and re.fullmatch(r"[0-9a-fA-F]+", body[k]) for k in fields):
            raise RuntimeError("The application did not return an RSA public key response.")
        return {"url": base + path, "status": response.status, "body": {k: body[k] for k in fields}}
    finally:
        conn.close()


def call_api():
    cid = owned_id()
    if not cid:
        raise RuntimeError("No local g1server container for this workspace.")
    return api(cid)


def stop():
    cid = owned_id()
    if cid:
        engine("rm", "-f", cid)
    return {"stopped": bool(cid), "container": NAME}


def start(build, *, not_root: bool):
    tenant = os.environ.get("G1_TENANT", "YHTXX"); profile = os.environ.get("G1_PROFILE", "local")
    if not re.fullmatch(r"[A-Z0-9_-]+", tenant) or not re.fullmatch(r"[A-Za-z0-9_-]+", profile):
        raise ValueError("Invalid local tenant or Spring profile name.")
    result = build()
    # docker run refuses a name conflict. Never replace even an owned running container.
    jar = Path(result["jars"][0]); run = Path(result["log"]).parent
    cid = engine("run", "-d", "--name", NAME, "--label", f"{OWNER_LABEL}={OWNER}",
                 "--label", f"{TENANT_LABEL}={tenant}", "--user", "10001:10001" if not_root else "0:0", "--workdir", "/tmp",
                 "--cap-drop=ALL", "--security-opt=no-new-privileges", "-p", "127.0.0.1::8080",
                 "-v", f"{jar}:/opt/g1server.jar:ro", "eclipse-temurin:11-jre", "java",
                 f"-Dspring.profiles.active={profile}", "-jar", "/opt/g1server.jar", "--server.port=8080",
                 "--server.address=0.0.0.0", "--server.ssl.enabled=false", "--server.servlet.context-path=/", timeout=240)
    try:
        deadline = time.monotonic() + 150
        while engine("inspect", "-f", "{{.State.Running}}", cid) == "true":
            try:
                response = api(cid)
                return {**result, "container": NAME, "api": response}
            except (ConnectionError, RemoteDisconnected, TimeoutError):
                if time.monotonic() >= deadline:
                    raise RuntimeError("No HTTP response within 150 seconds.")
                time.sleep(1)
        raise RuntimeError("The application exited during startup.")
    except Exception as exc:
        # Application logs may contain private configuration. Keep them local, not in MCP.
        log = run / "server.log"
        try:
            with log.open("wb") as stream:
                subprocess.run([*DOCKER, "logs", cid], stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, timeout=30, check=True)
        finally:
            engine("rm", "-f", cid)
        raise RuntimeError(f"{exc} Local startup log: {log}") from exc
