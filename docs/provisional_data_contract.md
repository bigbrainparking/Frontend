# 프론트엔드 임시 데이터 명세

이 문서는 로컬 Streamlit 시연을 위한 내부 조회 모델을 정의합니다. **확정된 API 명세가 아닙니다.** 화면은 `Repository`를 통해 조회하고, FastAPI 연동 시 별도 구현체가 서버 응답을 이 내부 모델로 변환합니다. 현재 인터페이스는 조회만 제공합니다.

## 공통 형식

- 날짜는 `YYYY-MM-DD`, 시각은 24시간제 `HH:MM` 문자열입니다. 날짜와 시각을 함께 해석할 때는 광주 현지 시각(`Asia/Seoul`)을 사용합니다. 시연 기준 시각은 `14:30`입니다.
- ID는 문자열입니다. 건수·면수·신뢰도는 정수이며 신뢰도 단위는 %입니다. 개략도 좌표는 원본 SVG의 단위 없는 좌표이며 실제 위경도와 축척은 제공하지 않습니다.
- 키는 표에 적힌 필드를 모두 포함합니다. `null`은 미수신 또는 미기록을 의미하는 해당 필드에 사용합니다. 조회 조건에 맞는 행이 없으면 빈 목록을 반환합니다. `0`은 실제로 집계된 0건입니다. 파일 누락이나 잘못된 JSON은 읽기 오류로 전달합니다.
- 장비 상태는 `ok` 정상, `warn` 확인 필요, `unk` 상태 미확인입니다. 탐지 확인 상태는 `unc` 미확인, `prog` 확인 중, `done` 확인 완료입니다.

## 데이터별 필드

| 파일 | 필드와 자료형 | 의미와 예시 |
| --- | --- | --- |
| `scenario.json` | `default_date, min_date, max_date: str`, `reference_time: str` | 기본 기준일 `2026-10-09`, 선택 범위 `2026-09-01`~`2026-11-30`(양끝 포함), 기준 시각 `14:30` |
| | `districts: str[]`, `presets: {date: str, label: str}[]` | 광주 5개 구 목록, 원본의 날짜 프리셋 5개. 예시 `2026-11-20`, '모든 축제 종료' |
| | `detection_types, review_results: str[]` | 탐지 유형과 확인 결과의 원본 문구 목록. 각각 탐지의 `type_index`, `result_index`로 참조 |
| `festivals.json` | `id, name, short_name, district, venue: str` | 축제 ID와 명칭, 약칭, 행정구, 행사장. 예시 `f1`, 추억의 충장 거리축제, 충장 거리축제, 동구, 충장로·금남로 일대 |
| | `start_date, end_date: str`, `map_x, map_y: int` | 운영일 양끝 포함. 예시 `2026-10-08`~`2026-10-12`, 좌표 `(700, 380)` |
| `parking_zones.json` | `id, festival_id, name: str`, `accessible_spaces, map_x, map_y: int` | 구역 ID, 소속 축제, 구역 이름, 장애인전용 면수, 개략도 절대 좌표. 예시 `f1z1` → `f1`, 충장로 공영주차장, 6면, `(640, 340)` |
| `devices.json` | `id, zone_id, device_type, installed_on: str`, `map_x, map_y: int` | 장비 ID, 설치 구역, 유형(‘AI 카메라’ 또는 ‘차량 감지 센서’), 설치일, 개략도 좌표. 예시 `CAM-111` → `f1z1`, AI 카메라, `(636, 354)` |
| `device_snapshots.json` | `date, device_id, status: str`, `last_received_time: str\|null`, `hourly_statuses: str[]` | 기준일별 스냅샷. 예시 `2026-10-09`, `CAM-111`, `ok`, `14:29`. 미수신은 `null`. 배열은 원본 표시 기준 09~14시의 6개 상태 |
| `detections.json` | `id, date, festival_id, zone_id, detected_time: str`, `device_id: str\|null` | 위반 의심 기록과 소속 및 시각. 예시 `f1-1009-3`, `2026-10-09`, `f1`, `f1z1`, `13:54`, `CAM-111`. 장비 표시는 원본처럼 구역의 첫 장비를 사용하며 미기록 시 `null` |
| | `number, type_index, confidence_pct: int`, `status: str`, `result_index: int\|null` | 날짜·행사별 화면 표시 번호(1부터), 유형 인덱스(0부터), 신뢰도 %, 확인 상태와 결과 인덱스(0부터). 예시 `10`, `0`, `75`, `unc`, `null` |
| | `illustration: {car_index: int, position: float}`, `logs: {time: str, message: str}[]` | 원본 시연 도식의 차량색 인덱스 0~4와 배치 난수 [0, 1), 초기 이력의 시각과 메시지. 예시 `2`, 약 `0.5462`, `13:54` 'AI 위반 의심 탐지 (시연)' |
| `daily_summaries.json` | `date, festival_id: str`, `total, unreviewed, completed: int` | 축제 운영일의 일별 시연 집계. 예시 `2026-10-09`, `f1`. `total = unreviewed + completed` |
| | `hourly_counts: int[]`, `zone_counts: dict[str, int]` | 09~22시의 14개 시간대별 건수, 구역 ID별 건수. 각 분포의 합은 `total` |
| `preparation.json` | `checklist_items: str[]`, `past_counts: {zone_id: str, count: int}[]` | 순서가 있는 원본 준비 항목 6개, 구역별 지난 회차의 위반 의심 건수. 예시 '관리 대상 주차구역 확정', `f1z1` |
| | `initial_checklists: {date: str, festival_id: str, checked: bool[]}[]` | 예정 축제의 날짜별 초기 완료 상태. `checked[0]`은 첫 준비 항목의 완료 여부 |

