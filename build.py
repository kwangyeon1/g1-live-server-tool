# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""No arguments: MCP over stdio. Subcommands: build, start, run-image, api, stop."""
import argparse
from functools import partial
import json
from pathlib import Path
import subprocess
import sys
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, RootModel

from build_output import ROOT, build_log, export_jar, load_image
import local_server


class _BuildMCP(FastMCP):
    async def call_tool(self, name, arguments):
        # Don't let stale clients silently select a different build by sending removed options.
        for tool in await self.list_tools():
            if tool.name == name and arguments.keys() - tool.inputSchema["properties"].keys():
                raise ToolError("Unsupported tool arguments. Refresh the MCP tool schema.")
        return await super().call_tool(name, arguments)


MCP = _BuildMCP(
    "local-app-runner",
    instructions=(
        "산출물만 필요하면 build_artifact, 실행까지 필요하면 build_and_run을 사용합니다. "
        "build_and_run은 as_image: false이면 기존 JAR 방식, as_image: true이면 Docker 이미지 방식입니다. "
        "Tomcat에 배포하는 웹 앱은 as_image: true와 실행 이미지용 Dockerfile 경로를 사용합니다. "
        "needs_input은 입력 대기 상태이며 아직 빌드하거나 실행하지 않은 결과입니다."
    ),
)

_REPO = Field(description="Git URL이 아닌 로컬 소스 폴더의 경로. 현재 앱 프로젝트가 명확하면 그 루트 절대 경로를 전달합니다.")
_DOCKERFILE = Field(description="로컬 Dockerfile 경로. JAR 방식(및 build_artifact)은 루트에 실행 가능한 JAR 하나를 출력해야 합니다. build_and_run의 as_image=true이면 필수이며 CMD/ENTRYPOINT가 있는 실행 이미지를 빌드합니다.")
_OVERLAY = Field(description="빌드 시 추가·교체할 파일을 repo와 같은 상대 경로로 배치한 로컬 폴더. 실행 컨테이너 마운트가 아닙니다.")
_CONTAINER = Field(description="build_and_run이 반환한 관리 컨테이너의 정확한 이름. repo 경로나 컨테이너 ID가 아닙니다.")


class _BuildResult(BaseModel):
    jars: list[str] = Field(description="생성된 실행 가능 JAR의 로컬 경로 목록. 현재는 경로 하나를 반환합니다.")
    log: str = Field(description="로컬 빌드 로그 파일 경로. 앱 실행 로그가 아닙니다.")


class _StartedContainer(_BuildResult):
    container: str = Field(description="로그 조회, 수동 HTTP 호출, 제거에 사용할 정확한 컨테이너 이름.")
    state: str = Field(description="기동 직후 Docker 상태. running은 앱이 준비됐음을 뜻하지 않습니다.")
    base_url: str | None = Field(description="실행 중인 컨테이너의 루프백 HTTP 주소. 실행 중이 아니면 null이며 앱 준비를 보장하지 않습니다.")


class _StartedImage(BaseModel):
    image: str = Field(description="이번 빌드에서 로컬 Docker에 로드한 실행 이미지 태그.")
    log: str = Field(description="로컬 빌드 로그 파일 경로. 앱 실행 로그가 아닙니다.")
    container: str = Field(description="로그 조회, 수동 HTTP 호출, 제거에 사용할 정확한 컨테이너 이름.")
    state: str = Field(description="기동 직후 Docker 상태. running은 앱이 준비됐음을 뜻하지 않습니다.")
    base_url: str | None = Field(description="실행 중인 컨테이너의 루프백 HTTP 주소. 동봉된 Tomcat 레시피는 ROOT 배포이므로 별도 컨텍스트 접두사 없이 앱 요청 경로를 붙입니다.")


class _NeedsInput(BaseModel):
    status: Literal["needs_input"]
    questions: dict[str, str] = Field(description="입력이 필요한 필드 이름과 사용자에게 보여줄 질문.")
    instructions: str = Field(description="질문을 처리하고 기동 도구를 다시 호출하는 데 필요한 안내.")


class _RunResult(RootModel[_NeedsInput | _StartedContainer | _StartedImage]):
    model_config = ConfigDict(json_schema_extra={"type": "object"})


class _HttpResult(BaseModel):
    container: str = Field(description="요청한 컨테이너 이름.")
    url: str = Field(description="실제로 요청한 루프백 URL.")
    status: int = Field(description="대상 앱이 반환한 HTTP 상태 코드.")


