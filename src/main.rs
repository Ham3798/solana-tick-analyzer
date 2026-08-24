use std::{
    collections::{BTreeMap, BTreeSet, HashMap, HashSet},
    fs::{self, File},
    ops::Range,
    path::{Path, PathBuf},
    sync::{Arc, Mutex, MutexGuard},
};

use anyhow::{Context, Result, anyhow, bail};
use clap::Parser;
use futures_util::FutureExt;
use jetstreamer_firehose::{
    SharedError,
    firehose::{self, BlockData, EntryData, RewardsData, TransactionData},
};
use serde::{Deserialize, Serialize};
use solana_reward_info::RewardType;
use tokio::sync::broadcast;

#[derive(Debug, Parser)]
#[command(version, about)]
struct Cli {
    /// Analyze exactly one slot.
    #[arg(long, conflicts_with_all = ["start_slot", "end_slot"])]
    slot: Option<u64>,

    /// First slot in an inclusive range.
    #[arg(long, requires = "end_slot")]
    start_slot: Option<u64>,

    /// Last slot in an inclusive range.
    #[arg(long, requires = "start_slot")]
    end_slot: Option<u64>,

    /// Directory that receives transactions.csv, entries.csv, and slots.csv.
    #[arg(long, default_value = "output")]
    output_dir: PathBuf,

    /// Number of firehose workers (or ripget download workers in sequential mode).
    #[arg(long, default_value_t = 1)]
    threads: u64,

    /// Use Jetstreamer's sequential/ripget mode. Usually unnecessary for a small slot range.
    #[arg(long)]
    sequential: bool,

    /// Expected tick boundary entries per produced slot. Set to 0 to disable the check.
    #[arg(long, default_value_t = 64)]
    expected_ticks_per_slot: usize,

    /// Optional CSV with columns: slot,leader_identity,client_type.
    /// Values here take precedence over leader inference from the block Fee reward.
    #[arg(long)]
    slot_metadata: Option<PathBuf>,

    /// Optional BAM MPP config JSON. Matching fee-payer/program pairs are labeled in
    /// transactions.csv; this identifies enrollment-compatible transactions, not ingress.
    #[arg(long)]
    mpp_config: Option<PathBuf>,

    /// Write only successful transactions that satisfy every locally reproducible MPP
    /// packet check. This is still not proof that the transaction entered through PTPU.
    #[arg(long, requires = "mpp_config")]
    successful_mpp_updates_only: bool,
}

impl Cli {
    fn requested_range(&self) -> Result<Range<u64>> {
        let (start, end_inclusive) = match (self.slot, self.start_slot, self.end_slot) {
            (Some(slot), None, None) => (slot, slot),
            (None, Some(start), Some(end)) if start <= end => (start, end),
            (None, Some(start), Some(end)) => {
                bail!("--start-slot ({start}) must be <= --end-slot ({end})")
            }
            _ => bail!("pass either --slot N or both --start-slot N --end-slot M"),
        };

        let end_exclusive = end_inclusive
            .checked_add(1)
            .ok_or_else(|| anyhow!("end slot cannot be u64::MAX"))?;
        Ok(start..end_exclusive)
    }
}

#[derive(Clone, Debug, Default, Deserialize)]
struct SlotMetadataRecord {
    slot: u64,
    #[serde(default)]
    leader_identity: String,
    #[serde(default)]
    client_type: String,
}

fn load_slot_metadata(path: Option<&Path>) -> Result<HashMap<u64, SlotMetadataRecord>> {
    let Some(path) = path else {
        return Ok(HashMap::new());
    };

    let mut reader = csv::Reader::from_path(path)
        .with_context(|| format!("failed to open slot metadata {}", path.display()))?;
    let mut result = HashMap::new();
    for row in reader.deserialize::<SlotMetadataRecord>() {
        let row = row.with_context(|| format!("invalid row in {}", path.display()))?;
        if result.insert(row.slot, row).is_some() {
            bail!("slot metadata contains duplicate slot entries")
        }
    }
    Ok(result)
}

