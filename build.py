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


_IMAGE_RECIPE = ROOT / "Dockerfile.tomcat"
_IMAGE_RECIPE_GUIDANCE = (
    f"webapp 전용 동봉 레시피: {_IMAGE_RECIPE}. "
    "Java 8 소스(src/main/java), 리소스(src/main/resources), 웹 파일(src/main/webapp), "
    "의존 라이브러리(src/main/webapp/WEB-INF/lib)가 있는 웹 아카이브 구조용입니다. "
    "ROOT 배포 및 기본 root 실행용이며 다른 구조에 범용으로 적용하지 마세요. "
    "이 구조에는 MCP run_docker_webapp=true 또는 CLI --run-docker-webapp을 사용하세요. dockerfile을 지정하면 해당 경로를 우선 사용하고 생략하면 동봉 파일을 선택합니다."
    if _IMAGE_RECIPE.is_file()
    else "이 설치에는 webapp 전용 동봉 레시피가 없습니다. as_image=true와 실행 이미지용 dockerfile 경로를 사용하세요."
)
_PORT_GUIDANCE = (
    "실행 전에 이번 요청의 포트 선택이 없으면 '네트워크 연결은 자동 포트 배정, 고정 포트 번호, "
    "host(호스트 네트워크 공유) 중 무엇을 사용할까요?'라고 다른 미확정 항목과 함께 질문하세요. "
    "고정 포트 필요 여부만 묻지 말고 host도 선택지로 제시하세요. "
    "컨테이너에서 localhost로 호스트에 공개된 서비스에 연결해야 할 때 host를 검토하되, 사용자 선택 없이 자동 적용하지 마세요. "
    "번호를 답하면 port로 전달하고, 자동 배정을 선택하면 port를 생략하며, host를 선택하면 port='host'를 전달하세요. "
    "port는 선택 인수이며 필수 입력 검사가 아닙니다. "
    "host는 앱의 수신 포트를 직접 사용합니다. base_url의 <서버설정포트>는 실제 HTTP 포트로 바꿔 안내하세요(모르면 그대로 표시). "
    "Docker Desktop 4.34 이상에서는 Enable host networking이 필요하며 도구가 설정을 변경하지 않습니다."
)

_RUN_GUIDANCE = (
    "사용자가 빌드·실행을 요청한 대상에 build_and_run을 사용하세요. 별도 선행 빌드는 필요 없습니다. "
    "클라이언트의 승인·보호 정책을 우회하지 마세요. "
    "프로젝트 이름이나 프레임워크 이름이 아니라 소스 구조와 빌드·실행 설정으로 방식을 판단하세요. "
    "실행 가능한 JAR를 내보내는 빌드는 as_image: false, CMD/ENTRYPOINT로 실행하는 이미지는 as_image: true입니다. "
    "이번 요청에 명시된 값과 읽기 허용된 설정으로 명확한 repo, as_image, run_docker_webapp, dockerfile을 채워 호출하세요. "
    "webapp 구조가 동봉 레시피 조건에 맞을 때만 run_docker_webapp=true를 안내하세요. 이 옵션은 이미지 실행을 포함합니다. "
    "run_docker_webapp=true는 선택 옵션입니다. as_image=true와 dockerfile을 직접 지정하는 기존 방식도 사용할 수 있습니다. "
    "다른 실행 이미지는 as_image=true와 dockerfile 경로를 사용하세요. "
    "확인된 값을 일부러 생략하지 말고, 여러 방식이 가능해 판단이 불명확하면 질문하세요. "
    "오버레이는 이번 요청에서 지정한 경로 또는 사용하지 않겠다는 답을 재사용하고, 선택이 없으면 질문하세요. "
    "JAR 방식은 profile이 없거나 공백이면 repo처럼 needs_input으로 실행 프로필을 질문하며 빌드하지 않습니다. "
    "사용자가 선택한 이름을 profile로 전달하세요. '없음'이라고 답하면 profile='없음'으로 전달하며 도구가 local로 처리합니다. "
    "환경변수나 local을 임의로 선택해 질문을 건너뛰지 마세요. "
    "이미지 방식은 profile을 보내지 말고 앱 설정·오버레이로 환경을 선택하세요. "
    "needs_input은 실행 실패가 아니라 미확정 입력입니다. 반환된 질문 중 아직 해결되지 않은 항목만 묶어서 물으세요. "
    "재호출 시 확인된 인수를 모두 유지하세요. overlay_mode='none'이면 overlay_dir를 빼고, "
    "'directory'이면 확인된 overlay_dir를 전달하세요. 취소하면 실행하지 마세요. "
    "repo, profile, overlay_dir, overlay_mode, port, as_image, run_docker_webapp, dockerfile은 프로젝트별로 구분하세요. 확인된 의존 순서가 있으면 따르되 "
    "실행 중이라는 이유만으로 의존 서비스나 앱의 준비 완료를 단정하지 마세요. "
    "보호 파일을 읽거나 우회하지 마세요. 내용을 읽지 못했다는 이유만으로 빌드·실행 불가나 오버레이 필수를 단정하지 마세요. "
    "알려진 필수 설정 누락이나 빌드 과정의 보호 파일 접근 제한이 있으면 해당 제약만 설명하고 질문하세요. "
    "과거 메모보다 현재 요청과 확인된 프로젝트 설정을 우선하세요. "
    "별도 Docker 목록 조회·자동 HTTP 요청·재시작은 하지 마세요. 후속 작업에는 반환된 container 이름을 사용하세요. "
    "사용자가 로그도 요청했다면 기동 성공 후 docker logs --tail 30 <container>로 확인하세요. "
    + _IMAGE_RECIPE_GUIDANCE
)

