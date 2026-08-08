# EndNote Style Factory 1.0.0

저널의 투고 규정, 참고문헌 작성 지침, reference list 예시를 로컬 LLM으로 분석하여 다음 산출물을 만드는 로컬 웹 애플리케이션입니다.

- 근거 줄이 연결된 `JournalStyleSpec` JSON
- 규칙별 결정론적 검증 보고서
- reference type별 출력 미리보기
- EndNote Style Editor 입력값을 정리한 설계도 JSON
- 감사용 CSL 파일
- 기존 EndNote 스타일을 시드로 수정한 `.ens` 초안
- 설치된 EndNote가 직접 열어 다시 저장한 경우에만 승인되는 최종 `.ens`
- 위 파일을 묶은 `stylepack.zip`

## 핵심 원칙

이 프로그램은 LLM이 생성한 텍스트를 곧바로 `.ens`로 저장하지 않습니다.

1. **근거 기반 추출**: 모든 핵심 규칙은 원문 줄 번호, 인용문, confidence를 가져야 합니다.
2. **결정론적 검증**: JSON Schema, 필수 필드, 문장부호, 저자 표기, 제공 예시 재현성을 코드로 다시 검사합니다.
3. **시드 기반 바이너리 보존**: 공개 직렬화 사양이 확인되지 않은 `.ens` 컨테이너를 빈 파일부터 임의로 만들지 않습니다. 사용자가 보유한 유효한 `.ens`를 파싱한 뒤, 알려지지 않은 영역을 그대로 보존하면서 검증된 규칙만 수정합니다.
4. **EndNote 네이티브 승인**: `strict_native` 모드에서는 EndNote가 생성본을 실제로 열고 다시 저장하지 못하면 최종 성공으로 판정하지 않습니다.
5. **불확실성 차단**: 미해결 규칙, 근거 누락, 예시 불일치, 지원하지 않는 EndNote 필드·reference type이 있으면 엄격 모드에서 `.ens` 최종화를 차단합니다.

## 빠른 실행

### 1. Python 환경

Python 3.10 이상을 사용합니다.

```bash
python -m venv .venv
```

Windows:

```powershell
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[windows]"
```

macOS/Linux:

```bash
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
```

### 2. 웹 앱 실행

```bash
ensf serve
```

브라우저가 열리지 않으면 `http://127.0.0.1:8765`로 접속합니다. 기본값은 로컬 인터페이스에만 바인딩되며 외부 네트워크에 노출되지 않습니다.

### 3. 로컬 LLM

다음 중 하나를 사용할 수 있습니다.

- Ollama: 기본 주소 `http://127.0.0.1:11434`
- LM Studio 또는 llama.cpp의 OpenAI 호환 서버: 예시 주소 `http://127.0.0.1:1234`
- Mock: 회귀시험과 재현 가능한 데모에 사용

LLM은 규칙 후보를 구조화할 뿐입니다. 최종 판정은 검증기와 EndNote 네이티브 단계가 수행합니다. 기본 설정에서는 `localhost`, 사설 IP, link-local IP, Docker 단일 호스트명 등 로컬 주소만 허용합니다. 공개·원격 LLM 주소는 웹 화면에서 명시적으로 허용하거나 CLI의 `--allow-remote-endpoint`를 지정해야 하며, 이 경우 소스 텍스트가 외부로 전송될 수 있습니다.

## 웹 화면 사용 순서

1. 저널 규정을 URL로 입력하거나 텍스트·HTML·PDF·DOCX·TXT 파일을 업로드합니다.
2. 로컬 LLM 제공자, 주소, 모델을 선택하고 규칙을 추출합니다.
3. 생성된 JSON과 검증 지적사항을 검토합니다. 필요하면 JSON을 직접 고친 뒤 다시 검증합니다.
4. EndNote에 설치된 유사 스타일 중 하나를 `.ens` 시드로 업로드합니다.
5. 생성 모드를 선택합니다.
   - `strict_native`: EndNote의 열기·재저장까지 성공해야 최종 `.ens` 승인
   - `draft`: 내부 구조 및 의미 자가검증까지만 수행한 `.draft.ens` 생성
   - `blueprint_only`: `.ens` 없이 설계도·미리보기·검증 보고서만 생성
6. `stylepack.zip`, 검증 보고서, 설계도, 미리보기, `.ens`를 다운로드합니다.

## 명령행 예시

