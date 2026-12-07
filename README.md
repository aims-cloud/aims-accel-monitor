# AIMS Accelerator Monitor

**시스템 자원 및 이기종 AI 가속기 주요 메트릭 통합 모니터링 도구**

마이크로 데이터센터의 여러 서버에서 CPU, 메모리와 GPU, NPU 상태를 수집하고, 터미널 화면에서 서버별로 비교할 수 있는 모니터링 도구입니다. Node Exporter, NVIDIA DCGM Exporter, Furiosa Metrics Exporter의 메트릭을 HTTP로 직접 수집하며, NPU 코어 상태는 SSH를 통해 조회합니다.

## 주요 기능

- 여러 서버의 exporter 메트릭과 NPU 상태 정보를 수집
- CPU, 메모리 사용률, GPU SM 활성률, 메모리 사용률, 전력, 온도를 통합 표시
- NPU 코어 상태, 전력, 온도를 표시
- 서버별 수집 주소, 타임아웃, 화면 갱신 주기를 설정
- 서버 설정 파일 분리 및 환경변수 치환 지원

## 파일 구성

| 파일 | 역할 |
| --- | --- |
| `udc_monitor.py` | 메트릭 수집, 지표 계산, 터미널 화면 출력 및 실행 옵션 처리 |
| `configuration.py` | 설정 JSON 읽기, `.env` 로드 및 `${변수명}` 치환 |
| `servers.example.json` | 공개용 서버 설정 예시 |
| `.gitignore` | 실제 서버 설정, 환경변수 파일, 실행 결과 등의 Git 추적 제외 |

`udc_monitor.py`가 `configuration.py`의 `load_json()`을 호출해 서버 설정을 읽습니다. 두 Python 파일은 같은 디렉터리에 두고 `udc_monitor.py`를 실행합니다.

## 수집 항목

| 구분 | 항목 | 단위·설명 | 수집 경로 |
| --- | --- | --- | --- |
| 시스템 | CPU 사용률 | CPU 시간 카운터의 변화량을 기반으로 계산한 비율(%) | Node Exporter |
| 시스템 | 메모리 사용률 | 전체 메모리 대비 사용 비율(%) | Node Exporter |
| GPU | SM 활성률 | SM 활성률 메트릭의 평균을 백분율로 환산(%) | DCGM Exporter |
| GPU | 메모리 사용률 | GPU 프레임버퍼 사용량의 집계 용량 대비 비율(%) | DCGM Exporter |
| GPU | 전력 | GPU별 전력(W) | DCGM Exporter |
| GPU | 온도 | GPU별 온도(°C) | DCGM Exporter |
| NPU | 코어 상태 | `available`, `busy` 등 코어별 상태 | SSH → `furiosactl list` |
| NPU | 전력 | exporter 전력 값을 W로 변환해 표시 | Furiosa Metrics Exporter |
| NPU | 온도 | exporter 온도 값을 °C로 변환해 표시 | Furiosa Metrics Exporter |

GPU가 여러 개면 SM 활성률은 시계열의 산술평균, 메모리 사용률은 집계 용량 기준으로 표시합니다. 전력과 온도 값은 장치별 값을 `/`로 구분합니다. NPU의 코어 상태는 할당 상태이며 연산 사용률(%)을 의미하지 않습니다.

## 실행 환경

- Python 3
- 모니터링 대상 서버의 exporter 주소에 HTTP로 접근할 수 있는 환경
- NPU 코어 상태 조회 시 SSH 클라이언트, 키 기반 인증 및 대상 서버의 `furiosactl`

Python 표준 라이브러리만 사용하므로 별도의 Python 패키지 설치는 필요하지 않습니다. 대상 서버에는 해당 장치용 exporter가 실행 중이어야 합니다.

## 서버 설정

### 1. 로컬 설정 파일 생성

```bash
cp servers.example.json servers.json
nano servers.json
```

예시의 서버 IP, exporter 포트와 SSH 사용자를 실제 환경에 맞게 수정합니다. 서버 이름은 화면의 열 이름으로 사용됩니다.

| 설정 키 | 설명 | 기본값·필수 여부 |
| --- | --- | --- |
| `timeout_sec` | HTTP 수집 타임아웃(초) | 기본 `0.8` |
| `command_timeout_sec` | SSH 등 외부 명령 실행 타임아웃(초) | 기본 `2.0` |
| `servers` | 모니터링 대상 서버 목록 | 필수 |
| `name` | 서버 표시 이름 | 필수 |
| `node_exporter` | Node Exporter의 메트릭 URL | 필수 |
| `accel_type` | 가속기 종류: `gpu` 또는 `npu` | `accel_exporter` 사용 시 필수 |
| `accel_exporter` | 가속기 exporter의 메트릭 URL | 선택 |
| `npu_status_cmd` | NPU 코어 상태를 조회하는 명령 | 선택 |

CPU·메모리만 확인하는 서버는 `name`과 `node_exporter`만 지정할 수 있습니다. 가속기 종류와 수집 주소는 서버 설정에 명시합니다.

