# EndNote Style Factory 1.0.0 빌드 및 회귀시험 검증 보고서

## 1. 판정

**배포 후보 판정: 통과, 단 EndNote 네이티브 호환성은 사용자 환경에서 최종 확인 필요**

이 보고서는 소스·웹 API·CLI·결정론적 렌더러·검증기·시드 기반 ENS 패처·배포 패키지의 재현 시험 결과를 기록합니다. Linux 빌드 환경에는 라이선스된 EndNote와 실제 로컬 LLM 서버가 없으므로, 해당 두 외부 프로그램이 필요한 단계는 별도 제한으로 명시합니다.

## 2. 검증 환경

| 항목 | 값 |
|---|---|
| 검증 일시 | 2026-08-08 12:35 KST |
| 운영체제 | Linux x86_64, kernel 6.18.35 |
| Python | 3.13.5 |
| Node.js | 22.16.0 |
| CPU | 5 logical CPUs |
| 메모리 | 6,368,813,056 bytes |
| FastAPI / Pydantic / httpx | 0.128.2 / 2.13.4 / 0.28.1 |
| lxml / pypdf / python-docx | 6.1.1 / 5.9.0 / 1.2.0 |

프로젝트가 선언하는 지원 범위는 Python 3.10 이상입니다. 이 빌드의 실제 회귀시험은 Python 3.13.5에서 수행했습니다.

## 3. 자동시험

| 시험 | 결과 |
|---|---:|
| pytest 수집 시험 | **107개** |
| pytest 실행 | **107 passed** |
| 코드 커버리지 | **74%** |
| 측정 statements | 2,848 |
| 미실행 statements | 732 |
| Python compileall | 통과 |
| JavaScript `node --check` | 통과 |
| JSON Schema·예시 JSON 파싱 | 통과 |

주요 회귀시험 범위는 다음과 같습니다.

- URL·텍스트·HTML·PDF·DOCX 입력과 크기 제한
- SSRF 차단, LLM 로컬 주소 강제, 원격 주소 명시적 허용
- Ollama JSON Schema 요청과 OpenAI 호환 structured-output 요청
- LLM 근거 줄·인용문 검증, 예시 근거 위조 탐지
- 저자·편집자·`et al.`·문장부호·조건부 affix 렌더링
- 4개 reference type 예시의 정규화 완전 일치
- ENS 서명 확인, byte-exact parse/serialize, 시드 기반 patch
- citation·reference template 전체 바이너리 의미 서명 자가감사
- 엄격 모드의 미지원 기능 차단과 draft 경고
- native verification 비활성화·환경변수 우회 차단
- native re-save 후 의미 변형 탐지
- 브라우저 XSS 이스케이프, sandbox preview, 보안 헤더
- 임의 filesystem 다운로드·시드 경로·Mock 파일 읽기 차단
- ZIP CRC와 산출물 SHA-256 일치

## 4. 샘플 E2E

`examples/example-guidelines.txt`와 `examples/example-style-spec.json`을 사용했습니다.

| 단계 | 결과 |
|---|---|
| 소스 입력 | 통과 |
| 구조화 spec 검증 | 통과, score 1.000 |
| reference 예시 비교 | **4/4 normalized exact** |
| HTML 미리보기 | 통과 |
| EndNote blueprint | 통과 |
| audit CSL | 통과 |
| synthetic seed draft patch | 통과 |
| strict 성공 경로 | 함수 주입 test double로 통과 |
| strict 실패·차단 경로 | 통과 |
| stylepack ZIP | 통과 |

엄격 성공 경로의 test double은 production 우회 플래그가 아니라 시험 시점의 함수 주입입니다. 배포 코드에는 `ENSF_NATIVE_FINALIZER`와 같은 성공 강제 환경변수가 없습니다.

## 5. 실제 로컬 서버 시험

Uvicorn을 `127.0.0.1`에 실행하여 HTTP를 직접 호출했습니다.

