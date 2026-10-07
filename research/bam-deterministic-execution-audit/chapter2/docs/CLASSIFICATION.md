> 상류 분류 방법론 기록입니다. 이 경량 묶음은 분류된 입력부터 재계산하며, 원장 전체의 재분류를 실행하지 않습니다.

# BisonFi·Scorch·Tessera 업데이트와 swap 분류 명세

검증일 2026-10-07. 이 명세는 가격 게시 후보, 실제 교환 흐름, MPP 자격, 가격 상태 적용의 증거를 분리한다. 모든 등록 signer 거래를 업데이트로, 나머지 프로그램 거래를 swap으로 분류하지 않는다.

## 1. 분석 단위와 전수 범위

기본 단위는 transaction이 아닌 **program invocation**이다. 식별키는 cohort·window·signature·program ID·direct/CPI·parent instruction index·inner instruction index다. 한 transaction의 여러 swap·시장 chunk를 유지한다. 시퀀싱을 transaction 단위로 요약할 때만 별도 중복 제거 규칙과 분모를 기록한다.

- 역사: 12개 window, 739,321개 저장 transaction detail 행 전체. 원장이 요청7200/생산7188slot인 cohort. 이 상세 파일은 선택한 tracked-program 거래를 저장한 자료이므로 네트워크의 모든 프로그램·자산에 대한 완전한 수집을 뜻하지 않는다.
- 새 구간: 6400개 finalized block, 7,018,891개 transaction 전체를 순회해 네 프로그램 ID(Scorch 역할2개 포함)를 추출한다.
- 20개 partition CSV에 성공·실패·unknown을 모두 기록한다. ordinal transaction index는 정확한 실행시각이 아니다. 새 구간에는 실제 PoH tick이 없으므로 tick을 임의 생성하지 않는다. MPP 등록은 저장 config snapshot, 클라이언트는 저장 cluster snapshot에 따른 분류이며 슬롯 당시의 실제 경로·plugin 사용을 인증하지 않는다.
- 전체 detail 정규화의 signer_count·account_writable·loaded address·parent/CPI stack 정보를 유지한다. 역사 tick manifest offset만 보정한다.

## 2. 독립적인 증거 축

| 축 | 기록 내용 | 증명하지 않는 것 |
|---|---|---|
| 호출 형태 | PID·opcode·payload 길이·ordered accounts·source/empirical variant | 성공·상태 반영 |
| 권한·범위 | 실제 message signer, 등록 signer, writable, market/item 범위 | CPI PDA 서명권한·프로그램 자체 허용정책 |
| 실행 결과 | 전체 transaction 성공/실패 | 성공 명령의 가격 필드 변경·no-op 여부 |
| 실제 이동 | 정확한 subtree의 raw SPL amount·user/vault 경로·mint/decimals/owner metadata | maker PnL·외부 가격 신선도 |
| MPP 자격 | canonical 필터·fee 제외 structural 필터·no-CPI 관측값 | 실제 가격 업데이트 의미·프로토콜 sequence 의미 |
| 상태 전이 | 모든 행 actual_state_write_verified=false | 가격 상태 검증을 완료했다는 주장 |

`authorized_update_shape_candidate`는 성공한 등록 signer의 top-level 형태 후보이며 verified price write가 아니다. 등록 밖 실제 signer의 형태는 signed_update_shape_candidate_unenrolled로 보존하고, 서명권한 또는 writable이 미확정인 경우와 구분한다. 등록 명단과 actual message signer는 독립 필드다. Enrollment는 MPP 명단이지 프로토콜이 허용하는 updater 전체 목록이라는 증거가 아니다.

`realized_swap_contract_flow`는 알려진 호출 형태와 raw SPL 입력 금액·양방향 vault 경로가 일치한 성공 거래다. mint/owner metadata가 없더라도 호출과 raw 경로는 검증 가능하지만 경제적 가격 표본에는 자동 포함하지 않는다. 확장형은 `realized_observed_swap_variant_flow`, payload가 미해독인 두 자산 교환은 `realized_two_asset_exchange_transfer_pair`로 따로 남긴다. `economic_transfer_pair_verified`는 실패 rollback·metadata 누락·Token-2022 수수료를 통과한 별도의 조건이다.

## 3. 프로그램별 업데이트 후보

| 프로그램 | 실증 형태 | 갱신 범위와 필드 |
|---|---|---|
| BisonFi | 0x14, Clock[1], 시장[2:], len=1+32×시장수 | 각 시장 chunk 첫8 byte를 u64LE 후보 필드로 추출. 첫 chunk 값을 다른 시장에 복사하지 않음 |
| BisonFi 새 확장형 | 0x1c, Clock[1], len=1+48×시장수 | 별도 경험적 형식. chunk 첫8 byte는 후보 필드이며 실제 상태 sequence 의미를 인증한 것은 아님 |
| Tessera | 0x0d/784 byte 또는 0x13/800 byte, signer+시장2 accounts | 호출마다 등록시장1개. 프로그램 전체 등록시장50개이며 single_market=거래쌍 하나가 아님 |
| Scorch oracle | 0x37(55), n=data[18], len=19+10n | 선택된 item ID 목록. 공통 state 계정에 기록하더라도 일부 항목만 포함됨 |
| Scorch oracle | 0x38(56), len=19+18n 또는 +8 footer, 관측된 추가 marker 계정 변형 포함 | item ID 목록과 footer 유무 보존. ID→mint·필드 의미 미검증 |

