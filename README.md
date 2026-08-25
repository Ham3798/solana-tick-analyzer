# Solana historical tick analyzer

The reproducible BAM/MPP scheduling analysis bundle built on this analyzer is available at
[`research/bam-deterministic-execution-audit/`](research/bam-deterministic-execution-audit/).

Replays Old Faithful historical CAR archives through Jetstreamer and analyzes the PoH tick interval in which each transaction was recorded for every slot.

The analyzer uses the same tick definition as `anza-xyz/tpu-tools/rate-latency-tool`:

- An entry with no transactions is treated as a tick boundary.
- Transactions before the first boundary are assigned to tick 0.
- `TransactionData.transaction_slot_index` is mapped using `EntryData.transaction_indexes`.

This represents the **recorded position in the ledger**, not the original TPU packet arrival timestamp.

## Prerequisites

- A stable Rust toolchain that supports the 2024 edition (`rustup`, `cargo`)
- Python 3 with `venv` (required only for plotting)
- An internet connection with access to the Old Faithful archive

On Ubuntu/Debian, if `python3 -m venv .venv` fails with `ensurepip is not available`, install the venv package matching the system Python version first.

```bash
sudo apt-get install python3-venv
# Example for an environment that requires an explicit Python version:
sudo apt-get install python3.14-venv
```

If you cannot install system packages, use the official PyPA bootstrap inside the project virtual environment only.

```bash
python3 -m venv --without-pip .venv
curl --fail --location --output /tmp/get-pip.py https://bootstrap.pypa.io/get-pip.py
.venv/bin/python /tmp/get-pip.py
.venv/bin/pip install -r requirements.txt
```

## Build

A toolchain supporting the Rust 2024 edition is required. The first build may take a while because the Solana and Jetstreamer dependency trees are large.

```bash
cargo build --release
```

List all available options with:

```bash
cargo run --release -- --help
```

## Quick start

The following commands fetch one historical slot, analyze it, and generate a plot.

```bash
RUST_LOG=info cargo run --release -- \
  --slot 300000000 \
  --output-dir output/300000000

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/plot_ticks.py \
  output/300000000/transactions.csv \
  --group-by leader_identity \
  --output output/300000000/ticks-by-leader.png
```

After completion, verify that the `warning` field in `output/300000000/slots.csv` is empty.

## Fetch and analyze slots

Single slot:

```bash
RUST_LOG=info cargo run --release -- \
  --slot 300000000 \
  --output-dir output/300000000
```

Inclusive slot range:

```bash
RUST_LOG=info cargo run --release -- \
  --start-slot 300000000 \
  --end-slot 300000003 \
  --threads 2 \
  --output-dir output/300000000-300000003
```

The default Jetstreamer archive and index URL is `https://files.old-faithful.net`. Set the Jetstreamer environment variables to use a mirror.

```bash
JETSTREAMER_HTTP_BASE_URL=https://my-mirror.example \
JETSTREAMER_COMPACT_INDEX_BASE_URL=https://my-mirror.example \
cargo run --release -- --slot 300000000
```

The default mode is suitable for random access to a small number of slots. For a large contiguous range, use `--sequential` with an appropriate `--threads` value.

## Output

The analyzer creates three files under `--output-dir`:

- `transactions.csv`: Per-transaction tick, block index, signature, vote/success status, fee/CU, and leader information
- `entries.csv`: Raw entry order, transaction index range, tick boundary, and `num_hashes`
- `slots.csv`: Block/entry/transaction count validation and warnings

To label transactions whose fee payer and invoked program match a snapshot of BAM's
public MPP enrollment config, pass the downloaded JSON explicitly:

```bash
cargo run --release -- \
  --slot 300000000 \
  --mpp-config output/test/mpp-config.json \
  --output-dir output/test
```

The resulting `mpp_config_match` is an enrollment-pattern match. It does not prove that
the transaction entered through the Plugin TPU; use BAM's signature-specific MPP
transaction endpoint when ingress proof is required.

To retain only successful transactions that pass the locally reproducible MPP packet
checks, add `--successful-mpp-updates-only`:

```bash
cargo run --release -- \
  --slot 300000000 \
  --mpp-config output/test/mpp-config.json \
  --successful-mpp-updates-only \
  --output-dir output/test-mpp-updates
```

The stricter check requires exactly one signer, the enrolled fee payer and program,
only the enrolled program plus Compute Budget/System instructions, enrolled writable
market accounts, a valid sequence number at the configured offset, the configured
minimum compute-unit price, and successful execution. The CSV exposes each check in
separate `mpp_*_match` columns. These are canonical update candidates, not cryptographic
proof that BAM received or scheduled the packets; the public config is also a current
snapshot rather than historical state.

The leader identity is initially inferred from the block's `RewardType::Fee` recipient. If a more accurate leader schedule or client-type label is available, provide a CSV in the following format:

```csv
slot,leader_identity,client_type
300000000,LeaderPubkeyHere,Agave
300000001,LeaderPubkeyHere,AgaveBam
```

```bash
cargo run --release -- \
  --start-slot 300000000 \
  --end-slot 300000001 \
  --slot-metadata config/my-slot-metadata.csv \
  --output-dir output/test
```

Leader values from `slot_metadata` override the Fee reward inference. The ledger does not identify the client implementation or whether BAM was used, so those fields require external labels.

## Validator metadata enrichment

