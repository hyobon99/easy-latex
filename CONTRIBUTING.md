# 기여하기

작은 재현 예제와 함께 증상, 기대 동작, 운영체제와 CPU, 앱 버전, 설치한 외부 도구를 알려 주세요. 개인 원고나 실험 데이터는 제외하세요. 보안 문제는 [보안 안내](SECURITY.md)를 따릅니다.

## 소스 구조

- `run.py`는 소스와 패키지의 공통 진입점입니다. `editor/host.py`는 플랫폼별 경로와 실행 환경을 다룹니다.
- `editor/studio.py`, `editor/desk.py`와 각 `*_ui.py`가 화면을 구성합니다. 순수 데이터 처리와 파일 변경은 가능하면 UI와 분리합니다.
- `editor/workspace.py`는 컴파일, `project_io.py`와 `paper_files.py`는 가져오기 및 내보내기를 처리합니다.
- `metrics.py`, `provenance.py`, `figtools.py`와 `plot_design.py`는 데이터 연결과 그림 렌더링을 담당합니다. MATLAB의 보조 코드는 `resources/rs_designer.m`에 있습니다.
- `zlibrary.py`, `evidence.py`, `journal.py`, `preflight.py`, `revisions.py`, `assistance.py`는 문헌·제출·검토 기능을 처리합니다.

## 변경 검증

1. `python tools/build.py --prepare-only`로 해당 플랫폼의 테스트 환경을 준비합니다. 표준 CPython 3.13 또는 3.14를 사용합니다.
2. 버그는 가능한 한 합성 자료로 재현하고 `tests`에 회귀 시험을 추가합니다. 실제 계정이나 프로젝트를 자동 시험에 넣지 않습니다.
3. 새 공용 파일을 `tools/public-files.txt`에 등록합니다. 패키지를 변경했다면 두 플랫폼의 잠금 파일, 해시, 라이선스 안내도 확인합니다.
4. `python tools/build.py --test-only`와 `python tools/build.py --source-only`를 실행합니다. 패키징 변경은 적용한 운영체제에서 전체 빌드도 시험합니다.
5. 변경 범위와 검증 결과, 미확인 환경을 설명합니다. 기존 프로젝트의 읽기 호환과 사본 복원, 선택적 통합의 비활성 상태를 유지하세요.

이 저장소에 기여하는 코드는 [MIT 라이선스](LICENSE)로 배포할 권한이 있어야 합니다. 외부 자료는 출처와 적용되는 라이선스를 명확히 표시하세요.
