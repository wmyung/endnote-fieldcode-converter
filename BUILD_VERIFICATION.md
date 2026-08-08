# EndNote Field Code Converter 2.1 빌드 및 회귀시험 검증 보고서

- 검증 일자: 2026-08-08
- 릴리스 버전: 2.1.0
- 입력 기준본: `endnote-fieldcode-converter-hardened-20260808.zip`
- 검증 대상: 보존형 DOCX EndNote 필드 변환, EndNote 라이브러리 이전 파일 생성, 단일 다운로드 패키지 생성

## 1. 결론

릴리스 후보는 Python 소스 컴파일, JSON Schema 검증, wheel 빌드와 분리 설치, 44개 자동 회귀시험, 다중 story part DOCX 종단간 변환, EndNote XML·ENW·RIS 왕복 검증, 패키지 ZIP의 CRC·manifest·SHA-256 검증, DOCX OOXML 필드 검증, 가시 텍스트·문자별 서식 보존 검증, 렌더링 및 전 페이지 육안 점검을 통과했습니다.

기본 실행 시 다음 산출물을 함께 생성합니다.

```text
<stem>_EndNote.docx
<stem>_EndNote.docx.report.json
<stem>_EndNote_Library.xml
<stem>_EndNote_Library.enw
<stem>_EndNote_Library.ris
<stem>_EndNote_Package.zip
```

패키지 ZIP 하나에는 변환된 DOCX, JSON 보고서, XML·ENW·RIS, 한국어 가져오기 안내, `PACKAGE_MANIFEST.json`, `SHA256SUMS.txt`가 들어갑니다.

네이티브 EndNote 라이브러리인 `.enl`과 `.Data`를 임의로 생성하지 않습니다. 대신 EndNote에서 가져올 수 있는 XML을 주 이전 파일로 생성하고, ENW와 RIS를 대체 형식으로 제공합니다. 사용자는 EndNote에서 새 라이브러리를 만든 뒤 XML을 가져와 네이티브 라이브러리를 생성합니다.

## 2. 검증 환경

| 항목 | 실제 검증 버전 |
|---|---|
| 운영 환경 | Linux container, x86_64 |
| Python | 3.13.5 |
| lxml | 6.1.1 |
| python-docx | 1.2.0 |
| jsonschema | 4.26.0 |
| LibreOffice | 25.2.3.2, 520(Build:2) |

지원 하한은 `pyproject.toml`에 Python 3.9 이상과 `lxml>=5,<7`로 선언했습니다. 위 표는 이번 릴리스를 실제로 실행한 환경입니다.

## 3. 소스, Schema 및 패키지 빌드

### 3.1 Python 소스 컴파일

```bash
python -m compileall -q .
```

결과: **통과**. 루트 패키지, 호환 패키지, CLI wrapper와 시험 코드에서 구문 오류가 발견되지 않았습니다.

### 3.2 수동 매핑 JSON Schema

다음 두 배포 경로를 각각 검사했습니다.

- `schemas/manual-mapping.schema.json`과 `examples/manual-mapping.example.json`
- `endnote-fieldcode-converter/schemas/manual-mapping.schema.json`과 `manual-mapping.example.json`

Draft 2020-12 Schema 자체 검증과 예시 인스턴스 검증 결과: **모두 통과**.

### 3.3 wheel 빌드 및 분리 설치

```bash
python -m pip wheel . --no-deps --no-build-isolation -w <wheel-dir>
python -m pip install --no-deps --target <clean-target> <wheel>
```

결과:

- `endnote_fieldcode_converter-2.1.0-py3-none-any.whl` 생성: **통과**
- 저장소 외부의 clean target에서 `endnote_hardened` import: **통과**
- 설치된 모듈 버전과 도구 버전 `2.1.0` 일치: **통과**
- 설치형 `python -m endnote_hardened --help`: **통과**
- 설치형 `endnote-docx --help`: **통과**
- `--library-format`, `--library-base`, `--bundle`, `--no-bundle` 노출: **통과**

### 3.4 CLI 호환 경로

다음 진입점을 각각 실행했습니다.

```text
python endnote_docx.py --help
python -m endnote_hardened --help
python endnote-fieldcode-converter/scripts/endnote_converter.py --help
python endnote-fieldcode-converter/scripts/endnote_docx.py --help
```

모든 진입점에서 라이브러리·패키지 옵션이 동일하게 노출됨: **통과**.

## 4. 자동 회귀시험