### 2. 환경변수 사용하기

서버 주소와 SSH 사용자를 `.env`에 따로 관리하려면 `servers.json`을 다음과 같이 작성할 수 있습니다. 포트는 각 exporter의 실제 배포 설정에 맞춥니다.

```json
{
  "timeout_sec": 0.8,
  "command_timeout_sec": 2.0,
  "servers": [
    {
      "name": "uDC #1",
      "node_exporter": "http://${GPU_SERVER_HOST}:9100/metrics",
      "accel_type": "gpu",
      "accel_exporter": "http://${GPU_SERVER_HOST}:9400/metrics"
    },
    {
      "name": "uDC #2",
      "node_exporter": "http://${CPU_SERVER_HOST}:9100/metrics"
    },
    {
      "name": "uDC #3",
      "node_exporter": "http://${NPU_SERVER_HOST}:9100/metrics",
      "accel_type": "npu",
      "accel_exporter": "http://${NPU_SERVER_HOST}:6254/metrics",
      "npu_status_cmd": "ssh -o BatchMode=yes -o ConnectTimeout=2 ${NPU_SSH_USER}@${NPU_SERVER_HOST} furiosactl list"
    }
  ]
}
```

`servers.json`과 같은 디렉터리에 `.env`를 생성합니다. 아래 호스트 이름은 설명용 예시이므로 실제 접근 가능한 주소로 변경합니다.

```dotenv
GPU_SERVER_HOST=gpu.example.invalid
CPU_SERVER_HOST=cpu.example.invalid
NPU_SERVER_HOST=npu.example.invalid
NPU_SSH_USER=user
```

이미 셸에 설정된 환경변수가 `.env`보다 우선합니다. `${변수명}`에 해당하는 값이 없거나 비어 있으면 설정 오류로 종료합니다. `.env`는 한 줄 `KEY=value` 형식을 지원하며, 셸 명령은 실행하지 않습니다.

NPU 코어 상태를 조회하려면 모니터링 실행 계정에서 해당 SSH 명령을 비대화형으로 실행할 수 있어야 합니다. 코어 상태가 필요하지 않으면 `npu_status_cmd`를 생략합니다.

실제 서버 정보를 담는 `servers.json`과 `.env`는 `.gitignore`에서 제외하며, 공개 설정 예시는 `servers.example.json`으로 관리합니다.

## 실행 방법

저장소 최상위 디렉터리에서 실행합니다.

```bash
# 기본 설정으로 1초마다 갱신
python3 udc_monitor.py

# 설정 파일과 갱신 주기를 지정
python3 udc_monitor.py -c servers.json -n 2

# 한 번 출력한 뒤 종료
python3 udc_monitor.py -c servers.json -n 0

# 실행 옵션 확인
python3 udc_monitor.py --help
```

| 옵션 | 설명 | 기본값 |
| --- | --- | --- |
| `-c`, `--config` | 서버 설정 파일 경로 | 실행 파일과 같은 디렉터리의 `servers.json` |
| `-n`, `--interval` | 갱신 간격(초), `0`이면 한 번 출력 | `1.0` |

`UDC_CONFIG` 환경변수로 기본 설정 파일 경로를 바꿀 수 있으며, `-c`를 지정하면 해당 경로를 우선합니다.

```bash
UDC_CONFIG=/path/to/servers.json python3 udc_monitor.py
```

CPU 사용률 계산을 위해 실행 직후 기준값을 수집하고 약 1초 뒤 첫 화면을 표시합니다. 반복 실행 중에는 `Ctrl+C`로 종료합니다.

## 화면 표시 예시

아래는 표시 항목을 설명하기 위한 가상 값이며 실측 결과가 아닙니다. 실제 터미널에서는 모든 수집 항목을 서버별 열로 표시합니다.

| 항목 | GPU 서버 | CPU 서버 | NPU 서버 |
| --- | --- | --- | --- |
| CPU 사용률(%) | 18.40 | 12.10 | 15.30 |
| 메모리 사용률(%) | 32.50 | 24.80 | 28.60 |
| GPU SM 활성률(%) | 46.20 | - | - |
| GPU 메모리 사용률(%) | 21.70 | - | - |
| GPU 전력(W) | 120 | - | - |
| GPU 온도(°C) | 48 | - | - |
| NPU 코어 상태 | - | - | 0 (available), 1 (busy) |
| NPU 전력(W) | - | - | 30 |
| NPU 온도(°C) | - | - | 42 |

| 표시 | 의미 |
| --- | --- |
| `-` | 해당 자원·수집 항목이 서버 설정에 없음 |
| `N/A` | 수집은 되었지만 해당 메트릭 값이나 상태를 얻지 못함 |
| `ERR` | HTTP 요청, 외부 명령 또는 서버 데이터 처리 실패 |

오류가 발생하면 화면 하단에 서버별 오류 내용을 함께 표시합니다. exporter 버전에 따라 메트릭 이름·라벨·단위가 달라질 수 있으므로 실제 `/metrics` 출력과 수집 코드를 확인합니다.