```bash
# 저널 규정 읽기
ensf ingest "https://journal.example.org/authors" -o source.json
ensf ingest saved-guidelines.pdf -o source.json

# 로컬 LLM 추출
ensf extract source.json \
  --provider ollama \
  --base-url http://127.0.0.1:11434 \
  --model qwen3:8b \
  -o journal-style-spec.json

# 엄격 검증과 미리보기
ensf validate journal-style-spec.json \
  --strict \
  --preview preview.html \
  -o validation.json

# 설치된 .ens 후보 탐색
ensf scan-seeds journal-style-spec.json

# 초안 생성
ensf compile journal-style-spec.json \
  --seed "Vancouver.ens" \
  --mode draft \
  -o output

# EndNote 네이티브 최종화
ensf compile journal-style-spec.json \
  --seed "Vancouver.ens" \
  --mode strict_native \
  -o output
```

## 입력 지원

- 공개 HTTP/HTTPS URL
- 붙여넣은 일반 텍스트
- HTML
- PDF의 텍스트 레이어
- DOCX 본문 및 표
- TXT/Markdown

URL 가져오기는 SSRF 방어를 적용하여 localhost, 사설 IP, link-local, 예약 주소, URL 내 인증정보를 차단합니다. URL 접근이 불필요한 경우 파일 또는 붙여넣기를 사용하면 핵심 파이프라인은 인터넷 없이 동작합니다.

## 출력 파일

| 파일 | 의미 |
|---|---|
| `*.style-spec.json` | 추출·수정된 전체 스타일 규칙 |
| `*.validation.json` | 오류, 차단 사유, 예시 재현 결과 |
| `*.endnote-blueprint.json` | EndNote Style Editor 패널별 설정값 |
| `*.preview.html` | 본문 인용 및 reference type별 출력 |
| `*.audit.csl` | 독립 검토용 CSL; EndNote 입력 파일은 아님 |
| `*.draft.ens` | EndNote 네이티브 검증 전 시드 기반 초안 |
| `*.ens` | EndNote 열기·재저장과 재파싱을 통과한 최종 파일 |
| `*.stylepack.zip` | 해당 실행의 전체 산출물 |

## 지원 범위

현재 직접 패치가 검증된 주요 항목은 다음과 같습니다.

- 본문 인용 템플릿
- numeric, author-date, note, label 모드 판별
- 다중 인용 구분자와 숫자 범위 축약 설정
- 참고문헌 Generic 및 주요 reference type 템플릿
- 저자·편집자 이름 순서, 이니셜, 구분자, `et al.`
- 참고문헌 번호 prefix
- 정렬 키
- hanging indent
- 제목 대소문자 옵션의 일부
- normal, bold, italic, bold italic, underline, superscript, subscript

저널명 약어 목록 선택과 문단 간격은 시드 설정을 보존하고 명시적 경고를 남깁니다. 현재 바이너리 패치의 지원 범위를 넘어서는 규칙은 EndNote 설계도에 보존되지만, 엄격 모드에서는 최종 `.ens` 생성을 차단합니다.

## 검증

```bash
python -m pytest
python scripts/verify_build.py
```

릴리스에는 다음이 포함됩니다.

- 107개 자동 회귀시험
- ZIP CRC 검사
- 전체 파일 SHA-256 manifest
- 샘플 규정에서 4개 reference type 예시를 문장부호까지 재현하는 E2E 시험
- 시드 바이너리의 byte-exact parse/serialize 시험
- 엄격 모드의 성공·차단·네이티브 우회 방지 경로 시험

실제 EndNote 프로그램을 사용한 최종 호환성은 EndNote가 설치된 Windows 또는 macOS에서 수행해야 합니다. 빌드 환경에 EndNote가 없으면 그 단계는 성공으로 기록되지 않습니다.

## 문서

- [한국어 빠른 사용 안내](docs/USAGE_KO.md)
- [아키텍처와 데이터 흐름](docs/ARCHITECTURE.md)
- [EndNote 네이티브 검증](docs/ENDNOTE_NATIVE_VERIFICATION.md)
- [보안 설계](docs/SECURITY.md)
- [알려진 제한](docs/KNOWN_LIMITATIONS.md)
- [스타일 스키마](docs/STYLE_SPEC.md)
- [근거 자료](docs/REFERENCES.md)

## 라이선스

AGPL-3.0-or-later. 역사적 EndNote 스타일 파서 연구에 사용한 Zotero 소스의 고지사항은 `THIRD_PARTY_NOTICES.md`와 `third_party/`에 포함되어 있습니다. EndNote와 Clarivate는 본 프로젝트와 별개의 상표 및 제품입니다.