실행 명령:

```bash
python -m unittest -v tests.test_hardened_converter
```

결과:

```text
Ran 44 tests in 3.290s
OK
```

- 전체: **44**
- 통과: **44**
- 실패: **0**
- 오류: **0**

주요 검증 범위는 다음과 같습니다.

1. 여러 run에 걸친 숫자형·저자-연도형·실제 위첨자형 인용
2. 중첩 `ADDIN EN.CITE` / `ADDIN EN.CITE.DATA`와 Base64 EndNote XML
3. 본문, 표, 머리글, 바닥글, 각주, 미주, 주석, 텍스트 상자
4. 하이퍼링크 관계, 북마크, 주석 범위 표식, content control 경계
5. Track Changes 삽입 텍스트 처리와 삭제·숨김 텍스트 제외
6. 전각 숫자형 인용, EndNote temporary citation, 한 문단의 다중 인용
7. RIS, ENW, BibTeX, CSL-JSON, EndNote XML 메타데이터 보강
8. strict 미해결 차단, lenient 롤백, JSON 수동 매핑 완료 경로
9. 기존 EndNote 필드·다단락 필드·비-EndNote `w:fldData` 비회귀
10. 수정하지 않은 DOCX ZIP member의 byte 일치와 재변환 멱등성
11. 디지털 서명 DOCX 거부, 잘못된 ZIP·매핑·출력 충돌 거부
12. EndNote XML·ENW·RIS 생성과 Unicode 왕복
13. EndNote XML의 정규 필드 순서, `accession-num`, standalone/traveling-library 메타데이터 분리
14. PMID, 내부 record number, RIS ID와 문서 참고문헌 번호의 오매칭 방지
15. conference paper와 web resource의 RIS 유형 왕복
16. strict 실패 시 DOCX·라이브러리·패키지 미생성
17. `.enl`, `.enlx`, `.enlp` 출력 대상 거부
18. ZIP checksum 변조, manifest 밖의 추가 member, 위험 경로 탐지

## 5. 종단간 DOCX·라이브러리·패키지 시험

두 페이지의 통합 시험 문서에 다음 요소를 함께 넣어 변환했습니다.

- 여러 Word run에 분리된 숫자 범위 인용
- 서술형 및 괄호형 저자-연도 인용
- 실제 위첨자 인용
- 하이퍼링크 안의 인용
- 표 셀의 인용
- 머리글·바닥글 인용
- 인용이 아닌 일반 연도 괄호 표현
- DOI와 PMID를 포함한 번호형 참고문헌 3개

변환 결과:

| 항목 | 결과 |
|---|---:|
| 구조화한 참고문헌 | 3 |
| 탐지한 인용 후보 | 9 |
| 해결된 인용 | 9 |
| 변환된 인용 | 9 |
| 미해결 인용 | 0 |
| 생성 `EN.CITE` | 9 |
| 생성 `EN.CITE.DATA` | 9 |
| 생성 `EN.REFLIST` | 1 |
| 유효한 Base64/XML `w:fldData` | 18/18 |
| 변경된 story part | document, header1, footer1 |
| DOCX 내부 검증 | 통과 |
| XML·ENW·RIS 검증 | 통과 |
| 패키지 ZIP 검증 | 통과 |

세 라이브러리 파일을 다시 읽은 결과는 모두 다음과 일치했습니다.

- 레코드 수: 3
- 문서 참고문헌 번호: 1, 2, 3
- PMID: `34567890` 보존
- DOI: `10.1000/e2e.1`, `10.1000/e2e.3` 보존
- 제목, 연도, 첫 저자 대조: 통과

패키지 검증 결과:

- manifest 대상 파일: 6개
- ZIP CRC: 통과
- 중복 member: 없음
- 위험 경로: 없음
- manifest 밖의 member: 없음
- 파일별 byte 크기·SHA-256: 모두 일치
- `SHA256SUMS.txt`와 `PACKAGE_MANIFEST.json`: 완전 일치

## 6. 렌더링 및 시각 검증

통합 시험의 원본과 변환본을 각각 `render_docx.py`와 LibreOffice로 PNG 렌더링하고, 2쪽 모두 직접 확인했습니다.

| 항목 | 원본 | 변환본 |
|---|---:|---:|
| 페이지 수 | 2 | 2 |
| 페이지 크기 | 1547 × 2002 px | 1547 × 2002 px |

Pixel 차이:

