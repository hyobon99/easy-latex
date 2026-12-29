# Projects and compatibility

Open an existing RS Studio folder containing `paper/main.tex` with **Open folder**. The file layout and identifiers are unchanged. Back up your project before editing. A successful build updates `paper/main.pdf`. Switching the interface language preserves your manuscript, plot code, citation keys, review statuses and translation target. The language preference is stored separately on your computer.

## 프로젝트와 기존 버전 호환성

## 이전 프로젝트 열기

1. 기존 프로젝트의 `paper/main.tex`와 `plots`를 같은 폴더에 둡니다. 이전 앱의 실행 파일과 런타임은 옮길 필요가 없습니다. 먼저 별도 위치에 백업하거나 프로젝트를 복제합니다.
2. 첫 화면에서 **폴더 열기**로 프로젝트 루트, `paper` 폴더 또는 `paper/main.tex`를 고릅니다. 기존 `rsstudio.json`의 버전 2 그림 이름과 설명을 읽을 수 있습니다. 프로젝트 열기만으로 수치 연결이나 그림 재작성을 실행하지 않습니다.
3. 기존 `paper/main.pdf`는 성공한 컴파일에서 갱신됩니다. `.session`이 생길 수 있습니다. 기존 원고 파일을 보존하려면 사본에서 시작하세요. 새 기능을 사용하면 별도 파일이 추가됩니다.
4. **프로젝트 버전과 심사 답변**에서 현재 버전을 보관합니다. 글의 인용, PDF 페이지, 그림의 축 단위와 파일 연결을 확인하고 편집을 시작합니다.

2.x에서 3.x로의 입력 호환을 우선합니다. 이전 앱이 3.x 전용 설정이나 주석을 저장·보존한다고 보장할 수 없습니다. 버전 간 이동 시 완전한 폴더 사본을 따로 보관하세요.

## 파일 배치

| 위치 | 내용 |
| --- | --- |
| `paper/main.tex` | 편집하는 대표 원고. UTF-8, BOM 또는 기존 CRLF 유지 |
| `paper/*.bib`, `paper/*.cls`, 하위 폴더 | 원고에서 사용하는 데이터베이스와 저널 양식·포함 파일 |
| `paper/Fig1.pdf` | 현재 적용한 그림 |
| `plots/Python/Fig1.py`, `plots/MATLAB/Fig1.m` | 같은 ID의 편집 가능한 코드 |
| `plots/data` | 원본 입력. 분석 결과 요약 파일을 함께 둘 수 있음 |
| `plots/settings`, `plots/maps` | 그림 스타일, 해당 PDF에 맞는 곡선과 표본 위치 |
| `plots/original`, `plots/inbox` | 초기 그림 보관 및 외부 프로그램 출력 대기 폴더 |
| `rsstudio.json`, `analysis.json` | 그림 설명, 입력 관계와 기록 시점의 파일 해시 |
| `results.json`, `paper/rs-values.tex` | 승인한 계산식·입력과 원고에서 사용할 숫자 |
| `links.json`, `evidence.json` | 인용 키 연결 및 발췌와 근거 메모 |
| `tracked-edits.json` | 수정편집을 처음 사용한 뒤 생기는 변경 표시, 색, 사유 및 삭제한 내용 |
| `reviews.json`, `lab.json`, `journal.json` | 검토 의견, 프로젝트 용어와 저널 설정 |
| `.session` | 자동 저장 기록, 미리보기, 임시 컴파일, 버전 ZIP과 편집 복구 기록. 공개·투고용이 아님 |

`results.json`과 `rs-values.tex`는 앱에서 함께 관리합니다. 이미 같은 이름의 사용자 TeX 파일이 있으면 덮어쓰지 않습니다. 연결한 값은 `\input{rs-values.tex}`와 `\RSvalue{Key}`를 사용하므로 앱 없이도 필요한 파일을 함께 컴파일할 수 있습니다.

## 외부 LaTeX 가져오기

