# EndNote DOCX 변환기 2.1 빠른 사용 안내

## 1. 설치

압축을 해제한 저장소 최상위 폴더에서 실행합니다.

```bash
python -m pip install -r requirements-hardened.txt
```

회귀시험까지 실행하려면 다음 의존성을 설치합니다.

```bash
python -m pip install -r requirements-dev.txt
```

도움말:

```bash
python endnote_docx.py --help
```

패키지 설치 방식:

```bash
python -m pip install .
endnote-docx --help
```

## 2. 기본 변환과 한 번에 다운로드할 패키지

```bash
python endnote_docx.py manuscript.docx
```

기본 산출물:

```text
manuscript_EndNote.docx
manuscript_EndNote.docx.report.json
manuscript_EndNote_Library.xml
manuscript_EndNote_Library.enw
manuscript_EndNote_Library.ris
manuscript_EndNote_Package.zip
```

실제 전달·보관에는 `manuscript_EndNote_Package.zip` 하나를 사용할 수 있습니다. ZIP에는 변환 DOCX, 라이브러리 이전 파일, 검증 보고서, EndNote 가져오기 안내, SHA-256 manifest가 모두 포함됩니다.

출력 DOCX 이름을 정하면 나머지 기본 이름도 같은 stem을 따릅니다.

```bash
python endnote_docx.py manuscript.docx \
  -o manuscript_endnote_ready.docx
```

이미 같은 산출물이 있으면 덮어쓰지 않습니다. 의도적으로 교체할 때만 다음을 사용합니다.

```bash
python endnote_docx.py manuscript.docx --force
```

## 3. EndNote 라이브러리 만들기

가장 먼저 `*_Library.xml`을 사용합니다.

1. EndNote에서 `File > New`로 빈 라이브러리를 만듭니다.
2. `File > Import > File`을 선택합니다.
3. `*_Library.xml`을 선택합니다.
4. `Import Option`을 `EndNote Generated XML`로 지정합니다.
5. `Import`를 실행합니다.
6. 가져온 레코드 수를 JSON 보고서의 `summary.references`와 대조합니다.

XML을 사용할 수 없는 환경에서는 다음 대체 파일을 사용합니다.

- `*.enw`: `EndNote Import`
- `*.ris`: `Reference Manager (RIS)`

네이티브 EndNote 라이브러리는 `.enl`과 같은 이름의 `.Data` 폴더로 구성됩니다. 변환기는 불완전한 `.enl`을 위조하지 않으며, EndNote가 XML을 가져오는 과정에서 정상적인 `.enl/.Data`를 생성하도록 합니다. 자세한 내용은 `ENDNOTE_LIBRARY_OUTPUTS_KO.md`를 확인합니다.

## 4. 먼저 분석만 하기

문서 구조나 인용 형식이 불규칙하면 분석부터 수행합니다.

```bash
python endnote_docx.py manuscript.docx --analyze-only
```

분석 모드에서는 DOCX·라이브러리·패키지를 만들지 않고 다음 보고서만 생성합니다.

```text
manuscript_EndNote.docx.report.json
```

주요 항목:

- `references`: 구조화된 참고문헌
- `citations`: 탐지된 인용 후보와 매칭 결과
- `summary.unresolved_citations`: 미해결 인용 수
- `manual_mapping_template`: 수동 매핑 기본 틀
- `library_exports.paths`: 실제 변환 시 생성할 라이브러리 경로
- `bundle.path`: 실제 변환 시 생성할 패키지 경로
- `warnings`: 참고문헌 절 미탐지 등 주의사항

## 5. 라이브러리와 패키지 옵션

XML만 생성:

```bash
python endnote_docx.py manuscript.docx \
  --library-format xml
```

XML과 RIS 생성:

```bash
python endnote_docx.py manuscript.docx \
  --library-format xml \
  --library-format ris
```

라이브러리 공통 기본 경로 지정:

```bash
python endnote_docx.py manuscript.docx \
  --library-base output/project_library
```

패키지 경로 지정:

```bash
python endnote_docx.py manuscript.docx \
  --bundle output/project_endnote_package.zip
```

라이브러리 또는 패키지 생성 끄기:

```bash
python endnote_docx.py manuscript.docx --no-library-export
python endnote_docx.py manuscript.docx --no-bundle
```

`.enl`, `.enlx`, `.enlp`를 `--library-base`에 지정하면 실행을 거부합니다.

## 6. 외부 서지정보로 정확도 보강

문서의 참고문헌이 축약되었거나 DOI·PMID가 빠져 있으면 구조화 파일을 함께 입력합니다.

```bash
python endnote_docx.py manuscript.docx \
  --metadata references.ris \
  --metadata existing_library.xml \
  --metadata additions.bib \
  --metadata corrections.json
```

지원 형식:

- EndNote Generated XML
- ENW 또는 EndNote tagged text
- RIS
- BibTeX
- JSON
- CSL-JSON

