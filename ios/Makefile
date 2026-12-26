# One-command build loop for the Cuisine iOS app.
# Everything runs through scripts/build_ios.py — see ios/README.md.

PYTHON ?= python3
SCRIPT := scripts/build_ios.py

.PHONY: doctor install update sim test

doctor: ## Check the toolchain, detect the signing team and devices
	$(PYTHON) $(SCRIPT) doctor

sim: ## Build, install and launch in the iOS simulator (mock data)
	$(PYTHON) $(SCRIPT) sim

install: ## Build, sign, install and launch on the paired iPhone
	$(PYTHON) $(SCRIPT) install

update: ## Rebuild + reinstall on the paired iPhone
	$(PYTHON) $(SCRIPT) update

test: ## Lint plists and scripts, compile check, unit tests if present
	$(PYTHON) $(SCRIPT) test