#[derive(Debug, Default, Deserialize)]
struct MppConfigFile {
    #[serde(default)]
    minimum_maker_lamports: u64,
    #[serde(default)]
    programs: Vec<MppProgramConfig>,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum MppUpdateMode {
    SingleMarket,
    MultiMarket,
}

#[derive(Clone, Debug, Deserialize)]
struct MppSeqnoConfig {
    offset: usize,
    length: usize,
    #[serde(default)]
    negative_indexed: bool,
    #[serde(default)]
    xor_mask: u64,
}

#[derive(Clone, Debug, Deserialize)]
struct MppMarketConfig {
    market_id: String,
    account_key_filter: String,
}

#[derive(Clone, Debug, Deserialize)]
struct MppProgramConfig {
    program_id: String,
    update_mode: MppUpdateMode,
    seqno_memcmp: MppSeqnoConfig,
    #[serde(default)]
    signers: Vec<String>,
    #[serde(default)]
    markets: Vec<MppMarketConfig>,
}

#[derive(Clone, Debug)]
struct MppEnrollment {
    program_id: String,
    update_mode: MppUpdateMode,
    seqno: MppSeqnoConfig,
    market_by_filter: HashMap<String, String>,
    minimum_compute_unit_price_micro_lamports: u64,
}

#[derive(Debug, Default)]
struct MppEnrollments {
    by_signer: HashMap<String, MppEnrollment>,
}

fn load_mpp_enrollments(path: Option<&Path>) -> Result<MppEnrollments> {
    let Some(path) = path else {
        return Ok(MppEnrollments::default());
    };

    let file = File::open(path)
        .with_context(|| format!("failed to open MPP config {}", path.display()))?;
    let config: MppConfigFile = serde_json::from_reader(file)
        .with_context(|| format!("invalid MPP config JSON {}", path.display()))?;
    let minimum_compute_unit_price_micro_lamports = config
        .minimum_maker_lamports
        .checked_mul(1_000_000)
        .ok_or_else(|| anyhow!("MPP minimum_maker_lamports overflows micro-lamports"))?;
    let mut by_signer = HashMap::new();
    for program in config.programs {
        let program_id = program.program_id.trim();
        if program_id.is_empty() {
            bail!("MPP config contains an empty program_id")
        }
        if program.seqno_memcmp.length != 8 {
            bail!(
                "MPP program {program_id} has unsupported seqno length {}; expected 8",
                program.seqno_memcmp.length
            )
        }
        let mut market_by_filter = HashMap::new();
        for market in &program.markets {
            let market_id = market.market_id.trim();
            let account_key_filter = market.account_key_filter.trim();
            if market_id.is_empty() || account_key_filter.is_empty() {
                bail!("MPP program {program_id} contains an empty market identifier")
            }
            if market_by_filter
                .insert(account_key_filter.to_owned(), market_id.to_owned())
                .is_some()
            {
                bail!(
                    "MPP program {program_id} contains duplicate market filter {account_key_filter}"
                )
            }
        }
        if market_by_filter.is_empty() {
            bail!("MPP program {program_id} contains no markets")
        }
        let enrollment = MppEnrollment {
            program_id: program_id.to_owned(),
            update_mode: program.update_mode,
            seqno: program.seqno_memcmp,
            market_by_filter,
            minimum_compute_unit_price_micro_lamports,
        };
        for signer in program.signers {
            let signer = signer.trim();
            if signer.is_empty() {
                continue;
            }
            if let Some(existing) = by_signer.insert(signer.to_owned(), enrollment.clone()) {
                bail!(
                    "MPP signer {signer} is enrolled for multiple programs: {}, {program_id}",
                    existing.program_id
                )
            }
        }
    }
    Ok(MppEnrollments { by_signer })
}

#[derive(Debug)]
struct TopLevelInstructionRecord {
    program_id: String,
    account_indexes: Vec<u8>,
    data: Vec<u8>,
}

#[derive(Debug)]
struct TransactionRecord {
    tx_index: usize,
    signature: String,
    message_hash: String,
    is_vote: bool,
    success: bool,
    error: String,
    fee: u64,
    compute_units: Option<u64>,
    cost_units: Option<u64>,
    transaction_id: Option<u64>,
    target_slot: Option<u64>,
    sent_timestamp_ms: Option<u64>,
    fee_payer: String,
    signer_count: u8,
    program_ids: Vec<String>,
    account_keys: Vec<String>,
    account_writable: Vec<bool>,
    instructions: Vec<TopLevelInstructionRecord>,
}

impl From<TransactionData> for TransactionRecord {
    fn from(value: TransactionData) -> Self {
        let message = &value.transaction.message;
        let fee_payer = message
            .static_account_keys()
            .first()
            .map(ToString::to_string)
            .unwrap_or_default();
        let signer_count = message.header().num_required_signatures;
        let account_keys: Vec<String> = message
            .static_account_keys()
            .iter()
            .chain(
                value
                    .transaction_status_meta
                    .loaded_addresses
                    .writable
                    .iter(),
            )
            .chain(
                value
                    .transaction_status_meta
                    .loaded_addresses
                    .readonly
                    .iter(),
            )
            .map(ToString::to_string)
            .collect();
        let account_writable = (0..account_keys.len())
            .map(|index| message.is_maybe_writable(index, None))
            .collect();
        let instructions: Vec<TopLevelInstructionRecord> = message
            .instructions()
            .iter()
            .filter_map(|instruction| {
                account_keys
                    .get(usize::from(instruction.program_id_index))
                    .map(|program_id| TopLevelInstructionRecord {
                        program_id: program_id.clone(),
                        account_indexes: instruction.accounts.clone(),
                        data: instruction.data.clone(),
                    })
            })
            .collect();
        let program_ids: Vec<String> = instructions
            .iter()
            .map(|instruction| instruction.program_id.clone())
            .collect::<BTreeSet<_>>()
            .into_iter()
            .collect();
        let probe = parse_probe_memo(value.transaction_status_meta.log_messages.as_deref());
        let success = value.transaction_status_meta.status.is_ok();
        let error = value
            .transaction_status_meta
            .status
            .as_ref()
            .err()
            .map(|error| format!("{error:?}"))
            .unwrap_or_default();

        Self {
            tx_index: value.transaction_slot_index,
            signature: value.signature.to_string(),
            message_hash: value.message_hash.to_string(),
            is_vote: value.is_vote,
            success,
            error,
            fee: value.transaction_status_meta.fee,
            compute_units: value.transaction_status_meta.compute_units_consumed,
            cost_units: value.transaction_status_meta.cost_units,
            transaction_id: probe.map(|probe| probe.transaction_id),
            target_slot: probe.map(|probe| probe.target_slot),
            sent_timestamp_ms: probe.map(|probe| probe.sent_timestamp_ms),
            fee_payer,
            signer_count,
            program_ids,
            account_keys,
            account_writable,
            instructions,
        }
    }
}

const COMPUTE_BUDGET_PROGRAM_ID: &str = "ComputeBudget111111111111111111111111111111";
const SYSTEM_PROGRAM_ID: &str = "11111111111111111111111111111111";

#[derive(Debug, Default)]
struct MppValidation {
    config_match: bool,
    program_id: String,
    single_signer_match: bool,
    allowed_programs_match: bool,
    signer_account_match: bool,
    market_match: bool,
    market_ids: Vec<String>,
    seqno_match: bool,
    sequence_number: Option<u64>,
    compute_unit_price_micro_lamports: Option<u64>,
    compute_unit_price_match: bool,
    canonical_update_match: bool,
    successful_update_candidate: bool,
}

fn extract_seqno(data: &[u8], config: &MppSeqnoConfig) -> Option<u64> {
    if config.length != 8 {
        return None;
    }
    let start = if config.negative_indexed {
        data.len().checked_sub(config.offset)?
    } else {
        config.offset
    };
    let bytes: [u8; 8] = data.get(start..start.checked_add(8)?)?.try_into().ok()?;
    Some(u64::from_le_bytes(bytes) ^ config.xor_mask)
}

fn compute_unit_price_micro_lamports(transaction: &TransactionRecord) -> Option<u64> {
    transaction
        .instructions
        .iter()
        .filter(|instruction| instruction.program_id == COMPUTE_BUDGET_PROGRAM_ID)
        .filter_map(|instruction| {
            let bytes: [u8; 8] = instruction.data.get(1..9)?.try_into().ok()?;
            (instruction.data.first() == Some(&3)).then(|| u64::from_le_bytes(bytes))
        })
        .next_back()
}

fn validate_mpp_transaction(
    transaction: &TransactionRecord,
    enrollments: &MppEnrollments,
) -> MppValidation {
    let Some(enrollment) = enrollments.by_signer.get(&transaction.fee_payer) else {
        return MppValidation::default();
    };
    let enrolled_instructions: Vec<&TopLevelInstructionRecord> = transaction
        .instructions
        .iter()
        .filter(|instruction| instruction.program_id == enrollment.program_id)
        .collect();
    if enrolled_instructions.is_empty() {
        return MppValidation::default();
    }

    let config_match = true;
    let single_signer_match = transaction.signer_count == 1;
    let allowed_programs_match = transaction.program_ids.iter().all(|program_id| {
        program_id == &enrollment.program_id
            || program_id == COMPUTE_BUDGET_PROGRAM_ID
            || program_id == SYSTEM_PROGRAM_ID
    });
    let signer_account_match = enrolled_instructions
        .iter()
        .all(|instruction| instruction.account_indexes.contains(&0));

    let enrolled_instruction_accounts: HashSet<usize> = enrolled_instructions
        .iter()
        .flat_map(|instruction| instruction.account_indexes.iter())
        .map(|index| usize::from(*index))
        .collect();
    let writable_nonpayer_indexes: Vec<usize> = transaction
        .account_writable
        .iter()
        .enumerate()
        .filter_map(|(index, writable)| (*writable && index != 0).then_some(index))
        .collect();
    let all_writes_are_enrolled_markets = !writable_nonpayer_indexes.is_empty()
        && writable_nonpayer_indexes.iter().all(|index| {
            transaction
                .account_keys
                .get(*index)
                .is_some_and(|key| enrollment.market_by_filter.contains_key(key))
                && enrolled_instruction_accounts.contains(index)
        });
    let mut market_ids: Vec<String> = writable_nonpayer_indexes
        .iter()
        .filter_map(|index| transaction.account_keys.get(*index))
        .filter_map(|key| enrollment.market_by_filter.get(key))
        .cloned()
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    market_ids.sort();
    let market_count_match = match enrollment.update_mode {
        MppUpdateMode::SingleMarket => market_ids.len() == 1,
        MppUpdateMode::MultiMarket => !market_ids.is_empty(),
    };
    let market_match = all_writes_are_enrolled_markets && market_count_match;

    let sequence_numbers: Vec<Option<u64>> = enrolled_instructions
        .iter()
        .map(|instruction| extract_seqno(&instruction.data, &enrollment.seqno))
        .collect();
    let sequence_number = sequence_numbers.first().copied().flatten();
    let seqno_match = sequence_number.is_some()
        && sequence_numbers
            .iter()
            .all(|candidate| *candidate == sequence_number);

    let compute_unit_price_micro_lamports = compute_unit_price_micro_lamports(transaction);
    let compute_unit_price_match = enrollment.minimum_compute_unit_price_micro_lamports == 0
        || compute_unit_price_micro_lamports
            .is_some_and(|price| price >= enrollment.minimum_compute_unit_price_micro_lamports);
    let canonical_update_match = config_match
        && single_signer_match
        && allowed_programs_match
        && signer_account_match
        && market_match
        && seqno_match
        && compute_unit_price_match;

    MppValidation {
        config_match,
        program_id: enrollment.program_id.clone(),
        single_signer_match,
        allowed_programs_match,
        signer_account_match,
        market_match,
        market_ids,
        seqno_match,
        sequence_number,
        compute_unit_price_micro_lamports,
        compute_unit_price_match,
        canonical_update_match,
        successful_update_candidate: canonical_update_match && transaction.success,
    }
}

#[derive(Clone, Debug)]
struct EntryRecord {
    entry_index: usize,
    transaction_indexes: Range<usize>,
    num_hashes: u64,
    hash: String,
}

impl From<EntryData> for EntryRecord {
    fn from(value: EntryData) -> Self {
        Self {
            entry_index: value.entry_index,
            transaction_indexes: value.transaction_indexes,
            num_hashes: value.num_hashes,
            hash: value.hash.to_string(),
        }
    }
}

#[derive(Debug, Default)]
struct SlotBuffer {
    transactions: BTreeMap<usize, TransactionRecord>,
    entries: Vec<EntryRecord>,
    fee_reward_leader: Option<String>,
    fee_reward_lamports: Option<i64>,
    possible_leader_skipped: bool,
}

#[derive(Debug, Default)]
struct CollectionState {
    slots: HashMap<u64, SlotBuffer>,
    completed_slots: HashSet<u64>,
}

#[derive(Debug, Serialize)]
struct TransactionCsvRow {
    slot: u64,
    leader_identity: String,
    leader_source: String,
    client_type: String,
    block_time: Option<i64>,
    block_height: Option<u64>,
    tick_in_slot: Option<usize>,
    transaction_index: usize,
    signature: String,
    message_hash: String,
    is_vote: bool,
    success: bool,
    error: String,
    fee: u64,
    compute_units: Option<u64>,
    cost_units: Option<u64>,
    transaction_id: Option<u64>,
    target_slot: Option<u64>,
    slot_delay: Option<i64>,
    sent_timestamp_ms: Option<u64>,
    fee_payer: String,
    signer_count: u8,
    program_ids: String,
    mpp_config_match: bool,
    mpp_program_id: String,
    mpp_single_signer_match: bool,
    mpp_allowed_programs_match: bool,
    mpp_signer_account_match: bool,
    mpp_market_match: bool,
    mpp_market_ids: String,
    mpp_seqno_match: bool,
    mpp_sequence_number: Option<u64>,
    mpp_compute_unit_price_micro_lamports: Option<u64>,
    mpp_compute_unit_price_match: bool,
    mpp_canonical_update_match: bool,
    mpp_successful_update_candidate: bool,
}

#[derive(Debug, Serialize)]
struct EntryCsvRow {
    slot: u64,
    leader_identity: String,
    client_type: String,
    entry_index: usize,
    tick_before_entry: usize,
    is_tick_boundary: bool,
    transaction_index_start: usize,
    transaction_index_end_exclusive: usize,
    transaction_count: usize,
    num_hashes: u64,
    hash: String,
}

#[derive(Debug, Serialize)]
struct SlotCsvRow {
    slot: u64,
    possible_leader_skipped: bool,
    leader_identity: String,
    leader_source: String,
    client_type: String,
    fee_reward_lamports: Option<i64>,
    parent_slot: Option<u64>,
    block_time: Option<i64>,
    block_height: Option<u64>,
    expected_transactions: Option<u64>,
    observed_transactions: usize,
    expected_entries: Option<u64>,
    observed_entries: usize,
    observed_tick_boundaries: usize,
    warning: String,
}

#[derive(Debug)]
struct BlockMetadata {
    parent_slot: u64,
    block_time: Option<i64>,
    block_height: Option<u64>,
    executed_transaction_count: u64,
    entry_count: u64,
}

struct Analyzer {
    state: Mutex<CollectionState>,
    transaction_writer: Mutex<csv::Writer<File>>,
    entry_writer: Mutex<csv::Writer<File>>,
    slot_writer: Mutex<csv::Writer<File>>,
    slot_metadata: HashMap<u64, SlotMetadataRecord>,
    mpp_enrollments: MppEnrollments,
    successful_mpp_updates_only: bool,
    expected_ticks_per_slot: usize,
}

impl Analyzer {
    fn new(
        output_dir: &Path,
        slot_metadata: HashMap<u64, SlotMetadataRecord>,
        mpp_enrollments: MppEnrollments,
        successful_mpp_updates_only: bool,
        expected_ticks_per_slot: usize,
    ) -> Result<Self> {
        fs::create_dir_all(output_dir)
            .with_context(|| format!("failed to create {}", output_dir.display()))?;

        Ok(Self {
            state: Mutex::new(CollectionState::default()),
            transaction_writer: Mutex::new(csv::Writer::from_path(
                output_dir.join("transactions.csv"),
            )?),
            entry_writer: Mutex::new(csv::Writer::from_path(output_dir.join("entries.csv"))?),
            slot_writer: Mutex::new(csv::Writer::from_path(output_dir.join("slots.csv"))?),
            slot_metadata,
            mpp_enrollments,
            successful_mpp_updates_only,
            expected_ticks_per_slot,
        })
    }

