"""Dry-run file moves, confirm with the user, then execute safely."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass
class MovePlanItem:
    source: Path
    destination: Path
    destination_folder: str


@dataclass
class MoveResult:
    source: Path
    destination: Path
    status: str
    detail: str = ""


@dataclass
class ExecutionReport:
    planned: list[MovePlanItem] = field(default_factory=list)
    results: list[MoveResult] = field(default_factory=list)

    @property
    def succeeded(self) -> int:
        return sum(1 for item in self.results if item.status == "moved")

    @property
    def skipped(self) -> int:
        return sum(1 for item in self.results if item.status == "skipped")

    @property
    def failed(self) -> int:
        return sum(1 for item in self.results if item.status == "failed")


def is_file_locked(path: Path) -> bool:
    """Return True if the file appears open or otherwise unavailable."""
    if not path.exists():
        return True
    try:
        with path.open("rb+"):
            return False
    except (PermissionError, OSError):
        return True


def unique_destination(path: Path) -> Path:
    """Append (1), (2), ... before the extension instead of overwriting."""
    if not path.exists():
        return path

    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    counter = 1
    while True:
        candidate = parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def build_move_plan(
    mappings: list[dict[str, Any]],
    destination_root: str | Path,
) -> list[MovePlanItem]:
    root = Path(destination_root).expanduser().resolve()
    plan: list[MovePlanItem] = []

    for item in mappings:
        source = Path(item["source"]).resolve()
        folder = str(item.get("destination_folder", "")).replace("\\", "/").strip("/")
        destination_dir = root / Path(folder) if folder else root
        destination = destination_dir / source.name
        plan.append(
            MovePlanItem(
                source=source,
                destination=destination,
                destination_folder=folder,
            )
        )

    return plan


def print_dry_run(plan: list[MovePlanItem], scheme_name: str | None = None) -> None:
    print("\n" + "=" * 72)
    print("DRY RUN — PROPOSED FILE MOVES")
    print("=" * 72)
    if scheme_name:
        print(f"Scheme: {scheme_name}")
    print(f"Total files: {len(plan)}")
    print("-" * 72)

    for index, item in enumerate(plan, start=1):
        print(f"{index:04d}. SOURCE:      {item.source}")
        print(f"      DESTINATION: {item.destination}")
        if item.destination_folder:
            print(f"      FOLDER:      {item.destination_folder}")
        print()

    print("=" * 72)
    print("No files have been moved yet.")
    print("=" * 72 + "\n")


def confirm_with_user() -> bool:
    print("Review the dry run above carefully.")
    while True:
        answer = input("Type YES to move files, or NO to cancel: ").strip().upper()
        if answer == "YES":
            return True
        if answer in {"NO", "N"}:
            return False
        print("Please type YES or NO.")


def execute_moves(plan: list[MovePlanItem]) -> ExecutionReport:
    report = ExecutionReport(planned=plan)

    print("\n" + "=" * 72)
    print("EXECUTING MOVES")
    print("=" * 72)

    for item in plan:
        source = item.source
        destination = item.destination

        if not source.exists():
            result = MoveResult(
                source=source,
                destination=destination,
                status="skipped",
                detail="Source file no longer exists.",
            )
            report.results.append(result)
            print(f"[SKIP] {source} -> {destination} ({result.detail})")
            continue

        if is_file_locked(source):
            result = MoveResult(
                source=source,
                destination=destination,
                status="skipped",
                detail="File is open or locked.",
            )
            report.results.append(result)
            print(f"[SKIP] {source} -> {destination} ({result.detail})")
            continue

        destination.parent.mkdir(parents=True, exist_ok=True)
        final_destination = unique_destination(destination)

        try:
            shutil.move(str(source), str(final_destination))
            result = MoveResult(
                source=source,
                destination=final_destination,
                status="moved",
                detail="",
            )
            report.results.append(result)
            print(f"[MOVED] {source} -> {final_destination}")
        except Exception as exc:  # noqa: BLE001 - log and continue
            result = MoveResult(
                source=source,
                destination=destination,
                status="failed",
                detail=str(exc),
            )
            report.results.append(result)
            print(f"[FAIL] {source} -> {destination} ({exc})")

    return report


def print_execution_log(report: ExecutionReport) -> None:
    timestamp = datetime.now().isoformat(timespec="seconds")
    print("\n" + "=" * 72)
    print("EXECUTION LOG")
    print("=" * 72)
    print(f"Timestamp: {timestamp}")
    print(f"Planned:   {len(report.planned)}")
    print(f"Moved:     {report.succeeded}")
    print(f"Skipped:   {report.skipped}")
    print(f"Failed:    {report.failed}")
    print("-" * 72)

    for result in report.results:
        line = f"[{result.status.upper()}] {result.source} -> {result.destination}"
        if result.detail:
            line += f" | {result.detail}"
        print(line)

    print("=" * 72 + "\n")
