# 아키텍처와 데이터 흐름

## 목표

EndNote Style Factory는 확률적 LLM과 비공개 바이너리 컨테이너 사이에 결정론적 검증 계층을 둡니다. 핵심은 "LLM이 `.ens`를 생성한다"가 아니라 "LLM이 근거가 있는 규칙 후보를 만들고, 검증기와 EndNote가 승인한다"는 구조입니다.

## 구성 요소

### 1. Source Ingestor

- 공개 URL 가져오기
- HTML 본문·표 추출
- PDF 텍스트 레이어 추출
- DOCX 본문·표 추출
- TXT/Markdown 읽기
- 줄 번호 고정
- 원문 SHA-256 기록
- SSRF 및 파일 크기 제한

### 2. Relevance Selector

긴 투고 규정에서 reference, citation, author, DOI, volume, issue, pages, journal abbreviation 등 관련 문맥을 우선 선택합니다. 원래 줄 번호를 유지하므로 LLM이 반환한 evidence를 원문에 대조할 수 있습니다.

### 3. Local LLM Adapter

- Ollama `/api/chat`의 JSON Schema structured output
- OpenAI 호환 `/v1/chat/completions`
- structured output 미지원 서버의 JSON 프롬프트 fallback
- Mock adapter

LLM 응답은 `JournalStyleSpec` Pydantic 모델을 통과해야 합니다. 1회 repair 이후에도 스키마 오류가 있으면 추출을 실패 처리합니다.

### 4. Evidence Verifier

각 evidence에 대해 다음을 검사합니다.

- source ID 존재
- 줄 범위 유효
- quote가 실제 해당 줄에 포함
- source SHA-256 연결

문제가 있는 결과는 버리지 않고 `unresolved`에 기록하여 검증기에서 차단합니다.

### 5. Deterministic Renderer

동일한 규칙과 레코드는 항상 동일한 출력이 됩니다.

- 이름 순서와 이니셜
- 단체 저자
- `et al.`
- 조건부 prefix/suffix
- font style
- title case
- journal abbreviation 필드

### 6. Validator

- 스키마와 필수 템플릿
- citation mode의 필수 필드
- 낮은 confidence와 evidence 누락
- 독립 문장부호
- DOI 표기
- unresolved
- 예시와의 exact/유사도/문장부호 비교

엄격 모드에서는 blocker 또는 error가 하나라도 있으면 최종 컴파일을 차단합니다.

### 7. Blueprint/Preview/CSL

- EndNote Style Editor 패널별 JSON 설계도
- 브라우저 검토용 HTML
- 독립 감사용 CSL

CSL은 EndNote 입력 파일이 아니라 추출 규칙을 다른 도구로 검토하기 위한 부가 산출물입니다.

### 8. Seed-backed ENS Compiler

1. 시드의 32-byte header와 식별 서명을 확인합니다.
2. 알려진 TLV 유사 노드를 재귀 파싱합니다.
3. 원본 노드는 수정 전까지 원래 바이트를 그대로 직렬화합니다.
4. 수정이 필요한 template field, name option, sort option만 donor node를 복제하여 변경합니다.
5. 미해석 노드와 raw chunk는 바이트 단위로 보존합니다.
6. 전체 파일을 다시 파싱하여 byte structure를 검사합니다.
7. 스타일 제목, citation mode, citation template의 필드·prefix·suffix·서식 비트, reference type 집합, 각 bibliography template의 전체 바이너리 서명을 의미 수준에서 자가감사합니다.

빈 컨테이너에서 `.ens`를 합성하는 경로는 제공하지 않습니다.

### 9. Native Finalizer

Windows와 macOS에서 EndNote를 실행하고 생성본을 열어 Save를 호출합니다. 파일 수정 시각이 갱신되어야 하며, 저장 결과를 다시 파싱해야 합니다. 둘 중 하나라도 실패하면 strict mode는 final `.ens`를 만들지 않습니다.

### 10. Artifact Registry

웹 API는 임의 filesystem 경로를 다운로드 URL로 노출하지 않습니다. 서버가 명시적으로 등록한 파일만 process-local random token으로 다운로드할 수 있습니다. 정적 화면과 API 응답에는 CSP, same-origin resource policy, nosniff, frame 차단 등 보안 헤더를 적용하며 대화형 API 문서는 배포 모드에서 비활성화합니다.

## 데이터 흐름

```text
URL / text / file
        │
        ▼
SourceDocument + line numbers + SHA-256
        │
        ▼
Relevant evidence selection
        │
        ▼
Local LLM structured extraction
        │
        ▼
JournalStyleSpec
        │
        ├── evidence verification
        ├── deterministic rendering
        ├── example regression tests
        └── strict validation
                │
        ┌───────┴────────┐
        ▼                ▼
Blueprint/preview     Seed .ens
                         │
                         ▼
               lossless seed-backed patch
                         │
                         ▼
                  structural self-audit
                         │
                         ▼
              EndNote open + re-save + reparse
                         │
                         ▼
                 verified final .ens
```

## 신뢰 경계

- 저널 웹페이지: 외부 입력, 신뢰하지 않음
- Local LLM: 확률적 제안자, 신뢰하지 않음
- `JournalStyleSpec`: 스키마 통과 후에도 미검증
- 결정론적 validator: 규칙 일관성과 예시 재현성 검증
- seed `.ens`: EndNote에서 열리는 사용자 제공 파일이지만 파싱 전에는 신뢰하지 않음
- EndNote native save: 최종 호환성 확인 단계