    fn state(&self) -> Result<MutexGuard<'_, CollectionState>, SharedError> {
        self.state
            .lock()
            .map_err(|_| boxed_error("collection state mutex poisoned"))
    }

    fn handle_transaction(&self, transaction: TransactionData) -> Result<(), SharedError> {
        let slot = transaction.slot;
        let record = TransactionRecord::from(transaction);
        let mut state = self.state()?;
        if state.completed_slots.contains(&slot) {
            return Ok(());
        }
        state
            .slots
            .entry(slot)
            .or_default()
            .transactions
            .insert(record.tx_index, record);
        Ok(())
    }

    fn handle_entry(&self, entry: EntryData) -> Result<(), SharedError> {
        let slot = entry.slot;
        let record = EntryRecord::from(entry);
        let mut state = self.state()?;
        if state.completed_slots.contains(&slot) {
            return Ok(());
        }
        state.slots.entry(slot).or_default().entries.push(record);
        Ok(())
    }

    fn handle_rewards(&self, rewards: RewardsData) -> Result<(), SharedError> {
        let mut state = self.state()?;
        if state.completed_slots.contains(&rewards.slot) {
            return Ok(());
        }
        let slot = state.slots.entry(rewards.slot).or_default();
        for (address, reward) in rewards.rewards {
            if reward.reward_type == RewardType::Fee {
                slot.fee_reward_leader = Some(address.to_string());
                slot.fee_reward_lamports = Some(reward.lamports);
            }
        }
        Ok(())
    }

