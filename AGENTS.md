# Functionality

What is this code repository for?

- Deploying a consistent, system / user software development environment for
  Linux-based distributions.
- Two distinct jobs live here, deliberately separated:
  1. **Configuration** — portable dotfiles (payload + a manifest/profiles
     contract) that can be linked on any machine *without* Ansible.
  2. **Deployment / remediation** — Ansible that installs and reconciles the
     tools those configs target.

It encompasses a number of packaging tools:
- APT (Advanced Packaging Tool) - The Debian Project, based on DPKG (Debian Package).
- DNF (Dandified YUM) - RedHat Project, based on RPM (RedHat Package Manager).
- NPM (Node Package Manager).
- Cargo - Rust package manager.
- Go tools - Retrieve and install remote packages with Go.

# Background

1. Software configuration management (SCM) - files that define software behaviour.
2. Infrastructure as Code (IaC) - automates provisioning of application software.

# Technology Stack
1. SCM - GNU Stow
2. IaC - Ansible

# Audience

- While the primary purpose is to implement a reliable, repeatable development
  environment for the author's personal machines, the structure is intended to
  be general enough to be reused. Operators should be comfortable with Ansible
  playbooks/roles and GNU Stow, and should review the per-host inventory before
  applying the playbook to a new machine.

# Repository layout (monorepo, two surfaces)

The repo is a monorepo with an enforced boundary between the portable
configuration surface and the IaC surface:

```
/                          # portable surface (clone + link, no Ansible needed)
├── config/                # L1 payload: one directory per GNU Stow package
├── manifest.yaml          # L2 contract: package -> tags/provider/tool
├── profiles.yaml          # L2 profiles: named flat sets of tags
├── bootstrap.py           # zero-dependency linker (level-1 hand-off)
├── Makefile               # convenience entrypoints (also drives ansible/)
└── ansible/               # L3 deployment/remediation (owned hosts only)
    ├── ansible.cfg
    ├── inventory.ini      # hosts + per-host `dotfiles_profile`
    ├── playbook.yaml
    ├── requirements.txt
    └── roles/
```

Rule of thumb: anything needed on a machine you do **not** own lives at the
root (`config/`, `manifest.yaml`, `profiles.yaml`, `bootstrap.py`). Anything
that installs/remediates software lives under `ansible/`.

# Configuration: manifest + profiles

`manifest.yaml` maps each stow package to what it needs:
- `source` — the `config/<pkg>` tree whose layout mirrors `$HOME`.
- `tags` — which capability tags select it (`base`, `dev`, `desktop`, `media`).
- `provider` — where the *tool* comes from: `distro`, `packages`, `rust`, `go`,
  `node`, `neovim`, `lua_ls`, `herdr`, `self` (ships its own binaries), or
  `external` (not installed by this repo; expected to pre-exist).
- `optional` — for `external` packages, link only when the tool is present.
- `tool` — binary name when it differs from the package name (e.g. `beets` -> `beet`).

`profiles.yaml` defines flat tag sets (no inheritance; a little duplication is
intentional):
- `server` = `[base, dev]`
- `workstation` = `[base, dev, desktop, media]` (a superset of `server`)
- `usb` = `[base, dev]` (hand-off bundle)

A host's profile is chosen in `ansible/inventory.ini` via `dotfiles_profile=...`
(e.g. `danielle dotfiles_profile=server`). Selection is the intersection of the
package's `tags` with the profile's tags.

# Validating the contract

`make validate` (or `./validate.py`) runs static checks with no side effects:

- schema/shape of `manifest.yaml` + `profiles.yaml`, including duplicate YAML
  keys (which PyYAML would otherwise silently collapse);
- closed tag vocabulary and **referential integrity** — every `provider` must be
  `distro`/`self`/`external` or a real role under `ansible/roles/`;
- `external` packages must be `optional: true`;
- filesystem drift — every `config/<dir>` is in the manifest, and every manifest
  `source` exists;
- **per-profile target collisions** — two packages mapping the same `$HOME`
  path (stow would abort);
- profile/inventory consistency — every `dotfiles_profile` value exists.

Exit code is non-zero on errors (warnings allowed). `make bootstrap` depends on
`validate`, so the hand-off path always checks the contract first.

# Stow store vs. repo source (important invariant)

Do not conflate these two paths:

