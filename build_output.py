"""Build images or export JARs; keep compiler output in a private run directory."""
from contextlib import contextmanager, nullcontext
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from local_server import DOCKER

ROOT = Path(__file__).resolve().parent


@contextmanager
def build_log():
    run = ROOT / "artifacts" / f"local-{uuid4().hex}"
    run.mkdir(mode=0o700, parents=True)
    log = run / "build.log"
    with log.open("w", encoding="utf-8") as stream:
        print("Building local working directory", file=stream, flush=True)
        try:
            yield run, stream
        except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
            reason = str(exc) if isinstance(exc, RuntimeError) else "Build timed out or failed during local I/O."
            print(reason, file=stream)
            raise RuntimeError(f"{reason}\nLocal build log: {log}") from None


def _buildx(context, dockerfile, run, stream, overlay, *output):
    if not shutil.which("docker"):
        raise RuntimeError("Docker CLI not found. Install Docker with Linux containers and Buildx.")
    # The bundled recipe always copies from "overrides", even when there are no replacements.
    with TemporaryDirectory() if overlay is None else nullcontext(overlay) as overrides:
        result = subprocess.run(
            [*DOCKER, "buildx", "build", "--file", dockerfile, "--build-context", f"overrides={overrides}",
             *output, context],
            cwd=run, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, timeout=1800,
        )
    if result.returncode:
        raise RuntimeError(f"Docker Buildx failed (exit {result.returncode}).")


def export_jar(context, dockerfile, run, stream, overlay):
    _buildx(context, dockerfile, run, stream, overlay, "--output", "type=local,dest=jar")
    jars = [str(p) for p in (run / "jar").glob("*.jar") if p.is_file() and p.stat().st_size]
    if len(jars) != 1:
        raise RuntimeError("The Dockerfile must export exactly one nonempty executable JAR at the output root.")
    print("bootJar exported.", file=stream)
    return {"jars": jars, "log": str(run / "build.log")}


def load_image(context, dockerfile, run, stream, overlay):
    image = f"g1server:{run.name}"
    _buildx(context, dockerfile, run, stream, overlay, "--load", "-t", image)
    print(f"Loaded image {image}.", file=stream)
    return {"image": image, "log": str(run / "build.log")}
