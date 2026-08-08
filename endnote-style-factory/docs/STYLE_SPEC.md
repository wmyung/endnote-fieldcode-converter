# JournalStyleSpec

`schemas/journal-style-spec.schema.json`이 규범적 스키마입니다.

## 상위 구조

```json
{
  "schema_version": "1.0",
  "metadata": {},
  "citation": {},
  "bibliography": {},
  "templates": [],
  "examples": [],
  "unresolved": [],
  "assumptions": [],
  "source_hashes": []
}
```

## TemplateSegment

EndNote 템플릿을 field/literal/line break의 순서로 표현합니다.

```json
{
  "kind": "field",
  "field": "Title",
  "prefix": "",
  "suffix": ". ",
  "font_style": "normal",
  "text_case": "sentence",
  "conditional": true,
  "provenance": {
    "confidence": 0.98,
    "evidence": [
      {
        "source_id": "source-1",
        "line_start": 42,
        "line_end": 42,
        "quote": "Article titles should be in sentence case.",
        "supports": "article title capitalization"
      }
    ],
    "inference": false
  }
}
```

점·쉼표·괄호는 가능한 한 인접 field의 prefix/suffix로 둡니다. 독립 literal punctuation은 필드 누락 시 남을 수 있어 validator가 경고합니다.

## 단체 저자 시험 레코드

예시 레코드에서 단체 저자는 다음처럼 표시할 수 있습니다.

```json
{
  "Author": [{"literal": "World Health Organization"}]
}
```

개인 저자는 다음 형식을 권장합니다.

```json
{
  "Author": [
    {"family": "Kim", "given": "Min J"},
    {"family": "Lee", "given": "Sara"}
  ]
}
```

## Provenance

- `confidence`: 규칙의 확실성
- `evidence`: 실제 원문 줄과 quote
- `inference=false`: 원문에 명시됨
- `inference=true`: 예시 또는 유사 규칙에서 추론
- `note`: 추가 설명

엄격 모드는 confidence가 0.70 미만이거나 confidence가 0보다 큰데 evidence가 없으면 오류로 처리합니다.

## 수동 override

`schemas/manual-mapping.schema.json`과 `examples/manual-mapping.example.json`을 사용합니다.

```bash
ensf apply-overrides journal-style-spec.json manual-mapping.json -o corrected.json
```

override는 RFC 6901 JSON Pointer로 이미 존재하는 값만 바꿀 수 있습니다. 원본 spec의 canonical SHA-256을 지정하면 잘못된 버전에 override를 적용하는 것을 차단할 수 있습니다.
