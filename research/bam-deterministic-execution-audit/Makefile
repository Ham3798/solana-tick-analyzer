PYTHON ?= python3

.PHONY: all figures report validate

all: figures report validate

figures:
	$(PYTHON) scripts/render_bam_client_scheduler_figures.py \
		--profiles-input data/client_tick_profiles.csv \
		--output-dir figures
	$(PYTHON) scripts/analyze_bam_update_streams.py \
		--from-metrics \
		--metrics-dir data \
		--figure-dir figures
	$(PYTHON) scripts/render_public_evidence.py \
		--summary data/public_evidence_summary.csv \
		--output figures/fig07_public_contract_gap.png

report:
	$(PYTHON) scripts/build_bam_report_html_from_markdown.py \
		--input report.md \
		--output report.html

validate:
	$(PYTHON) scripts/validate_bam_update_stream_report.py
