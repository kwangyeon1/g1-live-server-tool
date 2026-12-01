# g1server JAR 간편 실행

기본 모드는 **현재 로컬 폴더**를 그대로 Docker 빌드 컨텍스트로 사용한다. 기존처럼 커밋된 소스와 별도 설정 파일로 빌드하려면 `--git-build`를 추가한다.

## 처음 한 번

uv와 Python 3.11 이상(`uv python install 3.11`), 로컬 Docker Engine과 Buildx를 준비한다. Git 모드나 도구 저장소를 복제할 때는 Git도 필요하다. Windows에서는 Docker Desktop을 Linux 컨테이너 모드로 실행한다. OMP는 자연어 실행에만 필요하다.

```powershell
git clone https://github.com/kwangyeon1/g1-live-server-tool.git
cd g1-live-server-tool
docker info --format '{{.OSType}}'   # linux
docker buildx version
```

## 빌드 모드 선택

```powershell
$repo = 'C:\workspace\deploy2_daemon_bms\e-commerce-daemon'

# 기본: 현재 로컬 소스와 설정. Git 커밋이나 외부 설정 파일이 필요 없다.
$run = uv run --script build.py start --repo "$repo" | ConvertFrom-Json

# 레시피만 변경. COPY와 bind mount의 소스 기준은 여전히 $repo.
uv run --script build.py build --repo "$repo" -f .\Dockerfile

# 기존 방식: 커밋한 HEAD + 교체 설정. HTTPS Git URL도 이 모드에서 지원한다.
uv run --script build.py start --git-build --repo "$repo" --config-dir "D:\g1-config"
uv run --script build.py build --git-build --repo "https://github.com/kwangyeon1/g1server.git" --app-config "D:\settings\application.yml" --db-config "E:\private\DatabaseConfig.java"
```

- **로컬:** `--repo`는 로컬 디렉터리다. `-f/--file`을 생략하면 `<repo>/Dockerfile`, 없으면 도구에 동봉된 `Dockerfile`을 사용한다. `-f` 상대 경로는 명령을 실행한 폴더 기준이다. 파일을 복사해 덮어쓰지 않는다. 미커밋·미추적 파일도 Docker 컨텍스트에 들어갈 수 있다. 실행 전 소스 폴더의 `.dockerignore`로 `.git/`, `.gradle/`, `build/`, `artifacts/`, 개인 키·환경 파일 등 불필요한 입력을 제외한다. `.gitignore`는 Docker 제외 규칙이 아니다.
- **Git:** `git_build.py`가 로컬 HEAD 또는 HTTPS 원격 기본 브랜치의 커밋을 `git archive`로 묶고, 임시 컨텍스트에서 `Dockerfile.git`으로 빌드한다. `--config-dir` 또는 `--app-config`와 `--db-config`가 필요하다. `-f`는 로컬 모드 전용이다. 기존 명령의 설정을 조용히 무시하지 않도록, 로컬 모드에 Git 설정 옵션을 주면 오류로 안내한다.
- **출력 계약:** 동봉된 로컬 레시피는 JDK 11에서 소스 폴더의 `gradlew clean bootJar`를 실행한다. 다른 Dockerfile을 선택하면 최종 단계가 루트에 실행 가능한 JAR 하나를 내보내야 한다(예: `FROM scratch` 다음 `COPY --from=builder /work/build/libs/*.jar /`). 일반 서버 이미지를 `docker run`하는 모드가 아니다.
- 두 모드 모두 `build`는 JAR만 내보내고 `start`는 그 JAR를 Java 11 컨테이너로 한 번 실행한다. 앱 종류를 판별하거나 HTTP 응답을 기다리지 않는다.

## 확인·종료·다음 변경 반영

`start`는 빌드 결과와 `container`, Docker 상태 스냅샷 `state`, 실행 중일 때 할당된 `base_url`을 반환한다. `running`은 앱 준비나 작업 완료를 보장하지 않는다. 포트에 HTTP 서버가 없어도 시작한 컨테이너를 삭제하지 않는다.

CLI `start`가 출력한 JSON은 해당 실행의 `artifacts/<실행 ID>/start.txt`에도 UTF-8로 저장된다. `build.log`와 같은 폴더에 있으며 서버 콘솔 로그와는 별개다.

```powershell
$run.container
docker logs --tail 100 $run.container
uv run --script build.py api --container "$($run.container)" --path '/health?detail=1'
uv run --script build.py stop --container "$($run.container)"
```

