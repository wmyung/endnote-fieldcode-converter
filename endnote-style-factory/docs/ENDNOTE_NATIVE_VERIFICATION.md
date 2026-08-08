# EndNote 네이티브 검증

## 왜 필요한가

EndNote 공식 문서는 Output Style Editor의 템플릿, reference type, 이름 목록, 정렬, 레이아웃과 "Save As" 절차를 설명하지만 `.ens` 전체 바이너리 직렬화 사양을 공개 문서로 제공하지 않습니다. 따라서 내부 구조를 추론하여 생성한 파일은 구조 자가검증만으로 EndNote 호환성을 단정할 수 없습니다.

EndNote Style Factory는 이 문제를 다음과 같이 처리합니다.

- 기존 유효 `.ens`만 시드로 사용
- 미해석 데이터를 원본 바이트로 보존
- 수정 후 재파싱과 의미 자가감사
- 최종 단계에서 EndNote가 직접 열고 저장
- 네이티브 저장 실패 시 최종 승인 차단

## Windows

### 요구사항

- EndNote 20, 21 또는 2025
- Python 패키지의 `[windows]` extra
- 데스크톱 세션에서 실행

```powershell
python -m pip install -e ".[windows]"
```

### 동작

1. EndNote 실행 파일을 자동 탐색하거나 사용자가 지정합니다.
2. `.draft.ens`를 인수로 EndNote를 실행합니다.
3. 요청한 파일명 또는 내장 스타일 제목과 일치하는 EndNote Style Editor 창이 보일 때까지 기다립니다.
4. 일치하는 창에만 Save 단축키를 보냅니다.
5. 파일 수정 시각 변화를 확인합니다.
6. 저장된 파일을 다시 파싱합니다.

원격 세션, 잠금 화면, 다른 modal dialog, EndNote의 이미 열린 창이 자동화를 방해할 수 있습니다. 차단 보고서의 process ID와 오류를 확인합니다.

## macOS

### 요구사항

- EndNote 20, 21 또는 2025
- Terminal/Python의 손쉬운 사용 권한

### 동작

1. Spotlight metadata로 EndNote 앱을 찾습니다.
2. `open -a`로 `.draft.ens`를 엽니다.
3. EndNote 프로세스가 시작되고 전면 창 제목이 요청한 스타일과 일치하는지 확인합니다.
4. 일치하는 창에서만 AppleScript/System Events로 Save를 호출합니다.
5. 파일 수정 시각을 확인합니다.
6. 저장된 파일을 다시 파싱합니다.

AppleScript가 Save를 호출하지 못하면 시스템 설정에서 손쉬운 사용 권한을 확인합니다.

## 승인 상태

- `verified=false, kind=endnote_draft`: 내부 자가검증만 통과
- `verified=false, ENDNOTE_NATIVE_VERIFICATION_FAILED`: EndNote 검증 실패
- `verified=true, kind=endnote_style`: EndNote 저장과 재파싱을 모두 통과

## 수동 확인

자동화가 실패하더라도 생성된 `.draft.ens`는 보존됩니다. 다음 절차로 원인을 구분할 수 있습니다.

1. EndNote에서 `.draft.ens`를 직접 엽니다.
2. Style Editor가 오류 없이 열리는지 확인합니다.
3. "File > Save As"로 별도 이름에 저장합니다.
4. 저장본을 `ensf inspect-ens saved.ens`로 검사합니다.
5. 실제 문헌 10종 이상에서 출력 회귀시험을 수행합니다.

수동 확인은 자동 `verified=true` 플래그를 부여하지 않습니다. 투고에 사용할 파일은 실제 원고에서 추가 검토해야 합니다.
## 검증 우회 방지

배포 코드에는 환경변수나 숨은 플래그로 native verification을 성공 처리하는 경로가 없습니다. 자동시험은 production 함수를 직접 변경하지 않고 시험 함수 주입으로만 성공 경로를 검증합니다.

