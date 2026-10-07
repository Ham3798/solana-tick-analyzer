# BAM은 Solana에 더 나은 실행환경을 제공하는가?

애플리케이션의 실행 수요와 MPP의 실증 분석 — Chapter 2 재현 묶음.

**본문 그림 4장과 부록 그림 2장을 같은 Matplotlib 스타일로 생성합니다.** 공개된 분류 입력에서 업데이트 배치 비중·틱 간격 분위수·Binance BBO 매칭·체결 비용을 다시 계산하고, 기준표 3,240셀과 대조합니다. 전체 원장 아카이브나 RPC 자격 증명은 필요하지 않습니다.

## 실행

Python 3.11 이상. 검증 환경은 Python 3.13, NumPy 2.4.1, Matplotlib 3.10.8입니다.

```bash
git clone --branch research/bam-deterministic-execution-audit https://github.com/Ham3798/solana-tick-analyzer.git
cd solana-tick-analyzer/research/bam-deterministic-execution-audit/chapter2
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/reproduce.py
```

Windows에서는 `.venv/bin/python` 대신 `.venv\Scripts\python.exe`를 사용합니다. 의존성 설치 이후 재현 실행은 네트워크를 사용하지 않습니다. 작업 디렉터리가 달라도 스크립트의 절대 경로로 실행할 수 있습니다. 입력은 덮어쓰지 않으며, 결과는 `build/`에 저장합니다. 하나라도 검증에 실패하면 명령은 실패합니다.

- `build/ordering/`: 재계산한 선행 배치·틱 간격 표.
- `build/economics/`: 재계산한 클라이언트별 체결 비용 표와 거래별 BBO 연결.
- `build/figures/`: 본문 1–3, 부록 2장, 각 그림의 CSV·PNG·PDF·SVG와 합본 PDF.
- `build/ten_slot_case/`: 본문 4, 사례 입력 CSV와 검증 기록.
- `build/table_verification.json`, `build/figure_verification.json`: 검증 결과.

## 본문 그림과 설명

### Figure 1. 클라이언트별 업데이트 선행 배치

![Figure 1](figures/fig01_update_placement.png)

역사적 12개 구간, 생산된 7,188슬롯의 SOL/USDC 스왑을 대상으로, 같은 범위의 업데이트와 스왑이 한 슬롯에 함께 존재할 때 업데이트가 먼저 배치됐는지 비교합니다. 동시 활동 표본과 전체 스왑의 분모를 구분합니다. BisonFi·Tessera는 시장별로 연결하며 Scorch는 공유 상태 기준입니다. 애플리케이션이 원하는 실행 순서가 관측되는 정도이며, 도착 시각·검열·BAM의 인과효과를 입증하지 않습니다.

### Figure 2. 선행 업데이트와 스왑 사이의 틱 간격

![Figure 2](figures/fig02_update_swap_tick_gaps.png)

스왑 직전에 기록된 관련 업데이트까지의 간격을 P50·P90·P95·P99로 비교합니다. 같은 슬롯 안의 선행 업데이트와 스왑 사이의 틱 간격만 표시합니다. 이전 슬롯의 이월 업데이트는 그림에서 제외하며, 원래 집계표에는 보존합니다. 선행 배치 비중뿐 아니라 지연 꼬리도 짧은지 확인합니다. 실제 경과 ms나 가격 신선도로 해석할 수 없습니다. 소수 분위수는 보간 결과입니다. 빈 원은 표본 100건 미만입니다.

### Figure 3. Binance 중앙가 대비 체결 비용

![Figure 3](figures/fig03_binance_mid_execution_cost.png)

새 6,400블록에서 관측한 모든 클라이언트의 체결 비용 P50·P90·P95·P99를 비교합니다. 각 스왑의 정수 초 `blockTime` 이전에 로컬 수신한 마지막 Binance SOLUSDC BBO 중앙가를 연결하며, 수신 후 1초 이내인 호가만 사용합니다. 매수·매도 방향을 반영해 음수는 기준 중앙가보다 유리한 체결, 양수는 불리한 체결입니다. 정확한 틱 시각 비교나 Binance에서 실제 체결 가능한 비용 비교가 아니며, gas·거래소 수수료를 포함하지 않습니다. 클라이언트 간 표본 구성도 다릅니다. P50은 평균이 아닌 중앙값입니다.