    fn handle_block(&self, block: BlockData) -> Result<(), SharedError> {
        match block {
            BlockData::PossibleLeaderSkipped { slot } => {
                let mut state = self.state()?;
                if !state.completed_slots.contains(&slot) {
                    state.slots.entry(slot).or_default().possible_leader_skipped = true;
                }
                Ok(())
            }
            BlockData::Block {
                parent_slot,
                slot,
                block_time,
                block_height,
                executed_transaction_count,
                entry_count,
                ..
            } => {
                let buffer = {
                    let mut state = self.state()?;
                    if !state.completed_slots.insert(slot) {
                        return Ok(());
                    }
                    state.slots.remove(&slot).unwrap_or_default()
                };
                self.write_completed_slot(
                    slot,
                    buffer,
                    Some(BlockMetadata {
                        parent_slot,
                        block_time,
                        block_height,
                        executed_transaction_count,
                        entry_count,
                    }),
                )
            }
        }
    }

    fn finalize_pending(&self) -> Result<()> {
        let pending = {
            let mut state = self
                .state
                .lock()
                .map_err(|_| anyhow!("collection state mutex poisoned"))?;
            std::mem::take(&mut state.slots)
        };

        for (slot, buffer) in pending {
            self.write_completed_slot(slot, buffer, None)
                .map_err(|error| anyhow!(error.to_string()))?;
        }
        self.flush()
    }

