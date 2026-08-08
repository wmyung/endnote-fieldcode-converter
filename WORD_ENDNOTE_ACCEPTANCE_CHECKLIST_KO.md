# Microsoft Word·EndNote 최종 인수시험 점검표

이 점검은 실제 Microsoft Word와 EndNote Cite While You Write 플러그인이 설치된 환경에서 수행합니다. 오픈소스 OOXML 검사, 라이브러리 round-trip 검사, LibreOffice 재개봉 시험만으로 EndNote의 독점 importer와 CWYW 동작을 완전히 대체할 수 없습니다.

## A. 시험 환경 기록

- 운영체제와 버전:
- Microsoft Word 버전 및 빌드:
- EndNote 버전 및 빌드:
- CWYW 플러그인 버전:
- 사용한 Output Style:
- 원본 DOCX SHA-256:
- 변환 DOCX SHA-256:
- XML SHA-256:
- 패키지 ZIP SHA-256:
- 변환 보고서 파일명:
- JSON 보고서의 `tool_version`:
- JSON 보고서의 `summary.references`:
- JSON 보고서의 `summary.converted_citations`:

## B. 패키지 ZIP과 manifest

- [ ] 패키지 ZIP이 오류 없이 해제된다.
- [ ] 변환 DOCX가 들어 있다.
- [ ] JSON 변환 보고서가 들어 있다.
- [ ] 요청한 XML·ENW·RIS 파일이 모두 들어 있다.
- [ ] `ENDNOTE_IMPORT_GUIDE_KO.txt`가 들어 있다.
- [ ] `PACKAGE_MANIFEST.json`이 들어 있다.
- [ ] `SHA256SUMS.txt`가 들어 있다.
- [ ] manifest의 `reference_records`가 보고서의 `summary.references`와 일치한다.
- [ ] manifest에 `native_endnote_library_generated: false`가 명시되어 있다.
- [ ] 가능한 환경에서 `SHA256SUMS.txt`를 이용한 member hash 검증을 통과한다.

Linux:

```bash
sha256sum -c SHA256SUMS.txt
```

macOS:

```bash
shasum -a 256 -c SHA256SUMS.txt
```

## C. EndNote XML을 새 라이브러리에 가져오기

- [ ] EndNote에서 새 빈 라이브러리를 만든다.
- [ ] 새 라이브러리의 `.enl`과 같은 이름의 `.Data` 폴더가 함께 생성된다.
- [ ] `File > Import > File`에서 `*_Library.xml`을 선택한다.
- [ ] `Import Option`을 `EndNote Generated XML`로 지정한다.
- [ ] 가져오기 과정에서 XML 오류 또는 지원하지 않는 형식 경고가 없다.
- [ ] 가져온 레코드 수가 보고서의 `summary.references`와 일치한다.
- [ ] 제목, 저자, 연도, 저널명, 권·호·페이지를 표본 확인한다.
- [ ] DOI가 있는 레코드의 DOI가 정확하다.
- [ ] PMID가 있는 레코드의 Accession Number가 정확하다.
- [ ] 한국어 및 기타 비ASCII 문자가 깨지지 않는다.
- [ ] `Label` 또는 사용자 정의 필드에 converter-side 식별자가 필요 범위에서 유지된다.
- [ ] 자동 파싱 fallback 레코드의 `Custom 1`에 원래 참고문헌 문자열이 보존된다.

## D. ENW와 RIS 대체 경로

XML 가져오기가 실패하거나 기관별 환경에서 별도 검증이 필요한 경우 수행합니다.

### D.1 ENW

- [ ] `*_Library.enw`를 `EndNote Import` 옵션으로 가져올 수 있다.
- [ ] 레코드 수가 XML과 일치한다.
- [ ] 제목, 저자, 연도, DOI를 표본 확인한다.
- [ ] 한국어 문자열이 깨지지 않는다.

### D.2 RIS

- [ ] `*_Library.ris`를 `Reference Manager (RIS)` 옵션으로 가져올 수 있다.
- [ ] 레코드 수가 XML과 일치한다.
- [ ] 제목, 저자, 연도, DOI를 표본 확인한다.
- [ ] 페이지 범위가 올바르게 들어간다.

## E. Word 문서 열기

- [ ] Word가 복구 경고 없이 문서를 연다.
- [ ] 읽을 수 없는 내용 복구, XML 오류, 손상 경고가 없다.
- [ ] 원본과 변환본의 페이지 수가 예상 범위에서 동일하다.
- [ ] 본문, 표, 그림, 수식, 각주, 미주가 누락되지 않았다.
- [ ] 머리글과 바닥글이 유지된다.
- [ ] 하이퍼링크와 북마크가 작동한다.
- [ ] content control이 필요한 위치에서 유지된다.
- [ ] Track Changes가 있는 경우 삭제된 텍스트가 인용으로 변환되지 않았다.