### Figure 4. 연속 10슬롯의 BBO·업데이트·스왑 사례

![Figure 4](figures/ten_slots_order_bbo.png)

슬롯 454140917–454140926의 리더 클라이언트, BBO 변화, BisonFi 업데이트·스왑 순서, 개별 스왑의 체결 비용을 펼쳤습니다. 상단은 BBO의 실제 로컬 수신 시간, 하단은 슬롯 내 거래 순서입니다. 두 축을 정확한 실행 시각으로 겹쳐 읽으면 안 됩니다. 31건 중 방향을 식별한 26건에 비용을 표시했고, 모두 SOL 매도입니다.

이 사례는 27개 적격 후보 중 가장 이른 연속 구간입니다. 조건: 핵심 클라이언트만 존재, BAM 슬롯 3–7개, 방향 식별 BisonFi 스왑 12–28건, 업데이트와 방향 식별 스왑이 공존하는 슬롯 6개 이상, 10개 블록 기준 시각에 BBO 확보, 첫·마지막 블록 기준 시각 사이에 2개 이상의 BBO 가격 상태. 체결 비용의 크기는 선정 조건에 사용하지 않았습니다. 원장 전체에서 후보를 다시 찾는 과정은 이 경량 묶음의 실행 범위 밖이며 후보 목록을 동봉했습니다. 전체 분포를 대표하거나 BAM의 우월성을 입증하는 사례로 해석하지 않습니다.

## 입력과 재현 범위

| 입력 | 포함 내용 |
|---|---|
| `data/ordering_swaps.csv.gz` | SOL/USDC 분류 입력 53,416건: 역사 40,381 + 새 구간 13,035 |
| `data/execution_swaps.csv.gz` | 새 구간 교환 13,035건: 원가·수량·방향·식별키; BBO·비용 결과는 제거 |
| `data/native_bbo.csv.gz` | 원본 로컬 WSS 수신 BBO 14,451건; 다운샘플링 없음 |
| `data/blocks.csv.gz` | 연속 6,400블록의 시각·리더·클라이언트 |
| `data/tick_positions.csv` | 역사 구간의 호출 단위 틱 히스토그램; 다중 시장 업데이트는 호출당 한 번 |
| `data/case/` | 10슬롯 사례와 후보 목록 |
| `expected/` | 비교용 기준표 172행; 실제 계산의 입력으로 사용하지 않음 |

입력의 출처와 SHA-256은 [data/lineage.json](data/lineage.json), 상류 분류 명세는 [docs/CLASSIFICATION.md](docs/CLASSIFICATION.md)에 있습니다. 프로그램 호출·스왑 연결의 상류 분류는 이미 감사된 입력을 사용합니다. 틱 간격, 선행 배치 비중, 분위수, BBO as-of 연결과 비용은 이 묶음에서 재계산합니다. 전체 raw ledger에서의 재분류, 개별 업데이트의 실제 가격 상태 쓰기, 누락 없는 전체 시장 수집을 이 명령이 검증한다는 뜻은 아닙니다.

매수 비용 = `(체결가 / BBO 중앙가 − 1) × 10,000`; 매도 비용은 부호를 반전합니다. 방향과 호가를 확인한 8,965건이 signed cost 표본입니다. 미확인 방향은 임의 추정하지 않습니다. 클라이언트 이름은 저장된 분류 snapshot이며 슬롯 당시 바이너리나 BAM 경로의 인증이 아닙니다. 업데이트는 성공한 서명·호출 형태 후보이며 실제 가격 필드 갱신의 증거가 아닙니다. Scorch의 공유 상태 근접성은 자산별 오라클 신선도를 입증하지 않습니다.

폰트는 2.1 스타일을 따라 Comic Sans MS·Apple SD Gothic Neo가 설치돼 있으면 사용하고, 다른 환경에서는 DejaVu Sans로 대체합니다. OS·폰트·PDF 메타데이터에 따라 파일 해시와 글꼴 모양은 달라질 수 있습니다. 재현 검증은 수치·분모·누락값·사례 비용을 대상으로 합니다. `figures/`에는 본문 4장의 확인용 PNG와 PDF만 저장하고 모든 형식·부록은 실행 시 생성합니다.
