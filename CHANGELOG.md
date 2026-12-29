# easy latex release notes

## 3.1.0

- Save an editable project to the personal Zotero desktop library, sync its stored ZIP through Zotero Storage or WebDAV and open it on another computer. A preview lists included files and the compressed size.
- Continue a matching local copy, open older versions in new folders and keep parallel edits separate. Linked projects can remind you to save a version before closing. Project records stay out of citation search.
- Added an offline round-trip check to the Windows and macOS build and instructions in all four languages. Projects that do not use Zotero still open locally.

## 3.0.0

- RS Studio is now **easy latex**. Windows and macOS builds use the new app name and icon.
- English is the default. Select 日本語, 简体中文 or 한국어 from the globe on the start screen or in the editor. The interface and offline guide switch immediately. Your choice is saved on the device.
- Switching languages preserves the active document, selection, undo history, review data and translation target. Existing project files, linked values and previously configured tools continue to work.
- Improved the layout of compact windows and fixed a refresh that could run after the editor closed.
- Source and packaged checks now verify all four languages, including the offline guides and the standard Qt buttons.

### Earlier release candidates

## 3.0.0-rc.2

- 본문 편집에서 `\` 명령 목록, 공백 자동 변환, 인수형 수식 입력과 138개 명령의 오프라인 PDF 검사를 추가했습니다.
- 인용을 클릭해 Zotero의 PDF 또는 서지 항목으로 이동하고 저장된 원문을 별도 창에 띄울 수 있습니다. 묶음 인용과 선택 인수도 지원합니다.
- 수정편집에서 삭제 취소선, 추가 색상, 변경 사유, 문장 위 안내, 개별 및 일괄 수락·거절을 지원합니다. 수정 표시는 원고와 분리해 프로젝트에 보관합니다.
- 선택한 본문만 Google Cloud Translation으로 보내는 드래그 번역을 추가했습니다. 직접 켰을 때만 동작합니다. 응답으로 원고를 자동 교체하지 않습니다.
- 오프라인 수학 기호를 위한 AMSFonts 파일과 라이선스, 편집 및 번역 회귀 테스트를 보완했습니다.

## 3.0.0-rc.1

Windows와 macOS 공통 소스, 로컬 작업과 무료 공개를 위한 릴리스 후보입니다.

- 프로젝트 시작 화면, 예제 실습, 목차·그림·표·문헌·데이터 탐색과 LaTeX 가져오기를 추가했습니다.
- 입력 자료와 그림·코드의 변경을 확인하고, 같은 계산값을 여러 문장과 표에 연결한 뒤 선택 승인할 수 있습니다.
- 선과 표본 확인, 범례 이동, 패널·축 설정, 일괄 스타일 미리보기 및 코드 생성 기능을 추가했습니다.
- 표와 수식 편집, 인용 점검, 로컬 Zotero 서재·PDF 근거 메모, 문헌 지형도와 검토 파일 교환을 지원합니다.
- 프로젝트 버전 비교와 별도 폴더 복원, 심사 답변서, 저널 사본, 그림 품질 확인과 제출 자료 검사를 추가했습니다.
- 원고 점검과 선택적 모델 연동에서 전송 내용과 변경사항을 직접 검토할 수 있습니다.
- 내장 PDF 처리를 PDFium 기반으로 전환했습니다. 공개 소스에는 개인 원고, 실험 데이터, 저널 클래스 및 모델 파일을 포함하지 않습니다.
- Windows x64, Apple Silicon, Intel Mac의 네이티브 빌드, 의존성 해시와 자동 검사를 정리했습니다.

### 이전 프로젝트

2.x의 원고 및 그림 배치를 유지합니다. 자동 저장과 PDF 재생성은 열린 작업 폴더에서 수행됩니다. 새 기능을 사용하기 전 [기존 프로젝트 안내](docs/PROJECTS.md)를 확인하세요.

### 확인할 제약

외부 앱 기능은 해당 설치와 권한이 있어야 동작합니다. 고급 LaTeX 매크로, 그림의 사용자 정의 객체, Biber 전용 서지 옵션과 익명 심사용 메타데이터는 사람이 검토해야 합니다. 플랫폼별 실행 파일은 해당 OS에서 빌드하고 시험합니다.
