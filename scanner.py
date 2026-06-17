"""Walk scan folders, build a file inventory, and flag junk candidates."""

from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable


TEMP_EXTENSIONS = {".tmp", ".temp", ".bak", ".old", ".log"}
TEMP_NAMES = {"thumbs.db", "desktop.ini", ".ds_store"}
INSTALLER_EXTENSIONS = {".exe", ".msi", ".msp", ".dmg", ".pkg"}
SKIP_DIR_NAMES = {
    "$recycle.bin",
    "system volume information",
    "node_modules",
    ".git",
    "__pycache__",
}


@dataclass
class FileRecord:
    path: str
    name: str
    type: str
    size: int
    date_modified: str
    location: str
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _is_temp_file(path: Path) -> bool:
    name_lower = path.name.lower()
    if name_lower in TEMP_NAMES:
        return True
    if name_lower.startswith("~$"):
        return True
    if path.suffix.lower() in TEMP_EXTENSIONS:
        return True
    return False


def _is_old_installer(path: Path, cutoff: datetime) -> bool:
    if path.suffix.lower() not in INSTALLER_EXTENSIONS:
        return False
    try:
        modified = datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return False
    return modified < cutoff


def _scan_folder(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d for d in dirnames if d.lower() not in SKIP_DIR_NAMES
        ]
        for filename in filenames:
            files.append(Path(dirpath) / filename)
    return files


def build_inventory(
    folders: Iterable[str | Path],
    old_installer_days: int = 90,
) -> list[FileRecord]:
    """Scan folders and return a list of FileRecord objects."""
    cutoff = datetime.now() - timedelta(days=old_installer_days)
    records: list[FileRecord] = []
    size_name_index: dict[tuple[str, int], list[str]] = defaultdict(list)

    for folder in folders:
        root = Path(folder).expanduser().resolve()
        if not root.exists():
            print(f"[scanner] Skipping missing folder: {root}")
            continue
        if not root.is_dir():
            print(f"[scanner] Skipping non-directory path: {root}")
            continue

        for file_path in _scan_folder(root):
            try:
                stat = file_path.stat()
            except OSError as exc:
                print(f"[scanner] Could not stat {file_path}: {exc}")
                continue

            flags: list[str] = []
            if _is_temp_file(file_path):
                flags.append("temp")
            if _is_old_installer(file_path, cutoff):
                flags.append("old_installer")

            record = FileRecord(
                path=str(file_path),
                name=file_path.name,
                type=file_path.suffix.lower() or "(no extension)",
                size=stat.st_size,
                date_modified=datetime.fromtimestamp(stat.st_mtime).isoformat(
                    timespec="seconds"
                ),
                location=str(root),
                flags=flags,
            )
            records.append(record)
            size_name_index[(record.name.lower(), record.size)].append(record.path)

    for (name, size), paths in size_name_index.items():
        if len(paths) > 1:
            for path in paths:
                for record in records:
                    if record.path == path and "duplicate" not in record.flags:
                        record.flags.append("duplicate")

    return records


def inventory_summary(records: list[FileRecord]) -> str:
    """Build a structured text summary for the Gemini API."""
    lines = [
        "FILE INVENTORY SUMMARY",
        f"Total files: {len(records)}",
        "",
    ]

    by_type: dict[str, int] = defaultdict(int)
    flagged: dict[str, int] = defaultdict(int)
    for record in records:
        by_type[record.type] += 1
        for flag in record.flags:
            flagged[flag] += 1

    lines.append("Counts by extension:")
    for ext, count in sorted(by_type.items(), key=lambda item: (-item[1], item[0])):
        lines.append(f"  {ext}: {count}")

    if flagged:
        lines.append("")
        lines.append("Flagged items:")
        for flag, count in sorted(flagged.items()):
            lines.append(f"  {flag}: {count}")

    lines.append("")
    lines.append("File list:")
    for record in records:
        flag_text = f" [{', '.join(record.flags)}]" if record.flags else ""
        lines.append(
            f"- path={record.path} | name={record.name} | type={record.type} "
            f"| size={record.size} | modified={record.date_modified} "
            f"| location={record.location}{flag_text}"
        )

    return "\n".join(lines)
