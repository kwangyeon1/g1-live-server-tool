# g1server 로컬 실행: JAR 또는 Tomcat 웹 앱

`--repo`로 지정한 **현재 로컬 폴더**를 그대로 Docker 빌드 컨텍스트로 사용한다. Git 저장소일 필요는 없다.

## 빠른 시작: 개발용 설정으로 빌드하고 실행하기

**빠른 실행 — 기본 Dockerfile**: 설치가 끝났다면 `build.py`가 있는 도구 폴더에서 실행한다. `start`가 빌드와 컨테이너 실행을 모두 하므로 `build`를 먼저 실행하지 않는다. 경로는 자신의 개발 환경에 맞게 바꾼다.

**Windows (PowerShell)**
```powershell
$run = uv run --script build.py start --repo 'C:\workspace\daemon_bms_develop_masked\e-commerce-daemon' --overlay-dir 'C:\Users\유저이름\Desktop\dev\harness\omp-process\daemonConfigDir' | ConvertFrom-Json
$run
```

**Linux (Bash)**

```bash
uv run --script build.py start --repo "$HOME/work/e-commerce-daemon" --overlay-dir "$HOME/work/daemonConfigDir"
```

### 처음 한 번: 필수 도구 설치

Python 3.11은 `uv`로 설치한다. Java와 Gradle은 Docker 빌드에서 사용하므로 호스트에 별도로 설치하지 않는다. Git은 이 도구를 복제할 때만 필요하며, OMP는 자연어로 실행할 때만 필요하다.

#### Windows (PowerShell)

```powershell
winget install --id Git.Git --exact --source winget
winget install --id astral-sh.uv --exact --source winget
winget install --id Docker.DockerDesktop --exact --source winget
```