- `/api/health`: 200, version 1.0.0
- `/`: 200, CSP·nosniff·frame 차단 헤더 확인
- `/static/app.js`: 200, `innerHTML` 미사용 확인
- `/api/ingest`: 텍스트 입력 성공
- `/api/validate`: strict score 1.000
- `/api/preview`: HTML 생성 성공
- `/api/compile`: `blueprint_only` 성공
- `/api/artifacts/{token}`: stylepack 다운로드 성공, ZIP signature 확인

실행형 파이프라인 산출물은 6개였고 stylepack은 9,076 bytes였습니다. 크기는 실행별 metadata와 압축률에 따라 달라질 수 있습니다.

## 6. 성능 기준선

샘플 입력으로 각 연산을 100회 실행했습니다. 아래 값은 이 빌드 컨테이너의 평균이며, LLM 추론 시간은 포함하지 않습니다.

| 연산 | 평균 |
|---|---:|
| 텍스트 ingest | 0.041 ms |
| strict validation | 0.624 ms |
| preview render | 4.443 ms |
| synthetic ENS patch | 5.614 ms |

로컬 LLM 속도는 모델 크기, 양자화, CPU/GPU, context 길이에 좌우되므로 별도로 측정해야 합니다.

## 7. Wheel 검증

- 파일: `endnote_style_factory-1.0.0-py3-none-any.whl`
- 크기: 87,953 bytes
- SHA-256: `d3fb87309555909ed71e2bbff332c908b7e725e0905dbea30bf272ca1e52b6af`
- Wheel CRC: 통과
- 정적 웹 자산·Jinja template 포함 확인: 통과
- 별도 venv에 wheel 설치 후 `ensf version`·API import: 통과

별도 venv의 외부 의존성은 빌드 컨테이너의 검증된 site-packages를 참조했습니다. 완전한 무인터넷 신규 설치를 위한 dependency wheelhouse는 이 배포물에 포함하지 않습니다.

## 8. 검증하지 못한 외부 E2E

### 실제 EndNote GUI

빌드 컨테이너에 EndNote가 없으므로 Windows/macOS에서 실제 `.ens`를 열고 Style Editor가 다시 저장하는 E2E는 수행하지 못했습니다. 따라서 이 환경에서 실제 EndNote 호환성을 증명했다고 주장하지 않습니다.

대신 `strict_native`는 다음 조건을 모두 충족하지 못하면 최종 `.ens`를 배포하지 않습니다.

1. EndNote 실행 파일 또는 앱 탐색
2. 요청한 스타일 제목과 일치하는 Style Editor 창 확인
3. Save 후 파일 수정 관찰
4. 재파싱 성공
5. citation·bibliography template의 의미 서명 일치

### 실제 로컬 LLM 추론

Ollama, LM Studio, llama.cpp 서버와 모델이 빌드 컨테이너에 없었습니다. HTTP payload·structured-output 처리·fallback·오류 경로는 test double로 검증했고, 전체 추출 E2E는 deterministic Mock adapter로 검증했습니다. 실제 모델별 정확도는 제공한 reference 예시 회귀시험으로 판정해야 합니다.

### 실제 배포 EndNote seed

EndNote 설치본의 실제 `.ens` 시드를 이 Linux 환경에서 확보하지 못했습니다. 바이너리 parser/patcher 시험은 역사적 형식 연구에 근거한 synthetic seed로 수행했습니다. 실제 시드는 먼저 byte-exact round-trip을 통과해야 하며, 실패하면 프로그램이 수정하지 않습니다.

## 9. 최종 사용 판정

- `blueprint_only`: EndNote 없이 사용 가능
- `draft`: 구조 자가감사 산출물이며 실제 투고용 verified 파일이 아님
- `strict_native`: 사용자 Windows/macOS의 EndNote가 열고 다시 저장한 뒤 의미 재검증을 통과한 경우에만 최종 승인

따라서 이 릴리스는 **미검증 파일을 성공으로 위장하지 않는 fail-closed 배포 후보**입니다. 첫 실사용에서는 목표 저널의 실제 예시와 실제 EndNote 설치본으로 회귀시험을 추가해야 합니다.
