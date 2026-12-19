# 프론트엔드 Docker 배포 안내

Docker가 준비된 환경에서 저장소 최상위 폴더로 이동한 뒤 실행합니다. 이번 작업에서는 파일과 정적 검사만 준비했으며 이미지 빌드와 실행은 검증하지 않았습니다.

1. 이미지를 만듭니다.

```sh
docker build -t bigbrain-frontend .
```

2. 로컬에서 Mock 모드로 확인합니다. 브라우저에서 `http://localhost:8501`을 엽니다.

```sh
docker run --rm -p 8501:8501 bigbrain-frontend
```

3. API 모드는 아래 자리표시자를 실제 값으로 바꿔 실행합니다.

```sh
docker run --rm -p 8501:8501 -e DATA_MODE=api -e "API_BASE_URL=https://<백엔드 도메인>" -e "KAKAO_MAP_JS_KEY=<카카오 JavaScript 키>" bigbrain-frontend
```

API 모드는 HTTPS 주소에서만 로그인이 동작합니다(기존 보안 정책). 실제 값은 실행 환경이나 서버 env 파일로 전달하고 Git에 저장하지 마세요. 서버 env 파일을 사용하면 `-e` 옵션 대신 `--env-file <서버 env 파일 경로>`를 지정할 수 있습니다.

배포 전에 확인할 항목입니다.

- Kakao Developers의 JavaScript SDK 도메인에 실제 서비스의 HTTPS 도메인을 추가합니다.
- 서버에서는 8501을 외부에 열지 않고 Nginx의 443만 공개하도록 권장합니다. 같은 호스트의 Nginx를 사용한다면 위 실행 명령의 포트 옵션을 `-p 127.0.0.1:8501:8501`로 바꿉니다.
- Streamlit의 WebSocket 경로 `/_stcore/stream`도 프록시해야 합니다. XSRF·CORS 보호 설정은 유지합니다.
- `python:3.14-slim`은 Python 3.14 계열 태그입니다. 로컬 3.14.5와 패치 버전이 달라질 수 있으며 실제 Ubuntu 환경의 의존성 설치와 이미지 실행은 배포 전에 확인해야 합니다.

아래 Nginx 설정은 **참고 예시이며 팀 합의 전으로 확정되지 않았습니다.** 호스트에서 실행되는 Nginx의 HTTPS 서버 블록 안에 넣는 예시입니다. 인증서와 전체 서버 설정은 팀에서 별도로 결정합니다.

```nginx
location / {
    proxy_pass http://127.0.0.1:8501;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_read_timeout 86400;
}
```

이 예시의 HTTP 주소는 같은 호스트에 있는 프론트엔드 컨테이너 연결용입니다. 백엔드 API 주소는 HTTPS를 사용합니다. Compose 구성, Nginx 설정 파일, 서버 스크립트는 이번 작업에 포함하지 않았습니다.
