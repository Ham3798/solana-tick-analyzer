# BAM/MPP scheduling analysis bundle

Solana 메인넷의 확정 블록에서 복원한 PoH 위치를 이용해 BAM/MPP 대상 거래와 일반 스왑의 클라이언트별 기록 분포를 비교하는 재현 묶음이다. 글 원문과 HTML은 포함하지 않는다.

## 가장 빠른 재현

대용량 원장 원자료 대신 그림에 사용한 집계표를 커밋했다. 아래 명령은 핵심 그림을 다시 그리고 집계표와 그림을 검사한다.

```bash
python3 -m venv .venv
.venv/bin/pip install -r research/bam-deterministic-execution-audit/requirements.txt

cd research/bam-deterministic-execution-audit
make PYTHON=../../.venv/bin/python all
```

검증 성공 시 다음 문구가 출력된다.

```text
PASSED: BAM analysis metrics and figures validated
```

## 번들 구성

- `figures/`: 분석에 사용한 핵심 그림
- `data/`: 그림과 수치에 필요한 집계표
- `snapshots/`: 표본 슬롯, BAM 검증자, MPP 설정, 클라이언트 표기의 공개 자료
- `scripts/`: 집계·그림 생성과 검증 코드

원자료는 Git에 넣지 않았다. 7,200개 슬롯의 재생 자료는 약 1.8GB, 중간 파일인 `labeled_transactions.csv`는 약 291MB다. 대신 표본 구간과 공개 자료, 집계표, 분석 코드를 남겼다.

## 원장부터 다시 확인하기

현재 브랜치는 의기님의 최신 `main`인 `1a92579` 위에 있다. 최신 분석기는 Old Faithful/Jetstreamer 원장을 재생하고 공개 MPP 설정과 일치하는 표준 업데이트 후보를 직접 표시한다.

```bash
cargo build --release

target/release/solana-tick-analyzer \
  --start-slot 440645000 \
  --end-slot 440645599 \
  --mpp-config research/bam-deterministic-execution-audit/snapshots/2026-08-23/mpp-config.json \
  --successful-mpp-updates-only \
  --output-dir output/bam-audit-w01
```

`transactions.csv`의 `tick_in_slot`, `mpp_program_id`, `mpp_market_ids`, `mpp_successful_update_candidate`로 업데이트 후보의 PoH 위치를 다시 계산할 수 있다. `slot_metadata`를 함께 주면 리더와 클라이언트 표기도 고정할 수 있다.

## 정확한 재현 범위

커밋된 집계표에서는 핵심 그림과 수치를 재현할 수 있다. 다만 최초 7,200개 슬롯 분석은 `047200c` 기반의 자체 관측 확장으로 일반 스왑, 내부 호출, 마켓 계정을 추가로 표시했다. 최신 `1a92579`의 표준 MPP 선별 조건이 더 엄격하므로 두 표본을 동일하다고 가정하면 안 된다. 이 묶음은 MPP 유입 경로나 BAM 내부의 정렬된 트랜잭션 흐름을 증명하지 않는다.

팀원이 기여하기 좋은 다음 작업은 세 가지다.

1. 최신 분석기의 표준 MPP 형식으로 12개 구간을 다시 재생해 업데이트 그림을 교차 검증한다.
2. 일반 스왑·내부 호출 관측을 최신 형식에 최소 변경으로 이식해 업데이트→스왑 연결을 독립적으로 재현한다.
3. FireBAM 리더 표본을 늘려 AgaveBAM에서 보인 플러그인 스케줄링 구조가 다른 검증자 구현에서도 반복되는지 확인한다.

## 핵심 해석 경계

- `tick_in_slot`은 최종 확정 원장의 기록 위치이지 TPU 패킷 도착 시각이 아니다.
- 현재 클라이언트 ID와 BAM 검증자 목록은 당시 상태에 대한 증명이 아니다.
- MPP 설정 일치는 PTPU 유입 경로의 증명이 아니다.
- 그림 7은 Scorch의 같은 슬롯 업데이트→다음 스왑 간격을 350ms÷64틱의 명목 시간으로 환산한 값이다.
- 이 값은 최종 원장의 PoH 기록 위치에서 계산한 비교치이며 실제 벽시계 지연시간이나 Prop AMM 호가 스프레드가 아니다.
- `scripts/analyze_state_transition_window.py`는 커밋된 간격 집계표에서 그림 7을 다시 생성한다.

## Chapter 2: numerical and figure reproduction

[Chapter 2 standalone bundle](chapter2/README.md) includes compact classified inputs, native Binance BBO, numerical validation, and four main figures. Run `chapter2/scripts/reproduce.py` after installing its pinned Python requirements.
