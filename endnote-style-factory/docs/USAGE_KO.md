# 한국어 빠른 사용 안내

## 1. 설치

### Windows

PowerShell에서 저장소 폴더로 이동한 뒤 실행합니다.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[windows]"
.\scripts\launch_windows.ps1
```

Windows의 `strict_native` 모드는 `pywinauto`가 필요하므로 `[windows]` extra를 설치합니다.

### macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
chmod +x scripts/launch_macos.command
./scripts/launch_macos.command
```

처음 엄격 모드를 사용할 때 macOS가 터미널 또는 Python의 손쉬운 사용 권한을 요구할 수 있습니다. "시스템 설정 > 개인정보 보호 및 보안 > 손쉬운 사용"에서 실행 프로그램을 허용해야 EndNote의 저장 메뉴를 호출할 수 있습니다.

## 2. 로컬 LLM 준비

### Ollama

1. Ollama를 실행합니다.
2. 사용할 instruction model을 내려받습니다.
3. 웹 화면에서 제공자를 "Ollama"로 두고 모델 목록을 확인합니다.

서버 주소 기본값은 `http://127.0.0.1:11434`입니다.

### LM Studio 또는 llama.cpp

1. OpenAI 호환 로컬 서버를 시작합니다.
2. 웹 화면에서 제공자를 "OpenAI 호환 서버"로 선택합니다.
3. 서버 주소와 로드한 모델 ID를 입력합니다.

구조화 출력이 지원되지 않는 로컬 서버는 스키마가 포함된 프롬프트 방식으로 한 번 재시도합니다. 그 결과도 JSON Schema를 통과하지 못하면 추출을 중단합니다.

기본값은 localhost, 사설 IP, link-local IP, `.local`/`.home.arpa`, Docker 단일 호스트명만 허용합니다. 공개·원격 주소는 고급 설정의 확인란을 직접 선택해야 합니다. CLI에서는 `--allow-remote-endpoint`를 사용합니다. 이 선택을 켜면 입력한 저널 규정과 참고문헌 예시가 해당 서버로 전송될 수 있습니다.

## 3. 규정 입력

권장 순서는 다음과 같습니다.

1. 저널의 최신 투고 규정 페이지를 입력합니다.
2. 같은 페이지에 reference 예시가 부족하면 실제 해당 저널의 올바른 reference list 예시를 추가로 붙여넣습니다.
3. 최소한 journal article, book, book chapter, web page 중 저널이 사용하는 유형의 예시를 제공합니다.
4. 저자 수가 많은 예시, DOI가 없는 예시, issue가 없는 예시도 있으면 조건부 문장부호를 더 정확히 판별할 수 있습니다.

URL 가져오기는 인터넷 연결이 필요합니다. 이미 저장한 HTML, PDF, DOCX 또는 텍스트를 사용하면 추출과 검증 단계는 인터넷 없이 실행됩니다.

## 4. 규칙 추출 결과 읽기

`JournalStyleSpec`의 각 규칙에는 다음이 포함됩니다.

- `confidence`: 0.0~1.0
- `evidence`: 원문 줄 번호와 실제 인용문
- `inference`: 명시 규칙이 아니라 예시에서 추론했는지 여부
- `unresolved`: 확정하지 못한 항목
- `assumptions`: 적용한 보수적 가정

엄격 검증은 confidence 0.70 미만, evidence 누락, 잘못된 줄 번호, 원문에 없는 인용문, 미해결 규칙을 오류 또는 차단 사유로 처리합니다.

## 5. 검증 보고서

다음 판정이 모두 통과해야 합니다.

1. JSON Schema 유효성
2. Generic 참고문헌 템플릿 존재
3. citation mode와 필수 필드의 일치
4. 숫자 인용의 Bibliography Number 존재
5. author-date 인용의 Author와 Year 존재
6. 조건부 필드 문장부호 검사
7. 제공 예시의 렌더링 유사도와 문장부호 일치
8. 미해결 항목 없음
9. 근거와 confidence 기준 충족