## 관계와 집계 기준

- 축제 1개에 구역 여러 곳, 구역 1곳에 장비 0대 이상이 연결됩니다. 장비 스냅샷의 키는 (날짜, 장비 ID), 일별 집계와 준비 체크리스트의 키는 (날짜, 축제 ID)입니다.
- 탐지의 축제 ID는 연결된 주차구역의 소속 축제와 일치합니다. 탐지에 장비 ID가 있으면 동일 구역의 장비를 참조합니다. 각 일별 집계의 구역 ID에는 해당 행사 소속 구역만 포함됩니다.
- 축제 시작일 전은 `up`, 시작일~종료일은 `on`, 종료일 이후는 `end`입니다. 준비 체크리스트는 기준일 다음 날부터 45일 이내 시작하는 축제에 제공합니다.
- 종료 보고서는 행사 기간의 일별 집계를 사용합니다. 전체 통계는 선택 범위에서 기준일 이전의 일별 집계와 기준일의 상세 탐지 기록을 합산합니다. 원본의 두 생성 로직은 서로 독립적이므로 같은 날짜의 상세 기록 수와 일별 집계가 다를 수 있습니다.
- 원본 구역 우선순위는 미확인 × 3 + 확인 중 × 1 + 기준 시각 기준 최근 30분 내 탐지 시 2점입니다. 구역 상태는 미확인 기록 우선, 확인 중 기록 다음, 장비가 없거나 모두 미확인이면 데이터 미확인, 그 외 정상 순서입니다.

## 추출 규칙과 정규화

원본 HTML의 축제 정의와 시드 기반 생성 함수(`rng`, `pick`, `dayData`, `records`, `eqSt`, `pastCnt`, `getCk`)를 사용해 값을 JSON에 고정했습니다. 장비 상태는 선택 가능한 91일 전부, 기록과 일별 집계는 행사 운영일을 대상으로 합니다. 날짜를 ISO 형식으로 통일했고 수신 시각에서 UI 접두사와 지연 문구를 분리했습니다. 체크리스트는 해당 날짜에 처음 열었을 때의 값을 저장하므로 방문 순서에 따른 원본의 캐시 효과는 재현하지 않습니다.

## 백엔드 담당자와 협의할 항목

- 축제·구역·장비·탐지의 공식 ID, 구역과 행사 관계, 좌표 체계, 실제 탐지 장비 ID 제공 여부
- API 경로·필터, 시간대와 타임스탬프, 결측·장비 미수신의 표현, 공식 상태 및 결과 코드
- 보고서와 실시간 통계의 기준 데이터, 우선순위 산식과 동률 정렬, 조회 시점 및 기간 집계 범위
- 확인 상태·결과·메모·체크리스트의 저장 주체, 감사 이력, AI 신뢰도 및 이미지 제공 형식
