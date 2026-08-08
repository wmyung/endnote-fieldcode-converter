# 수동 매핑 사용 지침

자동 변환은 잘못된 참고문헌 연결보다 미해결 상태를 우선합니다. strict 모드가 차단되면 JSON 보고서의 `manual_mapping_template`을 복사하여 수동 매핑 파일로 사용합니다.

## 기본 구조

```json
{
  "version": 1,
  "reference_section": {},
  "reference_overrides": [],
  "citation_overrides": [],
  "global_text_mappings": {}
}
```

## 1. 참고문헌 레코드 추가 또는 수정

```json
{
  "reference_overrides": [
    {
      "id": "smith2020",
      "number": 1,
      "rec_number": 1001,
      "type": "journal_article",
      "authors": [
        {"family": "Smith", "given": "John"},
        {"family": "Doe", "given": "Ann"}
      ],
      "year": "2020",
      "title": "Example article title",
      "container_title": "Example Journal",
      "volume": "12",
      "issue": "3",
      "pages": "45-52",
      "doi": "10.1000/example",
      "pmid": "12345678",
      "url": "https://example.org/article",
      "raw_text": "Smith J, Doe A. Example article title..."
    }
  ]
}
```

`id`는 수동 인용 연결에 사용하는 고유 문자열입니다. `number`는 원고의 참고문헌 번호, `rec_number`는 EndNote traveling-library 내부 레코드 번호입니다. 중복되지 않는 정수를 사용합니다.

기존 문서 참고문헌과 `number`, `id`, DOI 중 하나가 일치하면 빈 필드를 보완합니다. 수동 레코드의 구조화 정보가 우선됩니다.

## 2. 특정 문단의 특정 인용 연결

```json
{
  "citation_overrides": [
    {
      "part": "word/document.xml",
      "paragraph_index": 12,
      "start": 48,
      "end": 61,
      "exact_text": "(Smith, 2020)",
      "reference_ids": ["smith2020"]
    }
  ]
}
```

- `part`: 보고서에 나온 Word story part 이름
- `paragraph_index`: 해당 part에서 0부터 시작하는 문단 번호
- `start`, `end`: 문단의 가시 텍스트 기준 0부터 시작하는 문자 범위
- `exact_text`: 범위가 가리키는 문자열을 재확인하기 위한 값
- `reference_ids`: 연결할 참고문헌 `id`, 번호 또는 `rec_number`

`start`와 `end` 대신 문자열과 출현 순서를 사용할 수도 있습니다.

```json
{
  "citation_overrides": [
    {
      "part": "word/document.xml",
      "paragraph_index": 12,
      "exact_text": "(Smith, 2020)",
      "occurrence": 2,
      "reference_ids": ["smith2020"]
    }
  ]
}
```

## 3. 같은 인용 문자열을 문서 전체에서 동일하게 연결

```json
{
  "global_text_mappings": {
    "(Smith, 2020)": ["smith2020"],
    "{Smith, 2020 #15}": ["smith2020"]
  }
}
```

같은 문자열이 문서에서 항상 같은 참고문헌을 뜻할 때만 사용합니다. 동일한 표기가 문맥에 따라 다른 문헌을 가리킬 수 있으면 문단별 `citation_overrides`를 사용합니다.

## 4. 하나의 인용에 여러 참고문헌 연결

```json
{
  "citation_overrides": [
    {
      "part": "word/document.xml",
      "paragraph_index": 20,
      "exact_text": "(Smith, 2020; Jones, 2021)",
      "reference_ids": ["smith2020", "jones2021"]
    }
  ]
}
```

`reference_ids` 배열의 순서는 인용 안의 표시 순서와 같아야 합니다.

## 5. 참고문헌 절 범위 직접 지정

```json
{
  "reference_section": {
    "heading_paragraph_index": 80,
    "start_paragraph_index": 81,
    "end_paragraph_index": 135
  }
}
```

다음 상황에서 사용합니다.

- 참고문헌 제목이 일반적인 제목이 아님
- 제목과 참고문헌 사이에 빈 문단이나 설명문이 있음
- 자동으로 다음 장 제목을 참고문헌 일부로 잘못 포함함

## 6. 보고서에서 매핑 파일 만들기

1. `--analyze-only` 또는 실패한 strict 실행의 JSON 보고서를 엽니다.
2. `manual_mapping_template` 전체를 새 파일에 복사합니다.
3. 각 `citation_overrides[].reference_ids`를 확정합니다.
4. 필요한 경우 `reference_overrides`에 누락된 서지정보를 추가합니다.
5. 다음 명령으로 다시 실행합니다.

```bash
python endnote_docx.py manuscript.docx --mapping mapping.json
```

## 7. 검증 규칙

수동 매핑을 사용해도 다음 항목은 자동 검증됩니다.

- 지정한 문단과 문자 범위가 실제 문서에 존재하는지
- `exact_text`가 해당 범위와 일치하는지
- 모든 `reference_ids`가 하나의 레코드로 확정되는지
- 인용 삽입 후 가시 텍스트와 문자별 run 서식이 동일한지
- 필드 구조와 Base64 EndNote XML이 유효한지

## 8. 주의할 점

- 자동 보고서의 문단 번호는 문서 편집 후 달라질 수 있습니다. 매핑 파일을 만든 뒤 원고 내용을 바꾸었다면 다시 분석합니다.
- 같은 번호가 두 참고문헌에 중복되면 `id`를 사용해 구분합니다.
- 디지털 서명된 DOCX는 변환하면 서명이 무효화됩니다. 서명되지 않은 작업 사본을 사용합니다.
- 인용 문자열이 content control의 안팎을 동시에 가로지르면 strict 모드가 안전을 위해 차단할 수 있습니다. Word에서 해당 인용을 하나의 일반 텍스트 범위로 정리한 뒤 다시 실행하는 것이 가장 보존적인 해결입니다.
