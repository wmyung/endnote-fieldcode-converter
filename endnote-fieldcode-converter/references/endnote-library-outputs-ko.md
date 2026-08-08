# EndNote 라이브러리 산출물 안내

## 1. 기본 동작

변환기는 DOCX에 EndNote 필드를 삽입하는 것과 동시에, 같은 참고문헌 레코드를 EndNote로 가져올 수 있는 세 가지 파일로 내보냅니다.

```text
manuscript_EndNote_Library.xml
manuscript_EndNote_Library.enw
manuscript_EndNote_Library.ris
```

또한 다음 파일을 하나의 ZIP으로 묶습니다.

```text
manuscript_EndNote_Package.zip
```

패키지 안에는 변환 DOCX, JSON 검증 보고서, XML·ENW·RIS, 한국어 가져오기 안내, 파일별 SHA-256 manifest가 들어갑니다. 따라서 사용자는 패키지 ZIP 하나만 전달하거나 다운로드한 뒤 EndNote 라이브러리와 Word 원고를 함께 복원할 수 있습니다.

## 2. 어떤 파일을 사용해야 하는가

### 2.1 XML: 기본 권장 형식

`*_Library.xml`은 EndNote의 `EndNote Generated XML` 가져오기 옵션에 맞춘 주 라이브러리 이전 파일입니다. 제목, 저자, 연도, 저널명, 권·호·페이지, DOI, PMID, URL, 원래 참고문헌 문자열을 가능한 범위에서 보존합니다.

EndNote에서 가져오는 절차:

1. EndNote에서 `File > New`를 선택하여 새 라이브러리를 만듭니다.
2. `File > Import > File`을 선택합니다.
3. `Import File`에서 `*_Library.xml`을 지정합니다.
4. `Import Option`을 `EndNote Generated XML`로 지정합니다.
5. 중복 처리 정책을 선택한 뒤 `Import`를 실행합니다.
6. 가져온 레코드 수가 JSON 보고서의 `summary.references`와 일치하는지 확인합니다.

### 2.2 ENW: EndNote Import 대체 형식

`*_Library.enw`는 EndNote의 태그형 `EndNote Import` 형식입니다. 각 레코드는 `%0`, `%A`, `%T`, `%D` 등의 필드로 구성됩니다.

가져오기 절차:

1. `File > Import > File`을 선택합니다.
2. `*_Library.enw`를 지정합니다.
3. `Import Option`을 `EndNote Import`로 지정합니다.
4. `Import`를 실행합니다.

XML 가져오기가 특정 EndNote 환경에서 실패할 때 우선적인 대체 경로로 사용합니다.

### 2.3 RIS: 범용 대체 형식

`*_Library.ris`는 RIS 호환 파일입니다. EndNote뿐 아니라 RIS를 지원하는 다른 서지관리 프로그램으로 이동할 때 사용할 수 있습니다.

EndNote 가져오기 절차:

1. `File > Import > File`을 선택합니다.
2. `*_Library.ris`를 지정합니다.
3. `Import Option`을 `Reference Manager (RIS)`로 지정합니다.
4. `Import`를 실행합니다.

## 3. 네이티브 `.enl`을 직접 생성하지 않는 이유

EndNote의 네이티브 데스크톱 라이브러리는 단일 `.enl` 파일만으로 완성되지 않습니다. 같은 기본 이름의 `.Data` 폴더가 함께 있어야 하며, 내부 데이터베이스와 첨부파일 구조는 EndNote 버전에 따라 관리됩니다.

이 변환기는 열리지 않는 가짜 `.enl` 또는 불완전한 `.enlx`를 생성하지 않습니다. 대신 EndNote가 가져올 수 있는 XML을 만들고, 사용자가 EndNote에서 새 라이브러리를 만든 뒤 XML을 가져오도록 합니다. 이 과정을 거치면 EndNote 자체가 정상적인 다음 쌍을 생성합니다.

```text
MyLibrary.enl
MyLibrary.Data/
```

두 항목은 이동·백업·공유할 때 항상 함께 보관해야 합니다.

## 4. 다운로드 패키지 ZIP의 구조

기본 패키지 예:

```text
manuscript_EndNote_Package.zip
├── manuscript_EndNote.docx
├── manuscript_EndNote.docx.report.json
├── manuscript_EndNote_Library.xml
├── manuscript_EndNote_Library.enw
├── manuscript_EndNote_Library.ris
├── ENDNOTE_IMPORT_GUIDE_KO.txt
├── PACKAGE_MANIFEST.json
└── SHA256SUMS.txt
```

`PACKAGE_MANIFEST.json`에는 다음이 기록됩니다.

- 변환기 버전
- 참고문헌 레코드 수
- 각 파일의 용도
- 각 파일의 byte 크기
- 각 파일의 SHA-256
- 네이티브 `.enl`을 직접 생성하지 않았다는 명시적 상태

`SHA256SUMS.txt`는 명령행 도구로 빠르게 무결성을 확인할 때 사용합니다.

Linux 또는 macOS 예:

```bash
sha256sum -c SHA256SUMS.txt
```

macOS 기본 `shasum`을 사용하는 경우:

```bash
shasum -a 256 -c SHA256SUMS.txt
```

Windows PowerShell에서는 다음처럼 개별 파일을 확인할 수 있습니다.

```powershell
Get-FileHash .\manuscript_EndNote_Library.xml -Algorithm SHA256
```

