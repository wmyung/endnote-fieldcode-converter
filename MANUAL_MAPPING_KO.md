# EndNote 변환기 수동 매핑 지침

## 1. 수동 매핑이 필요한 경우

수동 매핑은 자동 추정이 위험한 경우에만 사용합니다.

- 인용 번호가 참고문헌 목록에 없음
- 동일 저자·연도 참고문헌이 둘 이상임
- 본문 표기가 비표준이라 자동 탐지되지 않음
- 참고문헌 항목이 불완전함
- 자동 탐지된 토큰이 실제 인용이 아님

가장 안전한 시작점은 `--analyze --strict`로 만든 JSON 보고서의 `manual_mapping_template`입니다. 이 템플릿에는 입력 DOCX의 SHA-256과 미해결 후보의 정확한 위치가 포함됩니다.

## 2. 최상위 구조

```json
{
  "version": 1,
  "document_sha256": "...",
  "reference_section": {
    "heading_paragraph_index": 42
  },
  "reference_overrides": {},
  "additional_references": [],
  "citation_mappings": []
}
```

### `document_sha256`

매핑이 생성된 원본 DOCX를 식별합니다. 값이 현재 입력 파일과 다르면 변환을 중단합니다.

### `reference_section.heading_paragraph_index`

자동으로 참고문헌 제목을 찾지 못한 경우 본문 `word/document.xml`에서 제목 문단의 0 기반 인덱스를 지정합니다.

### `reference_overrides`

문서에서 읽은 참고문헌 레코드의 값을 번호별로 덮어씁니다.

```json
{
  "2": {
    "title": "Corrected title",
    "doi": "10.1000/corrected.2",
    "pmid": "12345678"
  }
}
```

### `additional_references`

문서에 없거나 파싱되지 않은 레코드를 추가합니다.

### `citation_mappings`

자동 발견 후보를 매핑·제외하거나, 자동 탐지되지 않은 문자열 범위를 새 후보로 추가합니다.

## 3. 참고문헌 레코드 필드

지원 필드:

```text
num 또는 number 또는 citation_number
raw_text 또는 formatted
ref_type 또는 type
authors 또는 author
title
journal 또는 container-title 또는 secondary-title
book_title 또는 book-title
publisher
year 또는 issued.date-parts
year_suffix
volume
issue
pages 또는 page
doi 또는 DOI
pmid 또는 PMID
url 또는 URL
record_number 또는 id
```

저자는 문자열 배열이 가장 명확합니다.

```json
"authors": ["Smith J", "Doe A"]
```

CSL-JSON 형식도 허용됩니다.

```json
"author": [
  {"family": "Smith", "given": "John"},
  {"family": "Doe", "given": "Alice"}
]
```

## 4. 자동 후보를 번호에 연결

분석 보고서에 있는 `candidate_id`를 유지하고 `reference_numbers`만 채우는 방식이 가장 안전합니다.

```json
{
  "candidate_id": "cite-58df2101ea34a2",
  "part": "word/document.xml",
  "paragraph_index": 9,
  "start": 17,
  "end": 36,
  "text": "(Smith et al., 2020)",
  "reference_numbers": [4],
  "action": "map"
}
```

한 인용에 여러 문헌이 포함되면 표시 순서대로 입력합니다.

```json
"reference_numbers": [4, 7, 8]
```

## 5. 비표준 범위를 직접 추가

`part`, `paragraph_index`, `start`, `end`, `text`를 모두 지정합니다.

```json
{
  "part": "word/document.xml",
  "paragraph_index": 15,
  "start": 30,
  "end": 33,
  "text": "가-1",
  "style": "manual-range",
  "reference_numbers": [12],
  "action": "map"
}
```

위치는 각 문단의 "보이는 텍스트"를 기준으로 한 0 기반 문자 offset입니다. `end` 위치의 문자는 포함하지 않습니다. 지정한 범위가 복잡한 OOXML 요소와 겹치면 보존을 위해 strict 모드가 차단할 수 있습니다.

## 6. 후보 제외

실제 인용이 아닌 경우에만 사용합니다.

```json
{
  "candidate_id": "cite-...",
  "action": "ignore",
  "reason": "표 번호임"
}
```

`ignore`는 해당 토큰을 EndNote 필드로 만들지 않습니다. 잘못 제외하면 인용 누락이 생기므로 원문과 참고문헌을 대조한 뒤 사용해야 합니다.

## 7. 매핑 적용과 검증

```bash
python endnote_docx.py \
  -i manuscript.docx \
  -o manuscript_EndNote.docx \
  --mapping mapping.json \
  --strict \
  --report conversion-report.json
```

다음을 모두 확인합니다.

- `status == "converted"`
- `counts.unresolved == 0`
- `issues`에 `error`가 없음
- `validation.visible_text_and_character_properties_preserved == true`
- 각 `validation.field_parts[].valid == true`
- `staging_zip_test == "passed"`
- `staging_reopen == "passed"`

마지막으로 Word+EndNote 수용시험을 수행합니다.
