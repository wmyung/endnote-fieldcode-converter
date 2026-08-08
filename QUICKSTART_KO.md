# EndNote 필드 코드 변환기 빠른 사용 안내

## 1. 목적

이 도구는 참고문헌이 들어 있는 `.docx` 원고의 일반 텍스트 인용을 EndNote 호환 Word 필드로 변환합니다. 문단 전체를 다시 작성하지 않고 인용 문자열 범위만 필드로 감싸며, 자동 판단이 불가능한 경우에는 JSON 수동 매핑으로 확정합니다.

기본 원칙은 다음과 같습니다.

1. 먼저 분석한다.
2. 미해결 항목이 없을 때만 `--strict`로 변환한다.
3. 모호한 인용은 임의로 연결하지 않고 수동 매핑한다.
4. 원본 파일은 직접 덮어쓰지 않는다.
5. 마지막에는 Microsoft Word와 EndNote CWYW에서 수동 수용시험을 한다.

## 2. 설치

압축을 해제한 저장소의 최상위 폴더에서 실행합니다.

```bash
python -m pip install -r requirements-hardened.txt
```

도움말 확인:

```bash
python endnote_docx.py --help
```

## 3. 가장 안전한 표준 절차

### 단계 1. 분석 보고서 생성

```bash
python endnote_docx.py \
  -i manuscript.docx \
  --analyze \
  --strict \
  --report manuscript.endnote-analysis.json
```

분석 결과의 핵심 항목:

- `status`: `analyzed`, `blocked`, `converted`, `failed` 중 하나
- `counts.references`: 발견한 참고문헌 수
- `counts.references_parsed`: 구조화한 참고문헌 수
- `counts.citation_candidates`: 인용 후보 수
- `counts.unresolved`: 자동으로 확정하지 못한 인용 수
- `issues`: 경고와 차단 원인
- `manual_mapping_template`: 미해결 항목을 수정할 수 있는 재사용 템플릿

`--strict --analyze`에서 종료 코드가 `1`이어도 분석 자체가 실패했다는 뜻은 아닙니다. 미해결 또는 안전하지 않은 항목이 보고서에 남았다는 뜻입니다.

### 단계 2. 바로 변환 가능한 문서 변환

```bash
python endnote_docx.py \
  -i manuscript.docx \
  -o manuscript_EndNote.docx \
  --strict \
  --report manuscript.endnote-report.json
```

성공 조건:

- `status`가 `converted`
- `counts.unresolved`가 `0`
- `validation.visible_text_and_character_properties_preserved`가 `true`
- 모든 `validation.field_parts[].valid`가 `true`
- `validation.staging_zip_test`와 `validation.staging_reopen`이 `passed`

### 단계 3. Word와 EndNote에서 최종 확인

`WORD_ENDNOTE_ACCEPTANCE_CHECKLIST_KO.md`의 절차에 따라 다음을 확인합니다.

- 문서가 복구 경고 없이 열리는지
- 인용이 EndNote 필드로 인식되는지
- "Update Citations and Bibliography"가 정상 작동하는지
- 인용 하나를 편집하고 다시 업데이트할 수 있는지
- 표, 머리글, 각주, 하이퍼링크, 북마크, 위첨자 서식이 유지되는지

## 4. 외부 서지정보 추가

참고문헌 문자열만으로 서지정보가 부족한 경우 RIS, ENW, BibTeX, JSON 또는 CSL-JSON을 함께 입력할 수 있습니다.

```bash
python endnote_docx.py \
  -i manuscript.docx \
  -o manuscript_EndNote.docx \
  --metadata endnote_export.ris \
  --metadata supplemental.bib \
  --strict
```

`--metadata`는 여러 번 사용할 수 있습니다. DOI 또는 PMID가 일치하면 우선 결합하며, 그 외에는 제목과 저자·연도를 보수적으로 비교합니다. 유사한 후보가 여러 개이면 자동 결합하지 않고 보고합니다.

## 5. 미해결 인용을 수동으로 확정하는 방법

### 5.1 자동으로 발견되었지만 참고문헌 번호를 확정하지 못한 경우

분석 보고서의 `manual_mapping_template.citation_mappings`에는 대략 다음과 같은 항목이 생성됩니다.

```json
{
  "candidate_id": "cite-...",
  "part": "word/document.xml",
  "paragraph_index": 12,
  "start": 37,
  "end": 41,
  "text": "[99]",
  "style": "numeric-bracket",
  "reference_numbers": [],
  "action": "map",
  "reason": "..."
}
```

실제 연결할 번호를 입력합니다.

```json
"reference_numbers": [99]
```

