SHELL := /bin/bash
ACTIVATE = source ~/.venvs/ansible/bin/activate

.PHONY: playbook common desktop all local update-tools update-rust-tools update-npm-tools
.PHONY: update-go-tools
.PHONY: packages stow rust go node neovim herdr

playbook: all

# Run against only the current machine. `localhost` is configured for a local
# connection in inventory.ini, so the system hostname need not be listed there.
# Pass extra args via ARGS, e.g. `make local ARGS="--tags stow"`
local:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --limit localhost $(ARGS)

# Baseline roles (everything except desktop GUI apps)
common:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags common

desktop:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags desktop

all:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml

# Individual roles (each is independently runnable via its tag)
packages:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags packages
stow:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags stow
rust:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags rust
go:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags go
node:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags node
neovim:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags neovim
herdr:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags herdr

# Force refresh of language toolchains (canary-gated, skipped by default)
update-rust-tools:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags rust --extra-vars update_rust_tools=true
update-npm-tools:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags node --extra-vars update_npm_tools=true
update-go-tools:
	$(ACTIVATE) && ansible-playbook -i inventory.ini playbook.yaml --tags go --extra-vars update_go_tools=true

# Refresh all language toolchains at once
update-tools: update-rust-tools update-npm-tools update-go-tools
