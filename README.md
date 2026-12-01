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
uv run --script build.py start --repo "$repo"

# 레시피만 변경. COPY와 bind mount의 소스 기준은 여전히 $repo.
uv run --script build.py build --repo "$repo" -f .\Dockerfile

# 기존 방식: 커밋한 HEAD + 교체 설정. HTTPS Git URL도 이 모드에서 지원한다.
uv run --script build.py start --git-build --repo "$repo" --config-dir "D:\g1-config"
uv run --script build.py build --git-build --repo "https://github.com/kwangyeon1/g1server.git" --app-config "D:\settings\application.yml" --db-config "E:\private\DatabaseConfig.java"
```

- **로컬:** `--repo`는 로컬 디렉터리다. `-f/--file`을 생략하면 `<repo>/Dockerfile`, 없으면 도구에 동봉된 `Dockerfile`을 사용한다. `-f` 상대 경로는 명령을 실행한 폴더 기준이다. 파일을 복사해 덮어쓰지 않는다. 미커밋·미추적 파일도 Docker 컨텍스트에 들어갈 수 있다. 실행 전 소스 폴더의 `.dockerignore`로 `.git/`, `.gradle/`, `build/`, `artifacts/`, 개인 키·환경 파일 등 불필요한 입력을 제외한다. `.gitignore`는 Docker 제외 규칙이 아니다.
- **Git:** `git_build.py`가 로컬 HEAD 또는 HTTPS 원격 기본 브랜치의 커밋을 `git archive`로 묶고, 임시 컨텍스트에서 `Dockerfile.git`으로 빌드한다. `--config-dir` 또는 `--app-config`와 `--db-config`가 필요하다. `-f`는 로컬 모드 전용이다. 기존 명령의 설정을 조용히 무시하지 않도록, 로컬 모드에 Git 설정 옵션을 주면 오류로 안내한다.
- **출력 계약:** 동봉된 로컬 레시피는 JDK 11에서 소스 폴더의 `gradlew clean bootJar`를 실행한다. 다른 Dockerfile을 선택하면 최종 단계가 루트에 실행 가능한 JAR 하나를 내보내야 한다(예: `FROM scratch` 다음 `COPY --from=builder /work/build/libs/*.jar /`). 일반 서버 이미지를 `docker run`하는 모드가 아니다.
- 두 모드 모두 `build`는 JAR만 내보내고 `start`는 같은 빌드 후 기존 JRE 컨테이너로 서버를 실행한다. `start`하려면 앱이 Java 11에서 실행 가능하고 `/{도입사}/security/getPublicKeys`를 제공해야 한다. 단순 데몬이라면 `build`만 사용한다.

## 확인·종료·다음 변경 반영

성공한 `start` 결과에는 `commit`(로컬 모드는 `null`, Git 모드는 실제 SHA), `jars`, `log`, `container`, `api.{url,status,body}`가 있다. `api.url`을 브라우저에서 열거나 PowerShell에서 `Invoke-RestMethod -Uri '<반환된 URL>'`로 호출한다. 서버는 로컬 호스트의 임의 포트에만 열린다. 해당 API의 HTTP 200은 다른 업무 API나 DB 조회의 성공을 보장하지 않는다.

```powershell
uv run --script build.py api   # 실행 중인 서버에 실제 GET, 재빌드 없음
uv run --script build.py stop  # 이 워크스페이스의 컨테이너만 종료·제거
```

한 도구 폴더에서 한 번에 한 서버를 관리한다. 기존 서버를 자동 교체하지 않는다. 변경을 반영하려면 `stop` 후 같은 입력으로 `start`한다. `api`, `stop`에는 입력 경로가 필요 없다. 결과물과 로그는 도구 폴더의 `artifacts/` 아래에 남는다.

`start`는 기본적으로 **서버 컨테이너 안에서 root(0:0)** 로 실행한다. 비루트로 실행하려면 기존 `start` 명령 끝에 `--not-root`를 붙인다(MCP `start_g1server`에서는 `"not_root": true`). 이 경우 로그·업로드 경로에 UID/GID 10001:10001의 쓰기 권한이 필요하다. 계정 변경은 다음 기동부터 적용되며 Gradle 빌드 계정은 바뀌지 않는다. 두 모드 모두 `--cap-drop=ALL`, `no-new-privileges`, JAR 읽기 전용 마운트를 유지한다. 컨테이너 안에서 만든 파일은 컨테이너 제거 시 사라진다.

## OMP / MCP

도구 폴더의 `.omp/mcp.json`으로 stdio 서버를 시작한다. 같은 폴더에서 예를 들어:

```powershell
omp -p "D:\work\g1server의 현재 작업 폴더를 빌드하고 로컬 서버를 띄워 공개키 API 결과를 알려줘"
omp -p "실행 중인 g1server의 공개키 API를 다시 호출해줘"
omp -p "이 워크스페이스의 g1server를 종료해줘"
```

두 MCP 도구 `start_g1server`, `build_g1server` 모두 로컬 모드는 `{"repo":"D:/work/g1server"}`, 레시피를 지정할 때는 `dockerfile`도 전달한다. 기존 Git 모드는 `{"git_build":true,"repo":"D:/work/g1server","config_dir":"D:/g1-config"}`이다. 개별 파일 지정은 `config_dir` 대신 `app_config`와 `db_config`를 함께 보낸다. `call_g1server_api`와 `stop_g1server`는 각각 `{}`를 받는다.

## 로컬 환경과 자격증명

- Git 모드에서 `src/main/resources/application.yml`과 `src/main/java/org/yht/config/DatabaseConfig.java`는 사용자가 제공한 완성본으로 패키징한다. `install/`, 하네스 ZIP, `src/test`는 archive에서 제외한다. 기본 로컬 모드는 Git 제외 규칙이나 외부 설정 교체를 적용하지 않는다.
- 신뢰하고 검토한 소스·설정만 함께 사용한다. 저장소의 Gradle 코드와 실행 앱은 제공한 설정을 읽을 수 있다. 원격 기본 브랜치가 바뀌면 실행 코드도 바뀐다. 설정 파일을 Git에 넣거나 비밀 토큰을 URL·프롬프트에 넣지 않는다. BuildKit secret mount를 사용해도 **결과 JAR와 로컬 빌더 캐시·로그는 민감**할 수 있다.
- 개발 서비스(DB·Redis 등)는 컨테이너 안에서 접근 가능해야 한다. 호스트 PC의 서비스는 Docker Desktop에서 `host.docker.internal` 사용을 검토한다. 운영 연결·외부 전송은 사용자가 제공한 파일에서 비활성화한다.
- 실제 설정이 기본 프로필 `local`·도입사 `YHTXX`와 다를 때만 CLI/OMP 시작 전에 같은 셸에서 `G1_PROFILE`, `G1_TENANT`를 지정한다. Windows: `$env:G1_PROFILE='local'`, `$env:G1_TENANT='YHTXX'`. Linux: `export G1_PROFILE=local G1_TENANT=YHTXX`.