후보 판별에는 transaction 성공, top-level 호출의 actual message signer, 해당 scope writable를 확인한다. 등록 identity 여부는 별도 축이며 등록 밖 서명 후보도 보존한다. MPP fee floor는 후보 정의에 넣지 않는다. 모든 관측 update-shaped 호출은 성공/실패/등록외 후보를 포함해 census에 남긴다.

Bison의 0x10/0x15, Tessera 0x15, Scorch 30/31/54/60은 알려진 후보 shape와 다르다. **가격에 영향 없는 관리명령이라고 확정하지 않고 unknown/other로 남긴다.** 알려지지 않은 opcode를 무조건 non-update 또는 swap이라고 확정하지 않는다. 따라서 확인된 candidate coverage는 전체 실제 가격 갱신의 완전성을 보장하지 않는다.

MPP config가 추출하는 `config_sequence`와 실제 프로토콜 sequence는 다르다. Scorch last8 추출은 footer 없는 payload의 항목 영역을 읽을 수 있다. 이를 nanosecond 시각이나 accepted sequence로 사용하지 않는다. 모든 equal/decreasing payload 값은 상태 적용 증거 없이 stale/no-op으로 제거하지 않는다.

## 4. 프로그램별 swap와 실제 transfer 교차검증

### BisonFi

PID BiSoNHVpsVZW2F7rx2eQ59yQwKxzU5NvBcmKshCSUypi. 소스 패턴0x02,18 byte,10 accounts. direction=data[17], amount=u64LE(data[1:9]). 시장1, vault2/3, user base/quote4/5. direction0은4→2 및3→5, direction1은5→3 및2→4. adapter의 user_src/dst 변수명으로 실제 base/quote 순서를 바꾸지 않는다. `src/lib.rs` 호출부와 원본 transfer로 확인한다. payload[9:17]의 의미는 미검증이며 ==0 조건을 강제하지 않는다.

0x07/0x13도 실제 교환이 관측되므로 버리지 않는다. 소스 계약이 없는 경우 정확한 subtree에서 두 자산 owner roundtrip을 확인한 exchange evidence로 보존한다.

### Tessera

PID TessVdML9pBGgG9yGks7o4HewRaXVAMuoVj4x83GLQH. 0x10/18 byte/12 accounts는 pinned adapter와 selector 정의를 확인했다. 0x11/19 byte/14 accounts는 관측 확장형이다. direction=data[1], amount=u64LE(data[2:10]). direction1: user5→vault3, vault4→user6; direction0: user6→vault4,vault3→user5. 마지막 min-out/reserved 값 ==1을 강제하지 않는다. 다른 형태는 unknown으로 유지하며 source가 지원하는 버전과 섞지 않는다.

### Scorch

**oracle PID ojh19ojaKduoJZuaJADhcVGp4xt1TcdAvZmpVsCorch와 실제 swap PID SCoRcH8c2dpjvcJD6FiPbCSQyQgu3PcUAWj2Xxx3mqn을 분리한다.** oracle 하위에서 transfer를 찾지 않고 실제 swap invocation의 subtree를 사용한다. swap이 oracle와 token을 형제 CPI로 호출하기 때문이다.

0x02/34 byte/17 accounts를 SDK builder와 원본으로 대조했다. input amount=u64LE(data[18:26]), input user2→vault4, output vault5→user3, input/output mint6/7, oracle11,공통 state12,pair state15. legacy0x01/34 byte/13 accounts는 offset을 임의 적용하지 않고 실제 token roundtrip을 독립 검사한다.

SDK는 배포 ELF verified source가 아니다. Source-supported는 호출 builder 규칙과 저장 호출의 일치이며 당시 전체 프로그램 구현 동일성을 뜻하지 않는다.

## 5. transfer·실패·CPI 안전 규칙

추가 marker 변형은 정확한 batch payload와 signer/common-state 위치를 유지하면서 관측된 jitodontfron… 계정을 하나 더 전달한 형태다. 다른 임의 추가 계정은 자동으로 동등 취급하지 않는다. marker의 정책 의미는 이 분류에서 인증하지 않는다. 새 구간의 성공 266건(opcode56, 667 byte, 3 accounts)은 batch payload는 맞지만 세 번째 계정 `8mRpvssHFeJJMtFxxNWdeVesmR3YQ1dariq2xMhi6dPV`의 역할이 미확인이다. 이들은 실패가 아니라 미확인 추가 계정 변형으로 unknown에 보존한다. 성공 후보 수는 이 변형을 포함한 전체 실제 업데이트 수의 인증이 아니다.

