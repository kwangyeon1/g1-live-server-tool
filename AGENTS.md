빌드만 요청하면 `build_g1server`, 컨테이너 실행은 `start_g1server`를 한 번 호출한다. 기본은 로컬 `repo`, 커밋된 소스·HTTPS 또는 교체 설정은 `git_build: true`와 `config_dir` 또는 `app_config` + `db_config`를 전달한다. 빠진 필수 입력만 묻고 비밀이 든 URL은 사용하지 않는다. 클라이언트가 제공한 공개 가능한 세션 ID가 있으면 기동 인수 `session_id`로 전달한다. 임의로 추측하지 않는다.
`start_g1server`는 기본적으로 컨테이너 내부 root로 실행한다. 사용자가 비루트 또는 `--not-root`를 요청하면 `not_root: true`를 전달한다. 빌드·조회·종료에는 이 인수가 없다.
반환된 `container` 이름을 유지한다. 요청이 있을 때만 `call_g1server_api(container, path)`로 수동 GET하거나 `stop_g1server(container)`로 해당 컨테이너만 제거한다. repo나 최근 기동 순서로 대상을 추측하지 않는다. 기동 중 HTTP 호출·자동 재시도·재시작을 하지 않는다.
빌드 결과와 컨테이너 이름·Docker 상태, 수동 요청의 실제 HTTP 상태를 구분해 보고한다. 설정 내용·비밀번호·전체 로그를 채팅에 복사하지 않는다. 테스트, 운영 서버 호출, 호스트 Gradle 우회, 배포는 하지 않는다. 방법을 묻는 질문에는 실행하지 않는다.