    fn write_completed_slot(
        &self,
        slot: u64,
        mut buffer: SlotBuffer,
        block: Option<BlockMetadata>,
    ) -> Result<(), SharedError> {
        buffer.entries.sort_by_key(|entry| entry.entry_index);

        let (leader_identity, leader_source, client_type) = self.resolve_slot_labels(slot, &buffer);
        let tick_assignment = assign_ticks(&buffer.entries);
        let observed_ticks = buffer
            .entries
            .iter()
            .filter(|entry| entry.transaction_indexes.is_empty())
            .count();

        let mut warnings = Vec::new();
        if let Some(block) = block.as_ref() {
            if block.executed_transaction_count as usize != buffer.transactions.len() {
                warnings.push(format!(
                    "transaction count mismatch: block={}, observed={}",
                    block.executed_transaction_count,
                    buffer.transactions.len()
                ));
            }
            if block.entry_count as usize != buffer.entries.len() {
                warnings.push(format!(
                    "entry count mismatch: block={}, observed={}",
                    block.entry_count,
                    buffer.entries.len()
                ));
            }
        }
        if self.expected_ticks_per_slot != 0 && observed_ticks != self.expected_ticks_per_slot {
            warnings.push(format!(
                "tick boundary count mismatch: expected={}, observed={observed_ticks}",
                self.expected_ticks_per_slot
            ));
        }
        if tick_assignment.overlap_count != 0 {
            warnings.push(format!(
                "{} transaction indexes appeared in overlapping entry ranges",
                tick_assignment.overlap_count
            ));
        }

        let block_time = block.as_ref().and_then(|block| block.block_time);
        let block_height = block.as_ref().and_then(|block| block.block_height);

        {
            let mut writer = self
                .entry_writer
                .lock()
                .map_err(|_| boxed_error("entry writer mutex poisoned"))?;
            let mut tick = 0usize;
            for entry in &buffer.entries {
                let is_tick_boundary = entry.transaction_indexes.is_empty();
                writer.serialize(EntryCsvRow {
                    slot,
                    leader_identity: leader_identity.clone(),
                    client_type: client_type.clone(),
                    entry_index: entry.entry_index,
                    tick_before_entry: tick,
                    is_tick_boundary,
                    transaction_index_start: entry.transaction_indexes.start,
                    transaction_index_end_exclusive: entry.transaction_indexes.end,
                    transaction_count: entry.transaction_indexes.len(),
                    num_hashes: entry.num_hashes,
                    hash: entry.hash.clone(),
                })?;
                if is_tick_boundary {
                    tick += 1;
                }
            }
        }

        {
            let mut writer = self
                .transaction_writer
                .lock()
                .map_err(|_| boxed_error("transaction writer mutex poisoned"))?;
            for (tx_index, transaction) in buffer.transactions {
                let tick_in_slot = tick_assignment.by_transaction_index.get(&tx_index).copied();
                if tick_in_slot.is_none() {
                    warnings.push(format!(
                        "transaction index {tx_index} has no entry/tick mapping"
                    ));
                }
                let slot_delay = transaction
                    .target_slot
                    .map(|target| i128::from(slot) - i128::from(target))
                    .and_then(|delay| i64::try_from(delay).ok());
                let mpp = validate_mpp_transaction(&transaction, &self.mpp_enrollments);
                if self.successful_mpp_updates_only && !mpp.successful_update_candidate {
                    continue;
                }

                writer.serialize(TransactionCsvRow {
                    slot,
                    leader_identity: leader_identity.clone(),
                    leader_source: leader_source.clone(),
                    client_type: client_type.clone(),
                    block_time,
                    block_height,
                    tick_in_slot,
                    transaction_index: transaction.tx_index,
                    signature: transaction.signature,
                    message_hash: transaction.message_hash,
                    is_vote: transaction.is_vote,
                    success: transaction.success,
                    error: transaction.error,
                    fee: transaction.fee,
                    compute_units: transaction.compute_units,
                    cost_units: transaction.cost_units,
                    transaction_id: transaction.transaction_id,
                    target_slot: transaction.target_slot,
                    slot_delay,
                    sent_timestamp_ms: transaction.sent_timestamp_ms,
                    fee_payer: transaction.fee_payer,
                    signer_count: transaction.signer_count,
                    program_ids: transaction.program_ids.join("|"),
                    mpp_config_match: mpp.config_match,
                    mpp_program_id: mpp.program_id,
                    mpp_single_signer_match: mpp.single_signer_match,
                    mpp_allowed_programs_match: mpp.allowed_programs_match,
                    mpp_signer_account_match: mpp.signer_account_match,
                    mpp_market_match: mpp.market_match,
                    mpp_market_ids: mpp.market_ids.join("|"),
                    mpp_seqno_match: mpp.seqno_match,
                    mpp_sequence_number: mpp.sequence_number,
                    mpp_compute_unit_price_micro_lamports: mpp.compute_unit_price_micro_lamports,
                    mpp_compute_unit_price_match: mpp.compute_unit_price_match,
                    mpp_canonical_update_match: mpp.canonical_update_match,
                    mpp_successful_update_candidate: mpp.successful_update_candidate,
                })?;
            }
        }

        let row = SlotCsvRow {
            slot,
            possible_leader_skipped: block.is_none() && buffer.possible_leader_skipped,
            leader_identity,
            leader_source,
            client_type,
            fee_reward_lamports: buffer.fee_reward_lamports,
            parent_slot: block.as_ref().map(|block| block.parent_slot),
            block_time,
            block_height,
            expected_transactions: block.as_ref().map(|block| block.executed_transaction_count),
            observed_transactions: tick_assignment.observed_transaction_indexes,
            expected_entries: block.as_ref().map(|block| block.entry_count),
            observed_entries: buffer.entries.len(),
            observed_tick_boundaries: observed_ticks,
            warning: warnings.join("; "),
        };

        self.slot_writer
            .lock()
            .map_err(|_| boxed_error("slot writer mutex poisoned"))?
            .serialize(row)?;
        Ok(())
    }

