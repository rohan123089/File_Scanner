"""Send inventory to Gemini 2.0 Flash and receive a JSON folder mapping."""

from __future__ import annotations

import json
import re
from typing import Any

import google.generativeai as genai

from scanner import FileRecord, inventory_summary

MODEL_NAME = "gemini-2.0-flash"

SYSTEM_PROMPT = """You are a file organization assistant for a Windows user.

Given a file inventory, suggest a practical folder structure under a destination root.
Group files logically (Documents, Images, Videos, Archives, Installers, Work, Personal, etc.).
Prefer shallow, readable folder names. Keep related file types together.

Return ONLY valid JSON with this exact shape:
{
  "scheme_name": "short description of the organization scheme",
  "mappings": [
    {
      "source": "full original file path exactly as provided",
      "destination_folder": "relative/subfolder/path under destination root"
    }
  ]
}

Rules:
- Include every file from the inventory in mappings.
- Use destination_folder paths with forward slashes, no drive letters.
- Do not include the filename in destination_folder; only the folder path.
- Put flagged temp files in a Junk/Temp subfolder.
- Put flagged old installers in Installers/Archive or similar.
- Put flagged duplicates in a Duplicates review folder or keep with type-based folders.
- Do not suggest deleting anything.
"""


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise ValueError("Gemini response did not contain valid JSON.") from None
        return json.loads(match.group(0))


def suggest_organization(
    api_key: str,
    records: list[FileRecord],
) -> dict[str, Any]:
    """Call Gemini and return parsed organization mapping."""
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(
        model_name=MODEL_NAME,
        system_instruction=SYSTEM_PROMPT,
    )

    summary = inventory_summary(records)
    prompt = (
        "Organize the following inventory. "
        "Return the JSON mapping only.\n\n"
        f"{summary}"
    )

    response = model.generate_content(prompt)
    raw_text = (response.text or "").strip()
    if not raw_text:
        raise ValueError("Gemini returned an empty response.")

    data = _extract_json(raw_text)

    if "mappings" not in data or not isinstance(data["mappings"], list):
        raise ValueError("Gemini JSON is missing a 'mappings' list.")

    known_paths = {record.path for record in records}
    mappings = []
    for item in data["mappings"]:
        source = item.get("source")
        destination_folder = item.get("destination_folder")
        if not source or destination_folder is None:
            continue
        if source not in known_paths:
            continue
        mappings.append(
            {
                "source": source,
                "destination_folder": str(destination_folder).replace("\\", "/").strip("/"),
            }
        )

    if len(mappings) != len(records):
        mapped_sources = {item["source"] for item in mappings}
        missing = sorted(known_paths - mapped_sources)
        if missing:
            raise ValueError(
                "Gemini mapping is incomplete. "
                f"Missing {len(missing)} file(s), e.g. {missing[:3]}"
            )

    data["mappings"] = mappings
    return data
