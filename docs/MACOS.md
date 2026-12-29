# Build easy latex for macOS

Use a Mac with macOS 13 or later and a native 64-bit CPython 3.13 or 3.14. A build targets the machine's own architecture. Build on both Apple Silicon and Intel if you plan to offer both versions.

1. Open Terminal in the extracted `easy-latex` folder. Run `bash macos/build.command`. Optionally add `--project "$HOME/Documents/Manuscript"` to compile a temporary copy.
2. In the new `dist/<architecture>-<timestamp>` directory, check `source-check.json` and `app-check.json`. Both should show `"ok": true`, `"initial_language": "en"` and the four entries under `languages`.
3. Verify the archive and the local signature with the commands below. Open `easy latex.app`. Switch languages from the globe, then relaunch the app to confirm the choice was saved.
4. Share the ZIP created by the build to preserve permissions and links. The default signature is ad hoc for local testing. Public distribution with a Developer ID and notarization requires a separate signing step.

## Mac에서 easy latex 빌드하기

이 저장소에는 Windows와 macOS가 공유하는 소스가 들어 있습니다. Mac 앱은 Mac에서 빌드합니다. CPU별로 독립적인 ZIP을 만들며 단일 Universal 앱을 생성하지 않습니다.

## 준비

- macOS 13 이상, 표준 64비트 CPython 3.13 또는 3.14, 첫 빌드에 필요한 인터넷 연결을 준비합니다. 무료 스레드 빌드와 별도 아키텍처의 에뮬레이션 환경은 피하세요.
- 소스 ZIP을 풀고 `README.md`, `run.py`, `macos`가 보이는 `easy-latex` 폴더에서 터미널을 여세요. 홈 디렉터리 아래에 로컬 사본을 두면 경로와 권한을 확인하기 쉽습니다.
- 앱 빌드에 MATLAB, Zotero, 모델 서버, 시스템 TeX 설치, 원고 데이터는 필요하지 않습니다.
- 저장소에서 받은 파일이 신뢰하는 배포자의 소스인지 확인하세요. 빌드 중 macOS의 보안 설정을 전역으로 해제할 필요는 없습니다.

## 한 번에 빌드하기

```bash
uname -m
bash macos/build.command
```

실행 권한이 보존되지 않은 ZIP도 위 명령으로 시작할 수 있습니다. `RS_PYTHON`을 지정하면 해당 Python을 사용합니다.

```bash
RS_PYTHON="$(command -v python3.13)" bash macos/build.command --source-only
```

기존 프로젝트 호환 시험은 다음과 같이 합니다. 경로는 `paper/main.tex`를 포함하는 상위 프로젝트 폴더입니다.

```bash
bash macos/build.command --project "$HOME/Documents/Manuscript"
```

- `--prepare-only`는 환경과 자료를 준비하며 소스 실행 명령을 보여 줍니다.
- `--test-only`는 환경을 준비하고 테스트를 수행합니다.
- `--source-only`는 테스트 후 소스 앱까지 점검합니다.
- 전체 빌드는 소스 검사와 패키징, Mac 앱의 로컬 서명 검사, 앱에서의 예제 컴파일과 Python 그래프 재생성을 거칩니다. 선택적인 프로젝트 검사는 원고 사본만 컴파일합니다.

## 결과 확인

`dist/arm64-날짜-시각/` 또는 `dist/x86_64-날짜-시각/` 안의 파일을 확인합니다. 빌드마다 다른 폴더를 만듭니다.

| 파일 | 확인 내용 |
| --- | --- |
| `easy latex.app` | 해당 Mac에서 실행할 앱 |
| `easy-latex_*_macOS_*.zip`, `.zip.sha256` | 앱과 비교용 체크섬. ZIP은 macOS의 ditto로 작성합니다. |
| `source-check.json`, `app-check.json` | `ok: true`, Python 그림, PDF 페이지, SyncTeX, 아키텍처, 화면 구성과 언어 전환 시험 |
| `project-check.json` | `--project` 지정 시 원고 사본의 검사 결과. 이 보고서는 공개 전에 개인 정보를 확인하세요. |