- 대표 `.tex` 파일을 직접 선택하면 파일 이름으로 찾은 의존 자료만 가져옵니다. `\input`, `\include`, `\graphicspath`, `\includegraphics`, `\bibliography` 등 일반 명령을 지원합니다. 매크로로 계산되는 이름이나 폴더 밖의 파일은 수동으로 확인하세요.
- 전용 폴더를 선택하면 지원하는 원고 자료를 새 작업 폴더로 복사합니다. 서로 무관한 원고가 모인 폴더 전체를 선택하지 마세요. ZIP은 루트의 대표 원고를 찾고 구성 파일을 검사합니다. 여러 후보가 모호하면 압축을 푼 후 대표 파일을 직접 선택하세요.
- 일반 원고는 대표 파일을 `paper/main.tex`로 가져옵니다. 상대 경로는 대표 파일 위치를 기준으로 합니다. 단일 파일 가져오기는 외부 그림 코드까지 자동으로 가져오지 않습니다.
- 별도 `.tex`를 편집하려면 탐색 패널에서 원고 파일을 엽니다. 본문 편집·수치 연결·SyncTeX 위치 이동의 중심은 `main.tex`입니다. 타 편집기의 모든 매크로, BibLaTeX 백엔드 및 외부 실행 기능을 에뮬레이션하지 않습니다.

## 그림 코드 규약

`starter/plots`의 파일을 예제로 사용하세요. 앱은 스크립트를 임시 폴더에 배치하고 다음 환경 변수를 전달합니다.

| 변수 | 값 |
| --- | --- |
| `RS_FIG_DATA` | 입력 폴더의 절대 경로 |
| `RS_FIG_OUTPUT` | 이번 미리보기 출력 폴더 |
| `RS_FIG_STYLE` | 글자·선·범례·패널 설정 JSON 경로 |

한 페이지 PDF를 지정된 폴더의 `<그림 ID>.pdf`로 저장하세요. MATLAB은 `<그림 ID>.fig`도 저장할 수 있습니다. 그림 속성 도구는 Matplotlib 및 지원되는 MATLAB 선 그래프에서 동작합니다. 직접 작성한 복잡한 레이아웃은 코드 탭에서 조정하세요. 점이 많은 곡선은 선택용 좌표 정보를 줄여 기록할 수 있습니다. 실제 분석 표본 수는 코드와 원본 데이터에서 확인합니다.

새 그림은 원고 끝의 참고문헌 앞에 들어갑니다. 표와 그림을 별도 파일에 두는 프로젝트는 생성 후 배치를 확인하세요. 전용 계측 라이브러리가 필요한 스크립트는 외부 환경에서 실행하고 PDF를 가져오거나 소스 환경에 필요한 패키지를 추가할 수 있습니다.

## 본문 수정 기록

- `paper/main.tex`는 수정본 자체를 담습니다. 오래된 편집기나 다른 LaTeX 환경에서도 그대로 빌드할 수 있습니다. 현재 버전의 본문 보기에서만 취소선과 사유가 보입니다.
- 재실행할 때 수정 기록은 동일한 소스 문단과 연결합니다. 다른 도구가 문단까지 바꾸어 위치를 확인할 수 없으면 **변경 → 분리됨**에서 이전 문구를 확인합니다. 수락·거절은 연결이 유효한 기록에만 적용합니다.
- `tracked-edits.json`의 버전은 1입니다. `rows`에는 현재 소스 줄과 표시할 조각이, `marks`에는 식별자별 색, 시간과 사유가 들어갑니다. 공유 전에 삭제한 내용, 메모와 이전 프로젝트 버전을 검토하세요.
- 파일이 외부에서 바뀐 경우 자동 덮어쓰기를 중지합니다. 현재 창 또는 디스크 기록을 선택합니다. 이 창의 기록 사본은 `.session/pending-tracked-edits.json`에 보존됩니다. 번역 키와 결과는 프로젝트의 어떤 파일에도 기록하지 않습니다.

## 자료 전달

- 프로젝트 ZIP은 지원 파일과 SHA-256 목록을 저장합니다. `.session`, 임시 출력, 앱별 신뢰 기록과 개인 설정은 공유되지 않습니다. 이전 편집 시점이 필요하면 해당 시점의 버전 ZIP도 별도로 내보내세요.
- 투고 제출물에는 표와 그림 및 TeX 의존 파일이 필요합니다. **제출 파일**에서 목록을 확인하고 새 폴더에서 검증하세요. 제출본에는 원고의 명령이 직접 참조하는 CSV 등이 포함될 수 있습니다.
- 공저자에게는 공개 가능한 연구 파일만 전달하세요. 대용량 ZIP은 파일 수 25,000개와 전체 약 8 GiB의 제한이 있습니다. 수치 계산용 파일은 96 MiB, 100만 행, 500만 셀, 4096열 이내입니다. 여러 열의 NPZ는 길이가 같은 1차원 수치 배열을 사용합니다.
- Windows와 macOS에서 대소문자를 일관되게 쓰고 경로를 짧게 유지하세요. 파일명 충돌, 상위 경로, 예약 이름과 링크가 있는 압축 파일은 거부될 수 있습니다.