## F. Word 필드 구조 확인

- [ ] `Alt+F9`를 눌렀을 때 각 변환 인용에 `ADDIN EN.CITE`가 보인다.
- [ ] 데이터 필드에 `ADDIN EN.CITE.DATA`가 보인다.
- [ ] 안전한 참고문헌 범위에는 `ADDIN EN.REFLIST`가 정확히 하나 존재한다.
- [ ] 보고서에서 참고문헌 필드 삽입이 보류되었다면 문서에도 잘못된 `EN.REFLIST`가 없다.
- [ ] 기존 EndNote 인용이 중첩되거나 중복되지 않았다.
- [ ] `Alt+F9`를 다시 눌렀을 때 원래 가시 인용이 복원된다.

## G. EndNote CWYW 동작

XML을 가져온 새 라이브러리를 연 상태에서 수행합니다.

- [ ] EndNote 탭의 `Edit & Manage Citation(s)`에서 변환 인용을 선택할 수 있다.
- [ ] 각 인용이 올바른 traveling-library 레코드와 연결된다.
- [ ] `Update Citations and Bibliography`가 오류 없이 완료된다.
- [ ] 지정한 Output Style에 따라 인용 형식이 변경된다.
- [ ] 참고문헌 순서와 번호가 본문 인용과 일치한다.
- [ ] 다중 인용의 레코드 순서가 의도한 순서와 같다.
- [ ] 저자-연도형 인용의 저자·연도가 올바르다.
- [ ] DOI, PMID, 저널명, 권호, 페이지가 기대한 값으로 표시된다.
- [ ] XML로 가져온 라이브러리 레코드와 문서 내 traveling-library 레코드 사이에 잘못된 대체 또는 중복이 없다.

## H. Traveling Library 회수

- [ ] EndNote 탭에서 `Export to EndNote > Export Traveling Library`를 실행할 수 있다.
- [ ] 별도의 새 EndNote 라이브러리에 인용된 레코드가 회수된다.
- [ ] 회수된 고유 레코드 수가 문서에서 실제 인용된 고유 참고문헌 수와 일치한다.
- [ ] 회수된 레코드와 XML로 가져온 레코드의 제목, 저자, 연도, DOI 또는 PMID를 표본 비교한다.
- [ ] converter-side record number가 EndNote import 후 달라져도 제목·식별자 기반 연결이 정확한지 확인한다.

## I. 서식 보존 비교

- [ ] 굵게, 기울임, 밑줄, 위첨자, 아래첨자가 유지된다.
- [ ] 인용 앞뒤의 공백과 문장부호가 바뀌지 않았다.
- [ ] 표 셀 내부 인용이 셀 밖으로 이동하지 않았다.
- [ ] 머리글·바닥글·각주·미주·주석의 인용 표시가 유지된다.
- [ ] 문단 들여쓰기, 줄 간격, 탭, 목록 번호가 유지된다.
- [ ] 하이퍼링크 안의 인용과 링크 자체가 유지된다.
- [ ] 원본과 변환본의 주요 페이지를 육안으로 대조했다.

## J. 재변환과 멱등성

- [ ] 변환본을 다시 변환해도 새 `EN.CITE` 필드가 추가되지 않는다.
- [ ] 두 번째 출력의 가시 텍스트가 첫 번째 출력과 동일하다.
- [ ] 두 번째 보고서의 `converted_citations`가 0이다.
- [ ] 두 번째 실행의 XML·ENW·RIS에 불필요한 중복 레코드가 생기지 않는다.

## K. 실패 시 수집할 자료

- 원본 DOCX의 작업 사본
- 변환 DOCX
- XML·ENW·RIS
- 패키지 ZIP
- JSON 변환 보고서
- `PACKAGE_MANIFEST.json`
- Word 또는 EndNote 오류 메시지 전체
- Word와 EndNote의 정확한 버전·빌드
- 문제가 난 인용의 가시 텍스트
- `Alt+F9` 상태의 해당 필드 화면
- EndNote에서 문제가 난 레코드 화면
- 가능한 경우 최소 재현 DOCX

## 합격 기준

다음이 모두 충족되어야 합니다.

1. XML이 `EndNote Generated XML`로 가져와지고 레코드 수와 핵심 서지정보가 보고서와 일치한다.
2. 변환 DOCX가 Word에서 복구 없이 열린다.
3. `Update Citations and Bibliography`와 `Edit & Manage Citation(s)`가 정상 작동한다.
4. traveling library 회수 결과가 XML 라이브러리와 서지학적으로 일치한다.
5. 원본과 비교해 임상·과학 내용, 표·그림·각주·머리글·서식의 손실이 없다.
6. 패키지 manifest 검증이 통과한다.