| Layer | Path | Renaming it |
|---|---|---|
| Repo source dir | `config/` | safe — it is only rsynced |
| Stow store (stow's `--dir`) | `~/.local/share/dotfiles/` | **breaking** — existing `$HOME` symlinks point here |
| Package name | direct child of the store, e.g. `nvim` | **breaking** — changes stow identity |
| Package contents | `nvim/.config/nvim/...` | changes the `$HOME` mapping |

The stow role syncs `config/` **contents** into `~/.local/share/dotfiles/`,
then stows each direct child of that store. Therefore the invariant is:

- The **direct children of `~/.local/share/dotfiles/` are package names.**
- Never add an intermediate directory such as `config/.dotfiles/<pkg>`; that
  would make `.dotfiles` a single package (linking `~/.dotfiles/...`) instead
  of per-package links, which is the classic stow footgun.
- Do not rename the store path; stow would see foreign symlinks and conflict.

# Portable hand-off (no Ansible)

`bootstrap.py` reads `manifest.yaml` + `profiles.yaml` and links (or copies)
the selected packages into a target root (default `$HOME`), gating tools by
presence. Use it on machines you do not own (USB / shared host).

```
make bootstrap PROFILE=server ARGS="--dry-run"          # preview
./bootstrap.py --profile workstation --target /tmp/home  # link into a tree
./bootstrap.py --profile usb --copy --target /mnt/usb/home
```

Flags: `--profile` (required), `--target`, `--mode link|copy` / `--copy`,
`--force` (replace conflicting symlinks), `--strict`, `--dry-run`, `-v`.
Requires only Python 3 + PyYAML.

# Ansible

The playbook lives under `ansible/`; `make` passes `ANSIBLE_CONFIG`,
`-i ansible/inventory.ini`, and `ansible/playbook.yaml` automatically.

- verify mode / dry run
  - `make local ARGS="--check"` runs the playbook against the current host in
    check mode (no changes applied); add `--diff` to preview file changes.
  - Ansible's `--check` and `--diff` flags can be passed through `ARGS`, e.g.
    `make local ARGS="--tags stow --check --diff"`.
- Run the full playbook: `make all` (or `make playbook`).
- Run baseline roles only (everything except the desktop GUI role):
  `make common`.
- Run a single role by its tag: `make packages`, `make stow`, `make rust`,
  `make go`, `make node`, `make neovim`, `make herdr`.
- Run against only the current machine: `make local`
  (uses the real hostname; pass extra args via `ARGS`).
- Force-refresh a language toolchain (skipped by default, canary-gated):
  `make update-rust-tools`, `make update-npm-tools`, `make update-go-tools`,
  or `make update-tools` for all three at once.

Provider roles run **before** `stow`, so managed tools (nvim, yazi, pi, ...)
exist before their configs are linked.

# Inventory

- Managed hosts are declared in `ansible/inventory.ini` under `[myhosts]`
  (e.g. `hanni`, `haerin`, `danielle`), each with a `dotfiles_profile`.
- `localhost` is configured for a local connection.
- The playbook targets `localhost,myhosts`, so `make local` runs against the
  current machine only, while `make all`/`make playbook` run against every
  host in `myhosts`.

# Roles (ansible/roles)

- `packages` - distro packages (APT/DNF) via per-distro vars files.
- `stow` - manifest-driven: loads `manifest.yaml` + `profiles.yaml`, selects
  by `dotfiles_profile`, gates `external` packages on tool presence, syncs
  `config/` into `~/.local/share/dotfiles`, and stows each selected package
  with `stow --no-folding` so individual files are symlinked into `$HOME`.
- `rust` - Rust toolchain and Cargo-installed CLI tools.
- `go` - Go toolchain and `go install`-based CLI tools (lazygit, fzf, gopls).
- `node` - nvm, npm globals (language servers, pi coding agent).
- `neovim` - Neovim (nightly-capable) installed via a dedicated channel var.
- `lua_ls` - lua-language-server.
- `herdr` - user-local Herdr binary.
- `desktop` - GUI/desktop applications (separate from the `common` baseline).

# Stow packages

Each subdirectory of `config/` is a GNU Stow package:

`alacritty`, `bash`, `beets`, `gallery-dl`, `ghostty`, `mpv`, `nvim`, `pi`,
`scripts`, `systemd`, `tmux`, `vim`, `yazi`, `yt-dlp`, `zellij`.

The `pi` package tracks `~/.pi/agent/settings.json` (non-secret config only);
`config/pi/.pi/agent/auth.json` and `config/pi/.pi/agent/sessions/` are
gitignored and never committed.

Note: `config/scripts/.local/bin/lua-language-server` is a stale shim that
shadows the role-installed binary; it should be removed (tracked separately).