MCP = _BuildMCP(
    "local-app-runner",
    instructions="산출물만 필요하면 build_artifact를 사용하세요. " + _RUN_GUIDANCE + " " + _PORT_GUIDANCE,
)

_REPO = Field(description="Git URL이 아닌 로컬 소스 폴더의 경로. 현재 앱 프로젝트가 명확하면 그 루트 절대 경로를 전달합니다.")
_DOCKERFILE = Field(description="MCP 서버에서 접근 가능한 Dockerfile 경로. JAR 방식(및 build_artifact)은 루트에 실행 가능한 JAR 하나를 출력해야 합니다. 실행 이미지 레시피는 CMD/ENTRYPOINT가 있어야 합니다. run_docker_webapp=true에서도 지정한 경로가 우선이며, 생략하면 동봉 Dockerfile.tomcat을 사용합니다.")
_OVERLAY = Field(description="빌드 시 추가·교체할 파일을 repo와 같은 상대 경로로 배치한 로컬 폴더. 실행 컨테이너 마운트가 아닙니다.")
_CONTAINER = Field(description="build_and_run이 반환한 관리 컨테이너의 정확한 이름. repo 경로나 컨테이너 ID가 아닙니다.")


class _BuildResult(BaseModel):
    jars: list[str] = Field(description="생성된 실행 가능 JAR의 로컬 경로 목록. 현재는 경로 하나를 반환합니다.")
    log: str = Field(description="로컬 빌드 로그 파일 경로. 앱 실행 로그가 아닙니다.")


class _StartedContainer(_BuildResult):
    container: str = Field(description="로그 조회, 수동 HTTP 호출, 제거에 사용할 정확한 컨테이너 이름.")
    state: str = Field(description="기동 직후 Docker 상태. running은 앱이 준비됐음을 뜻하지 않습니다.")
    base_url: str | None = Field(description="루프백 HTTP 주소. host 모드의 <서버설정포트>는 실제 포트가 아닌 표기입니다. 실행 중이 아니면 null이며 앱 준비를 보장하지 않습니다.")


class _StartedImage(BaseModel):
    image: str = Field(description="이번 빌드에서 로컬 Docker에 로드한 실행 이미지 태그.")
    log: str = Field(description="로컬 빌드 로그 파일 경로. 앱 실행 로그가 아닙니다.")
    container: str = Field(description="로그 조회, 수동 HTTP 호출, 제거에 사용할 정확한 컨테이너 이름.")
    state: str = Field(description="기동 직후 Docker 상태. running은 앱이 준비됐음을 뜻하지 않습니다.")
    base_url: str | None = Field(description="루프백 HTTP 주소. host 모드의 <서버설정포트>는 실제 포트가 아닌 표기입니다. 동봉 레시피는 ROOT 배포이므로 앱 요청 경로를 그대로 붙입니다.")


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


def _start_recipe(dockerfile, run_docker_webapp):
    if dockerfile is not None or not run_docker_webapp:
        return dockerfile
    if not _IMAGE_RECIPE.is_file():
        raise ValueError("The bundled webapp recipe is missing; supply a dockerfile.")
    return str(_IMAGE_RECIPE)


