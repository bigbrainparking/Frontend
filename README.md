# 광주시 축제기간 주차구역 운영 지원

광주시 축제 운영 담당 공무원을 위한 장애인전용 주차구역 관리 Streamlit 프론트엔드입니다. 홈에서 기준일별 운영 요약을 보고, 사전 준비·현장 관리·관리 지도·운영 결과·장비 현황·전체 통계에서 관련 정보를 조회할 수 있습니다. 체크리스트, 탐지 확인·메모, 보고서 열람 변경은 현재 시연 세션에 유지됩니다.

## 구현 범위와 데이터 저장

ADM-01~08의 주요 화면과 위반 의심 상세 조회·처리를 구현했습니다. 현재는 `mocks/`의 JSON 파일로 독립 실행하며 실제 백엔드 API와 AI 모델은 아직 연결하지 않았습니다. 체험 중 변경한 내용은 원본 JSON이나 서버에 저장되지 않습니다. 다른 사용자와 공유되지 않으며 세션이 종료되면 사라집니다.

## 설치 및 로컬 실행

Git과 Python을 먼저 설치하세요. Windows에서 검증한 실행 환경은 Python 3.14.5와 Streamlit 1.68.0입니다. Streamlit은 `requirements.txt`에 포함되어 있습니다.

### 저장소 내려받기 (공통)

```sh
git clone https://github.com/bigbrainparking/Frontend.git
cd Frontend
```

이후 명령은 `app.py`가 있는 프로젝트 폴더에서 실행합니다. 가상환경의 Python을 직접 호출하므로 별도로 활성화할 필요가 없습니다.

### Windows PowerShell (실행 확인)

처음 설치할 때 가상환경을 만들고 패키지를 설치합니다.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

설치가 끝났거나 기존 가상환경이 준비되어 있으면 다음 명령으로 실행합니다.

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### Ubuntu/Linux (미검증)

아래는 Python 3.14와 `venv`를 사용할 수 있는 환경을 가정한 예시입니다. Linux에서 패키지 설치와 앱 실행은 아직 검증하지 않았습니다.

```bash
python3.14 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python -m streamlit run app.py
```

### 접속 및 종료

브라우저에서 [http://localhost:8501](http://localhost:8501)을 열면 홈 대시보드와 사이드바가 표시됩니다. 상단의 시연 기준일에서 프리셋이나 직접 날짜를 선택할 수 있습니다. 종료하려면 실행 중인 터미널에서 `Ctrl+C`를 누릅니다.

## 프로젝트 구조

| 위치 | 역할 |
| --- | --- |
| `app.py` | Streamlit 진입점, 데이터 소스 선택, 현재 페이지 실행 |
| `.streamlit/config.toml` | 밝은 본문, 네이비 사이드바, 파란 강조색의 기본 테마 |
| `views/` | 홈, 사전 준비, 현장 관리, 관리 지도, 운영 결과, 장비 현황, 전체 통계 |
| `views/details/` | 구역, 탐지 목록, 위반 의심 기록, 장비 상세 |
| `components/` | 레이아웃, 카드, 상태 배지, 차트, 개략도 공통 UI |
| `domain/` | 내부 데이터 모델, 운영 규칙과 집계 로직 |
| `data/` | 공통 데이터 접근 인터페이스와 로컬 JSON 연결 |
| `mocks/` | 원본 HTML에서 추출한 시연 기준, 축제·구역·장비, 탐지·집계·준비 JSON |
| `assets/` | 대시보드 스타일 등 화면 리소스 |
| `docs/provisional_data_contract.md` | 팀 협의 전까지 사용하는 임시 데이터 명세 |
| `축제기간 주차구역 운영 지원(공무원).html` | 디자인, 화면 동작, 시연 데이터의 원본 시안 |

로컬 데이터는 `data/mock_repository.py`에서 조회할 수 있습니다. 화면 개발 단계에서는 `data/repository.py`의 공통 조회 인터페이스를 사용합니다. FastAPI 연동 시 같은 인터페이스를 구현하는 모듈을 추가해 응답을 내부 모델로 변환할 계획입니다. 통계 집계와 우선순위 계산은 팀 협의 전까지 시연용 임시 규칙으로 관리합니다.
