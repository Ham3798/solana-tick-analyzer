PYTHON ?= python3

.PHONY: all figures validate

all: figures validate

figures:
	$(PYTHON) scripts/render_bam_client_scheduler_figures.py \
		--profiles-input data/client_tick_profiles.csv \
		--output-dir figures
	$(PYTHON) scripts/analyze_bam_update_streams.py \
		--from-metrics \
		--metrics-dir data \
		--figure-dir figures
	$(PYTHON) scripts/analyze_state_transition_window.py \
		--metrics-input data/client_state_transition_window.csv \
		--figure-output figures/fig07_state_transition_window.png
validate:
	$(PYTHON) scripts/validate_bam_analysis.py