def _start(repo, *, caller, dockerfile=None, overlay_dir=None, session_id=None, not_root=False, profile=None, as_image=False, run_docker_webapp=False, port=None):
    dockerfile = _start_recipe(dockerfile, run_docker_webapp)
    if run_docker_webapp:
        as_image = True
    if as_image and dockerfile is None:
        raise ValueError("Image mode requires a dockerfile path (CLI: -f/--file).")
    output = load_image if as_image else export_jar
    return local_server.start(lambda: _build(repo, dockerfile, overlay_dir, output=output), repo=repo, caller=caller,
                              session_id=session_id, not_root=not_root, profile=profile, as_image=as_image, port=port)


@MCP.tool(title="빌드 후 실행", annotations=ToolAnnotations(readOnlyHint=False, idempotentHint=False), structured_output=True)
def build_and_run(
    repo: Annotated[str | None, _REPO] = None,
    not_root: Annotated[bool, Field(description="true이면 앱을 컨테이너 UID/GID 10001로 실행합니다. 기본값은 컨테이너 root입니다.")] = False,
    dockerfile: Annotated[str | None, _DOCKERFILE] = None,
    session_id: Annotated[str | None, Field(description="컨테이너 이름에 넣을 공개 가능한 클라이언트 세션 식별자. 모르면 생략합니다.")] = None,
    overlay_dir: Annotated[str | None, _OVERLAY] = None,
    profile: Annotated[str | None, Field(description="JAR 실행 프로필 이름. 생략하거나 공백이면 needs_input으로 질문하고 빌드·실행하지 않습니다. '없음'을 전달하면 환경변수와 무관하게 local로 실행합니다. 이미지 방식에서는 보내지 않고 앱 설정·오버레이를 사용합니다.")] = None,
    overlay_mode: Annotated[Literal["none", "directory"] | None, Field(
        description="생략하면 needs_input과 질문만 반환하며 빌드하지 않습니다. none은 오버레이 없이 실행(overlay_dir 생략), "
                    "directory는 이번 실행에 확인된 overlay_dir를 적용합니다."
    )] = None,
    as_image: Annotated[bool | None, Field(
        description="실행 가능한 JAR를 내보내는 빌드는 as_image: false, CMD/ENTRYPOINT로 실행하는 이미지는 as_image: true입니다. "
                    "사용자 요청과 확인된 빌드 구조로 명확하면 지정하고, 불명확하면 생략해 needs_input을 받습니다. "
                    "webapp 실행은 run_docker_webapp=true로 선택할 수도 있습니다. 다른 이미지는 dockerfile이 필수이며 JAR용 profile을 주입하지 않습니다."
    )] = None,
    run_docker_webapp: Annotated[bool, Field(
        description="true이면 webapp 이미지를 빌드하고 실행합니다. dockerfile을 생략하면 동봉 Dockerfile.tomcat을 사용합니다. "
                    "CLI --run-docker-webapp과 같습니다. as_image는 생략하거나 true로 지정합니다. dockerfile을 지정하면 해당 파일을 우선 사용합니다. "
                    + _IMAGE_RECIPE_GUIDANCE
    )] = False,
    port: Annotated[
        Annotated[int, Field(strict=True, ge=1, le=65535)] | Literal["host"] | None,
        Field(description="선택적 호스트 포트: 정수 1~65535는 127.0.0.1:<port>:8080 매핑, 생략은 자동 배정, 'host'는 -p 없이 --network host입니다. "
                          "host에서는 앱의 HTTP 포트를 알 수 없습니다. 사용자가 호스트 네트워크를 요청할 때만 선택하며 Docker Desktop에서는 Enable host networking이 필요합니다. "
                          "실행 전 포트 선택이 없으면 자동 배정·고정 포트 번호·host(호스트 네트워크 공유)를 모두 제시해 질문합니다. host를 자동 적용하지 않습니다.")
    ] = None,
) -> _RunResult:
    """현재 소스를 빌드하고 Docker에서 실행합니다. 선행 빌드는 필요 없습니다.
    확인된 인수는 첫 호출부터 전달하고, needs_input이면 미확정 값만 해결한 뒤 기존 인수를 유지해 재호출합니다.
    자동 HTTP 확인은 하지 않습니다. 후속 작업에는 성공 응답의 container 이름을 사용합니다."""
    if overlay_mode == "none" and overlay_dir is not None:
        raise ValueError("Omit overlay_dir when overlay_mode is 'none'.")
    if run_docker_webapp:
        if as_image is False:
            raise ValueError("run_docker_webapp requires image mode; omit as_image or set it to true.")
        as_image = True
    recipe = _start_recipe(dockerfile, run_docker_webapp)
    if as_image is True and profile is not None:
        raise ValueError("Image mode uses application settings or overlays, not profile.")
    if as_image is False and profile is not None and profile.strip() == "없음":
        profile = "local"
    questions = {}
    if not repo or not repo.strip():
        questions["repo"] = "실행할 프로젝트의 로컬 루트 경로가 필요합니다. 현재 요청에서 대상이 명확하면 해당 절대 경로를 전달해 주세요."
    if as_image is None:
        questions["as_image"] = (
            "빌드 결과가 실행 가능한 JAR이면 as_image: false, 실행 이미지이면 as_image: true입니다. "
            "확인된 빌드·실행 설정으로 판단하고, 불명확하면 사용자에게 사용할 방식을 질문해 주세요."
        )
    if as_image is False and not (profile or "").strip():
        questions["profile"] = "실행할 프로필 이름을 입력해 주세요(예: local). 지정할 프로필이 없으면 '없음'이라고 답해 주세요. '없음'은 local로 실행합니다."
    if as_image is True and not (recipe or "").strip():
        questions["dockerfile"] = (
            "실행 이미지용 Dockerfile의 로컬 절대 경로를 입력해 주세요. "
            "동봉 레시피 조건에 맞는 webapp이면 run_docker_webapp=true로 선택해 동봉 파일을 사용할 수도 있습니다. "
            + _IMAGE_RECIPE_GUIDANCE
        )
    if overlay_mode is None or (overlay_mode == "directory" and not (overlay_dir or "").strip()):
        questions["overlay_dir"] = (
            "프로젝트 파일 일부를 덮어쓰려면, 원본과 같은 디렉터리 구조로 파일을 모아 둔 폴더 경로를 입력해 주세요. "
            "사용하지 않으려면 ‘없음’이라고 답해 주세요."
        )
    if questions:
        return _RunResult.model_validate({
            "status": "needs_input",
            "questions": questions,
            "instructions": "아직 빌드하거나 실행하지 않았습니다. " + _RUN_GUIDANCE
                            + (" " + _PORT_GUIDANCE if port is None else ""),
        })
    return _RunResult.model_validate(_start(repo, caller="mcp", session_id=session_id, not_root=not_root,
                                            dockerfile=dockerfile, overlay_dir=overlay_dir, profile=profile,
                                            as_image=as_image, run_docker_webapp=run_docker_webapp, port=port))


