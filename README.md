# EndNote Field Code Converter 2.1

DOCX 원고의 일반 텍스트 인용과 참고문헌을 **EndNote Cite While You Write 형식의 Word 복합 필드**로 변환하고, 같은 참고문헌으로 **EndNote 라이브러리 이전 파일**과 **검증된 다운로드 패키지 ZIP**을 함께 생성하는 보존형 변환기입니다.

2.1의 기본 실행은 다음 산출물을 한 번에 만듭니다.

```text
manuscript_EndNote.docx
manuscript_EndNote.docx.report.json
manuscript_EndNote_Library.xml
manuscript_EndNote_Library.enw
manuscript_EndNote_Library.ris
manuscript_EndNote_Package.zip
```

패키지 ZIP에는 위 파일과 EndNote 가져오기 안내, 파일별 SHA-256 manifest가 포함됩니다.

## LLM 에이전트 사용

공개 저장소: <https://github.com/wmyung/endnote-fieldcode-converter>

이 링크를 Codex, Claude Code, Hermes의 에이전트에게 제공해 다음 목표로 사용할 수 있습니다.

> DOCX의 인용 형식과 참고문헌을 먼저 분석하고, 자동 연결이 불완전하면 원문과 분석 보고서를 근거로 복구 계획을 다시 세워라. 변환된 DOCX, XML·ENW·RIS 라이브러리 파일, 검증된 패키지를 생성하고 ZIP/XML 무결성·필드 균형·가시 텍스트 보존을 확인한 뒤에만 완료를 보고하라. 없는 서지정보를 추측하거나 원본을 덮어쓰지 마라.

웹 서비스에서는 Spark Agents-A1을 먼저 사용하고 실패하면 Mac Pro DeepSeek로 폴백합니다. 에이전트는 첫 오류에서 중단하지 않고, 분석 결과와 실패 원인을 다음 시도에 전달하여 citation mode 변경, 참고문헌 경계 보정, 수동 매핑 보정 후 재검증합니다.

## EndNote Style 제작기

`endnote-style-factory/`에는 제공된 EndNote Style 제작기가 함께 들어 있습니다. 이 구성요소는 저널 지침에서 근거가 있는 스타일 규칙을 추출하고 결정적으로 검증하여 blueprint, audit, preview 및 seed 기반 초안 `.ens` 패키지를 만듭니다. DOCX 변환기와 동일하게 Spark Agents-A1 우선, Mac Pro DeepSeek 폴백의 로컬 에이전트 경로를 사용할 수 있습니다.

이 저장소의 Style 제작기는 EndNote Desktop이 없는 환경에서 가짜 완성 `.ens`를 주장하지 않습니다. 실제 EndNote가 설치된 환경에서 열고 다시 저장하는 최종 검증이 필요합니다.

## 핵심 특성

### Word 인용 필드

- 실제 EndNote 문서에서 관찰되는 중첩 필드 구조 생성
  - `ADDIN EN.CITE`
  - Base64 `w:fldData`
  - 중첩 `ADDIN EN.CITE.DATA`
  - 구조적으로 안전한 참고문헌 범위의 `ADDIN EN.REFLIST`
- 인용 가시 텍스트와 문자별 run 서식 보존 검증
- 본문, 표, 머리글, 바닥글, 각주, 미주, 주석, 텍스트 상자 처리
- 기존 EndNote 필드, 다단락 필드, 삭제·숨김 텍스트의 중복 변환 방지
- 숫자형, 실제 위첨자형, 저자-연도형, 서술형, EndNote temporary citation 지원
- strict 모드, 문단 단위 롤백, staging 검증 후 다중 산출물 commit

### EndNote 라이브러리 이전 파일

- `XML`: 주 이전 형식. EndNote의 `EndNote Generated XML` 가져오기 옵션용
- `ENW`: EndNote Import tagged text
- `RIS`: 다른 서지관리 프로그램과의 호환을 위한 대체 형식
- XML·ENW·RIS를 다시 파싱하여 레코드 수, 제목, 연도, DOI, PMID, 문서 참고문헌 번호, 첫 저자를 원본 구조화 결과와 대조
- 생성한 EndNote XML을 다음 변환의 외부 메타데이터 입력으로 재사용 가능
- 한국어와 기타 Unicode 서지정보 보존

### 검증된 다운로드 패키지

