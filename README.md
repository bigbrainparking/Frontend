# 광주시 축제기간 주차구역 운영 지원

광주시 축제 운영 담당 공무원을 위한 장애인전용 주차구역 관리 Streamlit 프론트엔드입니다. 홈에서 기준일별 운영 요약을 보고, 사전 준비·현장 관리·관리 지도·운영 결과·장비 현황·전체 통계에서 관련 정보를 조회할 수 있습니다. 데이터 저장 범위는 실행 모드에 따라 다릅니다.

## 구현 범위와 데이터 저장

배포 방법은 [docs/DEPLOY.md](docs/DEPLOY.md) 참고.

기본 모드인 `DATA_MODE=mock`에서 ADM-01~08은 `mocks/`의 JSON으로 독립 실행합니다. 체험 중 변경한 내용은 원본 JSON이나 서버에 저장되지 않으며 세션이 종료되면 사라집니다.

### API 모드 (6단계)

ADM-03에 ⑳ 관리 구역 우선순위와 ⑦ 축제 기간 추가 필요 장애인면을 연결했습니다. 관리 구역은 서버 순서대로 상위 5개를 표시하며 전체 보기와 지도 선택을 지원합니다. 지도와 함께 10초마다 고정 시연 시각으로 조회합니다. 추가 필요 면수는 축제·반경이 바뀔 때 한 번 조회하고 사용자 세션에 보관합니다. 실패 후에는 다시 조회 버튼으로 재시도합니다. ㉑ detections는 다음 단계이며 기존 ⑨ 위반 목록과 ADM-04를 유지합니다.

PowerShell에서 아래와 같이 실행합니다. 승인된 HTTPS 서버의 기본 주소를 입력하세요. 환경변수 변경 후에는 앱을 다시 시작합니다.

```powershell
$env:DATA_MODE = "api"
$env:API_BASE_URL = Read-Host "HTTPS API 기본 주소"
$env:KAKAO_MAP_JS_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Kakao JavaScript 키" -AsSecureString)).Password
.\.venv\Scripts\python -m streamlit run app.py --server.headless=true
```

HTTP에서는 로그인 입력을 차단합니다. 인증 API가 배포되고 Streamlit 접속 구간과 백엔드 연결이 모두 안전한 환경에서만 실제 계정을 사용하세요. 비밀번호와 JWT는 환경변수나 파일에 넣지 않습니다. 비밀번호 변경 요청은 실제 계정에 반영됩니다.

로그인 후 비밀번호 변경이 필요하면 해당 화면을 먼저 표시합니다. API 홈(ADM-01)은 서버의 점유 데이터 기간을 날짜 선택 범위로 사용하고 기준일별 전체 축제를 예정·진행 중·종료로 집계합니다. 하단에서 축제별 일정과 지역, 시작일 기준 D-day를 확인할 수 있습니다. 미제공 지표는 데이터 없음으로 표시하고 조회 실패 시 로컬 데이터로 전환하지 않습니다.

시연 기본값은 축제 23번, 2026-12-24 18시(한국 시간), 반경 500m입니다. 상단의 시연 기준일 및 시각에서 19시 AI 테스트 프리셋도 선택할 수 있습니다. 현장 관리(ADM-03)와 관리 지도(ADM-05)에서 지도 마커나 오른쪽 목록으로 주차장을 선택하면 해당 주차장의 상세 정보가 표시됩니다.

#### 현장 관리(ADM-03)

- 로그인 후 사이드바의 현장 관리를 선택합니다. 이 화면이 열려 있는 동안 KPI, 지도, 위반 의심 목록을 각각 10초 간격으로 다시 조회합니다. 시연 시각은 고정되며 데이터 기준 시각은 KPI의 관측 시각입니다.
- 오늘 위반 의심과 미처리 건수는 축제 KPI입니다. 목록은 선택일 한국 시간 자정부터 선택 시각까지 조회하며 상태, 페이지당 건수, 페이지로 범위를 좁힐 수 있습니다. 필터를 바꿔도 KPI는 바뀌지 않습니다.
- 미처리는 미확인, 확인중은 검토 진행 중입니다. 정상이용·계도·과태료부과·오탐은 확인 완료로 구분합니다. 목록에 차량번호와 증거 경로는 표시하지 않습니다.
- 면수는 분석용 기록과 추정치를 포함합니다. 빈 면과 추가 필요 면수는 서버의 각 응답값을 그대로 표시합니다. 지도 갱신이 실패하면 같은 세션·축제·시각의 마지막 성공 결과가 있을 때만 경고와 함께 유지합니다. 조회에 성공해 빈 목록이 오면 이전 결과를 지웁니다.

