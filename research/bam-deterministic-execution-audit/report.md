# Auditing BAM’s Deterministic Execution Vision

## Solana의 실행 순서는 애플리케이션이 프로그래밍할 수 있는가?

[BAM의 Whiteboard Series](https://www.youtube.com/watch?v=2iCDxUjdtIY)가 내놓은 약속은 속도가 아니다. 여러 BAM Node가 transaction과 bundle을 받아 순서를 정하고, leader가 된 validator는 그 ordered stream을 그대로 실행한다. scheduler를 validator 밖으로 꺼내면 maker cancel priority, just-in-time oracle update, account별 fee market, preconfirmation처럼 애플리케이션이 요구하는 규칙을 consensus client의 release cycle과 분리해 배포할 수 있다. [BAM’s Dream](https://www.youtube.com/watch?v=bYkn7NXUujU)이 부른 “stable, deterministic world”는 모든 거래를 같은 tick에 넣는다는 뜻이 아니다. leader와 client가 달라져도 애플리케이션은 자신에게 적용될 실행 규칙을 알고, 그 규칙이 ordered stream에 반영됐는지 확인할 수 있어야 한다.

그 약속이 야심찬 이유는 현재 Solana가 반대로 움직이기 때문이다. 하나의 원장 위에서 Agave, Jito-Solana, Firedancer, Frankendancer, Harmonic, Rakurai가 서로 다른 scheduler를 운영한다. sender는 leader schedule을 읽고 TPU connection을 미리 열며, priority fee와 Jito bundle을 고르고, leader 교체가 가까워지면 fanout을 늘린다. 같은 transaction이라도 누구의 queue에 들어갔는지에 따라 블록 안의 위치가 달라진다. consensus는 최종 state를 하나로 만들지만 그 state에 도달하는 transaction ordering까지 하나로 만들지는 않는다.

Maker Priority Plugin(MPP)은 이 간극을 공개적으로 관찰할 수 있는 첫 Application-Controlled Execution 사례다. 등록된 maker update는 별도 PTPU로 들어가며, 같은 market에서 한 round 동안 여러 후보가 오면 가장 높은 sequence number의 update가 선택된다. 선택된 update는 bundle과 일반 transaction보다 앞선 단계에 배치된다. MPP를 보면 “애플리케이션이 요청한 ordering rule을 이질적인 validator 실행환경 위에서 실제로 집행할 수 있는가”라는 BAM의 코어 명제를 확인할 수 있다.

2026년 8월 epoch 1020의 7,200개 slot을 archive replay해 BisonFi, Scorch, Tessera의 update와 일반 스왑을 PoH tick에 연결했다. 세 프로그램이 호출된 801,023개 program-transaction row 가운데 공개 MPP config의 signer·program·market 조건과 정확히 맞는 성공 update 후보는 254,818건이었다. 여러 non-BAM client가 update를 AgaveBAM보다 앞쪽에 기록했다. 그러나 AgaveBAM에서는 세 애플리케이션의 update가 일반 스왑과 구분되는 반복 실행 지점을 만들었다. 다른 client에서는 같은 거래 흐름이 더 이르거나 넓게 퍼지거나 slot 끝에 쌓였다.

BAM의 현재 성과를 평균 latency로 평가하면 핵심을 놓친다. 메인넷에는 특정 애플리케이션 거래에 별도의 ordering rule을 적용하는 선택적 실행 구간이 먼저 구현됐다. MPP는 그 구간이 실제 block에 흔적을 남긴다는 사실을 보여준다. 다만 FireBAM 표본은 아직 작고, 공개 block은 PTPU ingress와 BAM Node의 ordered stream을 담지 않는다. AgaveBAM에서 보이는 규칙을 “모든 BAM client가 동일하게 준수하는 결정적 계약”으로 확장할 근거는 아직 없다.

BAM이 더 많은 plugin을 호스팅하려면 빠른 평균보다 두 가지가 중요하다. 같은 애플리케이션 규칙이 client implementation을 넘어 이식되는가. 외부 사용자가 그 규칙의 적용과 최종 실행을 transaction 단위로 검증할 수 있는가. 데이터는 첫 질문에 부분적인 긍정, 두 번째 질문에 뚜렷한 공백을 남긴다. “deterministic execution”이 공공 인프라가 되려면 규칙의 이식성과 receipt가 필요하다.

## 1. Solana에는 하나의 원장과 여러 실행 시계가 있다

Solana의 leader schedule은 누가 다음 블록을 만들지 정한다. 그러나 블록 안에서 transaction을 어느 순서와 시점에 실행할지는 완전히 통일하지 않는다. transaction은 RPC가 대신 forward할 수도 있고, sender가 QUIC로 현재 또는 미래 leader의 TPU에 직접 보낼 수도 있으며, Jito Block Engine을 통해 bundle로 들어갈 수도 있다. 마지막에는 leader의 validator client와 scheduler가 이 거래 흐름을 받아 실행한다.

이 구조는 consensus와 transaction scheduling을 다른 층으로 만든다. validator들은 실행 결과와 원장 state에 합의하지만, transaction이 어느 queue에서 기다렸는지, 충돌하는 transaction 가운데 무엇을 먼저 골랐는지, bundle과 TPU packet을 어떤 비중으로 섞었는지는 완성된 block에 직접 기록되지 않는다. 사용자는 signature가 포함됐다는 결과는 확인할 수 있어도 그 결과를 만든 ingress와 scheduling policy를 완전히 복원할 수 없다.

[Anza의 Transaction Landing on TPU](https://www.anza.xyz/blog/transaction-landing-on-tpu)는 이 보이지 않는 차이를 PoH tick으로 드러냈다. 연구진은 Amsterdam, Utah, Tokyo에서 100ms마다 TPU로 테스트 transaction을 보내고 predicted target slot과 included slot을 연결했다. 같은 속도로 보낸 transaction도 validator client와 지역에 따라 블록 내부 분포가 달랐다. RTT는 transaction이 처음 나타나는 offset의 일부를 설명했지만, 특정 tick의 spike와 slot 후반 집중은 scheduler 구현과 운영 전략을 반영했다.

PoH tick은 packet arrival timestamp가 아니다. 한 slot에 기록되는 64개 tick과 transaction entry의 순서를 결합해 얻는 finalized execution position이다. NIC 도착 시각, queue 진입 시각, worker의 실행 시작 시각은 보이지 않는다. 같은 종류의 transaction이 수천 slot에 걸쳐 같은 위치에 반복되면 scheduler가 거래를 모으고 내보내는 방식의 흔적은 남는다.

이번 replay에서도 client별 일반 거래 흐름은 달랐다. JitoLabs는 비교적 슬롯 전반에 펼쳐졌고, Frankendancer 계열은 일부 거래를 slot 끝에 강하게 모았다. Harmonic 계열은 또 다른 전반·후반 집중을 보였다. 현재 `getClusterNodes`의 client label을 과거 leader identity에 붙인 historical proxy이므로 client 성능 순위표로 읽을 수는 없다. 이 그림은 BAM이 해결하려는 실행환경이 실제로 이질적이라는 사실을 보여준다.

![Figure 1. 현재 메인넷 클라이언트별 일반 거래의 PoH 틱 분포](figures/fig01_many_solana_clocks.png)

**Figure 1. 같은 원장 안에 여러 실행 시계가 공존한다.** 같은 거래 표본도 validator client와 scheduler를 만나 다른 블록 내부 분포를 만든다. 이 replay는 packet arrival를 관찰하지 않으므로 분포 차이를 네트워크 지연과 scheduler 효과로 완전히 분해하지 않는다. x축은 finalized 블록의 기록 위치다.

애플리케이션 운영자는 다음 leader에 따라 transaction 목적지, connection warm-up, fanout, priority fee, 블록 엔진 사용 여부를 조정한다. market state update처럼 시간에 민감하고 반복적인 거래 흐름은 평균 landing latency보다 꼬리와 위치의 변동에 더 민감하다. update가 아홉 번 빠르게 들어가도 열 번째가 한 slot 밀리면 maker의 위험 노출 구간은 그 열 번째 거래가 결정한다.

BAM은 validator client의 다양성을 유지한 채 애플리케이션의 ordering rule을 별도 scheduler에서 공유하려 한다. Agave와 Firedancer는 각자의 consensus와 execution implementation을 유지한다. BAM을 평가할 때는 평균 tick보다 같은 종류의 거래가 반복 가능한 규칙을 만나는지를 먼저 봐야 한다.

## 2. BAM은 ordering decision을 validator 밖으로 옮긴다

[BAM Documentation](https://bam.dev/docs/bam/bam-overview/)에 따르면 BAM Node는 일반 transaction, Jito bundle, cluster state와 current leader state를 함께 받는다. 최신 state를 기준으로 유효성을 검사하고 programmatic stable rule에 따라 sequence한 뒤, leader rotation이 돌아온 BAM validator로 보낸다. validator는 받은 transaction을 exact order로 실행하고 execution feedback을 Node에 돌려준다.

이 구조에서 BAM Node는 단순 relay가 아니다. transaction과 bundle을 하나의 scheduling domain에 넣고, plugin이 정의한 우선순위와 fee policy를 적용한다. 하나의 Node가 여러 validator를 담당할 수 있으므로 policy가 특정 validator의 local scheduler에만 머무르지 않는다. direct TPU로 연결된 transaction도 BAM-connected leader에게 보내지면 BAM을 거쳐 처리된다고 공식 문서는 설명한다.

![Figure 2. BAM System Architecture](figures/bam-system-architecture-official.png)

**Figure 2. BAM System Architecture.** 일반 transaction과 Jito Block Engine의 bundle은 BAM Node에서 함께 sequence된 뒤 BAM validator로 전달된다. validator가 돌려보내는 결과는 Node가 다음 scheduling decision에 사용할 state를 갱신한다. 출처: [BAM Documentation](https://bam.dev/docs/bam/bam-overview/).

Validator 쪽 contract도 중요하다. BAM Node가 만든 순서가 validator의 기존 scheduler에서 다시 섞이면 애플리케이션 전용 ordering은 효력을 잃는다. BAM validator는 batch를 receive and buffer 단계로 받고, BAM Scheduler가 consume worker에 전달한 뒤 working bank에 commit한다. account lock이 충돌하지 않는 transaction은 병렬 실행할 수 있지만, 충돌하는 transaction의 상대적 순서와 ordered stream의 무결성은 지켜야 한다.

![Figure 3. BAM Validator Packet Flow](figures/bam-validator-flow-official.png)

**Figure 3. BAM Validator Packet Flow.** BAM Node의 ordered batch가 validator의 buffer, scheduler, consume worker를 거쳐 working bank에 반영된다. execution result와 leader state는 반대 방향으로 Node에 돌아간다. 출처: [BAM Documentation](https://bam.dev/docs/bam/bam-overview/).

MPP는 이 architecture가 실제 애플리케이션 규칙을 어떻게 표현하는지 보여주는 가장 구체적인 사례다. [MPP 문서](https://bam.dev/docs/bam/maker-plugin/how-it-works/)는 다음 과정을 설명한다.

1. 등록 maker는 update를 별도 PTPU endpoint로 보낸다.
2. BAM은 signer, program, market account, sequence number와 fee floor를 enrollment config에 맞춰 검증한다.
3. 같은 market에서 한 auction round 안에 여러 update가 들어오면 가장 높은 sequence number를 가진 update만 남긴다.
4. 선택된 update를 batch의 첫 phase에 두고 bundle과 regular transaction을 뒤에 배치한다.
5. 오래된 update와 normal TPU로 중복 제출된 update는 sequence number를 기준으로 제거한다.

이 규칙은 약 50ms의 round마다 그 시점에 가장 최신인 market state를 골라 이후 거래보다 먼저 실행한다. slot 전체에는 여러 round가 있으므로 같은 SOL/USDC market에서도 한 slot에 update가 여러 건 포함되는 것이 정상이다. 한 slot에 update가 하나뿐이라고 가정하면 MPP가 만들려는 연속적인 업데이트 흐름을 잘못 이해하게 된다.

MPP가 설명하는 선순환도 이 지점에서 시작한다. maker는 시장이 움직일 때마다 pre-signed update를 보낸다. scheduler는 오래된 후보를 제거하고 최신 후보에 규칙적인 실행 기회를 준다. maker가 update landing의 꼬리 위험을 더 작게 모델링할 수 있다면 quote에 넣는 execution-risk buffer를 줄일 여지가 생긴다. 실제 buffer와 spread, 사용자 체결가가 개선됐는지는 별도의 데이터가 필요하다.

MPP는 애플리케이션이 명시한 rule을 공통 scheduling layer가 집행할 수 있다는 BAM의 주장을 메인넷에서 관찰하게 해준다. Prop AMM의 경제적 성과는 그 다음 단계다. cancel priority나 just-in-time oracle 같은 plugin이 추가돼도 확인할 내용은 같다. 해당 거래가 개별 validator scheduler의 임의적인 위치보다 plugin이 정의한 실행 구조를 따르는지 보면 된다.

## 3. 같은 거래 흐름이 여덟 scheduler를 만났다

현재 메인넷에서 plugin rule과 대상 transaction을 함께 공개한 가장 선명한 사례가 MPP다. BisonFi, Scorch, Tessera의 update signer와 market account를 공개 enrollment config에 맞춰 찾고, 같은 세 프로그램의 일반 스왑을 대조군으로 두면 동일한 거래 흐름이 서로 다른 validator-client scheduler에서 어떻게 보이는지 비교할 수 있다. 이 글에서 `MPP 등록 조건을 충족한 update`는 공개 config의 signer·program·market 조건에 맞는 성공 transaction을 뜻한다. MPP는 BAM 전체를 대표하지 않으며 이 분류도 실제 PTPU ingress를 확인하지 않는다.

PoH tick은 한 slot의 64개 tick을 기준으로 transaction이 최종 블록의 어느 구간에 기록됐는지 보여준다. packet이 NIC에 도착한 시각이나 worker가 실행을 시작한 시각은 아니다. 아래 비교는 latency benchmark가 아니라 scheduler가 완성한 블록의 기록 위치 분포다. label 역시 당시의 attested client version이 아니라 현재 `getClusterNodes` client ID를 과거 leader identity에 붙인 proxy다. 틱의 절대값보다 같은 client 안에서 update와 일반 스왑이 서로 분리되는지, 그 분리가 client마다 어떻게 달라지는지를 읽어야 한다.

![Figure 4. 클라이언트별 MPP 등록 조건을 충족한 업데이트와 일반 스왑의 PoH 틱 분포](figures/fig05_client_scheduler_fingerprints.png)

**Figure 4. MPP 등록 조건을 충족한 update가 서로 다른 validator-client scheduler를 만났을 때의 블록 내부 분포.** 붉은 실선은 공개 MPP config에 맞는 성공 update, 청록색 점선은 같은 세 프로그램의 일반 스왑이다. 이 조건은 PTPU ingress 확인이 아니라 signer·program·market config 일치를 뜻한다. AgaveBAM과 FireBAM은 BAM 계열로 표시했고, 나머지는 non-BAM client 표본이다. 그래프마다 표본 수와 leader identity 수가 다르므로 선의 높이보다 두 거래 유형의 상대적 위치와 분리 정도를 읽어야 한다.

각 선은 거래 유형별 합이 100%가 되도록 따로 정규화했다. 붉은 실선이 청록색 점선보다 높아도 update 처리량이나 성공률이 더 높다는 뜻은 아니다. 이 그림은 client별 속도 순위가 아니라 한 client 안에서 두 거래 유형을 같은 queue에 섞는지, 별도 단계로 나누는지를 비교한다. 빠른 포함과 높은 처리량, 규칙에 따른 우선 실행은 서로 다른 성질이다.

AgaveBAM의 특징은 update를 가장 앞에 넣는 데 있지 않다. update는 slot 전반의 제한된 지점을 반복해서 사용하고 일반 스왑은 그 사이를 더 완만하게 채운다. 같은 client가 두 거래 유형에 다른 실행 구간을 제공한 셈이다. MPP가 설명하는 애플리케이션 전용 단계와 방향이 맞는다.

JitoLabs는 두 거래 유형을 slot 전반에 넓게 분산시킨다. update와 일반 스왑의 선이 비슷한 위치를 사용하며 AgaveBAM처럼 update만의 반복적인 봉우리가 이어지지는 않는다. Anza가 TPU로 보낸 테스트 거래에서 관찰한 넓은 JitoLabs 분포와도 방향이 맞는다. JitoLabs는 블록 공간을 계속 채우면서 bundle과 일반 traffic을 함께 처리하는 목표를 최적화할 수 있다. 애플리케이션이 지정한 update 단계는 최종 블록에서 뚜렷하게 분리되지 않는다.

HarmonicAgave는 update를 slot 앞쪽에 강하게 배치하지만 update와 일반 스왑을 가르는 반복 구조는 약하다. 모든 update를 일찍 넣는 정책과 약 50ms round마다 최신 update를 이후 거래보다 먼저 넣는 정책은 다른 블록 분포를 만든다. BAM은 두 번째 규칙을 애플리케이션이 프로그래밍할 수 있게 만드는 구조다.

Frankendancer에서는 일반 스왑이 slot 후반에 강하게 몰리고 update는 그보다 넓게 퍼진다. 같은 client family 안에서도 transaction path나 revenue strategy가 다른 queue를 사용할 수 있다는 신호다. Anza도 Frankendancer Revenue validator에서 TPU transaction과 Jito bundle이 블록의 다른 구간을 차지한다고 설명했다. client label 하나만으로 ordering contract를 추론하기 어려운 이유다.

Firedancer, HarmonicFrankendancer, Rakurai도 서로 다른 분포를 남긴다. Firedancer는 update를 앞쪽에 모으지만 반복 구조는 약하다. HarmonicFrankendancer는 비교적 평탄하다가 slot 끝에서 별도 spike가 나타나고, Rakurai는 초반 update와 중후반 일반 스왑을 나눈다. client diversity는 코드베이스뿐 아니라 애플리케이션이 만나는 실행환경의 다양성으로 이어진다.

같은 계열 이름도 하나의 scheduling rule을 보장하지 않는다. HarmonicAgave와 HarmonicFrankendancer는 slot 초반과 후반을 사용하는 방식이 다르고, Firedancer와 FireBAM도 동일한 분포를 만들지 않았다. client implementation과 transaction ingress, 별도 revenue strategy가 함께 블록 위치를 바꿀 수 있다. 외부 분석자는 `Agave 계열`, `Firedancer 계열`처럼 넓게 묶기보다 실제 client label과 BAM 지원 여부를 나눠야 한다. BAM이 이 차이를 흡수하는 공통 계층이라면 같은 plugin rule의 상대적 순서가 구현체를 넘어 반복돼야 한다.

FireBAM은 BAM의 이식성을 판단할 핵심 표본이지만 이번 비교에는 네 leader identity뿐이다. update와 swap이 서로 다른 위치를 사용하는 흔적은 보이지만 AgaveBAM과 같은 규칙을 재현한다고 말하기에는 표본이 작다. BAM이 Agave 위의 한 scheduler가 아니라 client와 독립된 실행 계층이라면, FireBAM에서도 같은 plugin rule의 상대적 순서와 batch 구조가 재현돼야 한다. 지금 데이터로는 그 가능성만 확인할 수 있다.

메인넷을 “BAM 대 non-BAM”이라는 두 막대로 압축할 수는 없다. non-BAM 안에도 여러 scheduler가 있고, BAM 안에도 AgaveBAM과 FireBAM이라는 서로 다른 validator implementation이 있다. MPP update와 일반 스왑도 같은 방식으로 처리되지 않는다. AgaveBAM에서 확인한 성과는 전체 블록의 획일화가 아니라 특정 애플리케이션 거래에 구분 가능한 실행 구간을 만든 것이다.

## 4. AgaveBAM은 가장 빠른 경로보다 선택적인 실행 구간을 만들었다

반복 실행 지점을 scheduler의 흔적으로 읽으려면 먼저 입력 거래량을 분리해야 한다. MPP는 market마다 slot당 update 하나만 남기는 구조가 아니다. 선택은 약 50ms auction round마다 일어나므로 한 slot 안에 여러 round가 존재한다. PTPU와 normal TPU에 중복 제출된 후보도 최종 block에 함께 남을 수 있다. 동일 SOL/USDC market에서 한 slot에 update transaction이 여러 건 발견되는 것은 정상적인 고빈도 update 흐름일 수 있다.

![Figure 5. 시장·슬롯별 업데이트 후보와 서로 다른 기록 tick](figures/fig04_update_stream_grain.png)

**Figure 5. 같은 slot에 들어온 update 수와 실제 기록 지점 수는 다르다.** 선의 왼쪽은 중앙값, 오른쪽은 95백분위다. coral은 MPP 등록 조건을 충족한 update 후보, teal은 같은 tick의 중복을 제거한 기록 지점이다. 프로그램별 입력 단위가 달라 scheduler 비교 전에 이를 통제해야 한다.

BAM 등록 구간의 BisonFi market-slot은 update 후보와 서로 다른 tick이 모두 P50 2, P95 5였고 같은 tick의 중복 비율은 0.4%였다. Tessera는 P50 3, P95 9였고 중복 비율은 0.5%였다. 두 프로그램에서는 transaction 수와 기록 지점 수가 거의 함께 움직인다. 반면 Scorch는 update 후보 P50 12, P95 20에 서로 다른 tick P50 9, P95 11이었다. 후보의 29.4%가 같은 tick에 다른 후보와 겹쳤다. transaction 행을 그대로 합치면 Scorch의 높은 전송 빈도가 scheduler의 특징을 과장할 수 있다.

non-BAM 대조군에서도 같은 market의 update가 여러 번 들어왔다. Scorch의 update 후보는 P50 5, P95 17, 서로 다른 tick은 P50 4, P95 13이었고 BisonFi에서는 한 market-slot에 최대 54개 후보가 기록됐다. BAM과 non-BAM을 비교하려면 서로 다른 크기의 입력을 어느 실행 위치에 정돈하는지 봐야 한다.

각 market-slot 안에서 서로 다른 update tick만 남기고 가중치 합을 1로 정규화했다. 기록 지점이 두 개면 각각 0.5, 열 개면 각각 0.1을 줬다. 특정 업데이트 송신자나 고빈도 market이 전체 분포를 지배하지 못하게 한 뒤에도 scheduler의 구조가 남는지 확인했다.

![Figure 6. 시장·슬롯 동일가중 업데이트 반복 기록 지점 분포](figures/fig05_market_slot_tick_profiles.png)

**Figure 6. BAM 등록 구간의 update는 입력 빈도를 통제한 뒤에도 제한된 기록 지점을 반복해 사용한다.** 세 프로그램 모두 BAM 등록 구간의 분포에 slot 전체를 가로지르는 반복 peak가 나타난다. non-BAM 대조군은 더 완만하거나 다른 위치에 집중한다. 각 market-slot은 같은 가중치를 가진다.

BAM 등록 구간의 BisonFi, Scorch, Tessera에는 tick 12~13 부근의 큰 peak 뒤로 여러 peak가 반복된다. 정확한 phase와 높이는 프로그램마다 다르지만 non-BAM 대조군보다 제한된 위치를 반복해서 사용한다. BisonFi는 update 수가 적은 market-slot에서도 이 구조가 보이고, Scorch는 훨씬 촘촘한 update를 같은 기록 지점에 정렬한다. Tessera는 slot 초반 non-BAM 집중이 강한 반면 BAM 등록 구간에서는 중반과 후반까지 반복 지점이 유지된다.

BisonFi와 Tessera는 한 market-slot에 기록되는 update가 비교적 적고 Scorch는 훨씬 촘촘하다. 입력 단위를 통제한 뒤에도 AgaveBAM의 반복 구조는 남는다. cancel priority를 분석할 때는 가장 활발한 maker의 order 수를 그대로 합치지 말아야 하고, JIT oracle에서는 feed 수와 update frequency를 분리해야 한다. plugin이 다루는 대상을 먼저 정하지 않으면 transaction 수가 scheduler 성과처럼 보인다.

BisonFi, Scorch, Tessera의 입력 cadence는 서로 다르지만 AgaveBAM 표본에서는 세 프로그램 모두 제한된 실행 지점을 반복해서 사용한다. 프로그램별 phase와 peak 높이가 다른 것은 BAM이 모든 transaction을 하나의 격자에 강제로 맞추지 않는다는 뜻이다. 애플리케이션 전용 scheduler는 같은 priority contract를 제공하면서도 업데이트 전송 주기, account conflict, round마다 선택되는 최신 sequence에 따라 다른 결과를 낼 수 있다. 결정적인 규칙과 동일한 histogram은 같은 말이 아니다.

현재 slot duration을 약 350ms로 놓더라도 PoH tick 수는 64개로 고정된다. 평균 환산은 tick당 약 5.47ms이며 문서상 50ms MPP round는 약 9.14 tick이다. 소수점이 생기는 이유는 고정된 tick 개수와 wall-clock duration을 나눈 평균이기 때문이다. Figure 6의 peak 간격을 공식 50ms round와 일대일로 대응시키면 안 된다. slot duration은 변동하고 replay는 BAM Node의 round boundary가 아니라 최종 블록 entry를 본다.

반복 구조는 한 업데이트 송신자에만 나타나지 않았다. BisonFi처럼 update가 적은 흐름, Scorch처럼 고빈도인 흐름, Tessera처럼 market 수가 많은 흐름이 AgaveBAM에서 각자의 입력을 유지한 채 slot 전체에 비슷한 반복 지점을 만든다. 반면 같은 프로그램의 non-BAM 대조군은 초반에 몰리거나 더 완만하게 퍼진다. 송신자가 원래 주기적으로 보낸다는 설명만으로 client 표본 사이의 차이를 모두 설명하기 어렵다.

반복 구조를 수치로 확인하려고 서로 다른 기록 지점 사이의 인접 간격도 계산했다. 각 market-slot에서 간격이 6 또는 7 tick인 비율을 구하고 market-slot 동일 가중 평균을 냈다. 이 구간은 Figure 6에서 보이는 짧은 반복 간격을 요약한 보조 지표이며 MPP 문서의 50ms round를 환산한 값이나 BAM의 공식 KPI가 아니다.

![Figure 7. 클라이언트·프로그램별 6–7 tick 인접 기록 지점 비율](figures/fig06_client_update_regularity.png)

**Figure 7. 짧은 인접 기록 간격은 AgaveBAM에서 강하지만 프로그램마다 강도가 다르다.** 숫자는 서로 다른 update tick 사이의 간격이 6 또는 7이었던 비율을 market-slot 동일 가중으로 평균한 값이다. PTPU ingress, 공식 round 준수율 또는 MPP 성공률을 뜻하지 않는다.

AgaveBAM에서 Scorch는 74.4%, Tessera는 51.7%, BisonFi는 14.4%였다. JitoLabs는 각각 7.6%, 11.4%, 2.9%였고 HarmonicAgave는 7.9%, 7.7%, 3.5%, Frankendancer는 6.8%, 8.8%, 4.0%였다. 업데이트 전송 주기가 모든 client에서 그대로 기록된다면 이렇게 큰 차이가 생기기 어렵다. AgaveBAM의 scheduling이 입력 cadence 위에 별도의 기록 구조를 더한다는 해석을 보조한다.

동시에 BisonFi가 AgaveBAM에서도 14.4%에 머문다는 사실은 공통 rule과 동일한 histogram을 구분하게 한다. market 수, update arrival, sequence selection, normal TPU duplicate와 account conflict가 final entry packing에 함께 작용한다. FireBAM은 Scorch 34.3%, Tessera 22.9%, BisonFi 7.3%였지만 분석에 남은 market-slot이 각각 32, 150, 56이고 leader identity도 네 개뿐이다. 이 값은 이식 가능성을 탐색할 뿐 AgaveBAM과의 동등성을 증명하지 않는다.

wall-clock으로 보면 6–7 tick은 평균 약 33–38ms이고 50ms는 약 9.14 tick이다. 실제 slot duration은 고정된 350ms가 아니며 archive replay에는 BAM Node의 round start timestamp가 없다. 최종 block에서 관찰한 6–7 tick gap을 50ms scheduler clock의 직접 측정치로 부를 수 없다. Figure 7은 full profile에서 읽은 차이가 임의의 시각적 인상만은 아니라는 보조 확인이다.

이 결과를 “MPP 준수율”로 부를 수는 없다. 공개 block은 어느 update가 PTPU를 통과했는지, 어느 round에 배정됐는지, BAM Node가 어떤 후보를 버렸는지 기록하지 않는다. Figure 6과 Figure 7은 MPP config와 일치하는 update 흐름이 BAM 등록 구간에서 보인 결과다. 내부 rule의 존재와 일치하는 정황이지만 transaction 단위의 준수 증명은 아니다.

AgaveBAM은 가장 이른 inclusion을 만들지는 않았지만 애플리케이션 거래가 반복해서 사용할 수 있는 별도 실행 구간을 만들었다. validator client가 바뀔 때마다 local scheduler를 다시 추정해야 했던 환경에서 ordering 정책을 BAM Node의 programmable layer로 옮기려는 비전이 실제 블록 분포로 나타났다. 다음 질문은 이 실행 구간이 기록 위치를 넘어 애플리케이션이 마주하는 state까지 안정화하는지다.

## 5. 정돈된 실행 순서는 애플리케이션의 최신 state로 이어져야 한다

반복 실행 지점이 있다는 사실만으로 애플리케이션이 최신 state를 사용했다고 말할 수 없다. scheduler는 받은 update의 순서를 정할 뿐이다. maker가 update를 얼마나 자주 만들었는지, 어떤 market account를 갱신했는지, transaction이 실패했는지, swap이 어느 순간 도착했는지는 scheduler 바깥의 문제다.

각 일반 스왑을 같은 program과 market의 직전 기록 update에 연결했다. `상태 연령(state age)`은 그 update의 PoH tick과 swap의 PoH tick 사이 거리다. 같은 slot이면 `swap_tick - update_tick`, 이전 slot이면 64 tick씩 더했다. 이 값은 swap instruction이 update가 쓴 모든 account state를 읽었다는 proof가 아니다. 공개 block에서 만들 수 있는 market 단위의 상태 신선도 추정치다.

![Figure 8. BAM·비BAM 환경의 업데이트-스왑 상태 연령](figures/fig07_state_freshness.png)

**Figure 8. 규칙적인 update 실행 구간이 애플리케이션 상태로 전달되는 정도는 프로그램마다 다르다.** 왼쪽은 직전 기록 update와 swap 사이 상태 연령의 P50→P95, 오른쪽은 8 tick 안에 swap이 실행된 비율이다. 이 값은 account-version proof가 아니라 같은 market의 직전 기록 update를 사용한 상태 신선도 추정치다.

Scorch에서는 BAM 등록 구간의 차이가 크다. 연결된 swap 5,398건의 상태 연령은 P50 1 tick, P95 6 tick이었다. 99.2%가 직전 기록 update에서 8 tick 안에 실행됐고 99.9%가 같은 slot에 있었다. non-BAM 7,600건은 P50 4, P95 23 tick이었고 8 tick 이내 비율은 72.8%, same-slot 비율은 90.6%였다. Figure 6에서 가장 선명했던 반복 구조가 Figure 8에서는 가장 짧은 update-to-swap 거리로 이어졌다.

BisonFi에서는 효과가 작고 방향이 섞인다. BAM 등록 구간의 상태 연령 P50은 7 tick으로 non-BAM의 6 tick보다 한 tick 늦었지만 P95는 26 대 28 tick으로 약간 짧았다. 8 tick 이내 비율은 64.0% 대 60.7%, same-slot 비율은 95.7% 대 91.1%였다. 중앙값은 개선되지 않았지만 같은 slot에 update와 swap이 연결되는 비율과 꼬리 일부는 좋아졌다. 규칙적인 scheduler가 가장 빠른 median을 보장하지 않으면서 rollover risk를 줄일 수 있다는 결과다.

Tessera는 더 복잡하다. BAM 등록 구간의 median은 4 tick으로 non-BAM의 6 tick보다 짧고 8 tick 이내 비율도 68.7% 대 58.9%로 높다. 그러나 P95는 71 tick으로 non-BAM의 37 tick보다 길고 same-slot 비율은 86.9% 대 88.2%로 낮다. 대부분의 swap은 더 신선한 update 가까이 실행되지만 일부 market이나 window에서 한 slot 이상 긴 공백이 생긴다. 중앙부는 좋아졌지만 꼬리는 길어졌다.

이 차이는 scheduler가 제공하는 기능의 경계를 보여준다. BAM은 update가 도착했을 때 어떤 후보를 고르고 무엇보다 먼저 실행할지를 안정화할 수 있다. update 자체가 늦게 생성되거나 특정 market의 업데이트 송신이 중단되면 scheduler는 최신 state를 만들어낼 수 없다. 여러 market을 하나로 합친 Tessera의 꼬리에는 market 구성과 운영 cadence가 들어간다. plugin rule과 operator behavior를 분리해야 “BAM이면 항상 최신 state”라는 잘못된 기대를 피할 수 있다.

이 결과는 결정적인 실행 인프라가 왜 경제적으로 의미가 있는지도 설명한다. maker가 update 생성 시점과 market별 cadence를 통제하려면 update가 실행되는 규칙이 외생적으로 흔들리지 않아야 한다. scheduler의 분산이 줄어야 운영자는 남은 상태 신선도의 꼬리를 업데이트 전송과 risk model의 문제로 다룰 수 있다. BAM은 역선택을 직접 없애기보다 역선택 위험의 한 축인 실행 불확실성을 분리 가능한 변수로 만든다.

BAM이 update ordering과 execution opportunity의 변동을 줄이면 operator는 market별 update 생성과 재전송을 더 안정적인 기준 위에서 조정할 수 있다. 상태 연령의 꼬리가 줄면 stale state에 노출되는 시간도 더 정확하게 모델링할 수 있다. maker는 이때 execution-risk buffer를 줄일 근거를 얻고, 경쟁이 작동하면 일부 이익이 더 나은 quote로 전달될 수 있다. 데이터에서는 ordering과 상태 신선도의 연결까지만 관찰했다. quote와 adverse selection은 측정하지 않았다.

## 6. 규칙은 보이지만 아직 receipt는 없다

최종 block에서 반복 분포를 찾는 일과 BAM의 contract가 지켜졌음을 확인하는 일은 다르다. 지금 공개된 정보로는 leader가 BAM 지원 대상이었는지, 특정 signature가 MPP endpoint에 접수됐는지, batch가 언제 열리고 닫혔는지, 최종 block의 어느 entry와 tick에 포함됐는지를 부분적으로 연결할 수 있다. 그러나 그 사이의 ordered stream 전체는 공개되지 않는다.

공개 MPP endpoint 표본에서는 transaction signature를 기준으로 `received`, `forwarded`, `commit_attempted` 같은 상태와 batch timing을 조회할 수 있었다. 420개 stratified signature를 확인했고 rate limit 응답 26건을 제외한 394건 가운데 305건에서 path evidence를 얻었다. batch duration이 제공된 279건의 중앙값은 15.5ms였다. 이 숫자는 MPP의 50ms round가 15.5ms라는 뜻이 아니다. endpoint가 공개한 개별 batch record의 observed duration일 뿐이며, 표본 선택과 API visibility의 영향을 받는다.

![Figure 9. BAM의 공개 증거 사슬과 남아 있는 ordered-stream 공백](figures/fig07_public_contract_gap.png)

**Figure 9. BAM에는 공개된 증거 사슬이 있지만 완전한 execution receipt는 아직 없다.** leader의 BAM 지원 여부, MPP ingress 일부, batch timing 일부와 최종 onchain 결과는 관찰할 수 있다. BAM Node가 만든 전체 ordered stream과 validator가 exact order를 실행했다는 transaction 단위의 이력은 외부에서 재구성할 수 없다.

이 공백 때문에 Figure 4, Figure 6과 Figure 7의 반복 분포를 MPP 준수율로 바꾸지 않았다. config에 등록된 signer가 BAM 등록 리더에서 실행됐더라도 normal TPU로 중복 제출됐을 수 있다. 한 signature의 PTPU ingress가 확인돼도 같은 batch 안에서 어떤 후보가 탈락했고 bundle·일반 transaction과 어떤 상대 순서를 가졌는지는 알 수 없다. final tick이 batch boundary처럼 보여도 account lock과 entry packing이 위치를 바꿀 수 있다.

BAM의 비전이 application-controlled execution이라면 관측 가능성도 실행 규칙의 일부여야 한다. 애플리케이션은 자신이 선택한 plugin version과 rule을 알아야 하고, validator는 BAM Node가 보낸 순서를 실행했다는 사실을 증명해야 한다. 외부 사용자는 final block과 receipt를 연결할 수 있어야 한다. TEE attestation이 scheduler binary를 증명하더라도 개별 transaction이 어떤 rule과 batch를 통과했는지 보여주는 이력이 없으면 실행 결과 감사는 통계적 추정에 머문다.

완전한 receipt가 반드시 원본 transaction 내용을 공개할 필요는 없다. attested BAM Node version, ingress class, plugin과 round identifier, ordered batch commitment, validator execution acknowledgement, final slot·entry·index를 signature 또는 privacy-preserving commitment로 연결할 수 있다. 그러면 MPP뿐 아니라 cancel priority, just-in-time oracle, dynamic fee rule도 동일한 형식으로 감사할 수 있다. plugin마다 별도 dashboard를 만드는 대신 BAM 자체가 application rule의 execution proof layer가 된다.

현재의 공개 endpoint는 ingress와 최종 outcome 사이의 일부를 연결한다. 그러나 아직 “이 transaction이 이 rule에 따라 이 위치에 배치됐다”는 완결된 receipt는 아니다. BAM이 여러 validator client 위에 이식 가능한 scheduler를 놓는다면 규칙뿐 아니라 receipt도 client에 관계없이 같은 형식으로 제공해야 한다.

## 7. BAM의 결정적 실행 비전은 어디까지 구현됐는가

BAM의 비전을 모든 transaction이 같은 tick에 들어가는 환경으로 이해하면 시작부터 틀린 기준을 세우게 된다. input arrival, account conflict, compute cost와 state가 다르면 최종 위치도 달라진다. BAM이 약속한 결정성은 결과의 획일성이 아니라 rule의 안정성이다. 애플리케이션이 요청한 sequencing policy가 local validator scheduler의 임의적인 선택보다 앞서고, leader와 client가 달라져도 같은 contract로 실행될 수 있어야 한다.

결정성은 세 층으로 나뉜다. 첫 번째는 **규칙의 결정성**이다. 어떤 transaction 종류가 먼저 선택되고, 같은 market의 여러 후보 가운데 무엇이 남으며, bundle과 일반 거래가 어느 phase에 들어가는지가 안정적이어야 한다. 두 번째는 **기록 위치의 반복성**이다. 그 rule이 반복될 때 최종 block의 tick과 index에 구분 가능한 구조가 남아야 한다. Figure 4~7은 AgaveBAM에서 두 번째 층의 강한 흔적을 보여주지만 첫 번째 층을 transaction 단위로 직접 증명하지는 못한다.

세 번째는 **애플리케이션 결과의 안정성**이다. update가 규칙적인 phase에 들어가도 업데이트 전송이 늦거나 market account가 다르면 swap의 상태 연령은 길어질 수 있다. Figure 8에서 Scorch, BisonFi, Tessera가 서로 다른 결과를 보인 이유다. scheduler의 반복 분포를 곧바로 더 좋은 호가나 낮은 역선택으로 번역하면 한 단계를 건너뛴다. BAM은 애플리케이션 결과 자체보다 운영자가 결과를 더 예측 가능하게 설계할 수 있는 실행 기반을 제공한다.

epoch 1020의 블록 결과는 AgaveBAM에서 그 비전의 첫 조각을 보여준다. BisonFi, Scorch, Tessera는 서로 다른 update cadence와 market 구성을 가졌지만 AgaveBAM에서는 일반 스왑과 구분되는 반복적인 update 실행 구간을 공유했다. HarmonicAgave는 더 일찍 넣었고 JitoLabs는 더 넓게 펼쳤으며 Frankendancer는 일부 거래를 slot 끝에 모았다. AgaveBAM의 차별점은 가장 빠른 median이 아니라 애플리케이션 전용 거래가 별도의 실행 지점을 반복해서 사용할 수 있게 했다는 데 있다.

이 결론은 `BAM 전체`가 아니라 `AgaveBAM 표본`에 한정된다. FireBAM은 같은 architecture를 Firedancer에 이식하는 중요한 구현이지만 이번 데이터에는 네 leader identity밖에 없었다. BAM의 공통 rule이 validator implementation을 초월하는지는 아직 검증되지 않았다. AgaveBAM의 분포를 FireBAM이나 미래의 scheduler node에도 적용하면 이식성 문제를 결론으로 미리 가정하게 된다.

상태 신선도는 scheduler와 애플리케이션 운영자의 역할을 가른다. Scorch에서는 BAM 등록 slot의 swap 99.2%가 직전 기록 update에서 8 tick 안에 실행됐다. BisonFi는 같은 slot에서 연결되는 비율이 소폭 개선됐고, Tessera는 중앙부가 좋아진 동시에 P95 꼬리가 길어졌다. 공통 실행 구간이 있어도 update 생성 cadence, market별 활동, 실패와 재전송 정책이 다르면 최종 상태 연령은 같아지지 않는다. BAM은 최신 state를 생성하지 않고 도착한 update를 예측 가능한 규칙으로 다룬다.

실행 불확실성이 줄어야 operator는 남은 stale-state risk를 업데이트 전송과 market design 문제로 분해할 수 있다. 그 위에서 quote buffer와 재전송 정책을 조정하고 더 나은 호가나 낮은 adverse selection으로 연결할 수 있다. 다만 그 경제적 연결은 quote snapshot, sub-second external mid와 markout이 있는 별도 분석의 몫이다. 이 리포트가 확인한 범위는 애플리케이션 전용 ordering과 상태 신선도의 연결까지다.

가장 큰 미완성은 공개 검증성이다. 우리는 client별 블록 분포, MPP endpoint의 일부 path state, batch timing과 final tick을 봤다. 보지 못한 것은 BAM Node가 만든 ordered stream과 validator의 exact-order execution 이력이다. 현재 결과는 설계와 일치하는 통계적 흔적이지만 개별 transaction의 준수 증명은 아니다. plugin이 늘어나면 maker cancel, JIT oracle, dynamic fee rule이 서로 다른 분포를 만들 것이고 외부인은 histogram만으로 적용된 rule을 구분하기 어려워진다.

BAM의 다음 단계에는 Agave와 Firedancer에서 같은 rule을 재현하는 이식성과 ingress부터 final execution까지 이어지는 receipt가 필요하다. 두 조건을 갖춘 BAM Node는 Solana 애플리케이션이 신뢰할 수 있는 실행 정책 계층이 된다. 지금 메인넷은 그 출발점을 보여준다. MPP는 rule이 block에 흔적을 남길 수 있음을 보였다. 이제 BAM은 그 rule이 어디서나 같은 의미를 갖고 누구에게나 검증 가능하다는 사실을 보여줘야 한다.

## 데이터와 재현 방법

### 표본과 분류

epoch 1020에서 12개 sampling window, 총 7,200 slot을 사전에 정했다. 12 slot은 archive replay에서 block을 얻지 못했고, target program transaction이 있었던 slot은 7,174개였다. 전체 span은 약 39.3시간, leader window는 1,788개, unique leader identity는 375개였다. 두 차례 BAM validator snapshot에 모두 존재한 identity를 `stable_bam`, 두 snapshot 모두에 없던 identity를 `stable_other`로 분류했다. stable label coverage는 99.83%였다.

이 label은 historical attestation이 아니다. sampling 당시 특정 validator가 BAM Node에 정상 연결돼 있었는지, fallback 중이었는지, 어느 plugin version을 실행했는지 증명하지 않는다. `client_id_current`도 현재 cluster snapshot을 과거 identity에 붙인 proxy다. client별 결과는 과거 구현의 성능 비교보다 scheduler별 분포를 설명하는 표본으로 읽어야 한다.

### Tick 복원

[solana-tick-analyzer](https://github.com/0114kek/solana-tick-analyzer) commit `047200c` 기반 로컬 관측 확장으로 BisonFi, Scorch, Tessera program transaction을 label하고 transaction index, entry sequence와 tick entry를 연결했다. 공개 번들은 최신 `main`의 `1a92579` 위에 정리했으며, 해당 버전에 추가된 canonical MPP 후보 필터로 후속 replay를 교차검증할 수 있다. 두 필터의 표본이 자동으로 같다는 뜻은 아니다. 이 도구는 [Anza Jetstreamer](https://github.com/anza-xyz/jetstreamer)가 제공하는 archive 블록·entry replay를 사용한다. Yellowstone gRPC처럼 live entry update를 받지는 않지만 finalized 블록 내부의 tick position을 복원할 수 있다.

이 방식으로 packet arrival time, RPC latency, TPU send time, dropped transaction은 측정할 수 없다. 포함된 transaction의 블록 내부 위치만 측정한다. 따라서 success rate의 분모를 “보낸 transaction”으로 만들 수 없고 end-to-end landing latency도 계산할 수 없다. 이번 분석은 최종 scheduling 결과와 기록된 상태 신선도만 다룬다.

### Update 후보

`maker_update`로 분류됐고 성공했으며 공개 MPP config의 signer·program·market 조건과 정확히 일치한 transaction을 `MPP 등록 조건을 충족한 update 후보`로 사용했다. Scorch는 이 조건을 적용하면 stable BAM 29,149건, stable other 20,915건이 남는다. BisonFi는 16,409건과 39,976건, Tessera는 54,518건과 93,851건이었다.

market account가 여러 개 label된 transaction은 market별 row로 펼쳤다. 이후 `environment × program × market × slot`으로 묶었다. Figure 5의 후보 수는 이 group의 row 수이고 distinct tick 수는 `tick_in_slot`의 unique 수다. Figure 6은 distinct tick마다 `1 / distinct tick count` 가중치를 줘 각 market-slot의 합이 1이 되게 했다.

### Client별 반복성

Figure 7은 `client × program × market × slot` group에서 distinct ticks를 정렬하고 인접 gap을 계산한다. gap이 6 또는 7인 비율을 market-slot마다 구한 뒤 모든 market-slot에 같은 가중치를 줬다. 같은 tick의 중복 후보는 gap 계산 전에 제거했다. `6–7 tick`은 문서상 50ms round의 환산값이 아니라 Figure 6에서 보이는 짧은 반복 간격을 요약한 보조 구간이다.

AgaveBAM은 BisonFi 4,353, Scorch 2,269, Tessera 10,424 market-slot이 gap 분석에 들어갔다. FireBAM은 각각 56, 32, 150뿐이다. Figure 7의 FireBAM cell은 방향 탐색에만 사용하고 cross-client equivalence의 증거로 사용하지 않았다.

### 상태 신선도

일반 스왑을 같은 program과 market의 가장 최근 성공 update 후보에 연결했다. `state_age_ticks = 64 × (swap_slot - update_slot) + swap_tick - update_tick`으로 계산했다. 주요 표본은 BisonFi 49,003건, Scorch 12,998건, Tessera 12,301건이었다.

이 연결은 transaction read-set과 account version을 직접 확인한 것이 아니다. 같은 market의 직전 기록 update가 swap 이전 상태 신선도를 대표한다는 추정치다. 여러 update instruction이 같은 market state의 서로 다른 필드를 바꾸거나 CPI 안에서 추가 state를 읽는다면 실제 읽은 state의 신선도와 다를 수 있다.

### 공개 실행 증거

MPP transaction endpoint와 batch endpoint에서 stratified signature 420건을 조회했다. rate-limit 응답 26건은 path 연결률의 분모에서 제외했다. 남은 394건 가운데 305건에서 transaction path state가 확인됐고 279건에서 batch duration을 얻었다. endpoint 응답은 public API가 노출한 상태를 기록한 것이며 BAM Node의 내부 ordered stream 원본이나 validator execution receipt를 대체하지 않는다.

final outcome은 archive replay의 slot, entry, tick과 transaction index로 연결했다. leader capability는 두 번의 BAM validator snapshot과 current client label proxy를 사용했다. 이 연결은 public evidence chain의 가용성을 측정할 뿐, 표본 당시 validator가 attested binary와 healthy BAM connection을 유지했다는 사실을 증명하지 않는다.

### 산출물

- 표본·스냅샷: `research/bam-deterministic-execution-audit/snapshots/`
- update-stream 분석: `research/bam-deterministic-execution-audit/scripts/analyze_bam_update_streams.py`
- market-slot 요약: `research/bam-deterministic-execution-audit/data/market_slot_stream_summary.csv`
- client별 gap 요약: `research/bam-deterministic-execution-audit/data/client_gap_regularity.csv`
- 상태 신선도 요약: `research/bam-deterministic-execution-audit/data/state_freshness_summary.csv`

## 한계

가장 큰 한계는 실제 처리 경로를 식별할 수 없다는 점이다. 공개 MPP config와 transaction 구조가 일치해도 실제 PTPU ingress를 증명하지 않는다. BAM 등록 validator가 해당 slot에서 BAM Node와 정상 연결을 유지했다는 receipt도 없다. 분석 범위는 MPP의 인과 효과나 validator compliance가 아니라 BAM 등록 구간에서 관찰된 공개 결과의 비교다.

두 번째는 tick의 의미다. tick은 실행 위치의 근사치이며 wall-clock arrival가 아니다. 350ms slot을 64로 나눈 ms 환산은 평균적 설명일 뿐 slot마다 실제 duration이 다를 수 있다. transaction index와 tick position만으로 parallel account execution의 logical order를 모두 복원할 수 없다.

세 번째는 업데이트 송신자와 market 구성이다. 세 프로그램의 update 생성 정책, market 수와 swap 흐름이 다르다. market-slot 동일가중은 대형 market의 지배를 줄이지만 market 자체의 risk와 activity를 맞추지는 않는다. 특히 Tessera 상태 연령의 꼬리는 일부 market의 긴 update 공백이 만든 것일 수 있다.

## 참고문헌

- BAM, [BAM Overview](https://bam.dev/docs/bam/bam-overview/)
- BAM, [Maker Priority Plugin: How It Works](https://bam.dev/docs/bam/maker-plugin/how-it-works/)
- BAM, [An Update on BAM’s Maker Priority Plugin](https://bam.dev/blog/an-update-on-bams-maker-priority-plugin-mpp/)
- BAM, [Prop AMMs: The Challenges Market Makers Face Today on Solana](https://bam.dev/blog/prop-amms-the-challenges-market-makers-face-today-on-solana/)
- BAM, [BAM’s Dream — Whiteboard Series](https://www.youtube.com/watch?v=bYkn7NXUujU)
- BAM, [What Does a BAM World Look Like? — Whiteboard Series](https://www.youtube.com/watch?v=2iCDxUjdtIY)
- Anza, [Transaction Landing on TPU](https://www.anza.xyz/blog/transaction-landing-on-tpu)
- Anza, [Jetstreamer](https://github.com/anza-xyz/jetstreamer)
- 김의기, [solana-tick-analyzer](https://github.com/0114kek/solana-tick-analyzer)