참고문헌 99가 문서에 없다면 `additional_references`에 추가합니다.

```json
{
  "num": 99,
  "authors": ["Kim H", "Lee S"],
  "title": "Example article title",
  "journal": "Example Journal",
  "year": "2024",
  "volume": "12",
  "issue": "3",
  "pages": "101-110",
  "doi": "10.1000/example.99",
  "pmid": "12345678"
}
```

### 5.2 자동 탐지되지 않은 비표준 인용을 직접 지정하는 경우

문단의 보이는 텍스트에서 0부터 시작하는 문자 위치를 사용합니다.

```json
{
  "part": "word/document.xml",
  "paragraph_index": 7,
  "start": 24,
  "end": 27,
  "text": "XYZ",
  "style": "manual-range",
  "reference_numbers": [1],
  "action": "map"
}
```

`text`는 지정한 `start:end` 범위의 실제 문자열과 정확히 같아야 합니다. 다르면 strict 모드가 변환을 차단합니다.

### 5.3 인용이 아닌 토큰을 제외하는 경우

자동 탐지된 항목이 실제 인용이 아니라는 점을 확인한 뒤에만 다음과 같이 지정합니다.

```json
{
  "candidate_id": "cite-...",
  "action": "ignore",
  "reason": "척도 문항 번호이며 인용이 아님"
}
```

### 5.4 수동 매핑 적용

```bash
python endnote_docx.py \
  -i manuscript.docx \
  -o manuscript_EndNote.docx \
  --mapping manuscript.endnote-mapping.json \
  --strict \
  --report manuscript.endnote-report.json
```

수동 매핑에는 원본 DOCX의 SHA-256이 기록됩니다. 다른 파일에 잘못 적용되는 것을 막기 위한 장치입니다. `--ignore-mapping-hash`는 문서가 정말 동일한 논리 구조를 가진다는 점을 별도로 검증한 경우에만 사용합니다.

자세한 형식은 `MANUAL_MAPPING_KO.md`와 `manual-mapping.schema.json`을 참고하십시오.

## 6. 참고문헌 영역 처리 옵션

기본값은 `--bibliography wrap`입니다.

```text
--bibliography wrap   기존 참고문헌 표시 텍스트를 ADDIN EN.REFLIST로 감쌈
--bibliography keep   인용 필드만 만들고 참고문헌은 일반 텍스트로 유지
--bibliography none   참고문헌 필드 작업을 하지 않음
```

참고문헌 항목이 여러 컨테이너나 표 셀에 걸쳐 있어 안전하게 하나의 필드로 감쌀 수 없으면 strict 모드가 차단합니다. 이 경우 `keep`을 사용하고 Word+EndNote에서 참고문헌을 다시 생성하는 방법이 더 안전할 수 있습니다.

## 7. 본문 외 영역 처리

기본값 `--stories all`은 WordprocessingML 문단이 있는 다음 영역을 검사합니다.

- 본문과 표 셀
- 머리글과 바닥글
- 각주와 미주
- 주석
- glossary와 텍스트 상자

본문만 처리하려면 다음을 사용합니다.

```bash
python endnote_docx.py -i manuscript.docx -o manuscript_EndNote.docx --stories main --strict
```

## 8. 원본 덮어쓰기

권장하지 않습니다. 불가피한 경우에만 다음을 사용합니다.

```bash
python endnote_docx.py -i manuscript.docx --in-place --strict
```

검증이 끝난 뒤 원본을 교체하며 `manuscript.docx.pre-endnote.bak` 백업을 만듭니다. 같은 이름의 백업이 이미 있으면 `--overwrite` 없이 진행하지 않습니다.

## 9. 자주 발생하는 차단 사유

- 참고문헌 제목 또는 항목을 찾지 못함
- 본문 인용 번호가 참고문헌에 없음
- 동일 저자·동일 연도의 후보가 여러 개임
- 인용이 기존 비-EndNote Word 필드와 겹침
- 인용이 복잡한 run 구조에 걸쳐 있어 안전한 분리가 불가능함
- 참고문헌 범위를 하나의 `ADDIN EN.REFLIST`로 감쌀 수 없음
- 암호화, 손상, 또는 디지털 서명된 DOCX
- 수동 매핑의 SHA-256 또는 지정 문자열이 현재 문서와 다름

차단은 실패를 숨기는 대신 문서 손상을 방지하기 위한 동작입니다. 분석 보고서에서 원인을 확인하고 외부 메타데이터, 수동 매핑, 또는 안전한 작업 사본으로 해결하십시오.

## 10. 회귀시험

```bash
python -m unittest discover -s tests -v
```

전체 검증:

```bash
python verify_hardened_build.py
```
