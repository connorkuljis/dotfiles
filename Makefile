SHELL := /bin/bash
ACTIVATE = source ~/.venvs/ansible/bin/activate

# IaC lives under ansible/. The repo root stays a portable dotfiles surface
# (config/ + manifest.yaml + profiles.yaml + bootstrap.py) so it can be
# cloned and bootstrapped without Ansible.
ANSIBLE_DIR := ansible
export ANSIBLE_CONFIG := $(ANSIBLE_DIR)/ansible.cfg
PLAYBOOK := $(ANSIBLE_DIR)/playbook.yaml
INVENTORY := $(ANSIBLE_DIR)/inventory.ini

# Default profile for the Ansible-free local linker (see profiles.yaml).
PROFILE ?= workstation

.PHONY: playbook common desktop all local update-tools update-rust-tools update-npm-tools
.PHONY: update-go-tools
.PHONY: packages stow rust go node neovim herdr bootstrap validate

# Static checks: schema, closed tags, provider->role integrity, config/ drift,
# per-profile target collisions, inventory/profile consistency.
validate:
	./validate.py

playbook: all

# Level-1 hand-off: link dotfiles only, no Ansible.
#   make bootstrap PROFILE=server ARGS="--dry-run"
bootstrap: validate
	./bootstrap.py --profile $(PROFILE) $(ARGS)

# Run against only the current machine. `localhost` is configured for a local
# connection in ansible/inventory.ini. Pass extra args via ARGS, e.g.
# `make local ARGS="--tags stow"`.
local:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --limit localhost $(ARGS)

# Baseline roles (everything except desktop GUI apps)
common:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags common

desktop:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags desktop

all:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK)

# Individual roles (each is independently runnable via its tag)
packages:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags packages
stow:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags stow
rust:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags rust
go:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags go
node:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags node
neovim:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags neovim
herdr:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags herdr

# Force refresh of language toolchains (canary-gated, skipped by default)
update-rust-tools:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags rust --extra-vars update_rust_tools=true
update-npm-tools:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags node --extra-vars update_npm_tools=true
update-go-tools:
	$(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK) --tags go --extra-vars update_go_tools=true

# Refresh all language toolchains at once
update-tools: update-rust-tools update-npm-tools update-go-tools
