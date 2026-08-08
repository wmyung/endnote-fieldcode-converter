# 알려진 제한

## 1. 실제 EndNote E2E 검증 환경

이 릴리스의 자동시험은 Linux 빌드 컨테이너에서 수행되었습니다. 해당 환경에는 라이선스된 EndNote가 없으므로 실제 EndNote 20/21/2025의 GUI 열기·재저장 E2E는 실행되지 않았습니다. 코드에는 Windows/macOS native finalizer와 strict gate가 구현되어 있으며, 사용자 환경에서 EndNote가 실제로 저장하기 전에는 최종 `.ens`를 verified로 표시하지 않습니다.

## 2. `.ens` 직렬화

공개된 전체 바이너리 사양을 확인하지 못했으므로 빈 파일에서 `.ens`를 생성하지 않습니다. 역사적 Zotero 파서가 처리하던 노드 구조를 바탕으로 유효 시드의 특정 필드를 수정하고, 미해석 영역을 보존합니다. 현재 파서가 byte-exact round-trip하지 못하는 시드는 거부합니다.

## 3. 지원 reference type

직접 패치 코드가 확인된 유형은 Generic, Journal Article, Book, Thesis, Conference Proceedings, Personal Communication, Newspaper Article, Book Section, Magazine Article, Edited Book, Report, Patent, Web Page, Bill, Legal Case, Manuscript, Conference Paper입니다.

Dataset, Software, Preprint 등은 스타일 스키마와 미리보기에는 표현할 수 있지만 현재 ENS type code를 verified로 보지 않으므로 직접 `.ens` 패치는 차단합니다. Generic fallback 또는 EndNote Style Editor에서의 수동 추가가 필요합니다.

## 4. 저널 약어

`journal_name=abbreviation_1/2/3` 규칙은 설계도와 미리보기에 반영됩니다. `.ens` 내부의 정확한 Journal Names 옵션과 사용자의 Term List 상태는 EndNote 버전 및 라이브러리에 의존하므로 시드 설정을 보존하고 경고합니다.

## 5. 문단 레이아웃

line spacing과 entry 간 space는 설계도에 기록되지만 현재 바이너리 패치에서는 시드 값을 보존합니다. hanging indent는 지원합니다.

## 6. 제목 대소문자

EndNote 전역 Title Capitalization의 as-is, title, sentence 일부를 매핑합니다. 특정 단어 보호, 학명, 약어, 고유명사의 예외는 EndNote 데이터의 capitalization과 Change Case 목록에 영향을 받습니다.

## 7. 조건부 문장부호

prefix/suffix로 연결된 문장부호는 필드 누락 시 함께 제거됩니다. 복잡한 adjacent text linking, singular/plural, 특수 separator 규칙은 시드 구조에 따라 지원 정도가 달라질 수 있습니다. 검증 예시를 충분히 제공해야 합니다.

## 8. PDF

텍스트 레이어가 있는 PDF만 지원합니다. 스캔 PDF에 OCR을 자동 적용하지 않습니다. 스캔 문서는 텍스트로 변환한 뒤 입력하십시오.

## 9. 동적 웹페이지

JavaScript 실행이 필요한 페이지는 정적 HTTP 응답에 reference 규정이 없을 수 있습니다. 브라우저에서 본문을 복사하거나 페이지를 HTML/PDF로 저장해 업로드하십시오.

## 10. LLM 품질

작은 로컬 모델은 긴 reference 예시에서 필드 경계, 저자 수 규칙, 조건부 punctuation을 잘못 추론할 수 있습니다. 이 프로그램은 그런 결과를 검출하도록 설계했지만, 제공되지 않은 예시의 모든 edge case를 증명할 수는 없습니다. 실제 원고 회귀시험이 필요합니다.

## 11. 원격 LLM 명시적 허용

기본적으로 공개 FQDN의 LLM 주소는 차단됩니다. 사내 FQDN처럼 구문만으로 사설 여부를 증명할 수 없는 주소도 차단될 수 있으며, 사용자가 `allow_remote_endpoint`를 명시적으로 켜야 합니다. 이 경우 소스가 해당 서버로 전송되는 점을 별도로 검토해야 합니다.

## 12. 엄격 `.ens` 백엔드에서 차단되는 규칙

다음 항목은 스타일 스키마·설계도·미리보기에는 표현할 수 있으나 현재 검증된 바이너리 패치가 정확히 직렬화한다고 증명하지 못했으므로 `strict_native`에서 blocker로 처리합니다. `draft`에서는 경고를 남기며 verified로 표시하지 않습니다.

- 세그먼트별 강제 대소문자 변환
- 필드가 없을 때도 남아야 하는 비조건부 affix
- 별도의 subsequent citation template
- 이름·이니셜·연도 접미사 disambiguation 옵션
- 사용자 정의 숫자 범위 구분자
- 반복 저자 생략 또는 대시 치환
- 문맥 의존형 마지막 저자 구분자
- 내림차순 sort key
- 전역 lower/upper/small-caps 제목 변환

저널명 약어 선택, line spacing, entry 간격은 시드 값을 보존하므로 엄격 모드에서도 경고가 남습니다. EndNote Style Editor와 실제 원고에서 별도로 확인해야 합니다.

