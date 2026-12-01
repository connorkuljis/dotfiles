SHELL := /bin/bash

# --- Ansible (IaC surface) --------------------------------------------------
ACTIVATE = source ~/.venvs/ansible/bin/activate
ANSIBLE_DIR := ansible
export ANSIBLE_CONFIG := $(ANSIBLE_DIR)/ansible.cfg
INVENTORY := $(ANSIBLE_DIR)/inventory.ini
PLAYBOOK := $(ANSIBLE_DIR)/playbook.yaml
ANSIBLE_PLAY = $(ACTIVATE) && ansible-playbook -i $(INVENTORY) $(PLAYBOOK)

# Default profile for the Ansible-free linker (see profiles.yaml).
PROFILE ?= workstation
ARGS ?=

.PHONY: help validate list plan bootstrap all playbook common desktop local
.PHONY: packages stow rust go node neovim herdr update-tools
.PHONY: update-rust-tools update-npm-tools update-go-tools update-go

help:
	@echo "dotfiles -- portable config + Ansible IaC"
	@echo
	@echo "Contract (no Ansible; also the agent interface):"
	@echo "  make validate               static checks"
	@echo "  make list                   packages / tags / providers / profiles"
	@echo "  make plan PROFILE=server    resolve a profile (no effects)"
	@echo "  make bootstrap PROFILE=..   validate + link into \$$HOME"
	@echo "    ARGS='--dry-run' or ARGS='--copy --target /mnt/usb/home'"
	@echo
	@echo "Ansible (owned hosts):"
	@echo "  make all | common | desktop | local"
	@echo "  make packages|stow|rust|go|node|neovim|herdr"
	@echo "  make update-tools"
	@echo
	@echo "Low-level CLI: ./df --help"

validate:
	./df validate
list:
	./df list
plan:
	./df plan --profile $(PROFILE) $(ARGS)
bootstrap:
	./df link --profile $(PROFILE) $(ARGS)

all:
	$(ANSIBLE_PLAY)
playbook: all
common:
	$(ANSIBLE_PLAY) --tags common
desktop:
	$(ANSIBLE_PLAY) --tags desktop
local:
	$(ANSIBLE_PLAY) --limit localhost $(ARGS)

packages:
	$(ANSIBLE_PLAY) --tags packages
stow:
	$(ANSIBLE_PLAY) --tags stow
rust:
	$(ANSIBLE_PLAY) --tags rust
go:
	$(ANSIBLE_PLAY) --tags go
node:
	$(ANSIBLE_PLAY) --tags node
neovim:
	$(ANSIBLE_PLAY) --tags neovim
herdr:
	$(ANSIBLE_PLAY) --tags herdr

update-rust-tools:
	$(ANSIBLE_PLAY) --tags rust --extra-vars update_rust_tools=true
update-npm-tools:
	$(ANSIBLE_PLAY) --tags node --extra-vars update_npm_tools=true
update-go-tools:
	$(ANSIBLE_PLAY) --tags go --extra-vars update_go_tools=true
# Force a clean Go toolchain (re)install (removes /usr/local/go first).
update-go:
	$(ANSIBLE_PLAY) --tags go --extra-vars update_go=true
update-tools: update-rust-tools update-npm-tools update-go-tools
