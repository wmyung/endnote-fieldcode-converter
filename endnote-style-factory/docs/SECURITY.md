# 보안 설계

## 로컬 우선

- 웹 서버 기본 바인딩: `127.0.0.1`
- LLM 기본 주소: localhost
- LLM 주소는 기본적으로 loopback, 사설/link-local IP, `.local`/`.home.arpa`, Docker 단일 호스트명만 허용
- 공개·원격 LLM은 명시적 `allow_remote_endpoint=true` 또는 `--allow-remote-endpoint`가 있어야 허용
- telemetry 없음
- Mock LLM은 inline JSON만 허용하며 로컬 파일 경로를 읽지 않음
- 원격 주소를 명시적으로 허용하지 않는 한 소스 텍스트를 공개 LLM으로 보내지 않음

LLM 주소 검사는 DNS 조회 없이 구문적으로 수행됩니다. 사내 FQDN처럼 구문만으로 사설임을 확인할 수 없는 주소는 원격 주소로 간주됩니다.

`--host 0.0.0.0`으로 바꾸면 네트워크에 노출될 수 있으므로 인증·TLS가 없는 기본 애플리케이션을 외부에 공개하면 안 됩니다.

## 브라우저 응답 보안

- Content Security Policy: self-origin 스크립트·연결만 허용
- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY` 및 `frame-ancestors 'none'`
- `Cross-Origin-Resource-Policy: same-origin`
- 카메라·마이크·위치 권한 차단
- 배포 앱의 Swagger/Redoc 대화형 문서 비활성화

## URL 가져오기

다음을 차단합니다.

- `file:`, `ftp:` 등 HTTP/HTTPS 이외 scheme
- localhost
- 사설 IP
- loopback, link-local, multicast, reserved, unspecified 주소
- URL 내 username/password
- redirect 후 비공개 주소
- 10 MB 초과 응답
- HTML/text 이외 Content-Type

DNS rebinding을 완전히 방지하려면 운영체제 수준의 egress 정책이 추가로 필요합니다. 민감 환경에서는 URL 기능을 사용하지 않고 저장 파일을 업로드하십시오.

## 파일 업로드

- 소스 파일 최대 10 MB
- 시드 `.ens` 최대 20 MB
- 확장자와 parser 확인
- 업로드 이름에서 디렉터리 구성요소 제거
- 서버 생성 workspace에 저장

## 다운로드

브라우저가 임의 경로를 지정하는 다운로드 API는 없습니다. 서버가 생성하거나 명시적으로 업로드 받은 파일만 random token으로 등록됩니다. token은 프로세스 메모리에만 있으며 프로세스가 종료되면 만료됩니다.

## LLM 프롬프트 주입

저널 웹페이지는 신뢰하지 않는 데이터로 취급합니다. 시스템 프롬프트는 웹페이지의 지시를 따르지 않고 참고문헌 규칙만 추출하도록 요구합니다. 그러나 LLM 자체는 보안 경계가 아니므로 다음 결정론적 검사를 반드시 통과해야 합니다.

- 스키마
- evidence line/quote
- confidence
- unresolved
- 예시 재현
- EndNote seed 구조
- EndNote native save

## API 키

OpenAI 호환 로컬 서버가 API 키를 요구할 때만 메모리에서 요청 헤더에 사용합니다. 프로그램은 키를 파일에 저장하지 않습니다. CLI에서는 `ENSF_LLM_API_KEY` 환경변수를 사용할 수 있습니다.

## 신고

보안 취약점을 발견하면 공개 배포 전에 재현 절차, 영향, 관련 버전을 분리하여 보고하십시오. 실제 저널 규정이나 원고의 민감정보를 재현 파일에 포함하지 마십시오.