## 5. 파일명과 출력 위치 지정

### 5.1 기본 실행

```bash
python endnote_docx.py manuscript.docx
```

### 5.2 라이브러리 공통 기본 경로 지정

확장자를 붙이지 않습니다.

```bash
python endnote_docx.py manuscript.docx \
  --library-base output/project_library
```

생성 파일:

```text
output/project_library.xml
output/project_library.enw
output/project_library.ris
```

`--library-base`에 `.xml`, `.enw`, `.ris`를 붙여도 내부적으로 확장자를 제거하고 요청한 형식을 다시 붙입니다. `.enl`, `.enlx`, `.enlp`를 지정하면 가짜 네이티브 라이브러리 생성을 막기 위해 실행을 거부합니다.

### 5.3 필요한 형식만 생성

XML만:

```bash
python endnote_docx.py manuscript.docx \
  --library-format xml
```

XML과 RIS:

```bash
python endnote_docx.py manuscript.docx \
  --library-format xml \
  --library-format ris
```

### 5.4 패키지 ZIP 경로 지정

```bash
python endnote_docx.py manuscript.docx \
  --bundle output/project_endnote_package.zip
```

### 5.5 라이브러리 또는 패키지 출력 끄기

```bash
python endnote_docx.py manuscript.docx --no-library-export
python endnote_docx.py manuscript.docx --no-bundle
```

두 옵션을 함께 사용하면 기존 2.0 동작처럼 DOCX와 JSON 보고서만 생성합니다.

## 6. 자동 검증

라이브러리 파일은 단순히 기록한 뒤 종료하지 않습니다. 최종 저장 전에 다음 검증을 수행합니다.

1. XML, ENW, RIS를 메모리에서 다시 파싱합니다.
2. 파싱된 레코드 수가 구조화된 참고문헌 수와 같은지 확인합니다.
3. 각 레코드의 제목과 연도를 비교합니다.
4. DOI와 PMID가 있는 경우 각각 비교합니다.
5. 문서 참고문헌 번호가 있는 경우 명시적 번호 표식이 왕복 보존되는지 확인합니다.
6. 저자가 있는 경우 첫 저자를 비교합니다.
7. XML에서 EndNote record의 핵심 필드 순서와 정식 필드명을 사용합니다.
8. 패키지 ZIP을 다시 열어 CRC, 중복 member, 위험 경로, manifest 밖의 추가 파일을 검사합니다.
9. ZIP의 각 member를 manifest의 byte 크기·SHA-256 및 `SHA256SUMS.txt`와 대조합니다.
10. 모든 검증을 통과한 staging 파일만 최종 경로로 이동합니다.

JSON 보고서에서 다음 항목을 확인할 수 있습니다.

```text
library_exports.enabled
library_exports.formats
library_exports.paths
library_exports.validation.ok
bundle.enabled
bundle.path
bundle.validation.ok
```

## 7. strict 실패와 원자적 저장

기본 strict 모드에서는 인용-참고문헌 연결이 하나라도 미해결이면 다음 최종 산출물을 만들지 않습니다.

- 변환 DOCX
- XML, ENW, RIS
- 패키지 ZIP

JSON 보고서만 남기고 수동 매핑 정보를 제공합니다. 변환 도중 라이브러리 또는 패키지 검증이 실패해도 부분적으로 완성된 파일을 최종 파일명으로 남기지 않습니다.

이미 같은 경로의 파일이 있으면 기본적으로 덮어쓰지 않습니다. 명시적으로 교체할 때만 `--force`를 사용합니다.

```bash
python endnote_docx.py manuscript.docx --force
```

## 8. 메타데이터 한계

XML·ENW·RIS는 문서 참고문헌과 사용자가 제공한 외부 메타데이터에서 구조화한 레코드를 담습니다. 다음은 자동으로 포함되지 않습니다.

- EndNote 라이브러리에 보관된 PDF 원문 파일
- figure 또는 첨부파일 binary
- EndNote 그룹·스마트 그룹 구조
- EndNote 동기화 상태
- 사용자별 라이브러리 환경설정
- 원본 EndNote의 내부 record number 보존 보장

정확한 DOI, PMID, 저자명, 저널명 등이 중요하고 문서 참고문헌이 축약되어 있다면 기존 EndNote에서 내보낸 XML·ENW·RIS 또는 다른 구조화 메타데이터를 `--metadata`로 함께 입력해야 합니다.

```bash
python endnote_docx.py manuscript.docx \
  --metadata existing_library.xml \
  --metadata corrections.ris
```

## 9. Word 원고와 새 라이브러리의 최종 연결 확인

1. XML을 새 EndNote 라이브러리로 가져옵니다.
2. 변환 DOCX를 Microsoft Word에서 엽니다.
3. Word의 EndNote 탭에서 `Update Citations and Bibliography`를 실행합니다.
4. `Edit & Manage Citation(s)`에서 각 인용이 편집 가능한지 확인합니다.
5. 인용 수와 참고문헌 수를 JSON 보고서와 대조합니다.
6. 필요하면 `Export Traveling Library`로 DOCX 안의 레코드를 새 라이브러리에 회수하여 비교합니다.

운영 환경의 Word·EndNote 버전에서 수행할 전체 절차는 `WORD_ENDNOTE_ACCEPTANCE_CHECKLIST_KO.md`에 있습니다.