기본 `<output_stem>_Package.zip`에는 다음이 포함됩니다.

- 변환된 DOCX
- JSON 변환·검증 보고서
- EndNote XML, ENW, RIS
- `ENDNOTE_IMPORT_GUIDE_KO.txt`
- `PACKAGE_MANIFEST.json`
- `SHA256SUMS.txt`

ZIP CRC와 manifest의 크기·SHA-256을 재검증한 후에만 최종 경로로 이동합니다.

## 네이티브 `.enl`에 대한 정확한 처리

EndNote의 네이티브 라이브러리는 단일 파일이 아니라 `.enl`과 같은 이름의 `.Data` 폴더로 구성되며, EndNote 버전에 종속된 데이터베이스 형식입니다. 이 저장소는 열리지 않는 가짜 `.enl`을 생성하지 않습니다.

대신 EndNote에서 공식적으로 가져올 수 있는 XML을 생성합니다. EndNote에서 새 라이브러리를 만든 뒤 XML을 `EndNote Generated XML`로 가져오면 EndNote 자체가 정상적인 `.enl`과 `.Data`를 생성합니다. 자세한 절차는 `ENDNOTE_LIBRARY_OUTPUTS_KO.md`와 각 패키지의 `ENDNOTE_IMPORT_GUIDE_KO.txt`에 있습니다.

## 설치

```bash
python -m pip install -r requirements-hardened.txt
```

Python 3.9 이상과 `lxml`이 필요합니다. 회귀시험에는 `python-docx`와 `jsonschema`도 사용합니다.

```bash
python -m pip install -r requirements-dev.txt
```

패키지 설치:

```bash
python -m pip install .
endnote-docx --help
```

## 기본 실행

```bash
python endnote_docx.py manuscript.docx
```

출력 DOCX를 지정하면 라이브러리와 패키지 이름도 해당 출력 stem을 따릅니다.

```bash
python endnote_docx.py manuscript.docx \
  -o manuscript_with_EndNote.docx
```

기존 산출물을 교체하려면 `--force`를 명시합니다.

## 라이브러리 출력 설정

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

라이브러리 공통 경로 지정:

```bash
python endnote_docx.py manuscript.docx \
  --library-base output/my_manuscript_library
```

패키지 ZIP 경로 지정:

```bash
python endnote_docx.py manuscript.docx \
  --bundle output/my_manuscript_endnote_package.zip
```

라이브러리 출력 또는 패키지를 끄는 옵션:

```bash
python endnote_docx.py manuscript.docx --no-library-export
python endnote_docx.py manuscript.docx --no-bundle
```

`.enl`, `.enlx`, `.enlp`를 `--library-base`로 지정하면 실행을 거부합니다. 네이티브 라이브러리를 위조하지 않기 위한 의도된 동작입니다.

## 분석만 실행

```bash
python endnote_docx.py manuscript.docx --analyze-only
```

DOCX·라이브러리·패키지는 만들지 않고, 인용 탐지와 참고문헌 구조화, 미해결 항목, 예정 출력 경로를 JSON 보고서에 기록합니다.

## 외부 서지정보 결합

```bash
python endnote_docx.py manuscript.docx \
  --metadata references.ris \
  --metadata exported_library.xml \
  --metadata additions.bib \
  --metadata corrections.json
```

지원 형식:

- RIS
- EndNote tagged text/ENW
- EndNote Generated XML
- BibTeX
- JSON
- CSL-JSON

문서 참고문헌과 외부 레코드는 DOI, PMID, 제목, 저자, 연도를 조합하여 보수적으로 병합합니다. 번호는 이 변환기가 기록한 `Document reference number` 표식이나 수동 매핑처럼 문서 번호임이 명시된 경우에만 사용합니다. EndNote의 내부 `rec-number`, ENW의 Accession Number, RIS의 일반 `ID`를 인쇄된 참고문헌 번호로 간주하지 않습니다. 후보가 모호하면 임의로 선택하지 않습니다.

## strict 모드와 수동 매핑

strict 모드가 기본값입니다. 인용 후보를 참고문헌과 확정적으로 연결하지 못하거나 안전한 OOXML 경계를 만들 수 없으면 DOCX, 라이브러리 파일, 패키지 ZIP을 만들지 않습니다. JSON 보고서에는 원인과 `manual_mapping_template`이 남습니다.

```bash
python endnote_docx.py manuscript.docx --mapping mapping.json
```

