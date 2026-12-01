`g1build`에서 빌드만 요청하면 `build_g1server`, 기동 및 첫 API 호출은 `start_g1server`를 한 번 호출한다. 기본은 사용자가 지정한 로컬 `repo` 폴더를 컨텍스트로 사용하며 선택적 `dockerfile`은 `-f`와 같다. 커밋된 소스·HTTPS Git 주소 또는 교체 설정을 요청하면 `git_build: true`와 `config_dir` 또는 `app_config` + `db_config`를 전달한다. 빠진 필수 입력만 묻고 파일을 검색하거나 자격증명을 담은 URL을 사용하지 않는다.
`start_g1server`는 기본적으로 컨테이너 내부 root로 실행한다. 사용자가 비루트 또는 `--not-root`를 요청하면 `not_root: true`를 전달한다. 빌드·조회·종료에는 이 인수가 없다.
실행 중인 서버의 API 재호출은 `call_g1server_api({})`, 종료는 `stop_g1server({})`이다. 다른 저장소나 변경 사항을 적용하려고 기존 서버를 임의로 종료하지 않는다.
도구 결과의 커밋, JAR 경로, 로컬 URL, 공개키 API 응답 또는 오류와 로그 경로만 보고한다. 설정 내용·비밀번호·전체 로그를 읽거나 채팅에 복사하지 않는다. 테스트, 운영 서버 호출, 호스트 Gradle 우회, 배포는 하지 않는다. 방법을 묻는 질문에는 실행하지 않는다.