class _RemoveResult(BaseModel):
    container: str = Field(description="제거를 요청한 컨테이너 이름.")
    stopped: bool = Field(description="제거했다면 true, 해당 이름의 관리 컨테이너가 없었다면 false.")


def _build(repo, dockerfile=None, overlay_dir=None, *, output=export_jar):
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
        return output(context, recipe, run, stream, overlay)


@MCP.tool(title="빌드만", annotations=ToolAnnotations(readOnlyHint=False, idempotentHint=False), structured_output=True)
def build_artifact(
    repo: Annotated[str, _REPO],
    dockerfile: Annotated[str | None, _DOCKERFILE] = None,
    overlay_dir: Annotated[str | None, _OVERLAY] = None,
) -> _BuildResult:
    """빌드 산출물과 빌드 로그 경로를 반환합니다. 앱은 실행하지 않습니다."""
    return _BuildResult.model_validate(_build(repo, dockerfile, overlay_dir))


def _start(repo, *, caller, dockerfile=None, overlay_dir=None, session_id=None, not_root=False, profile=None, as_image=False):
    if as_image and dockerfile is None:
        raise ValueError("Image mode requires a dockerfile path (CLI: -f/--file).")
    output = load_image if as_image else export_jar
    return local_server.start(lambda: _build(repo, dockerfile, overlay_dir, output=output), repo=repo, caller=caller,
                              session_id=session_id, not_root=not_root, profile=profile, as_image=as_image)


@MCP.tool(title="빌드 후 실행", annotations=ToolAnnotations(readOnlyHint=False, idempotentHint=False), structured_output=True)
def build_and_run(
    repo: Annotated[str | None, _REPO] = None,
    not_root: Annotated[bool, Field(description="true이면 앱을 컨테이너 UID/GID 10001로 실행합니다. 기본값은 컨테이너 root입니다.")] = False,
    dockerfile: Annotated[str | None, _DOCKERFILE] = None,
    session_id: Annotated[str | None, Field(description="컨테이너 이름에 넣을 공개 가능한 클라이언트 세션 식별자. 모르면 생략합니다.")] = None,
    overlay_dir: Annotated[str | None, _OVERLAY] = None,
    profile: Annotated[str | None, Field(description="JAR 실행에만 적용할 Spring 프로필. 생략 시 G1_PROFILE 또는 local입니다. 이미지 방식에서는 주입하지 않으므로 앱 설정 또는 오버레이로 지정합니다.")] = None,
    overlay_mode: Annotated[Literal["none", "directory"] | None, Field(
        description="생략하면 needs_input과 질문만 반환하며 빌드하지 않습니다. none은 오버레이 없이 실행(overlay_dir 생략), "
                    "directory는 이번 실행에 확인된 overlay_dir를 적용합니다."
    )] = None,
    as_image: Annotated[bool | None, Field(
        description="생략하면 needs_input으로 실행 방식을 질문하며 빌드하지 않습니다. as_image: false는 기존 JAR 방식, as_image: true는 Docker 이미지 방식입니다. "
                    "Tomcat에 배포하는 웹 앱에는 as_image: true와 실행 이미지용 dockerfile 경로를 지정합니다. "
                    "이미지의 CMD/ENTRYPOINT를 그대로 실행하며 JAR용 profile을 주입하지 않습니다."
    )] = None,
) -> _RunResult:
    """현재 소스를 빌드하고 Docker에서 실행합니다. 선행 빌드는 필요 없습니다.
    대화형 첫 호출은 as_image와 overlay_mode 없이 보내고, needs_input이면 사용자 답변 후 다시 호출합니다.
    자동 HTTP 확인은 하지 않습니다. 후속 작업에는 성공 응답의 container 이름을 사용합니다."""
    if overlay_mode == "none" and overlay_dir is not None:
        raise ValueError("Omit overlay_dir when overlay_mode is 'none'.")
    questions = {}
    if not repo or not repo.strip():
        questions["repo"] = "서버를 실행하기 위해 프로젝트 경로를 입력해 주세요."
    if as_image is None:
        questions["as_image"] = (
            "as_image 값을 선택해 주세요: as_image: false는 기존 JAR 방식, "
            "as_image: true는 Docker 이미지 방식입니다. Tomcat에 배포하는 웹 앱에는 as_image: true를 권장합니다."
        )
    if as_image is True and not (dockerfile or "").strip():
        questions["dockerfile"] = "이미지로 빌드할 Dockerfile의 로컬 경로를 입력해 주세요. Tomcat 웹 앱용으로 도구 폴더의 Dockerfile.tomcat을 사용할 수 있습니다."
    if overlay_mode is None or (overlay_mode == "directory" and not (overlay_dir or "").strip()):
        questions["overlay_dir"] = (
            "프로젝트 파일 일부를 덮어쓰려면, 원본과 같은 디렉터리 구조로 파일을 모아 둔 폴더 경로를 입력해 주세요. "
            "사용하지 않으려면 ‘없음’이라고 답해 주세요."
        )
    if questions:
        return _RunResult.model_validate({
            "status": "needs_input",
            "questions": questions,
            "instructions": (
                "아직 빌드하거나 실행하지 않았습니다. repo가 비어 있으면 현재 작업 중인 앱 프로젝트가 하나로 명확할 때만 "
                "그 루트 절대 경로를 사용하세요. 불명확하면 repo 질문부터 하고 답을 기다리세요. "
                "as_image 질문이 있으면 as_image: false(기존 JAR 방식) 또는 as_image: true(이미지 방식)를 선택하도록 묻고 답을 기다리세요. "
                "Tomcat에 배포하는 웹 앱에는 as_image: true를 권장하되 사용자 선택 없이 확정하지 마세요. "
                "이미지 방식은 dockerfile 경로도 확인하세요. 도구의 Dockerfile.tomcat을 쓰려면 그 절대 경로를 전달하세요. "
                "오버레이 질문이 있으면 별도로 묻고 이번 실행의 사용자 응답을 기다리세요. 이미 경로가 주어졌으면 "
                "그 경로를 사용할지 확인하세요. 이전 요청의 오버레이는 재사용하지 마세요. 취소하면 다시 호출하지 마세요. "
                "같은 도구를 다시 호출할 때 확인된 as_image, dockerfile과 기존 인수, repo를 전달하세요. 오버레이를 사용하지 않으면 overlay_mode='none'을 "
                "전달하고 overlay_dir는 빼세요. 사용하면 overlay_mode='directory'와 확인된 overlay_dir를 전달하세요. "
                "사용자가 로그도 요청했다면 기동 성공 후 반환된 container 이름으로 docker logs --tail 30을 실행해 요약하세요."
            ),
        })
    return _RunResult.model_validate(_start(repo, caller="mcp", session_id=session_id, not_root=not_root,
                                            dockerfile=dockerfile, overlay_dir=overlay_dir, profile=profile, as_image=as_image))