예시가 없으면 검증기는 경고를 남깁니다. 스타일을 실제 투고에 사용하기 전에는 적어도 3~5개의 reference 예시로 회귀시험하는 것이 안전합니다.

## 6. 시드 스타일 선택

`.ens`는 빈 파일에서 새로 만들지 않고 기존 유효 스타일을 시드로 사용합니다.

좋은 시드는 다음 조건을 만족합니다.

- 목표 저널과 같은 citation mode
- 필요한 reference type 템플릿이 이미 많음
- 이름 형식과 번호 형식이 유사함
- 현재 사용 중인 EndNote 버전에서 정상적으로 열림

CLI의 다음 명령은 설치된 스타일 폴더를 검색하고 후보를 점수화합니다.

```bash
ensf scan-seeds journal-style-spec.json
```

웹 화면에서는 사용자가 선택한 `.ens`를 업로드할 때 서명, citation mode, reference type, byte-exact round-trip을 검사합니다.

## 7. 생성 모드

### `blueprint_only`

`.ens`는 만들지 않습니다. 추출 규칙, 검증 보고서, HTML 미리보기, EndNote Style Editor 설계도, 감사용 CSL만 생성합니다. EndNote 없이도 사용할 수 있습니다.

### `draft`

시드의 미해석 바이트를 보존하여 `.draft.ens`를 만들고 다시 파싱합니다. citation mode, citation 필드, reference type 집합이 요청과 일치하는지 자가감사합니다. EndNote가 실제로 열었다는 보장은 없으므로 "verified"로 표시하지 않습니다.

### `strict_native`

`draft`의 모든 검사를 통과한 뒤 설치된 EndNote로 파일을 열고 저장을 호출합니다. 파일 수정이 관찰되고, 저장된 파일을 다시 파싱했을 때 내부 구조가 유효해야 최종 `.ens`로 이름을 바꾸고 verified 상태로 배포합니다.

EndNote가 없거나 자동화 권한이 없거나 저장이 확인되지 않으면 최종 파일을 승인하지 않고 `.draft.ens`와 차단 보고서를 제공합니다.

## 8. 결과 점검

최종 `.ens`를 받은 뒤 실제 논문에서 다음을 시험합니다.

1. 저자 1명, 2명, 6명, 7명 이상
2. DOI 있음/없음
3. issue 있음/없음
4. 페이지 있음/없음 또는 article number
5. 같은 저자·같은 연도
6. 연속 및 비연속 다중 인용
7. journal article, book, chapter, web page
8. 영문 저자, 단체 저자, 한글 저자
9. 참고문헌 정렬과 들여쓰기
10. 저널 약어 목록

시험 결과가 지침 예시와 다르면 JSON을 수정하고 다시 검증·생성합니다. `examples/manual-mapping.example.json`처럼 해시가 연결된 수동 override를 사용할 수도 있습니다.

## 9. 문제 해결

### "No EndNote seed style was supplied"

`draft` 또는 `strict_native`에는 유효한 `.ens` 시드가 필요합니다. 설계도만 필요하면 `blueprint_only`를 사용합니다.

### "Seed style could not be losslessly round-tripped"

현재 파서가 해당 `.ens` 버전 또는 내부 구조를 안전하게 보존하지 못한다는 뜻입니다. 다른 최신 시드를 사용하십시오. 이 경우 프로그램은 파일을 수정하지 않습니다.

### "ENDNOTE_NATIVE_VERIFICATION_FAILED"

EndNote 미설치, 실행 파일 탐색 실패, Windows UI 자동화 문제, macOS 손쉬운 사용 권한 부족, Save 후 파일 수정 미관찰 중 하나입니다. 차단 보고서의 `details`를 확인하십시오.

### 예시가 거의 맞지만 punctuation mismatch

점, 쉼표, 괄호를 독립 literal segment로 두지 말고 해당 필드의 `prefix` 또는 `suffix`에 연결하십시오. 그래야 필드가 비어 있을 때 문장부호도 함께 사라집니다.