관련 파일:

- `MANUAL_MAPPING_KO.md`
- `schemas/manual-mapping.schema.json`
- `examples/manual-mapping.example.json`

자동 확정된 인용만 변환하려면 명시적으로 lenient 모드를 사용합니다.

```bash
python endnote_docx.py manuscript.docx --lenient
```

## 지원하는 인용 예

```text
[1]
(1)
[1,2,5]
[1-3,5]
［1；2］
실제 위첨자 1,2-4
(Smith, 2020)
(Smith, 2020; Jones et al., 2021)
Smith et al. (2020)
{Smith, 2020 #15}
```

## 원본 덮어쓰기

```bash
python endnote_docx.py manuscript.docx \
  -o manuscript.docx \
  --in-place
```

기본적으로 `manuscript.docx.pre-endnote.bak`을 생성합니다. 백업을 끄려면 `--no-backup`을 명시합니다.

## 자동 검증

최종 commit 전에 다음을 검사합니다.

1. DOCX ZIP 무결성과 수정 XML 구문
2. Word 필드 begin/separate/end 구조
3. 모든 생성 `w:fldData`의 Base64와 EndNote record 구조
4. 모든 story part의 가시 텍스트 일치
5. 가시 문자별 run 속성 일치
6. 수정하지 않은 DOCX ZIP member payload의 byte 일치
7. 예상 `EN.CITE`, `EN.CITE.DATA`, `EN.REFLIST` 개수
8. staging DOCX 재개봉
9. 기존 비-EndNote `w:fldData` 및 기존 필드 오류의 비회귀
10. XML·ENW·RIS 재파싱과 서지 레코드 대조
11. 패키지 ZIP CRC, 안전한 member 경로, manifest 완전성, 파일 크기, SHA-256 및 `SHA256SUMS.txt` 일치
12. 여러 최종 산출물의 rollback 가능한 commit
13. 동일 문서 재변환 시 필드 비중첩

## 회귀시험

```bash
python -m unittest -v tests.test_hardened_converter
```

2.1 회귀시험은 44개 시나리오로 구성됩니다. 기존 Word 보존·필드 시험에 라이브러리 XML·ENW·RIS 생성, Unicode round-trip, XML 재입력, canonical XML 구조, traveling-library와 standalone XML 메타데이터 분리, PMID·문서 번호 보존, 외부 record-number 오매칭 방지, RIS conference/web 유형, strict 실패 시 산출물 미생성, 선택적 출력 비활성화, 네이티브 확장자 거부, 출력 덮어쓰기 정책, package checksum·manifest 변조, 참고문헌 뒤 표 경계 및 인접 위첨자 run 처리를 추가했습니다.

## 저장소 구조

```text
.
├── pyproject.toml
├── endnote_docx.py
├── endnote_hardened/
│   ├── __init__.py
│   └── core.py
├── requirements-hardened.txt
├── requirements-dev.txt
├── QUICKSTART_KO.md
├── ENDNOTE_LIBRARY_OUTPUTS_KO.md
├── MANUAL_MAPPING_KO.md
├── WORD_ENDNOTE_ACCEPTANCE_CHECKLIST_KO.md
├── ARCHITECTURE_AND_LIMITS.md
├── BUILD_VERIFICATION.md
├── schemas/
├── examples/
├── tests/
└── endnote-fieldcode-converter/
    ├── SKILL.md
    ├── endnote_hardened/
    ├── references/
    └── scripts/
```

## 기술적 경계

Microsoft Word용 EndNote CWYW와 네이티브 EndNote 데이터베이스 엔진은 독점 소프트웨어입니다. 이 저장소는 DOCX 필드 구조와 EndNote 이전 파일을 자동 검증하지만, 실제 Word의 `Update Citations and Bibliography`, `Edit & Manage Citation(s)`, EndNote의 XML import, `Export Traveling Library`는 사용하는 Word·EndNote 환경에서 최종 인수시험해야 합니다.

암호화되거나 손상된 DOCX는 처리할 수 없습니다. XML 디지털 서명이 있는 DOCX는 수정 시 서명이 무효화되므로 실행을 거부합니다. OOXML Strict 문서는 검증 대상이 아니므로 Microsoft Word의 표준 DOCX 작업 사본을 사용합니다.

## 라이선스

MIT License. `LICENSE` 참조.