- 1쪽 비동일 pixel 비율: 약 **0.212974%**
- 2쪽 비동일 pixel 비율: 약 **0.021730%**

육안 점검 결과 제목, 본문, 위첨자, 하이퍼링크, 표, 참고문헌, 머리글·바닥글에서 잘림, 겹침, 누락, 페이지 밀림이 없었습니다. 미세한 pixel 차이는 필드가 삽입된 DOCX를 LibreOffice가 다시 해석하고 래스터화한 데 따른 수준이며, 보이는 문서 레이아웃의 회귀는 확인되지 않았습니다.

## 7. 라이브러리 산출물의 검증 방식

변환기는 XML·ENW·RIS를 작성한 직후 각각 다시 파싱하여 원본 구조화 참고문헌과 대조합니다.

검사 항목:

- 레코드 수
- 제목
- 연도
- DOI
- PMID
- 명시적으로 기록한 문서 참고문헌 번호
- 첫 저자

검증을 통과하지 못하면 최종 라이브러리 파일과 패키지를 commit하지 않습니다. 생성된 EndNote XML은 이후 변환에서 `--metadata` 입력으로 다시 사용할 수 있습니다.

## 8. 원자적 저장과 실패 안전성

다음을 확인했습니다.

- DOCX, XML, ENW, RIS, JSON 보고서, ZIP을 모두 staging 경로에서 먼저 생성
- DOCX 재개봉과 OOXML 필드 검증 후에만 다음 단계 진행
- 라이브러리 왕복 검증 후에만 패키지 생성
- 패키지 CRC와 두 manifest 검증 후에만 최종 경로로 이동
- 다중 산출물 commit 중 오류가 나면 이미 교체한 기존 파일을 rollback
- strict 모드에서 미해결 인용이 있으면 DOCX·라이브러리·ZIP 미생성
- 문제가 발생한 문단의 XML 즉시 롤백
- 입력 직접 교체 시 기본 백업 생성
- 디지털 서명 파트가 있는 DOCX는 서명 무효화를 피하기 위해 거부

## 9. 최종 배포 ZIP 재검증

배포 ZIP을 작업 저장소와 다른 빈 디렉터리에 해제한 뒤 다음을 다시 수행했습니다.

| 재검증 항목 | 결과 |
|---|---|
| ZIP CRC 무결성 | 통과 |
| `MANIFEST_SHA256.txt` 전체 파일 hash | 모두 일치 |
| 해제본 회귀시험 | 44/44 통과 |
| 해제본 Python 소스 컴파일 | 통과 |
| 루트·모듈·호환 CLI 도움말 | 통과 |
| JSON Schema 및 예시 | 통과 |
| 해제본 기반 통합 DOCX 변환 | 통과 |
| 통합 변환 미해결 인용 | 0 |
| XML·ENW·RIS 재파싱 | 통과 |
| 생성 패키지 ZIP 자체 검증 | 통과 |

따라서 소스 작업 디렉터리에서만 통과한 것이 아니라, 사용자가 받는 ZIP을 새로 해제한 상태에서도 동일한 기능과 검증 결과를 재현할 수 있음을 확인했습니다.

## 10. 남아 있는 기술적 경계

이번 검증 환경에는 Microsoft EndNote Desktop과 Microsoft Word용 EndNote Cite While You Write 플러그인이 설치되어 있지 않습니다. 따라서 다음 독점 소프트웨어 단계는 자동화하지 못했습니다.

- EndNote Desktop에서 생성 XML을 실제로 import하는 시험
- import 후 `.enl`과 `.Data`를 열고 저장하는 시험
- Word의 `Update Citations and Bibliography`
- Word의 `Edit & Manage Citation(s)`
- Word의 `Export Traveling Library`

저장소는 위 단계를 위한 `WORD_ENDNOTE_ACCEPTANCE_CHECKLIST_KO.md`와 패키지 내부 `ENDNOTE_IMPORT_GUIDE_KO.txt`를 제공합니다. 실제 운영 전에는 사용하는 EndNote·Word 버전에서 한 차례 인수시험해야 합니다.

또한 XML·ENW·RIS는 서지 레코드 이전용입니다. PDF 원문, 첨부파일, 그룹·스마트 그룹, 동기화 상태, 사용자 환경설정과 네이티브 데이터베이스 내부 상태는 포함하지 않습니다. 이러한 요소가 필요하면 EndNote Desktop에서 원본 라이브러리를 직접 백업하거나 압축 라이브러리 기능을 사용해야 합니다.
