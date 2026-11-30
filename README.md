# g1server JAR 간편 실행

**소스 한 곳과 설정 위치만 지정한다.** 직접 복제하거나, 작업 폴더를 연결하거나, 설정 파일을 ZIP 안으로 복사할 필요가 없다.

## 처음 한 번

Git, uv와 Python 3.11 이상(`uv python install 3.11`), 로컬 Docker Engine과 Buildx를 준비한다. Windows에서는 Docker Desktop을 Linux 컨테이너 모드로 실행한다. OMP는 자연어 실행에만 필요하다. ZIP을 풀고 **`build.py`가 있는 `g1-build/` 폴더**에서 명령을 실행한다.

```powershell
Expand-Archive .\g1-build.zip -DestinationPath .
cd .\g1-build
docker info --format '{{.OSType}}'   # linux
docker buildx version
```

## 시작: A·B·C 중 한 줄만

| 옵션 | 사용자 입력 |
|---|---|
| `--repo` | 신뢰하는 HTTPS Git 주소 또는 기존 로컬 Git 작업 폴더의 루트 |
| `--config-dir` | 개발용 `application.yml`, `DatabaseConfig.java` 두 파일이 들어 있는 폴더 |
| `--app-config`와 `--db-config` | 파일이 서로 다른 곳에 있다면 `--config-dir` 대신 두 파일을 각각 지정 |

```powershell
# A. IDE로 작업 중인 로컬 저장소 + 설정 폴더
uv run --script build.py start --repo "D:\work\g1server" --config-dir "D:\g1-config"

# B. 원격 기본 브랜치 + 설정 폴더
uv run --script build.py start --repo "https://github.com/kwangyeon1/g1server.git" --config-dir "D:\g1-config"

# C. 파일 위치가 서로 다른 경우
uv run --script build.py start --repo "D:\work\g1server" --app-config "D:\settings\application.yml" --db-config "E:\private\DatabaseConfig.java"
```

Linux 예시: `uv run --script build.py start --repo "$HOME/work/g1server" --config-dir "$HOME/g1-config"`. 경로에 공백이 있으면 따옴표로 감싼다. JAR만 만들 때는 같은 명령의 `start`를 `build`로 바꾼다. `start` 자체가 빌드를 포함한다.

로컬 저장소는 **커밋된 현재 HEAD**만 사용한다. 푸시할 필요가 없으며, 미커밋·스테이징만 한 파일은 포함하지 않는다. HTTPS 주소는 호출 시점에 원격 기본 브랜치를 받아 사용한다. 원래 작업 폴더에 pull하거나 브랜치를 바꾸지 않는다. 정확한 빌드 커밋은 결과의 `commit`으로 확인한다.

## 확인·종료·다음 변경 반영

성공한 `start` 결과에는 `commit`, `jars`, `log`, `container`, `api.{url,status,body}`가 있다. `api.url`을 브라우저에서 열거나 PowerShell에서 `Invoke-RestMethod -Uri '<반환된 URL>'`로 호출한다. 서버는 로컬 호스트의 임의 포트에만 열린다. `GET /{도입사}/security/getPublicKeys`의 HTTP 200과 두 공개키 필드는 확인할 수 있지만 다른 업무 API나 DB 조회의 성공을 보장하지는 않는다.

```powershell
uv run --script build.py api   # 실행 중인 서버에 실제 GET, 재빌드 없음
uv run --script build.py stop  # 이 워크스페이스의 컨테이너만 종료·제거
```

한 `g1-build/`에서 한 번에 한 서버를 관리한다. 실행 중인 서버를 자동 교체하지 않는다. 소스 커밋이나 설정 파일이 바뀌면 `stop` 후 같은 입력으로 `start`한다. `api`, `stop`에는 입력 경로가 필요 없다. 결과물과 로그는 `g1-build/artifacts/` 아래에 남는다.

`start`는 기본적으로 **서버 컨테이너 안에서 root(0:0)** 로 실행한다. 비루트로 실행하려면 기존 `start` 명령 끝에 `--not-root`를 붙인다(MCP `start_g1server`에서는 `"not_root": true`). 이 경우 로그·업로드 경로에 UID/GID 10001:10001의 쓰기 권한이 필요하다. 계정 변경은 다음 기동부터 적용되며 Gradle 빌드 계정은 바뀌지 않는다. 두 모드 모두 `--cap-drop=ALL`, `no-new-privileges`, JAR 읽기 전용 마운트를 유지한다. 컨테이너 안에서 만든 파일은 컨테이너 제거 시 사라진다.

## OMP / MCP

ZIP에 들어 있는 `.omp/mcp.json`으로 stdio 서버를 시작한다. 같은 `g1-build/`에서 예를 들어:

```powershell
omp -p "D:\work\g1server를 D:\g1-config 설정으로 빌드하고 로컬 서버를 띄워 공개키 API 결과를 알려줘"
omp -p "실행 중인 g1server의 공개키 API를 다시 호출해줘"
omp -p "이 워크스페이스의 g1server를 종료해줘"
```

`start_g1server`와 `build_g1server`의 MCP 인수 예: `{"repo":"D:/work/g1server","config_dir":"D:/g1-config"}`. 개별 파일 지정은 `config_dir` 대신 `app_config`와 `db_config`를 함께 보낸다. `call_g1server_api`와 `stop_g1server`는 각각 `{}`를 받는다.

## 로컬 환경과 자격증명

- 소스의 `src/main/resources/application.yml`과 `src/main/java/org/yht/config/DatabaseConfig.java`는 사용자가 고른 **완성본**으로 패키징한다. `install/`, 하네스 ZIP, `src/test`는 제외하며 JDK 11에서 `clean bootJar`만 실행한다.
- 신뢰하고 검토한 소스·설정만 함께 사용한다. 저장소의 Gradle 코드와 실행 앱은 제공한 설정을 읽을 수 있다. 원격 기본 브랜치가 바뀌면 실행 코드도 바뀐다. 설정 파일을 Git에 넣거나 비밀 토큰을 URL·프롬프트에 넣지 않는다. BuildKit secret mount를 사용해도 **결과 JAR와 로컬 빌더 캐시·로그는 민감**할 수 있다.
- 개발 서비스(DB·Redis 등)는 컨테이너 안에서 접근 가능해야 한다. 호스트 PC의 서비스는 Docker Desktop에서 `host.docker.internal` 사용을 검토한다. 운영 연결·외부 전송은 사용자가 제공한 파일에서 비활성화한다.
- 실제 설정이 기본 프로필 `local`·도입사 `YHTXX`와 다를 때만 CLI/OMP 시작 전에 같은 셸에서 `G1_PROFILE`, `G1_TENANT`를 지정한다. Windows: `$env:G1_PROFILE='local'`, `$env:G1_TENANT='YHTXX'`. Linux: `export G1_PROFILE=local G1_TENANT=YHTXX`.