1. parent index0·inner index0을 결측으로 취급하지 않는다. CPI 범위는 같은 top-level parent에서 stackHeight가 호출 높이 이하가 되기 전까지다. 누락된 stack 때문에 ancestry를 확정할 수 없으면 pair를 확정하지 않는다.
2. CPI swap의 payer가 transaction signer가 아니어도 invoke_signed PDA일 수 있다. swap에 top-level signer 조건을 강제하지 않는다.
3. SPL Token Transfer3는 source/destination0/1, TransferChecked12는0/2. 입력 amount는 raw bytes로 읽는다. Token-2022가 섞이면 fee accounting 미검증으로 경제 표본에서 제외한다.
4. 정확히 두 개라는 판정은 typed decoder 결과 수만 사용하지 않는다. subtree의 raw transfer 수와 시도 수, typed metadata 해독 수가 모두2여야 한다. 추가 transfer의 metadata가 빠져도 두 개로 승격하지 않는다.
5. 서로 다른 두 mint, metadata decimals/owner의 roundtrip을 확인한다. source-layout 교차검증에는 방향별 user/vault 경로와 payload 입력 amount 일치를 별도로 기록한다. source/형태가 미해독인 교환과 source 계약 일치를 구분한다.
6. transaction 실패의 transfer는 실행 시도 증거이며 committed exchange가 아니다. economic flag는 항상false다.
7. 한 subtree에 또 다른 tracked swap invocation이 있으면 outer/inner transfer 중복 귀속을 막는다. 후보 단위 중복만 제거하며 서로 다른 CPI leg·시장 chunk·같은 tick transaction은 보존한다.

## 6. 신선도 연결과 기존 결과의 영향

Bison/Tessera는 동일 실제 시장 계정에 연결한다. update 한 transaction의 여러 시장은 각각 별개 기록이다. Scorch는 item ID→mint 매핑을 검증하기 전 **공통 state batch 후보와 swap의 기록 간격**으로만 부른다. 공통 계정 최신 호출이 swap 두 자산의 최신 호가라는 주장은 금지한다.

실험용 Scorch proxy는 window별 최신 엄격 선행 transaction의 55/56 후보에 실제 outer swap을 연결한다. 같은 tx 내부 ordering은 이 proxy에서는 제외했다. 여러 swap invocation을 가진 tx는 첫 관측 swap 한 건으로 요약했으며 원본 invocation은 census에 모두 보존한다. slot 차이×64+tick 차이는 ledger 좌표 거리이지 ms가 아니다. window 시작 미상과 이전 슬롯 연결을 함께 기록한다.

과거 Scorch 6/6.45tick proxy를 다른 시장 연결 오류로 폐기하지 않는다. 그러나 이전 anchor는 광범위한 maker 호출, endpoint는 oracle child를 포함한 non-update 성공 거래였으므로 새 후보55/56→실제 swap 결과와 정확히 같은 분모·정의가 아니다. 기존 결과와 새 값은 별도로 보존한다.

## 7. 재현과 완료 범위

```sh
python3 -m unittest discover -s output/chapter2/scripts -p test_prop_amm_classifier.py
python3 -m unittest discover -s output/chapter2/scripts -p test_token_transfer_decode.py
python3 -m unittest discover -s output/chapter2/scripts -p test_live_bbo.py
python3 output/chapter2/scripts/audit_prop_amm_classification.py --cohort both
python3 output/chapter2/scripts/summarize_prop_amm_classification.py
```

FULL_CENSUS_VALIDATION.json은20partition hash·source hash·중복0·실패 경제flag0·정확한 transfer수/stack assertions를 기록한다. opcode_shape_census.csv는 실패와 unknown도 포함한다. verified_exchange_pairs.csv.gz는 economic gate를 통과한 표본만 포함한다.

남은 미확정은 상태 before/after bytes, 당시 배포 ELF, Scorch item ID→mint 매핑, unknown payload/opcode의 실제 역할, same-tx 내부 가격 적용 순서다. 이 자료가 없어도 관측된 호출·실제 이동의 분류는 검증할 수 있으나, 가격 상태 갱신과 실제 자산별 freshness를 인증했다고 표현하지 않는다.

## 소스

- [pmm-sim 고정 커밋](https://github.com/Ham3798/pmm-sim/tree/2d4b186b586e74fa5bdfac841db41e3c719dbfab): cfg/ADAPTERS.md,src/cfg.rs,src/lib.rs.
- [Magnus selector 고정 원본](https://raw.githubusercontent.com/limechain/magnus/9ecd34b634031f5dfdf5747c33a329605ea6e7c4/crates/shared/src/lib.rs).
- [Scorch SDK builder 고정 원본](https://github.com/1000xsh/swaps/blob/2372dd6f5b5385f3814d709f112f124b3ff3f3c8/src/dex/scorch.rs).
- 프로그램별 bounded/full probe 범위와 anchor: program_audit/BISON_AUDIT.md,TESSERA_AUDIT.md,SCORCH_AUDIT.md 및 각 probe.json.