    fn resolve_slot_labels(&self, slot: u64, buffer: &SlotBuffer) -> (String, String, String) {
        if let Some(metadata) = self.slot_metadata.get(&slot) {
            let leader = metadata.leader_identity.trim();
            if !leader.is_empty() {
                return (
                    leader.to_owned(),
                    "slot_metadata".to_owned(),
                    metadata.client_type.clone(),
                );
            }
        }

        if let Some(leader) = buffer.fee_reward_leader.as_ref() {
            let client_type = self
                .slot_metadata
                .get(&slot)
                .map(|metadata| metadata.client_type.clone())
                .unwrap_or_default();
            return (leader.clone(), "fee_reward".to_owned(), client_type);
        }

        let client_type = self
            .slot_metadata
            .get(&slot)
            .map(|metadata| metadata.client_type.clone())
            .unwrap_or_default();
        (String::new(), "unknown".to_owned(), client_type)
    }

    fn flush(&self) -> Result<()> {
        self.transaction_writer
            .lock()
            .map_err(|_| anyhow!("transaction writer mutex poisoned"))?
            .flush()?;
        self.entry_writer
            .lock()
            .map_err(|_| anyhow!("entry writer mutex poisoned"))?
            .flush()?;
        self.slot_writer
            .lock()
            .map_err(|_| anyhow!("slot writer mutex poisoned"))?
            .flush()?;
        Ok(())
    }
}

