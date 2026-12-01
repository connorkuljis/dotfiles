#!/usr/bin/env python3
"""validate.py -- static validation of manifest.yaml + profiles.yaml.

No side effects, no network, no Ansible. Checks:

  1. shape / schema of manifest + profiles
  2. closed vocabularies (tags, providers) and referential integrity
     (each provider maps to a real role under ansible/roles, or is a special)
  3. filesystem drift (manifest packages <-> config/ directories)
  4. target collisions within each profile (two packages writing the same
     $HOME path would make stow abort)
  5. profile/inventory consistency (dotfiles_profile values exist)
  6. duplicate YAML keys (PyYAML silently keeps the last one otherwise)

Exit: 0 ok (warnings allowed), 1 errors.

Usage: ./validate.py [--repo-root DIR]
"""
import argparse
import os
import sys
from typing import Any

try:
    import yaml
except ImportError:
    sys.exit("error: PyYAML required (apt install python3-yaml | pip install pyyaml)")

SPECIAL_PROVIDERS = {"distro", "self", "external"}


class UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys instead of silently
    overwriting them (a real source of 'valid-looking' broken manifests)."""


def _no_dup_mapping(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                None, None, f"duplicate key {key!r}", key_node.start_mark)
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_dup_mapping)


def load_yaml(path: str) -> tuple[Any, str | None]:
    """Return (data, error_message); data is None only when error is set."""
    try:
        with open(path) as fh:
            return yaml.load(fh, Loader=UniqueKeyLoader), None
    except FileNotFoundError:
        return None, f"missing file: {path}"
    except yaml.YAMLError as exc:
        return None, f"invalid YAML in {path}: {exc}"


def is_str_list(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def role_names(repo_root):
    roles_dir = os.path.join(repo_root, "ansible", "roles")
    if not os.path.isdir(roles_dir):
        return set()
    return {d for d in os.listdir(roles_dir)
            if os.path.isdir(os.path.join(roles_dir, d))}


def walk_rel(root):
    """All file paths under root, relative (the $HOME-mirrored targets)."""
    out = set()
    for dirpath, _dirnames, filenames in os.walk(root):
        for f in filenames:
            out.add(os.path.relpath(os.path.join(dirpath, f), root))
    return out


def resolve_selection(packages, profile_tags):
    return {pkg for pkg, spec in packages.items()
            if set(spec.get("tags", [])) & profile_tags}


def parse_inventory(path):
    """Return {host: profile} from `dotfiles_profile=` tokens in inventory.ini."""
    hosts = {}
    if not os.path.isfile(path):
        return hosts
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith(("#", "[")):
                continue
            tokens = line.split()
            host = tokens[0]
            for tok in tokens[1:]:
                if tok.startswith("dotfiles_profile="):
                    hosts[host] = tok.split("=", 1)[1]
    return hosts


def validate(repo_root):
    errors, warnings = [], []

    manifest, err = load_yaml(os.path.join(repo_root, "manifest.yaml"))
    if err:
        return [err], warnings
    profiles_doc, err = load_yaml(os.path.join(repo_root, "profiles.yaml"))
    if err:
        return [err], warnings

    # ---- manifest shape ---------------------------------------------------
    if not isinstance(manifest.get("version"), int):
        errors.append("manifest: 'version' must be an integer")
    tags = manifest.get("tags")
    if not is_str_list(tags) or not tags:
        errors.append("manifest: 'tags' must be a non-empty list of strings")
        tags = []
    elif len(tags) != len(set(tags)):
        errors.append("manifest: duplicate tag in 'tags'")
    closed = set(tags)

    packages = manifest.get("packages")
    if not isinstance(packages, dict) or not packages:
        errors.append("manifest: 'packages' must be a non-empty mapping")
        packages = {}

    known_providers = SPECIAL_PROVIDERS | role_names(repo_root)

    for pkg, spec in packages.items():
        if not isinstance(spec, dict):
            errors.append(f"package {pkg!r}: entry must be a mapping")
            continue
        src = spec.get("source")
        if not isinstance(src, str):
            errors.append(f"package {pkg!r}: 'source' must be a string")
        else:
            src_path = os.path.join(repo_root, src)
            if not os.path.isdir(src_path):
                errors.append(f"package {pkg!r}: source dir not found: {src}")
            elif not walk_rel(src_path):
                warnings.append(f"package {pkg!r}: source dir is empty: {src}")
        ptags = spec.get("tags")
        if not is_str_list(ptags) or not ptags:
            errors.append(f"package {pkg!r}: 'tags' must be a non-empty list of strings")
        else:
            bad = set(ptags) - closed
            if bad:
                errors.append(f"package {pkg!r}: tags outside closed set: {sorted(bad)}")
        provider = spec.get("provider")
        if provider not in known_providers:
            errors.append(f"package {pkg!r}: unknown provider {provider!r} "
                          f"(known: {sorted(known_providers)})")
        if provider == "external" and not spec.get("optional", False):
            errors.append(f"package {pkg!r}: provider 'external' must set optional: true")
        if "optional" in spec and not isinstance(spec["optional"], bool):
            errors.append(f"package {pkg!r}: 'optional' must be a boolean")
        if "tool" in spec and not isinstance(spec["tool"], str):
            errors.append(f"package {pkg!r}: 'tool' must be a string")
        if "source" in spec and isinstance(src, str) and src.startswith("config/"):
            if os.path.basename(src) != pkg:
                warnings.append(f"package {pkg!r}: source basename "
                                f"{os.path.basename(src)!r} != package name")

    # ---- filesystem drift -------------------------------------------------
    config_dir = os.path.join(repo_root, "config")
    if os.path.isdir(config_dir):
        on_disk = {d for d in os.listdir(config_dir)
                   if os.path.isdir(os.path.join(config_dir, d))}
        for orphan in sorted(on_disk - set(packages)):
            errors.append(f"config/{orphan}/ exists on disk but is not in the manifest")

    # ---- profiles ---------------------------------------------------------
    if not isinstance(profiles_doc.get("version"), int):
        errors.append("profiles: 'version' must be an integer")
    profiles = profiles_doc.get("profiles")
    if not isinstance(profiles, dict) or not profiles:
        errors.append("profiles: 'profiles' must be a non-empty mapping")
        profiles = {}
    for name, prof in profiles.items():
        ptags = (prof or {}).get("tags")
        if not is_str_list(ptags) or not ptags:
            errors.append(f"profile {name!r}: 'tags' must be a non-empty list of strings")
            continue
        bad = set(ptags) - closed
        if bad:
            errors.append(f"profile {name!r}: tags outside manifest closed set: {sorted(bad)}")

    for host, profile in profiles_doc.get("hosts", {}).items() if isinstance(
            profiles_doc.get("hosts"), dict) else []:
        if profile not in profiles:
            errors.append(f"profiles.hosts[{host!r}]: unknown profile {profile!r}")

    # ---- per-profile target collisions -----------------------------------
    for name, prof in profiles.items():
        ptags = set((prof or {}).get("tags") or [])
        selection = resolve_selection(packages, ptags)
        seen = {}
        for pkg in selection:
            src = packages[pkg].get("source")
            if not isinstance(src, str) or not os.path.isdir(os.path.join(repo_root, src)):
                continue
            for rel in walk_rel(os.path.join(repo_root, src)):
                if rel in seen and seen[rel] != pkg:
                    errors.append(
                        f"profile {name!r}: target collision '~/{rel}' from "
                        f"packages {seen[rel]!r} and {pkg!r}")
                seen[rel] = pkg

    # ---- reachability warnings -------------------------------------------
    for pkg, spec in packages.items():
        ptags = set(spec.get("tags") or [])
        if not any(ptags & set((prof or {}).get("tags") or [])
                   for prof in profiles.values()):
            warnings.append(f"package {pkg!r}: tags select no profile "
                            f"(never deployed): {sorted(ptags)}")

    # ---- inventory consistency -------------------------------------------
    inv = parse_inventory(os.path.join(repo_root, "ansible", "inventory.ini"))
    for host, profile in inv.items():
        if profile not in profiles:
            errors.append(f"inventory: host {host!r} dotfiles_profile={profile!r} "
                          f"is not a known profile")

    return errors, warnings


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo-root", default=os.path.dirname(os.path.abspath(__file__)))
    args = ap.parse_args()

    errors, warnings = validate(os.path.abspath(args.repo_root))
    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    if errors:
        print(f"\nINVALID: {len(errors)} error(s), {len(warnings)} warning(s)")
        return 1
    print(f"OK: manifest + profiles valid ({len(warnings)} warning(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
