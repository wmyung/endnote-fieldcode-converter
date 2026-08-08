# Hardened 2.0 변경 기록

## 2.0.2-hardened — 2026-08-08

- 하이퍼링크·추적 변경 등 서로 다른 인라인 wrapper에 연속된 위첨자 인용을 하나의 숫자로 합치지 않고 각각 변환
- 해당 wrapper 경계 회귀시험 추가

## 2.0.1-hardened — 2026-08-08

### 실제 원고 회귀 및 인용 오탐 방지

- 참고문헌 제목 뒤의 표·도형·부록 문단을 참고문헌으로 삼키지 않도록 직접 형제 문단과 연속 번호 범위로 제한
- 초록/서론 이전의 저자 소속 위첨자를 인용으로 오인하지 않도록 본문 시작점 탐지 추가
- 소수·신뢰구간·의학 코드 등 숫자 조각을 일반 숫자 인용으로 오인하지 않도록 보호 규칙 추가
- `--citation-style` 선택과 Lancet 계열 위첨자 전용 모드 추가
- 하이퍼링크·content control·revision 등 서로 다른 XML 컨테이너를 가로지르는 인용만 안전하게 차단

### OOXML 및 패키지 안전성

- `w:fldData`를 중첩 `ADDIN EN.CITE.DATA` 시작 필드에 한 번만 저장하고 바깥 `EN.CITE`와의 연결을 검증
- `DOCTYPE`/외부 엔터티를 거부하는 XML 파서 적용
- ZIP 경로 탈출, 중복 member, 암호화, 과도한 압축률·member 크기·전체 해제 크기 차단
- 실제로 변경된 Word part만 재직렬화해 머리글·각주·미주 등 비수정 member의 바이트를 보존
- 실제 29쪽 추적변경 원고에서 참고문헌 23개와 본문 인용 24개를 strict 모드로 변환하고 페이지 수와 레이아웃을 검증

## 2.0.0-hardened — 2026-08-08

### 보존형 OOXML 편집

- 문단 전체 재작성 대신 인용 범위의 시작·끝 run만 분할하도록 변경
- 기존 텍스트 run과 속성을 필드 결과 영역 안에 유지
- 한 문단의 여러 인용을 오른쪽에서 왼쪽으로 처리해 offset 변형 방지
- 하이퍼링크, 북마크, 표 셀, content control 등 주변 구조를 가능한 한 유지
- 수정하지 않은 DOCX ZIP member의 바이트 해시 보존 검증 추가

### 인용 및 참고문헌 지원 확대

- 대괄호·소괄호 숫자형, 범위형, 실제 위첨자형, 저자-연도형, 서술형, EndNote temporary citation 지원
- 전각 구두점과 Unicode dash 정규화
- 본문 외 Word story part 처리
- RIS, ENW, BibTeX, JSON, CSL-JSON 메타데이터 입력 지원
- DOI, PMID, 제목, 저자·연도 기반의 보수적 메타데이터 결합

### EndNote 필드

- `ADDIN EN.CITE`와 중첩 `ADDIN EN.CITE.DATA` 생성
- `w:fldData`에 Base64 EndNote XML과 traveling-library 레코드 삽입
- 안전한 참고문헌 범위에 `ADDIN EN.REFLIST` 삽입
- 기존 EndNote 필드의 중복 변환 방지

### 결정적 fallback

- JSON 분석 보고서와 `manual_mapping_template` 생성
- 미해결 자동 후보의 명시적 번호 매핑
- 누락 참고문헌 추가 및 기존 레코드 덮어쓰기
- 자동 탐지되지 않은 비표준 인용의 정확한 문자 범위 지정
- 인용이 아닌 후보의 명시적 제외
- 매핑 파일의 입력 DOCX SHA-256 검증

### 안전성 및 검증

- strict 모드에서 미해결·손상 위험이 있으면 출력 차단
- 필드 begin/separate/end stack 검증
- `w:fldData` Base64 및 XML 디코딩 검증
- 변환 전후 보이는 텍스트와 문자별 run 속성 비교
- staging DOCX ZIP 검사, XML 재파싱, 재개봉 후 재검증
- 원자적 최종 교체와 in-place 백업
- 손상·암호화·디지털 서명 패키지 차단
- 재변환 시 필드 중첩이 생기지 않는 idempotence 시험 추가