@MCP.tool(title="HTTP 상태 조회", annotations=ToolAnnotations(readOnlyHint=False), structured_output=True)
def http_get(
    container: Annotated[str, _CONTAINER],
    path: Annotated[str, Field(description="/로 시작하는 URL 인코딩된 요청 경로(예: /health?detail=1). 전체 URL과 fragment는 허용하지 않습니다.")],
) -> _HttpResult:
    """지정한 컨테이너에 수동 GET을 한 번 보내 요청 URL과 HTTP 상태를 반환합니다. 응답 본문은 반환하지 않습니다."""
    return _HttpResult.model_validate(local_server.call_api(container, path))


@MCP.tool(title="컨테이너 종료 및 제거", annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False), structured_output=True)
def remove_container(container: Annotated[str, _CONTAINER]) -> _RemoveResult:
    """지정한 관리 컨테이너를 종료하고 제거합니다. 필요한 실행 로그는 먼저 저장하세요."""
    return _RemoveResult.model_validate(local_server.stop(container))


def _run_image(image):
    cid = local_server.engine("run", "-d", "--pull=never", "--label", local_server.MANAGED,
                              "--cap-drop=ALL", "--security-opt=no-new-privileges",
                              "-p", "127.0.0.1::8080", "--", image)
    return {"container": local_server.engine("inspect", "-f", "{{.Name}}", cid).lstrip("/")}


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
            command.add_argument("--as-image", action="store_true", help="Build and run the image from -f instead of exporting a JAR")
    commands.add_parser("run-image").add_argument("--image", required=True, help="Run an already-built local image on container port 8080")
    api = commands.add_parser("api")
    api.add_argument("--container", required=True, help="Exact container name returned by start")
    api.add_argument("--path", required=True, help="URL-encoded request path, optionally with a query")
    commands.add_parser("stop").add_argument("--container", required=True, help="Exact container name returned by start")
    args = vars(parser.parse_args())
    name = args.pop("command")
    actions = {"build": _build, "start": partial(_start, caller="local"), "run-image": _run_image,
               "api": local_server.call_api, "stop": local_server.stop}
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
