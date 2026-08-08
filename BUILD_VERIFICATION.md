# 빌드 및 회귀시험 검증 보고서

- 빌드명: EndNote Field Code Converter Hardened 2.0.2
- 버전: `2.0.2-hardened`
- 검증일: 2026-08-08 (KST)
- 사용자 제공 ZIP SHA-256: `3b3ebb40ae6b02cf1791855dc37ffcc546ea2ff0257a4693fb93ace7f1a43cba`
- 핵심 스크립트 SHA-256: `d486a46631567685805b6b1d70efbde6257ea7e8cd5d598197e740b4da99b382`
- 회귀시험 SHA-256: `1474e4ca06faa4ffdb80a9ff324e8e160fcb037311c9ff876cf5652b86f55c93`

## 1. 검증 환경

```text
Python 3.12.13
lxml 6.0.2
macOS 26.5.1 arm64
```

실행 의존성은 `requirements-hardened.txt`의 `lxml>=4.9`입니다.

## 2. 사용자 제공본에서 발견한 문제와 수정

사용자가 제공한 2.0.0 ZIP은 합성 fixture의 9개 시험을 통과했지만 실제 원고에서는 strict 분석에 실패했습니다.

- `References` 뒤의 표·도형·후속 문단까지 98개 참고문헌으로 잘못 읽음
- 본문 위첨자뿐 아니라 표지의 소속 번호와 소수·통계값 조각을 인용으로 오인함
- 바깥 `EN.CITE`와 중첩 `EN.CITE.DATA`에 같은 `w:fldData`를 중복 저장함
- XML/ZIP 입력 자원 제한과 컨테이너 경계 검사가 충분하지 않음

2.0.1~2.0.2에서는 참고문헌을 제목의 직접 형제인 연속 번호 문단으로 제한하고, 본문 시작점·인용 계열 선택·통계값 보호 규칙을 추가했습니다. 서로 다른 인라인 wrapper에 연속된 위첨자도 각각의 인용으로 분리합니다. 인용 범위는 동일한 즉시 XML 컨테이너 안에서만 편집하고, `w:fldData`는 중첩 `EN.CITE.DATA` 시작 필드에 한 번만 저장합니다. 비수정 ZIP member는 다시 직렬화하지 않습니다.

## 3. 자동 검증

```bash
python verify_hardened_build.py
```

결과:

```text
바이트코드 컴파일: 통과
CLI --help: 통과
자동 회귀시험: 13/13 통과
Hardened build verification: PASSED
```

회귀시험은 다음을 포함합니다.

1. 보이는 텍스트·문자 속성·비수정 ZIP member 보존
2. `EN.CITE`/중첩 `EN.CITE.DATA`/`EN.REFLIST` 필드 스택과 단일 `fldData` 연결 검증
3. 재변환 idempotence
4. strict 미해결 차단과 수동 매핑
5. 복잡한 run 및 서로 다른 XML 컨테이너를 가로지르는 범위의 안전 차단
6. 디지털 서명 패키지 차단과 in-place 백업
7. RIS, ENW, BibTeX, JSON/CSL-JSON 파서
8. 참고문헌 연속 번호 경계
9. 표지 소속 번호와 소수·신뢰구간 조각 오탐 방지
10. 서로 다른 인라인 wrapper에 연속된 위첨자 인용의 독립 변환

## 4. 실제 제공 DOCX E2E

개인 원고 내용은 저장소나 보고서에 포함하지 않고, 사용자가 제공한 29쪽 작업 사본으로 로컬 검증했습니다.

```text
status: converted
references: 23
references_parsed: 23
citation_candidates: 24
converted: 24
unresolved: 0
bibliography_wrapped: 1
modified_members: word/document.xml
unchanged_member_byte_hashes_preserved: true
visible_text_and_character_properties_preserved: true
staging_zip_test: passed
staging_reopen: passed
```

필드 검증:

```text
ADDIN EN.CITE fields: 24
ADDIN EN.CITE.DATA fields: 24
ADDIN EN.REFLIST fields: 1
decoded w:fldData payloads: 24
field errors: 0
```

원본과 변환본을 LibreOffice 기반 렌더러로 29쪽 모두 렌더링했습니다. 페이지 수는 동일하고 24쪽은 픽셀 단위로 동일했습니다. 인용 field가 삽입된 5쪽의 차이는 인용 주변의 미세한 글자 배치뿐이며, 전체 contact sheet와 해당 페이지를 확인한 결과 겹침·잘림·빈 페이지·표/도형 붕괴는 없었습니다.

## 5. 안전성 판정

다음 조건에서는 strict 모드가 최종 DOCX를 기록하지 않습니다.

- 미해결 또는 존재하지 않는 참고문헌 번호
- 인용 범위를 동일한 안전 컨테이너에서 분리할 수 없음
- 기존 비-EndNote field와 충돌
- 보이는 텍스트나 문자 속성 변화
- field begin/separate/end 또는 `EN.CITE.DATA` 연결 오류
- Base64/EndNote XML 검증 실패
- staging ZIP·재개봉·비수정 member 해시 검증 실패
- 손상·암호화·디지털 서명 패키지
- ZIP 경로 탈출, 중복 member, 과도한 member/전체 크기 또는 압축률
- `DOCTYPE` 또는 외부 엔터티가 포함된 XML

## 6. 남은 수용시험 경계

이 환경에는 Microsoft Word용 EndNote CWYW 추가 기능이 없으므로 다음 proprietary 동작은 자동 검증하지 못했습니다.

- EndNote가 생성 필드를 편집 대상으로 여는지
- `Edit & Manage Citation(s)`에서 traveling-library 레코드를 표시하는지
- `Update Citations and Bibliography` 후 선택한 출력 스타일로 갱신되는지

OOXML 구조는 공개 Word complex-field 규칙과 관찰된 `ADDIN EN.CITE { ADDIN EN.CITE.DATA }` 패턴에 맞추고 정적·재개봉 검증을 통과했습니다. 최종 애플리케이션 수준 수용은 `WORD_ENDNOTE_ACCEPTANCE_CHECKLIST_KO.md`에 따라 Word+EndNote에서 수행해야 합니다.

## 7. 종합 판정

- 2.0.0 사용자 제공본: 실제 원고 E2E 실패
- 2.0.2 보완본: 자동 시험 13/13 및 실제 원고 24/24 인용 변환 통과
- DOCX ZIP·XML·field 구조·보이는 텍스트·문자 속성·비수정 member 보존: 통과
- 29쪽 렌더링: 통과
- Microsoft Word + EndNote CWYW proprietary 수용시험: 별도 확인 필요