외부 서지정보는 확정적으로 일치하는 문서 참고문헌을 보완합니다. DOI, PMID, 제목, 첫 저자, 연도를 조합하며, 번호는 `Document reference number`처럼 문서 번호임이 명시된 경우에만 사용합니다. EndNote의 내부 `rec-number`, ENW의 `%M` Accession Number, RIS의 일반 `ID`를 본문 인용 번호로 취급하지 않습니다. 모호한 후보는 임의로 선택하지 않습니다.

## 7. strict 모드에서 차단된 경우

strict 모드가 기본값입니다. 다음 상황에서는 DOCX·라이브러리·패키지를 만들지 않습니다.

- 본문 인용 번호가 참고문헌에 없음
- 동일 저자·동일 연도의 참고문헌을 하나로 확정할 수 없음
- 저자-연도 인용을 유일하게 매칭할 수 없음
- 인용 경계가 content control 등 안전하지 않은 OOXML 경계를 가로지름
- 수동 매핑의 reference ID가 존재하지 않음
- 수동 매핑 JSON 구조가 잘못됨

보고서의 `manual_mapping_template`을 별도 JSON으로 저장한 뒤 `reference_ids`를 확정합니다.

```bash
python endnote_docx.py manuscript.docx \
  --mapping mapping.json
```

예시와 Schema:

```text
examples/manual-mapping.example.json
schemas/manual-mapping.schema.json
MANUAL_MAPPING_KO.md
```

자동 확정된 인용만 변환할 때만 명시적으로 lenient 모드를 사용합니다.

```bash
python endnote_docx.py manuscript.docx --lenient
```

## 8. 참고문헌 제목 또는 범위 지정

문서의 참고문헌 제목이 표준 제목이 아니면 추가합니다.

```bash
python endnote_docx.py manuscript.docx \
  --references-heading "인용 문헌 목록"
```

제목이 없거나 자동 범위 탐지가 어려우면 수동 매핑에 문단 범위를 지정합니다.

```json
{
  "version": 1,
  "reference_section": {
    "heading_paragraph_index": 45,
    "start_paragraph_index": 46,
    "end_paragraph_index": 92
  }
}
```

문단 번호는 분석 보고서에서 0부터 시작합니다.

## 9. 표 안의 참고문헌

참고문헌 항목들이 하나의 표 셀 안에서 여러 문단으로 구성되면 `EN.REFLIST` 삽입이 가능합니다. 서로 다른 표 셀에 나뉘어 있으면 Word 필드가 셀 경계를 가로지를 수 없으므로 `EN.REFLIST`는 삽입하지 않습니다.

이 경우에도 본문 인용의 traveling-library 레코드와 별도 XML·ENW·RIS 라이브러리 파일은 생성됩니다. JSON 보고서에서 다음을 확인합니다.

```text
summary.bibliography_field_inserted: false
summary.bibliography_field_reason: reference paragraphs cross table cells ...
```

## 10. 참고문헌 절이 없는 문서

외부 메타데이터 또는 `reference_overrides`로 레코드를 제공하면 인용 필드와 라이브러리 파일을 만들 수 있습니다. 참고문헌 목록을 필드로 감싸지 않으려면 다음을 사용합니다.

```bash
python endnote_docx.py manuscript.docx \
  --metadata references.xml \
  --no-bibliography-field
```

## 11. 원본 파일을 직접 교체하는 경우

```bash
python endnote_docx.py manuscript.docx \
  -o manuscript.docx \
  --in-place
```

기본 백업:

```text
manuscript.docx.pre-endnote.bak
```

백업 없이 실행해야 하는 특수한 경우:

```bash
python endnote_docx.py manuscript.docx \
  -o manuscript.docx \
  --in-place \
  --no-backup
```

## 12. Word와 EndNote에서 최종 확인

1. XML을 새 EndNote 라이브러리에 가져옵니다.
2. 출력 DOCX를 Microsoft Word에서 엽니다.
3. `Alt+F9`로 `ADDIN EN.CITE`와 `ADDIN EN.CITE.DATA`를 확인합니다.
4. EndNote 탭에서 `Update Citations and Bibliography`를 실행합니다.
5. `Edit & Manage Citation(s)`에서 인용을 선택·편집할 수 있는지 확인합니다.
6. 참고문헌 수, 제목, 저자, 연도, DOI·PMID를 보고서와 대조합니다.
7. 필요한 경우 `Export Traveling Library`를 실행하여 DOCX 내 레코드를 비교합니다.
8. 원본과 페이지 수, 표, 각주, 머리글·바닥글, 하이퍼링크를 대조합니다.

전체 점검표는 `WORD_ENDNOTE_ACCEPTANCE_CHECKLIST_KO.md`에 있습니다.

## 13. 회귀시험

```bash
python -m unittest -v tests.test_hardened_converter
```

## 14. 기존 명령 경로

기존 호환 스크립트도 2.1 엔진을 실행합니다.

```bash
python endnote-fieldcode-converter/scripts/endnote_converter.py \
  -i manuscript.docx \
  -o manuscript_EndNote.docx \
  --skip-crossref
```