#[derive(Debug, Default, PartialEq, Eq)]
struct TickAssignment {
    by_transaction_index: HashMap<usize, usize>,
    overlap_count: usize,
    observed_transaction_indexes: usize,
}

fn assign_ticks(entries: &[EntryRecord]) -> TickAssignment {
    let mut result = TickAssignment::default();
    let mut tick = 0usize;

    for entry in entries {
        if entry.transaction_indexes.is_empty() {
            tick += 1;
            continue;
        }
        for transaction_index in entry.transaction_indexes.clone() {
            if result
                .by_transaction_index
                .insert(transaction_index, tick)
                .is_some()
            {
                result.overlap_count += 1;
            }
        }
    }
    result.observed_transaction_indexes = result.by_transaction_index.len();
    result
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct ProbeMemo {
    transaction_id: u64,
    target_slot: u64,
    sent_timestamp_ms: u64,
}

fn parse_probe_memo(log_messages: Option<&[String]>) -> Option<ProbeMemo> {
    let log = log_messages?
        .iter()
        .find(|line| line.starts_with("Program log: Memo"))?;
    let payload = log.split('"').nth(1)?;
    let mut fields = payload.split(',');
    let transaction_id = fields.next()?.parse().ok()?;
    let target_slot = fields.next()?.parse().ok()?;
    let sent_timestamp_ms = fields.next()?.parse().ok()?;
    Some(ProbeMemo {
        transaction_id,
        target_slot,
        sent_timestamp_ms,
    })
}

fn boxed_error(message: impl Into<String>) -> SharedError {
    Box::new(std::io::Error::other(message.into()))
}

#[tokio::main]
async fn main() -> Result<()> {
    env_logger::Builder::from_env(env_logger::Env::default().default_filter_or("info"))
        .format_timestamp_secs()
        .init();

    let cli = Cli::parse();
    let slot_range = cli.requested_range()?;
    if cli.threads == 0 {
        bail!("--threads must be greater than zero");
    }

    let slot_metadata = load_slot_metadata(cli.slot_metadata.as_deref())?;
    let mpp_enrollments = load_mpp_enrollments(cli.mpp_config.as_deref())?;
    let analyzer = Arc::new(Analyzer::new(
        &cli.output_dir,
        slot_metadata,
        mpp_enrollments,
        cli.successful_mpp_updates_only,
        cli.expected_ticks_per_slot,
    )?);

    let on_block = {
        let analyzer = analyzer.clone();
        move |_thread_id: usize, block: BlockData| {
            let analyzer = analyzer.clone();
            async move { analyzer.handle_block(block) }.boxed()
        }
    };
    let on_transaction = {
        let analyzer = analyzer.clone();
        move |_thread_id: usize, transaction: TransactionData| {
            let analyzer = analyzer.clone();
            async move { analyzer.handle_transaction(transaction) }.boxed()
        }
    };
    let on_entry = {
        let analyzer = analyzer.clone();
        move |_thread_id: usize, entry: EntryData| {
            let analyzer = analyzer.clone();
            async move { analyzer.handle_entry(entry) }.boxed()
        }
    };
    let on_reward = {
        let analyzer = analyzer.clone();
        move |_thread_id: usize, rewards: RewardsData| {
            let analyzer = analyzer.clone();
            async move { analyzer.handle_rewards(rewards) }.boxed()
        }
    };

    let (shutdown_sender, shutdown_receiver) = broadcast::channel(1);
    tokio::spawn(async move {
        if tokio::signal::ctrl_c().await.is_ok() {
            let _ = shutdown_sender.send(());
        }
    });

    println!(
        "Fetching historical slots {}..={} from Old Faithful",
        slot_range.start,
        slot_range.end - 1
    );
    firehose::firehose(
        cli.threads,
        cli.sequential,
        false,
        None,
        slot_range,
        Some(on_block),
        Some(on_transaction),
        Some(on_entry),
        Some(on_reward),
        None::<firehose::OnErrorFn>,
        None::<firehose::OnStatsTrackingFn>,
        Some(shutdown_receiver),
    )
    .await
    .map_err(|(error, slot)| anyhow!("firehose failed near slot {slot}: {error}"))?;

    analyzer.finalize_pending()?;
    println!("Wrote analysis to {}", cli.output_dir.display());
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn entry(index: usize, range: Range<usize>) -> EntryRecord {
        EntryRecord {
            entry_index: index,
            transaction_indexes: range,
            num_hashes: 1,
            hash: String::new(),
        }
    }

    #[test]
    fn assigns_transactions_to_tick_intervals() {
        let entries = vec![
            entry(0, 0..1),
            entry(1, 1..3),
            entry(2, 3..3),
            entry(3, 3..4),
            entry(4, 4..4),
            entry(5, 4..6),
            entry(6, 6..6),
        ];
        let result = assign_ticks(&entries);
        let ticks: Vec<_> = (0..6)
            .map(|index| result.by_transaction_index[&index])
            .collect();
        assert_eq!(ticks, vec![0, 0, 0, 1, 2, 2]);
        assert_eq!(result.overlap_count, 0);
    }

    #[test]
    fn advances_across_consecutive_empty_ticks() {
        let entries = vec![
            entry(0, 0..0),
            entry(1, 0..0),
            entry(2, 0..3),
            entry(3, 3..3),
            entry(4, 3..3),
            entry(5, 3..4),
        ];
        let result = assign_ticks(&entries);
        let ticks: Vec<_> = (0..4)
            .map(|index| result.by_transaction_index[&index])
            .collect();
        assert_eq!(ticks, vec![2, 2, 2, 4]);
    }

    #[test]
    fn parses_rate_latency_probe_memo() {
        let logs = vec![
            "Program MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr invoke [1]".to_owned(),
            "Program log: Memo (len 23): \"42,123456,1700000000123\"".to_owned(),
        ];
        assert_eq!(
            parse_probe_memo(Some(&logs)),
            Some(ProbeMemo {
                transaction_id: 42,
                target_slot: 123456,
                sent_timestamp_ms: 1_700_000_000_123,
            })
        );
    }

    #[test]
    fn extracts_negative_indexed_xored_seqno() {
        let expected = 123_456_789_u64;
        let xor_mask = 0x55aa_aa55_55aa_aa55;
        let mut data = vec![9, 8, 7, 6];
        data.extend_from_slice(&(expected ^ xor_mask).to_le_bytes());
        assert_eq!(
            extract_seqno(
                &data,
                &MppSeqnoConfig {
                    offset: 8,
                    length: 8,
                    negative_indexed: true,
                    xor_mask,
                }
            ),
            Some(expected)
        );
    }

    #[test]
    fn validates_successful_canonical_mpp_update() {
        let signer = "Signer111111111111111111111111111111111".to_owned();
        let market = "Market111111111111111111111111111111111".to_owned();
        let program = "Program11111111111111111111111111111111".to_owned();
        let sequence_number = 77_u64;
        let mut update_data = vec![42];
        update_data.extend_from_slice(&sequence_number.to_le_bytes());
        let mut price_data = vec![3];
        price_data.extend_from_slice(&1_000_000_u64.to_le_bytes());
        let mut transaction = TransactionRecord {
            tx_index: 0,
            signature: String::new(),
            message_hash: String::new(),
            is_vote: false,
            success: true,
            error: String::new(),
            fee: 0,
            compute_units: None,
            cost_units: None,
            transaction_id: None,
            target_slot: None,
            sent_timestamp_ms: None,
            fee_payer: signer.clone(),
            signer_count: 1,
            program_ids: vec![COMPUTE_BUDGET_PROGRAM_ID.to_owned(), program.clone()],
            account_keys: vec![
                signer.clone(),
                market.clone(),
                COMPUTE_BUDGET_PROGRAM_ID.to_owned(),
                program.clone(),
            ],
            account_writable: vec![true, true, false, false],
            instructions: vec![
                TopLevelInstructionRecord {
                    program_id: program.clone(),
                    account_indexes: vec![1, 0],
                    data: update_data,
                },
                TopLevelInstructionRecord {
                    program_id: COMPUTE_BUDGET_PROGRAM_ID.to_owned(),
                    account_indexes: vec![],
                    data: price_data,
                },
            ],
        };
        let enrollment = MppEnrollment {
            program_id: program.clone(),
            update_mode: MppUpdateMode::SingleMarket,
            seqno: MppSeqnoConfig {
                offset: 1,
                length: 8,
                negative_indexed: false,
                xor_mask: 0,
            },
            market_by_filter: HashMap::from([(market.clone(), market.clone())]),
            minimum_compute_unit_price_micro_lamports: 1_000_000,
        };
        let enrollments = MppEnrollments {
            by_signer: HashMap::from([(signer, enrollment)]),
        };

        let validation = validate_mpp_transaction(&transaction, &enrollments);
        assert!(validation.canonical_update_match);
        assert!(validation.successful_update_candidate);
        assert_eq!(validation.market_ids, vec![market]);
        assert_eq!(validation.sequence_number, Some(sequence_number));
        assert_eq!(
            validation.compute_unit_price_micro_lamports,
            Some(1_000_000)
        );

        transaction.success = false;
        let validation = validate_mpp_transaction(&transaction, &enrollments);
        assert!(validation.canonical_update_match);
        assert!(!validation.successful_update_candidate);

        transaction.success = true;
        transaction
            .account_keys
            .push("UnenrolledWritable1111111111111111111111111".to_owned());
        transaction.account_writable.push(true);
        let validation = validate_mpp_transaction(&transaction, &enrollments);
        assert!(!validation.market_match);
        assert!(!validation.canonical_update_match);
    }
}
