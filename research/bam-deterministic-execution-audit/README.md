# Auditing BAM’s Deterministic Execution Vision

Solana 메인넷의 기록된 PoH 위치를 이용해 BAM/MPP의 실행 규칙이 공개 결과에 어떤 흔적을 남기는지 살펴본 리서치 번들이다. 완성된 글은 [`report.html`](report.html), 편집 원본은 [`report.md`](report.md)에 있다.

## 가장 빠른 재현

대용량 원장 원자료 대신 Figure에 사용한 집계표를 커밋했다. 아래 명령은 핵심 Figure를 다시 그리고 HTML을 재생성한 뒤, 본문 수치·그림 수·주장 경계를 검사한다.

```bash
python3 -m venv .venv
.venv/bin/pip install -r research/bam-deterministic-execution-audit/requirements.txt

cd research/bam-deterministic-execution-audit
make PYTHON=../../.venv/bin/python all
```

검증 성공 시 다음 문구가 출력된다.

```text
PASSED: report grain, metrics, figures, claim boundaries, and length validated
```

## 번들 구성

- `report.md`, `report.html`: 최종 리서치와 로컬 미리보기
- `figures/`: 본문에 실제 사용한 9개 Figure
- `data/`: Figure와 핵심 주장에 필요한 compact evidence table
- `snapshots/`: 표본 슬롯, BAM validator, MPP config, client label의 공개 스냅샷
- `scripts/`: 집계·Figure·HTML 생성과 검증 코드

원자료는 Git에 넣지 않았다. 7,200 slot replay는 약 1.8GB, 중간 `labeled_transactions.csv`는 약 291MB다. 대신 sampling window와 공개 스냅샷, 집계표, 분석 코드를 남겼다.

## 원장부터 다시 확인하기

현재 브랜치는 의기님의 최신 `main`인 `1a92579` 위에 있다. 최신 analyzer는 Old Faithful/Jetstreamer 원장을 replay하고 공개 MPP config와 일치하는 canonical update 후보를 직접 표시한다.

```bash
cargo build --release

target/release/solana-tick-analyzer \
  --start-slot 440645000 \
  --end-slot 440645599 \
  --mpp-config research/bam-deterministic-execution-audit/snapshots/2026-08-23/mpp-config.json \
  --successful-mpp-updates-only \
  --output-dir output/bam-audit-w01
```

`transactions.csv`의 `tick_in_slot`, `mpp_program_id`, `mpp_market_ids`, `mpp_successful_update_candidate`로 update 후보의 PoH 위치를 다시 계산할 수 있다. `slot_metadata`를 함께 주면 leader/client label도 고정할 수 있다.

## 정확한 재현 범위

커밋된 집계표에서는 보고서의 Figure와 수치를 재현할 수 있다. 다만 최초 7,200-slot 분석은 `047200c` 기반의 로컬 관측 확장으로 일반 스왑, inner invocation, market account를 추가 라벨링했다. 최신 `1a92579`의 canonical MPP 필터가 더 엄격하므로 두 표본을 동일하다고 가정하면 안 된다. 보고서도 MPP ingress나 BAM 내부 ordered stream을 증명한다고 주장하지 않는다.

팀원이 기여하기 좋은 다음 작업은 세 가지다.

1. 최신 analyzer의 canonical MPP schema로 12개 window를 다시 replay해 update Figure를 교차검증한다.
2. 일반 스왑·inner invocation 관측을 최신 schema에 최소 변경으로 이식해 state-age 연결을 독립 재현한다.
3. FireBAM leader 표본을 늘려 AgaveBAM에서 보인 plugin scheduling 구조가 다른 validator implementation에서도 반복되는지 확인한다.

## 핵심 해석 경계

- `tick_in_slot`은 finalized ledger의 기록 위치이지 TPU packet 도착 시각이 아니다.
- 현재 client ID와 BAM validator snapshot은 historical attestation이 아니다.
- MPP config 일치는 PTPU ingress 증명이 아니다.
- 상태 신선도는 같은 market의 직전 기록 update를 연결한 proxy이며 실제 account read-set 증명이 아니다.
