#!/usr/bin/env python3
"""bootstrap.py -- profile-driven dotfiles linker (L1, Ansible-free).

Reads manifest.yaml (tool -> config mapping) and profiles.yaml (flat tag sets),
resolves a profile to a set of packages, checks that each package's tool is
present, then links (default) or copies the package trees into a target root
(default $HOME). No Ansible and no `stow` binary required -- this is the
level-1 hand-off path (USB / shared host).

Usage:
    ./bootstrap.py --profile server --dry-run
    ./bootstrap.py --profile workstation --target /tmp/fakehome
    ./bootstrap.py --profile usb --copy --target /mnt/usb/home

Exit codes: 0 ok, 1 usage/data error, 2 conflicts in --strict mode.
"""
import argparse
import os
import shutil
import sys

try:
    import yaml
except ImportError:
    sys.exit("error: PyYAML required (apt install python3-yaml | pip install pyyaml)")

HERE = os.path.dirname(os.path.abspath(__file__))

# Extra dirs to search for tool binaries beyond $PATH (toolchains install here).
TOOL_DIRS = ["~/.local/bin", "~/.cargo/bin", "~/go/bin", "/usr/local/bin"]
# Providers that don't map to an installable binary.
NON_BINARY_PROVIDERS = {"self"}


def load_yaml(path):
    with open(path) as fh:
        return yaml.safe_load(fh)


def find_tool(name):
    found = shutil.which(name)
    if found:
        return found
    for d in TOOL_DIRS:
        cand = os.path.join(os.path.expanduser(d), name)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def resolve(manifest, profiles, profile_name):
    prof = profiles["profiles"].get(profile_name)
    if prof is None:
        sys.exit(f"error: unknown profile '{profile_name}' "
                 f"(have: {', '.join(profiles['profiles'])})")
    profile_tags = set(prof.get("tags", []))
    closed = set(manifest.get("tags", []))
    unknown = profile_tags - closed
    if unknown:
        sys.exit(f"error: profile '{profile_name}' uses tags outside the "
                 f"closed set: {sorted(unknown)}")

    selected = []
    for pkg, spec in manifest["packages"].items():
        if set(spec.get("tags", [])) & profile_tags:
            selected.append((pkg, spec))
    selected.sort(key=lambda x: x[0])
    return profile_tags, selected


def tool_status(pkg, spec):
    """Return (present, tool_name_or_None, provider)."""
    provider = spec["provider"]
    if provider in NON_BINARY_PROVIDERS:
        return True, None, provider
    tool = spec.get("tool", pkg)
    return find_tool(tool) is not None, tool, provider


def plan_tree(src_root, dst_root, mode, force):
    """Yield (action, dst, src) for every file, mirroring stow --no-folding.

    action in {link, copy, skip-same, conflict, relink}.
    """
    for dirpath, dirnames, filenames in os.walk(src_root):
        dirnames.sort()
        rel = os.path.relpath(dirpath, src_root)
        dst_dir = dst_root if rel == "." else os.path.join(dst_root, rel)
        for fname in sorted(filenames):
            src = os.path.join(dirpath, fname)
            dst = os.path.join(dst_dir, fname)
            if os.path.islink(dst):
                if os.path.realpath(dst) == os.path.realpath(src):
                    yield ("skip-same", dst, src)
                elif force:
                    yield ("relink", dst, src)
                else:
                    yield ("conflict", dst, src)
            elif os.path.exists(dst):
                yield ("conflict", dst, src)
            else:
                yield (mode, dst, src)


def apply_action(action, dst, src, mode, dry):
    if dry or action == "skip-same":
        return
    if action == "conflict":
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if action == "relink":
        os.remove(dst)
        os.symlink(src, dst)
    elif action == "copy":
        shutil.copy2(src, dst)
    elif action == "link":
        os.symlink(src, dst)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", required=True, help="profile name from profiles.yaml")
    ap.add_argument("--manifest", default=os.path.join(HERE, "manifest.yaml"))
    ap.add_argument("--profiles", default=os.path.join(HERE, "profiles.yaml"))
    ap.add_argument("--target", default=os.path.expanduser("~"),
                    help="destination root (default: $HOME)")
    ap.add_argument("--mode", choices=["link", "copy"], default="link",
                    help="symlink into the clone (default) or copy files")
    ap.add_argument("--copy", action="store_true",
                    help="shorthand for --mode copy (foreign/hand-off targets)")
    ap.add_argument("--force", action="store_true",
                    help="replace conflicting symlinks that point elsewhere")
    ap.add_argument("--strict", action="store_true",
                    help="fail when a non-optional tool is missing")
    ap.add_argument("--dry-run", action="store_true", help="report, change nothing")
    ap.add_argument("-v", "--verbose", action="store_true", help="per-file output")
    args = ap.parse_args()
    if args.copy:
        args.mode = "copy"

    manifest = load_yaml(args.manifest)
    profiles = load_yaml(args.profiles)
    repo_root = os.path.dirname(os.path.abspath(args.manifest))
    target = os.path.abspath(os.path.expanduser(args.target))

    profile_tags, selected = resolve(manifest, profiles, args.profile)

    print(f"profile: {args.profile}  tags: {sorted(profile_tags)}  "
          f"target: {target}  mode: {args.mode}{'  (dry-run)' if args.dry_run else ''}")
    print("-" * 68)

    counts = {"packages": 0, "linked": 0, "skipped": 0, "files": 0, "conflicts": 0}
    exit_code = 0
    for pkg, spec in selected:
        counts["packages"] += 1
        present, tool, provider = tool_status(pkg, spec)
        if not present:
            reason = f"tool missing: {tool} (provider: {provider})"
            if args.strict and not spec.get("optional", False):
                print(f"[FAIL]    {pkg:<12} {reason}")
                exit_code = 1
            else:
                print(f"[skip]    {pkg:<12} {reason}")
            counts["skipped"] += 1
            continue

        src_root = os.path.join(repo_root, spec["source"])
        if not os.path.isdir(src_root):
            print(f"[ERROR]   {pkg:<12} source not found: {src_root}")
            exit_code = 1
            continue

        actions = list(plan_tree(src_root, target, args.mode, args.force))
        files = [a for a in actions if a[0] in ("link", "copy", "relink")]
        conflicts = [a for a in actions if a[0] == "conflict"]
        for action, dst, src in actions:
            apply_action(action, dst, src, args.mode, args.dry_run)
            if args.verbose:
                print(f"          {action:<10} {dst} -> {src}")
        counts["files"] += len(files)
        counts["conflicts"] += len(conflicts)
        if conflicts:
            print(f"[conflict]{pkg:<12} {len(conflicts)} file(s) exist and point elsewhere"
                  f"{'' if args.force else ' (use --force to replace)'}")
            if args.strict:
                exit_code = 2
        elif files:
            print(f"[{'plan' if args.dry_run else 'link'}]    {pkg:<12} {len(files)} file(s)")
            counts["linked"] += 1
        else:
            print(f"[ok]      {pkg:<12} already linked")

    print("-" * 68)
    print(f"packages: {counts['packages']}  linked: {counts['linked']}  "
          f"skipped: {counts['skipped']}  files: {counts['files']}  "
          f"conflicts: {counts['conflicts']}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