이름은 CLI의 경우 `<repo폴더>-local-<UTC날짜시각>-<고유값>`, MCP는 `<repo폴더>-mcp-[세션ID-]<고유값>`이다. 같은 repo와 세션에서 재호출해도 별도 컨테이너가 생긴다. 로컬은 폴더명, HTTPS는 URL 마지막 경로에서 `.git`을 제거한 이름을 사용한다. 이름 조각은 소문자 영숫자와 하이픈으로 정리한다. repo 경로나 도구 폴더로 대상을 자동 선택하지 않는다. 매 호출의 반환 이름을 보관한다.

`api`는 선택한 컨테이너의 루프백 포트에 요청한 경로로 GET을 한 번 보내고 URL과 HTTP 상태만 반환한다. 404도 실제 응답으로 반환한다. 전체 외부 URL이나 리디렉션을 따라가지 않으며 연결 실패는 종료 사유가 아니다. 본문이 필요하면 `$run.base_url`에 경로를 붙여 브라우저나 curl로 직접 요청한다.

`stop`은 해당 이름에 `omp.g1server.managed=true` 라벨이 있는 컨테이너만 제거한다. 이전 버전 컨테이너는 이 라벨이 없으므로 `docker ps -a`에서 이름을 확인해 직접 관리한다. 기동 로그는 `docker logs <이름>`으로 확인하고 필요한 로그는 종료 전에 보관한다. 빌드 결과와 `build.log`는 `artifacts/`에 남는다.

`start`는 기본적으로 **서버 컨테이너 안에서 root(0:0)** 로 실행한다. 비루트로 실행하려면 기존 `start` 명령 끝에 `--not-root`를 붙인다(MCP `start_g1server`에서는 `"not_root": true`). 이 경우 로그·업로드 경로에 UID/GID 10001:10001의 쓰기 권한이 필요하다. 계정 변경은 다음 기동부터 적용되며 Gradle 빌드 계정은 바뀌지 않는다. 두 모드 모두 `--cap-drop=ALL`, `no-new-privileges`, JAR 읽기 전용 마운트를 유지한다. 컨테이너 안에서 만든 파일은 컨테이너 제거 시 사라진다.

## OMP / MCP

도구 폴더의 `.omp/mcp.json`으로 stdio 서버를 시작한다. 같은 폴더에서 예를 들어:

```powershell
omp -p "D:\work\g1server의 현재 폴더를 빌드하고 서버를 띄운 뒤 컨테이너 이름을 알려줘"
omp -p "컨테이너 <반환된 이름>의 /health 경로를 GET하고 HTTP 상태를 알려줘"
omp -p "컨테이너 <반환된 이름>만 종료해줘"
```

로컬 빌드 인수는 `{"repo":"D:/work/g1server"}`, Git 빌드는 `{"git_build":true,"repo":"D:/work/g1server","config_dir":"D:/g1-config"}`이다. MCP `start_g1server`의 선택 인수 `session_id`는 클라이언트가 제공하는 공개 가능한 식별 문자열이다. 생략하면 이름에서 세션 부분만 빠진다. `call_g1server_api`에는 `{"container":"<반환 이름>","path":"/health"}`, `stop_g1server`에는 `{"container":"<반환 이름>"}`를 보낸다.

## 로컬 환경과 자격증명

- Git 모드에서 `src/main/resources/application.yml`과 `src/main/java/org/yht/config/DatabaseConfig.java`는 사용자가 제공한 완성본으로 패키징한다. `install/`, 하네스 ZIP, `src/test`는 archive에서 제외한다. 기본 로컬 모드는 Git 제외 규칙이나 외부 설정 교체를 적용하지 않는다.
- 신뢰하고 검토한 소스·설정만 함께 사용한다. 저장소의 Gradle 코드와 실행 앱은 제공한 설정을 읽을 수 있다. 원격 기본 브랜치가 바뀌면 실행 코드도 바뀐다. 설정 파일을 Git에 넣거나 비밀 토큰을 URL·프롬프트에 넣지 않는다. BuildKit secret mount를 사용해도 **결과 JAR와 로컬 빌더 캐시·로그는 민감**할 수 있다.
- 개발 서비스(DB·Redis 등)는 컨테이너 안에서 접근 가능해야 한다. 호스트 PC의 서비스는 Docker Desktop에서 `host.docker.internal` 사용을 검토한다. 운영 연결·외부 전송은 사용자가 제공한 파일에서 비활성화한다.
- 기본 Spring 프로필은 `local`이다. 다른 개발 프로필이 필요하면 CLI/OMP 시작 전 Windows에서 `$env:G1_PROFILE='local'`, Linux에서 `export G1_PROFILE=local`의 값을 바꾼다. 수동 API 경로에 도입사가 필요하면 호출자가 경로에 포함한다.