@MCP.tool(title="HTTP 상태 조회", annotations=ToolAnnotations(readOnlyHint=False), structured_output=True)
def http_get(
    container: Annotated[str, _CONTAINER],
    path: Annotated[str, Field(description="/로 시작하는 URL 인코딩된 요청 경로(예: /health?detail=1). 전체 URL과 fragment는 허용하지 않습니다.")],
) -> _HttpResult:
    """지정한 컨테이너에 수동 GET을 한 번 보내 요청 URL과 HTTP 상태를 반환합니다. 응답 본문은 반환하지 않습니다.
    host 네트워크 모드에서는 요청을 보내지 않고 오류를 반환합니다. 실제 앱 HTTP 포트로 직접 접속하세요."""
    return _HttpResult.model_validate(local_server.call_api(container, path))


@MCP.tool(title="컨테이너 종료 및 제거", annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False), structured_output=True)
def remove_container(container: Annotated[str, _CONTAINER]) -> _RemoveResult:
    """지정한 관리 컨테이너를 종료하고 제거합니다. 필요한 실행 로그는 먼저 저장하세요."""
    return _RemoveResult.model_validate(local_server.stop(container))


def _run_image(image, port=None):
    networking = local_server.port_args(port)
    cid = local_server.engine("run", "-d", "--pull=never", "--label", local_server.MANAGED,
                              "--cap-drop=ALL", "--security-opt=no-new-privileges",
                              *networking, "--", image)
    return {"container": local_server.engine("inspect", "-f", "{{.Name}}", cid).lstrip("/")}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's message can contain raw tokens, including credentialed URLs.
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. Use --help for the expected options.\n")


def _cli_port(value):
    return "host" if value == "host" else int(value)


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
            command.add_argument("--run-docker-webapp", action="store_true", help="Build and run a supported webapp image; use -f when provided, otherwise the bundled Dockerfile.tomcat")
            command.add_argument("--port", type=_cli_port, help="Host loopback port (1-65535) or 'host' for --network host without -p; omit for automatic port assignment")
    run_image = commands.add_parser("run-image")
    run_image.add_argument("--image", required=True, help="Run an already-built local image on container port 8080")
    run_image.add_argument("--port", type=_cli_port, help="Host loopback port (1-65535) or 'host' for --network host without -p; omit for automatic port assignment")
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
