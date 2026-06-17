"""Orchestrate scan -> suggest -> dry run -> confirm -> move."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from mover import (
    build_move_plan,
    confirm_with_user,
    execute_moves,
    print_dry_run,
    print_execution_log,
)
from scanner import build_inventory
from suggester import suggest_organization

CONFIG_PATH = Path(__file__).with_name("config.json")


def load_config(path: Path = CONFIG_PATH) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"Config not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def main() -> int:
    print("One-Time File Cleanup Tool")
    print("-" * 40)

    config = load_config()
    api_key = config.get("gemini_api_key", "").strip()
    folders = config.get("folders_to_scan", [])
    destination_root = config.get("destination_root")
    old_installer_days = int(config.get("old_installer_days", 90))

    if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE":
        print("Error: Set your Gemini API key in config.json before running.")
        return 1

    if not folders:
        print("Error: No folders_to_scan configured in config.json.")
        return 1

    if not destination_root:
        print("Error: No destination_root configured in config.json.")
        return 1

    extra_folder = None
    if len(sys.argv) > 1:
        extra_folder = sys.argv[1]
        folders = list(folders) + [extra_folder]
        print(f"Additional scan folder: {extra_folder}")

    print("\n[1/4] Scanning folders...")
    for folder in folders:
        print(f"  - {folder}")
    records = build_inventory(folders, old_installer_days=old_installer_days)
    print(f"Found {len(records)} file(s).")

    if not records:
        print("Nothing to organize. Exiting.")
        return 0

    print("\n[2/4] Requesting organization scheme from Gemini...")
    suggestion = suggest_organization(api_key, records)
    scheme_name = suggestion.get("scheme_name", "Suggested organization")
    print(f"Received scheme: {scheme_name}")

    print("\n[3/4] Building dry run...")
    plan = build_move_plan(suggestion["mappings"], destination_root)
    print_dry_run(plan, scheme_name=scheme_name)

    if not confirm_with_user():
        print("Cancelled by user. No files were moved.")
        return 0

    print("\n[4/4] Moving files after explicit approval...")
    report = execute_moves(plan)
    print_execution_log(report)

    if report.failed:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
