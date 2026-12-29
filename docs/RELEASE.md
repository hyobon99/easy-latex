# Preparing a public release

- Run `python tools/source_archive.py` and inspect the contents against `tools/public-files.txt`. Extract the source ZIP into an empty directory for each native build.
- Run `.\windows\build.cmd` on Windows or `bash macos/build.command` on a Mac. Keep build reports, private projects and credentials out of public archives.
- Check the product name, version, English default, all four language choices and localized help in the packaged application. Open an existing manuscript in a test folder and verify that switching languages preserves the text, selection and review status.
- The package check must include `zotero-projects-offline`. For an end-to-end test, use a synthetic project in two dedicated test libraries. Verify personal-library saves, a missing attachment, a round trip, local-only closing and separate edits. A successful desktop save does not establish that a cloud upload finished.
- Review notices and corresponding sources for the components you ship. Sign where applicable, test the final files and verify your published checksums against them. Document the architectures and platforms you actually tested.

## 공개용 파일 만들기

## 소스 공개

1. 새 저장소에는 이 소스 폴더의 공개 파일만 넣습니다. 연구 프로젝트를 같은 폴더에 두지 마세요. 새로 추가한 소스와 공용 문서가 `tools/public-files.txt`에 있는지 검토하세요.
2. `python tools/source_archive.py`를 실행합니다. `dist` 안의 소스 ZIP과 `.zip.sha256`이 생성됩니다. 루트 폴더 이름은 `easy-latex`입니다. 같은 이름의 다른 ZIP은 덮어쓰지 않습니다.
3. ZIP을 새 빈 폴더에 풀고 그 안의 소스로 네이티브 빌드를 검증하세요. `.gitignore`와 `.gitattributes` 등 숨김 파일도 보존합니다.
4. 공개 저장소의 최상위에 `LICENSE`, `README.md`, `run.py`가 있는지 확인합니다. 해당 파일들을 담은 소스 디렉터리에서 Git에 추가할 파일을 검토합니다. 저장소가 다른 폴더를 가리키지 않는지 먼저 확인하세요.
5. Windows에서 Git에 추가했다면 `git update-index --chmod=+x macos/build.command`로 실행 비트를 설정할 수 있습니다. `bash macos/build.command`는 실행 비트가 없어도 작동합니다.
6. 시험 결과와 운영체제별 지원 범위를 릴리스 설명에 기록합니다. 배포 전에는 실제로 빌드한 OS와 소스 준비만 된 OS를 구분합니다. 소스만 먼저 공개할 수도 있습니다.

`editor/version.py`의 `VERSION`이 ZIP 파일명과 앱에 표시되는 버전입니다. `NATIVE_VERSION`은 숫자 세 개로 구성합니다. 소스 ZIP은 지정한 파일 목록과 고정된 파일 시각을 사용합니다. 인터프리터, 압축 구현과 도구 버전에 따라 네이티브 바이너리의 해시는 달라질 수 있습니다.

## 로컬에서 네이티브 빌드 검증

| 대상 | 명령 |
| --- | --- |
| Windows x64 | `.\windows\build.cmd` |
| macOS 13+ | `bash macos/build.command` |
| 모든 대상에서 의존성 준비와 단위 시험 | `python tools/build.py --test-only` |
| 기존 원고 사본 검사 포함 | `python tools/build.py --project "path to project"` |

기본 빌드는 독립적인 프로필에서 프로그램을 실행합니다. 다운로드는 Python 패키지 해시, Tectonic 공식 아카이브 해시·CPU 종류, TeX 번들 내 파일별 해시와 대조합니다. TeX 서버에서 범위 요청을 사용할 수 없으면 네트워크와 프록시를 확인한 뒤 다시 시도하세요. `--wheelhouse`는 Python 패키지에만 적용됩니다.

- `source-check.json`과 `app-check.json`에서 `ok`, `architecture`, `initial_language`(en), `languages`(en, ja, zh-CN, ko), `synthetic_plot_rendered`, 문서 쪽 수와 SyncTeX 행 수를 확인합니다.
- 새 사용자 프로필에서 예제 실습, 자동 저장, 수치 승인, 그림 속성, 인용, 투고 ZIP 재컴파일, 버전 복원을 테스트합니다. MATLAB·Zotero가 없는 경우와 설치된 경우를 구분하세요.
- 실패 로그, `project-check.json`과 개인 프로젝트를 GitHub에 함께 올리지 마세요. 사용자 홈 경로와 실제 문헌 정보가 포함될 수 있습니다.
- 생성된 ZIP은 전체를 풉니다. Windows는 `Get-FileHash -Algorithm SHA256 -LiteralPath '파일명.zip'` 결과를 `.sha256`과 대조합니다. Mac은 [빌드 문서](MACOS.md)의 검증 절차를 사용합니다.

## 바이너리도 올리기 전

easy latex 자체의 MIT 라이선스와 별도로 [외부 구성요소의 조건](../THIRD_PARTY.md)을 검토합니다. 각 플랫폼의 실제 파일 구성을 확인해야 합니다.

- 빌드된 앱의 `licenses/packages/COMPONENTS.json`과 동봉한 고지문을 확인합니다. Windows는 `_internal`, macOS는 `Contents/Resources` 아래에 있습니다.
- `python tools/qt_sources.py`는 `tools/qt-sources.json`의 버전과 해시로 Qt Base, SVG, Image Formats, 번역, PySide 및 Shiboken의 원본 소스를 `dist/qt-sources-6.11.3`에 준비합니다. 해당 폴더의 원본 파일과 체크섬을 함께 제공합니다. 앱에 실제로 포함된 모듈과 해당 배포판의 빌드 과정, 패치, 추가로 필요한 소스와 고지가 있는지 확인하세요.
- 위 도구는 선택한 Qt 구성요소만 다룹니다. TeX 자료, 폰트, PDFium, Tectonic과 그 종속성 등은 각각 별도 확인 대상입니다. 사용자가 보유한 저널 양식, 모델 가중치와 논문 자료를 앱에 추가하지 마세요.
- 기본 Windows 실행 파일은 코드 서명 인증서가 없고 Mac은 로컬 ad-hoc 서명입니다. 정식 배포 서명이나 공증을 추가했다면 앱을 다시 시험한 뒤 압축 및 해시 계산을 다시 수행하세요.
- 공개에 필요한 권리와 파일 구성을 확인하기 전에는 이 저장소의 소스와 사용자가 직접 빌드하는 절차를 제공하는 편이 좋습니다.

## 배포 후 문제 보고

새 릴리스마다 편집기 버전, 플랫폼과 CPU, 시험한 Python 버전, 주요 변경과 알려진 제약을 기록합니다. [기여 방법](../CONTRIBUTING.md) 및 [보안 안내](../SECURITY.md)에 따라 재현이 가능한 가상 예제를 이용하세요.