#### 위반 의심 상세(ADM-04)

현장 관리 목록에서 행을 선택하면 해당 기록의 상세 정보와 서버 이력이 오른쪽 패널에 열립니다. 목록이 갱신돼도 선택한 기록 ID와 작성 중인 메모는 유지됩니다. 패널을 닫으면 저장하지 않은 입력은 사라집니다. 증거 파일은 인증된 열람 방식이 정해질 때까지 요청하지 않습니다.

- `viewer`는 조회만 가능합니다. `admin`과 `officer`는 서버가 허용하는 범위에서 처리할 수 있습니다. **API 모드에서 저장하면 연결된 서버의 기록이 변경됩니다.**
- 확인 완료를 선택한 후 처리 결과를 지정하고 **처리 상태 저장**을 누릅니다. 과태료부과는 담당자가 확인한 결과를 기록하는 항목입니다. 과태료를 자동 부과하지 않습니다. 미처리로 되돌리면 현재 처리자, 처리 시각, 처리 메모가 지워집니다.
- 별도 메모는 500자 이내로 작성하고 **메모 남기기**를 누릅니다. 상태 저장과 메모 저장은 각각 독립된 요청입니다.
- 응답 지연이나 네트워크 오류로 저장 여부가 불확실하면 **서버 기록 다시 조회**로 이력을 먼저 확인하세요. 앱은 저장 요청을 자동 재전송하지 않습니다.

### 공개 지도 로컬 미리보기

[카카오 지도 가이드](https://apis.map.kakao.com/web/guide/)에 따라 카카오맵 사용을 활성화하고 JavaScript 키의 SDK 도메인에 `http://127.0.0.1:8502`를 등록하세요. 공무원 앱에서 사용할 때는 해당 앱의 접속 주소도 등록합니다. JavaScript 키는 브라우저가 SDK를 불러올 때 사용하므로 브라우저에서 확인할 수 있습니다. REST API 키나 관리자 키를 사용하지 마세요.

프로젝트 루트에서 아래 명령을 실행하고 브라우저로 `http://127.0.0.1:8502`에 직접 접속합니다. 공개 API 기본 주소에는 서버의 프로토콜, 호스트, 포트까지만 입력합니다.

```powershell
$env:API_BASE_URL = Read-Host "공개 API 기본 주소"
$env:KAKAO_MAP_JS_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Kakao JavaScript 키" -AsSecureString)).Password
.\.venv\Scripts\python -m streamlit run map_preview.py --server.address=127.0.0.1 --server.port=8502 --server.headless=true
```

미리보기는 공개 축제 목록과 지도만 조회합니다. 공무원 로그인이나 관리자 기능이 없으며 날짜 선택은 공개 축제 조회용입니다. HTTP로 받은 공개 데이터는 시연에만 사용하세요. 키가 없으면 지도 대신 안내와 주차장 목록이 표시됩니다. SDK 로드에 실패하면 키, 등록 도메인, 네트워크를 확인하고 새로고침하세요. 종료 후 PowerShell을 닫으면 해당 프로세스에 설정한 환경변수도 사라집니다.

기존 화면으로 돌아가려면 `$env:DATA_MODE = "mock"`으로 설정하고 다시 실행하세요. 브라우저와 실서버 없이 테스트하려면 프로젝트 루트에서 `.\.venv\Scripts\python -B -m unittest discover -s tests -v`를 실행하세요.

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

로컬 화면은 `data/repository.py`의 인터페이스와 `data/mock_repository.py`를 사용합니다. API 모드는 `data/api_client.py`와 `data/api_repository.py`에서 인증과 서버 조회를 처리합니다. 통계 집계와 우선순위 계산은 팀 협의 전까지 시연용 임시 규칙으로 관리합니다.