결과 폴더에서 확인하는 명령입니다.

```bash
shasum -a 256 -c easy-latex_*_macOS_*.zip.sha256
codesign --verify --deep --strict --verbose=2 "easy latex.app"
file "easy latex.app/Contents/MacOS/easy latex"
open "easy latex.app"
```

처음 실행하면 영어로 시작합니다. 시작 화면 오른쪽 위 지구본에서 한국어를 선택하고, 편집기 오른쪽 아래에서도 언어를 바꿔 보세요. 앱을 다시 열어 마지막 선택이 유지되는지 확인합니다. **Try tutorial**(예제 실습)에서 데이터 검토, 그림 갱신, 수치 승인, 복원을 수행하세요. 본문과 LaTeX 전환은 ⌘ + E, 컴파일은 ⌘ + Return입니다. MATLAB은 `/Applications/MATLAB_R20xx*.app`, Zotero는 `/Applications/Zotero.app` 등에서 감지하며 **External apps**(외부 프로그램 설정)에서도 지정할 수 있습니다.

## 다른 Mac으로 옮길 때

- 앱 상태와 소스는 따로 관리합니다. 기본 설정은 `~/Library/Application Support/RS Studio Local`, TeX 캐시는 `~/Library/Caches/RS Studio Local`에 있습니다. 프로젝트는 **그림 코드·데이터 포함 ZIP**으로 별도 전달합니다. 연결한 논문 PDF와 신뢰 권한은 새 컴퓨터에서 다시 지정합니다.
- 입력 파일의 상대 경로와 대소문자, 사용자 글꼴, 사용한 MATLAB 버전을 확인하세요. 플랫폼별 폰트와 렌더러 차이로 줄바꿈이나 배치가 달라질 수 있습니다.
- `.app`을 일반 ZIP 도구로 다시 압축하면 번들 내부 링크나 권한이 달라질 수 있습니다. 빌드에서 만든 ZIP을 사용하세요.
- 기본 앱은 로컬 테스트용 ad-hoc 서명입니다. Developer ID 서명과 공증을 한 빌드는 별도로 마련해야 합니다. [Apple의 배포용 서명 안내](https://developer.apple.com/documentation/xcode/creating-distribution-signed-code-for-the-mac)와 [공증 안내](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)를 참고하세요.

## Zotero 프로젝트 확인

빌드 검사의 `features` 목록에서 `zotero-projects-offline`을 확인하세요. 이 검사는 임시 프로젝트와 가상 서재를 사용하므로 계정 없이 실행됩니다. 실제 연동을 확인할 때는 별도의 시험용 서재와 예제만 사용하세요. **Zotero → Zotero에 저장…**으로 보낸 ZIP을 Mac과 Windows 양쪽에서 열고 한글 파일명, 참고문헌 연결, 그림 및 코드, PDF 재컴파일을 확인하세요. Zotero의 파일 동기화가 끝나기 전에는 다른 컴퓨터에서 최신 첨부파일을 읽지 못할 수 있습니다.

## Mac의 코딩 도우미에게 전달할 요청

> 이 폴더는 easy latex의 Windows 및 macOS 공용 소스다. README.md와 docs/MACOS.md를 읽고 현재 Mac의 CPU, macOS 버전과 Python을 확인하라. bash macos/build.command로 네이티브 앱과 ZIP을 만들고 실패 시 원인을 고쳐 다시 검사하라. 보고서와 체크섬, codesign 결과, 초기 영어 표시와 4개 언어 전환, 가상 사인파 예제 컴파일과 그림 갱신을 직접 확인하라. 원고 폴더를 제공받은 경우에만 --project로 원고 사본도 검사하라. 개인 파일을 패키지에 포함하지 말고 외부 게시나 인증서 사용은 하지 마라. 완료 후 앱, ZIP, 체크섬 경로와 아직 확인하지 못한 항목을 알려 줘.

[저장소 안내로 돌아가기](../README.md)