The ledger exposes the leader identity but not its validator client. The enrichment script joins three sources:

1. Solana `getVoteAccounts` maps the leader identity to a vote account.
2. Jito Validator History supplies the epoch-specific client ID and binary version.
3. `config/validator-client-ids.csv`, mirrored from the Solana Foundation registry, resolves the numeric client ID to names such as `Agave BAM`, `HarmonicAgave`, and `Frankendancer`.

```bash
.venv/bin/python scripts/enrich_validator_metadata.py \
  output/test/slots.csv \
  --transactions-csv output/test/transactions.csv \
  --output-dir output/test
```

The script creates:

- `validator_metadata.csv`: One row per leader/epoch, including vote account, client ID, client name, version, source, and warnings
- `slots_enriched.csv`: Slot rows with the validator metadata attached
- `transactions_enriched.csv`: Transaction rows with the validator metadata attached
- `slot_metadata.csv`: A minimal file that can be passed back to the Rust analyzer

The script caches the current `getVoteAccounts` response and each Jito Validator History response. To cross-check current BAM connectivity, save the current Kobe validator snapshot and pass it explicitly:

```bash
curl --fail --location \
  --output output/test/kobe-validators-current.json \
  https://kobe.mainnet.jito.network/api/v1/validators

.venv/bin/python scripts/enrich_validator_metadata.py \
  output/test/slots.csv \
  --transactions-csv output/test/transactions.csv \
  --kobe-validators-json output/test/kobe-validators-current.json \
  --output-dir output/test
```

`running_bam_current` and `bam_connection_rate_current` describe the time at which the Kobe snapshot was downloaded, not the historical block epoch.

The identity-to-vote mapping also comes from the current bank. Old Faithful does not include account updates, so an identity rotation between the analyzed epoch and the enrichment run can make this join incorrect. Keep `validator_metadata.csv` with the analysis and inspect its `warning` column.

The generated `bam_cohort` treats official client IDs 6 (`Agave BAM`) and 12 (`FireBAM`) as BAM-family clients. This is useful for a first comparison, but it does not prove that a particular BAM node, plugin, or transaction builder sequenced every transaction in a block.

## BAM cohort comparison

Compare non-vote transaction placement after enrichment:

```bash
.venv/bin/python scripts/analyze_client_ticks.py \
  output/test/transactions_enriched.csv \
  --group-by client_type \
  --summary output/test/client-tick-summary.csv \
  --output output/test/client-tick-distribution.png

.venv/bin/python scripts/analyze_client_ticks.py \
  output/test/transactions_enriched.csv \
  --group-by bam_cohort \
  --summary output/test/bam-vs-non-bam-tick-summary.csv \
  --output output/test/bam-vs-non-bam-tick-distribution.png
```

Each block is normalized to total weight 1 before client-group averaging. This prevents client groups with more blocks or higher-throughput blocks from dominating the distribution. By default, groups with at least two distinct leaders share the primary y-axis. Lower-support groups remain in the summary and are rendered as small-sample panels with independent y-axes; change the threshold with `--min-leaders`. The plotted intervals are descriptive only: consecutive leader slots and repeated slots from the same validator are not independent samples.

The comparison script accepts multiple transaction CSV files and combines them. This
is useful when a large replay is split into independent ranges:

```bash
.venv/bin/python scripts/analyze_client_ticks.py \
  output/mpp-parts/part-*/transactions.csv \
  --group-by mpp_program_id \
  --group-labels output/mpp-program-labels.json \
  --title "Successful canonical MPP update candidates by PropAMM" \
  --summary output/mpp-update-tick-summary.csv \
  --output output/mpp-update-tick-distribution.png
```

## Plot

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -c "import matplotlib; print(matplotlib.__version__)"
```

One-slot tick histogram grouped by leader:

```bash
.venv/bin/python scripts/plot_ticks.py \
  output/test/transactions.csv \
  --group-by leader_identity \
  --output output/test/ticks-by-leader.png
```

To group the plot by client type, first include client-type values in `--slot-metadata`.

```bash
.venv/bin/python scripts/plot_ticks.py \
  output/test/transactions.csv \
  --group-by client_type \
  --exclude-votes \
  --output output/test/ticks-by-client.png
```

For probe transactions generated by `rate-latency-tool`, the Rust analyzer also extracts `target_slot` and `slot_delay` when the log memo has the format
`"transaction_id,target_slot,sent_timestamp_ms"`. To plot two consecutive landed slots as in the example image:

```bash
.venv/bin/python scripts/plot_ticks.py \
  output/test/transactions.csv \
  --group-by client_type \
  --use-slot-delay \
  --min-slot-delay 0 \
  --max-slot-delay 1 \
  --exclude-votes \
  --output output/test/two-slot-delay.png
```

Regular historical transactions do not contain `target_slot`, so this mode automatically includes only matching probe transactions.

## Development checks

```bash
cargo fmt --check
cargo test
cargo clippy --all-targets -- -D warnings
.venv/bin/python -m py_compile scripts/*.py
```

## Integrity checks

By default, the analyzer expects 64 tick boundaries in a produced block. When analyzing a different network or protocol period, change or disable this check as follows:

```bash
cargo run --release -- --slot 123 --expected-ticks-per-slot 0
```

If the `warning` field in `slots.csv` is not empty, inspect the block metadata, observed event counts, and tick mapping before using the results.