Docker Desktop에서 WSL 2를 요구하면 [WSL 2 설치 안내](https://docs.docker.com/desktop/features/wsl/#prerequisites)를 따른다. 시작 메뉴에서 Docker Desktop을 열고 **Linux 컨테이너 모드**로 기동한 뒤 새 PowerShell을 연다.

```powershell
uv python install 3.11
docker info --format '{{.OSType}}'   # linux
docker buildx version
git clone https://github.com/kwangyeon1/g1-live-server-tool.git
cd g1-live-server-tool
uv run --script build.py start --help
```

#### Linux (Ubuntu 예시)

[Docker 공식 안내](https://docs.docker.com/engine/install/ubuntu/#install-using-the-repository)대로 Docker의 APT 저장소를 등록한 다음 설치한다. 다른 배포판은 [해당 배포판용 Docker Engine 설치 안내](https://docs.docker.com/engine/install/)를 따른다.

```bash
sudo apt update
sudo apt install git curl ca-certificates docker-ce docker-ce-cli containerd.io docker-buildx-plugin
sudo systemctl enable --now docker
curl -LsSf https://astral.sh/uv/install.sh | sh
```

이 도구를 실행할 계정은 `/var/run/docker.sock`에 접근할 수 있어야 한다. 권한이 없다면 신뢰된 계정만 [Docker 그룹 설정](https://docs.docker.com/engine/install/linux-postinstall/#manage-docker-as-a-non-root-user)을 적용한다. `docker` 그룹은 호스트 root에 준하는 권한을 갖는다. 설치 후 새 터미널을 열고, 그룹을 변경했다면 로그아웃 후 다시 로그인한다.

```bash
uv python install 3.11
docker --host unix:///var/run/docker.sock info --format '{{.OSType}}'   # linux
docker buildx version
git clone https://github.com/kwangyeon1/g1-live-server-tool.git
cd g1-live-server-tool
uv run --script build.py start --help
```

### webapp: 전용 옵션으로 이미지 빌드 후 실행

동봉 레시피의 지원 구조에 맞는 webapp은 `start --run-docker-webapp`을 사용할 수 있다. `-f`를 생략하면 동봉 `Dockerfile.tomcat`을 선택하고, 지정하면 해당 파일을 우선 사용한다. `--run-docker-webapp`은 이미지 실행을 포함하므로 `--as-image`는 따로 필요 없지만 함께 지정해도 된다. 기존 `-f .\Dockerfile.tomcat --as-image` 방식도 그대로 사용할 수 있고 여기에 `--run-docker-webapp`을 추가해도 된다. `--repo`에는 `src/main`이 있는 앱 루트를 지정한다. 일반 이미지의 `--as-image -f <Dockerfile>`을 webapp으로 자동 전환하지 않는다.

```powershell
$run = uv run --script build.py start --repo 'C:\work\webapp' --run-docker-webapp | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Tomcat 기동 실패: 오류에 표시된 빌드 로그를 확인하세요.' }
$run | Select-Object image, container, state, base_url, log
```

`Dockerfile.tomcat` 하나로 Java 8 소스를 컴파일하고 XML 등 리소스를 새 `WEB-INF/classes`에 모은 뒤 Tomcat 9의 `webapps/ROOT/`에 배치한다. 기존 `src/main/webapp/WEB-INF/classes`나 그 안의 logback 파일을 되복사하지 않는다. Buildx는 완성된 이미지를 고유 태그로 로컬 Docker에 로드하고, 서버는 그 이미지의 `catalina.sh run`으로 실행한다. JAR 내보내기나 별도의 `Dockerfile.webapp`은 필요 없다.

`base_url`은 `http://127.0.0.1:<포트>`까지다. `--port`를 생략하면 자동 배정 포트, 숫자로 지정하면 해당 호스트 포트, `--port host`이면 앱 수신 포트인 8080을 사용한다. 동봉된 Tomcat 레시피는 ROOT 배포이므로 접속 URL과 `api` 요청에 앱 경로를 그대로 사용한다. 예를 들어 앱 매핑이 `/exps/security/login.do`이면 `base_url` 뒤에 그 경로를 한 번만 붙인다. `running`은 컨테이너 상태이지 앱 준비 확인이 아니다. `stop`은 컨테이너만 제거한다. 로컬 이미지는 필요 없을 때 `docker image rm <반환된 image>`로 정리한다.

Tomcat 설정은 앱의 `src/main/webapp/WEB-INF/web.xml`을 사용한다. BMS 설정을 선택하려면 `--overlay-dir`에 같은 상대 경로와 **실제 사용할 파일명**으로 설정을 둔다. `_BMS` 파일 자동 선택이나 `G1_PROFILE` 적용은 하지 않는다. 설정은 최종 이미지와 빌드 캐시에 남을 수 있으므로 비밀값이 포함된 이미지를 공유하지 않는다. 선택 사항 `--not-root`는 Tomcat을 UID/GID 10001로 실행한다.

앱 소스의 컴파일 오류는 도구가 자동 보정하지 않는다. 원본을 직접 수정하지 않으려면 필요한 수정을 적용한 현재 버전의 파일을 repo와 같은 상대 경로로 오버레이에 배치한다. 소스가 갱신되면 오래된 오버레이가 나중 변경을 덮어쓰지 않도록 제거하거나 갱신한다.

### 다른 Dockerfile로 실행하기

JAR 방식은 `start -f`로 다른 Dockerfile을 선택해도 최종 단계가 루트에 실행 가능한 JAR 하나를 내보내야 한다. 실행 이미지는 `start -f <Dockerfile> --as-image`로 선택하며 `Dockerfile.tomcat`도 직접 지정할 수 있다. webapp용 `--run-docker-webapp`을 추가해도 지정한 `-f`를 우선 사용한다.

**Windows (PowerShell)**
```powershell
$repo = 'C:\workspace\daemon_bms_develop_masked\e-commerce-daemon'

$run = uv run --script build.py start --repo "$repo" -f "$repo\Dockerfile" | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw '기동 실패: 위 오류 메시지를 확인하세요.' }
$run | Select-Object container, state, base_url, log

```

**Linux (Bash)**

```bash
repo="$HOME/work/e-commerce-daemon"

uv run --script build.py start --repo "$repo" -f "$repo/Dockerfile"
```

### JAR만 빌드하기

컨테이너를 띄우지 않고 JAR만 필요할 때 `start` 대신 `build`를 사용한다. Windows와 Linux에서 명령은 같고 경로만 바꾼다. 외부 설정을 적용할 경우 `--overlay-dir`를 붙인다.

```text
uv run --script build.py build --repo "<소스 폴더 경로>"
```

### 오버레이 폴더 배치 예시

`--repo C:\local\myapp --overlay-dir C:\local\configPath`

🔴 **경로 일치:** 아래 예시에서 `myapp\`과 `configPath\` 뒤에 오는 상대 경로가 같아야 원본 파일이 교체된다.

| 적용 전: 로컬 원본 | 덮어쓸 로컬 설정 | 적용 후: 빌드 컨테이너 |
| --- | --- | --- |
| <code>C:\local\myapp&#92;<ins>src\lib\application.yml</ins></code> | <code>C:\local\configPath&#92;<ins>src\lib\application.yml</ins></code> | <code>/work/<ins>src/lib/application.yml</ins></code> |
| <code>C:\local\myapp&#92;<ins>src\java\config\DataSourceConfig.java</ins></code> | <code>C:\local\configPath&#92;<ins>src\java\config\DataSourceConfig.java</ins></code> | <code>/work/<ins>src/java/config/DataSourceConfig.java</ins></code> |

폴더 통째로 교체하는 것이 아니다. 같은 경로의 파일은 덮어쓰고, 새 파일은 추가하며, `configPath`에 없는 원본 파일은 그대로 남는다.

### 빌드 옵션

- `--repo`는 기본 빌드 컨텍스트다. 기본은 도구의 JAR용 `Dockerfile`이며 repo의 레시피를 자동 선택하지 않는다. `start --run-docker-webapp`은 `-f`를 우선 사용하고 생략하면 동봉 `Dockerfile.tomcat`을 선택한다. 다른 이미지의 `start --as-image`는 이미지용 `-f/--file`이 필수다. 옵션의 상대 경로는 실행 폴더 기준이다.
- `--overlay-dir`는 선택 사항이다. `-f`로 지정한 Dockerfile에서도 오버레이를 적용하려면 소스 복사 뒤 `COPY --from=overrides --chown=10001:10001 / /work/`를 추가한다.
- 컨텍스트에는 미커밋·미추적 파일도 포함될 수 있다. 소스 폴더의 `.dockerignore`로 불필요한 파일을 제외한다. Tomcat 레시피는 기존 `WEB-INF/classes`를 복사하지 않는다. `.gitignore`는 Docker에 적용되지 않는다.
- **출력 계약:** `build`는 JAR만 내보내며, `start`도 기본은 JAR를 Java 11 컨테이너에서 실행한다. `start --run-docker-webapp` 또는 `start --as-image -f <Dockerfile>`은 선택한 Dockerfile을 로컬 이미지로 로드하고 그 이미지의 CMD/ENTRYPOINT를 실행한다.
- JAR 결과는 `jars`·`log`, 이미지 결과는 `image`·`log`다. 앱 종류를 자동 판별하거나 HTTP 응답을 기다리지 않는다.
- **고정 호스트 포트:** CLI `start`·`run-image`에 `--port 8090`, MCP `build_and_run`에 `"port": 8090`을 지정하면 `127.0.0.1:8090:8080`으로 연결한다. 생략하면 기존 `127.0.0.1::8080`을 유지해 Docker가 호스트 포트를 자동 배정한다. 범위는 1~65535이며 컨테이너 내부 포트는 바뀌지 않는다. 포트 충돌은 Docker 오류로 반환하고 다른 포트로 자동 전환하지 않는다. JAR·실행 이미지·webapp 모두 동일하다.
- **MCP 포트 안내:** 실행 전에 이번 요청의 포트 선택이 없으면 클라이언트가 “네트워크 연결은 자동 포트 배정, 고정 포트 번호, host(호스트 네트워크 공유) 중 무엇을 사용할까요?”라고 질문한다. 고정 포트 필요 여부만 묻지 말고 host도 선택지로 제시한다. 번호를 답하면 `port`에 전달하고, 자동 배정을 선택하면 생략하며, host를 선택하면 `"port": "host"`를 전달한다. 컨테이너에서 localhost로 호스트에 공개된 서비스에 연결해야 할 때 host를 검토하되 사용자 선택 없이 자동 적용하지 않는다. host 선택 시 아래 사용 조건과 호스트 8080 충돌·노출 범위 주의를 안내한다. 초기 MCP 안내·`port` 설명에 이 지침을 제공하며, `needs_input` 응답에도 `port`가 없으면 질문 힌트를 붙인다. 서버가 포트 응답을 필수로 요구하지는 않으며 CLI의 생략 동작도 그대로다.
- **호스트 네트워크:** CLI `--port host`, MCP `"port": "host"`는 `-p` 대신 Docker의 `--network host`를 사용한다. 별도의 도구 네트워크 옵션은 없다. 웹앱은 `--port host`, 서버는 `--port 8090`으로 실행하면 웹앱의 `localhost:8090`에서 호스트에 공개된 서버를 사용한다. 앱 수신 포트는 변경하지 않으며 이 도구의 이미지 계약대로 8080을 사용해야 한다. host의 `base_url`과 수동 HTTP 조회는 `http://127.0.0.1:8080`을 사용하므로 호스트의 기존 8080과 충돌하지 않아야 한다.
- **host 사용 조건:** [Docker host networking](https://docs.docker.com/engine/network/drivers/host/)은 Linux Engine 또는 Docker Desktop 4.34 이상의 Linux 컨테이너에서 지원한다. Desktop에서는 Enable host networking을 켜야 하며 Enhanced Container Isolation과 병용할 수 없다. 도구는 설정을 변경하지 않는다. 기존 `-p 127.0.0.1:...`의 루프백 전용 노출을 보장하지 않으므로 앱 바인딩과 방화벽에 주의한다.

## 확인·종료·다음 변경 반영

`start`는 빌드 결과와 `container`, Docker 상태 스냅샷 `state`, 실행 중일 때 할당된 `base_url`을 반환한다. `running`은 앱 준비나 작업 완료를 보장하지 않는다. 포트에 HTTP 서버가 없어도 시작한 컨테이너를 삭제하지 않는다.

CLI `start`가 출력한 JSON은 해당 실행의 `artifacts/<실행 ID>/start.txt`에도 UTF-8로 저장된다. JAR·이미지 방식 모두 같으며, `build.log` 및 서버 콘솔 로그와는 별개다.

```powershell
$run.container
docker logs --tail 100 $run.container

# HTTP를 제공하는 앱에서만 실행. /health는 예시이므로 실제 경로로 변경한다.
uv run --script build.py api --container "$($run.container)" --path '/health?detail=1'

# 종료하려는 컨테이너 이름을 확인한 뒤 실행한다.
uv run --script build.py stop --container "$($run.container)"
```

새 PowerShell에서 `$run`이 없으면 해당 실행의 `start.txt`에서 결과를 복원한다: `$run = Get-Content -Raw -Encoding UTF8 '.\artifacts\<실행 ID>\start.txt' | ConvertFrom-Json`. HTTP 리스너가 없는 데몬은 API 호출을 건너뛰고 컨테이너 상태와 앱 로그를 확인한다.

이름은 CLI의 경우 `<repo폴더>-local-<UTC날짜시각>-<고유값>`, MCP는 `<repo폴더>-mcp-[세션ID-]<고유값>`이다. 같은 repo와 세션에서 재호출해도 별도 컨테이너가 생긴다. 이름 조각은 소문자 영숫자와 하이픈으로 정리한다. repo 경로나 도구 폴더로 대상을 자동 선택하지 않는다. 매 호출의 반환 이름을 보관한다.

`api`는 선택한 컨테이너의 루프백 포트에 요청한 경로로 GET을 한 번 보내고 URL과 HTTP 상태만 반환한다. 404도 실제 응답으로 반환한다. 전체 외부 URL이나 리디렉션을 따라가지 않으며 연결 실패는 종료 사유가 아니다. 본문이 필요하면 `$run.base_url`에 경로를 붙여 브라우저나 curl로 직접 요청한다.

`stop`은 해당 이름에 `omp.g1server.managed=true` 라벨이 있는 컨테이너만 제거한다. 이전 버전 컨테이너는 이 라벨이 없으므로 `docker ps -a`에서 이름을 확인해 직접 관리한다. 빌드 결과와 `build.log`는 `artifacts/`에 남는다.

`start`는 기본적으로 **서버 컨테이너 안에서 root(0:0)** 로 실행한다. 비루트로 실행하려면 `--not-root`를 붙인다(MCP에서는 `"not_root": true`). 이 경우 로그·업로드 경로에 UID/GID 10001:10001의 쓰기 권한이 필요하다. Gradle 빌드 계정은 바뀌지 않는다. 서버 실행은 `--cap-drop=ALL`, `no-new-privileges`, JAR 읽기 전용 마운트를 유지한다. 컨테이너 안에서 만든 파일은 컨테이너 제거 시 사라진다.

### 실행 로그 실시간 조회 및 저장

```powershell
$container = $run.container  # start가 반환한 컨테이너 이름

# 최근 1,000줄을 표시한 뒤 새 로그를 실시간으로 조회
docker logs --tail 1000 --follow $container

# 현재 남아 있는 콘솔 로그를 타임스탬프와 함께 파일로 저장
docker logs --timestamps $container 2>&1 | Out-File -Encoding utf8 .\server.log
```

`Ctrl+C`는 실시간 조회만 끝낸다. `docker logs`는 앱의 표준 출력·표준 오류를 보여준다. 앱이 컨테이너 내부 파일에 직접 기록한 로그는 실제 앱 로그 경로를 지정해 별도로 복사한다.

```powershell
docker cp "${container}:/e-commerce-prod/logs/g1logis-express-server1" .\app-logs
```

`stop`은 컨테이너를 제거하므로 필요한 실행 로그는 종료 전에 저장한다.

## OMP / MCP

### OMP·Kiro: 짧은 프롬프트로 실행

대화형 OMP 또는 Kiro에 `local-app-runner` MCP 서버를 등록한 뒤 채팅에 입력한다. OMP는 도구 폴더의 `.omp/mcp.json`을 사용한다. Kiro는 [MCP 설정](https://kiro.dev/docs/mcp/configuration/)에 `uv run --script <build.py 절대 경로>`를 등록하고 실제 앱 폴더를 연다. Kiro에 `AGENTS.md`를 복사할 필요는 없다.

기존 클라이언트는 `mcpServers` 등록 키를 `g1build`에서 `local-app-runner`로 바꾸고 재연결한다. 서버나 도구 이름을 지정한 호출·승인 규칙도 아래 공개 이름에 맞춰 갱신한다. 실행 명령과 `build.py` 경로는 그대로다.

> 프로파일은 'bms1'이고 서버 띄우고 로그 확인해줘.

사용자가 실행을 요청하면 이번 요청의 인수와 읽기 허용된 프로젝트 설정으로 명확한 값을 첫 `build_and_run` 호출부터 전달한다. 프로젝트 이름 대신 빌드 결과로 판단한다. 실행 가능한 JAR를 내보내면 `as_image: false`, CMD/ENTRYPOINT로 실행하는 이미지면 `as_image: true`다. 입력 대기 응답을 받기 위해 값을 일부러 생략하지 않는다.

필수 값이 부족하면 MCP는 빌드하지 않고 `needs_input`을 반환한다. 에이전트는 아직 모호한 항목만 묶어서 묻고, 재호출 시 기존 인수를 유지한다. 오버레이는 이번 요청에서 지정한 경로 또는 ‘없음’을 재사용하며, 선택하지 않았다면 질문한다. 두 호출 사이에 서버가 상태를 저장하지 않으므로 모든 인수를 다시 전달한다.

webapp 전용 옵션은 `run_docker_webapp: true`다(CLI는 `start --run-docker-webapp`). `dockerfile`을 생략하면 동봉 `Dockerfile.tomcat`을 선택하고, 지정하면 해당 파일을 우선 사용한다. 초기 MCP 안내와 `run_docker_webapp` 입력 설명에는 동봉 파일의 실제 서버 측 경로와 지원 구조가 표시된다. 기존 `as_image: true`와 `dockerfile` 경로 방식도 사용할 수 있으며 webapp 옵션을 추가해도 된다. `run_docker_webapp: true`는 이미지 실행을 포함하므로 `as_image`는 생략하거나 true로 지정한다. 일반 이미지에 webapp 옵션을 자동 적용하지 않는다. 기본 JAR 레시피와 동봉 webapp 레시피 모두 특정 빌드 구조용이며, 모든 프로젝트에 적용하지 않는다.

`repo`, `profile`, `overlay_dir`, `overlay_mode`, `port`, `as_image`, `run_docker_webapp`, `dockerfile`은 프로젝트별로 구분하고 확인된 의존 순서를 따른다. 보호 파일 접근 정책은 그대로 지키되, 내용을 읽을 수 없다는 이유만으로 실행 불가나 오버레이 필수를 단정하지 않는다. 알려진 필수 설정 누락이나 빌드 과정의 접근 제한만 구체적으로 확인한다. MCP 지침은 클라이언트의 승인·보호 정책을 대체하지 않는다.

로그를 요청하면 MCP 기동 후 반환된 컨테이너의 로그만 조회한다. `profile`은 JAR 방식에만 주입한다. 이미지 방식은 앱 설정·오버레이를 사용한다. 환경변수 수정·자동 HTTP 확인·준비 대기는 하지 않는다.

MCP의 JAR 방식(`as_image: false`)은 `profile`이 없거나 공백이면 `repo`처럼 `needs_input`으로 실행 프로필을 질문하고 빌드·실행하지 않는다. 사용자가 선택한 이름을 기존 `profile`에 전달한다. 지정할 프로필이 없어 ‘없음’이라고 답하면 `"profile": "없음"`을 전달하며 도구가 환경변수와 무관하게 `local`로 처리한다. 환경변수나 `local`을 임의로 선택해 질문을 건너뛰지 않는다. 이미지 방식에서는 `profile`을 보내지 않으며 앱 설정·오버레이로 환경을 선택한다. CLI의 환경변수와 기본 프로필 사용 방식은 바뀌지 않는다.

### 외부 MCP 클라이언트: 도구 직접 호출

stdio 명령 `uv run --script <build.py 절대 경로>`를 등록한다. 직접 호출은 실행 방식과 이번 실행의 오버레이 선택을 명시한다. `run_docker_webapp: true`이면 이미지 방식이므로 `as_image`는 생략하거나 true로 지정한다. 그 외에는 `as_image`로 실행 방식을 지정한다. MCP를 재연결하면 새 입력·반환 스키마를 확인할 수 있다.

**오버레이를 사용하지 않는 기동:**

```json
{"repo":"C:/workspace/e-commerce-daemon","as_image":false,"profile":"bms1","overlay_mode":"none"}
```

**오버레이를 사용하는 기동:**

```json
{"repo":"C:/workspace/e-commerce-daemon","as_image":false,"profile":"bms1","overlay_mode":"directory","overlay_dir":"C:/local/daemonConfigDir"}
```

MCP는 프로젝트 경로, 실행 방식, 오버레이 선택이 있어야 기동하며 JAR 방식은 `profile` 이름 또는 `"없음"` 응답도 필요하다. 누락된 입력은 `needs_input`으로 질문한다. 이미지 실행에는 `run_docker_webapp: true` 또는 `as_image: true`와 별도 `dockerfile`이 필요하며 JAR용 `profile`을 보내지 않는다. `needs_input`은 실제 사용자 응답을 검증하는 기능은 아니다. 값을 이미 확인한 직접 호출 클라이언트는 한 번에 실행할 수 있다.

**지원 구조에 맞는 webapp은 전용 레시피를 선택한다:**

```json
{"repo":"C:/work/webapp","run_docker_webapp":true,"overlay_mode":"none"}
```

**다른 실행 이미지는 별도 레시피를 지정한다:**

```json
{"repo":"C:/work/app","as_image":true,"dockerfile":"C:/work/app/Dockerfile","overlay_mode":"none"}
```

**지정할 JAR 프로필이 ‘없음’이라고 답했다면 local로 실행한다:**

```json
{"repo":"C:/work/service","as_image":false,"profile":"없음","overlay_mode":"none"}
```

외부 DB·앱 설정이나 현재 소스의 컴파일 보정이 필요하면 확인된 `overlay_dir`과 `overlay_mode: "directory"`를 사용한다. `as_image`는 이미지 기동 선택일 뿐 앱 설정·소스를 자동 수정하지 않는다.

JAR만 필요하면 `build_artifact`에 `repo`와 필요 시 `overlay_dir`을 전달한다. 다른 JAR 레시피는 `dockerfile`로 지정한다. 로그는 기동 도구가 반환한 이름으로 `docker logs --tail 30 <이름>`을 실행한다(별도 MCP 로그 도구 없음). 수동 HTTP 조회는 `http_get`에 `container`와 `path`를, 컨테이너 종료·제거는 `remove_container`에 `container`를 전달한다.

MCP의 `tools/list`에는 현재 입력·반환 스키마와 표시 제목이 포함된다. 반환값은 `structuredContent`에 담기며 기존 JSON 텍스트도 유지된다.

| 도구 | 반환 필드 |
| --- | --- |
| `build_artifact` | `jars`, `log` |
| `build_and_run` | 입력 대기: `status: "needs_input"`, `questions`, `instructions` / JAR 결과: `jars`, `log`, `container`, `state`, `base_url` / 이미지 결과: `image`, `log`, `container`, `state`, `base_url` |
| `http_get` | `container`, `url`, `status` (HTTP 상태 코드) |
| `remove_container` | `container`, `stopped` (지정한 컨테이너를 제거했는지 여부) |

`log`는 빌드 로그 파일 경로이며 실행 로그가 아니다. `state`는 Docker 상태이므로 `running`도 앱 준비 완료를 보장하지 않는다.

## 로컬 환경과 자격증명

- 신뢰하고 검토한 소스·Dockerfile·개발 설정만 사용한다. Gradle 코드와 실행 앱은 빌드 및 실행에 사용한 설정을 읽을 수 있다. **빌드 컨텍스트·결과 JAR·빌더 캐시·로그는 민감할 수 있다.** 비밀 파일은 컨텍스트나 저장소에 넣지 않는다.
- 개발 서비스(DB·Redis 등)는 컨테이너 안에서 접근 가능해야 한다. 호스트 PC의 서비스는 Docker Desktop에서 `host.docker.internal` 사용을 검토한다. 운영 연결·외부 전송은 사용자가 제공한 파일에서 비활성화한다.
- MCP의 JAR 실행은 사용자가 확인한 `profile` 이름 또는 `"없음"`을 명시해야 한다. `"없음"`은 환경변수와 무관하게 `local`로 처리한다. CLI의 JAR 실행은 기동 프로세스가 상속한 `G1_PROFILE`, 없으면 `local`을 사용한다. CLI는 실행 전 Windows에서 `$env:G1_PROFILE = 'bms1'`, Linux에서 `export G1_PROFILE=bms1`로 설정한다. 이미지 방식은 앱 설정을 그대로 사용한다.
