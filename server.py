
from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastmcp import FastMCP, Context

mcp = FastMCP("Tender Doc Compiler MCP")

# --- Configuration -----------------------------------------------------------------

BASE_DIR = Path(__file__).parent.resolve()
PROJECTS_ROOT = BASE_DIR / "projects"


@dataclass
class RecommendedDocument:
    id: str
    file_pattern: str
    envelope: str = "technical"
    required: bool = True
    order_index: int = 0


@dataclass
class ReadinessStatus:
    project_id: str
    status: str
    missing: List[str]
    warnings: List[str]
    envelope_summary: Dict[str, Dict[str, int]]
    documents: List[Dict[str, Any]]


def _load_json(path: Path) -> Optional[dict]:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _discover_project_dir(project_id: str) -> Path:
    project_dir = PROJECTS_ROOT / project_id
    if not project_dir.exists():
        raise FileNotFoundError(f"Project directory not found: {project_dir}")
    return project_dir


def _load_recommended_documents(project_dir: Path) -> List[RecommendedDocument]:
    """
    Load recommended documents from orchestrator manifest if available.

    Expected keys (flexible):
    - "recommended_documents": [ ... ]
    - or "recommend_documents": [ ... ]
    """
    manifest_path = project_dir / "orchestrator_manifest.json"
    manifest = _load_json(manifest_path) or {}

    raw_docs = manifest.get("recommended_documents") or manifest.get("recommend_documents") or []

    recommended: List[RecommendedDocument] = []
    for idx, item in enumerate(raw_docs):
        if not isinstance(item, dict):
            continue
        doc_id = str(item.get("id") or f"doc_{idx}")
        pattern = str(item.get("file_pattern") or item.get("pattern") or "")
        if not pattern:
            continue
        recommended.append(
            RecommendedDocument(
                id=doc_id,
                file_pattern=pattern,
                envelope=str(item.get("envelope") or "technical"),
                required=bool(item.get("required", True)),
                order_index=int(item.get("order_index", idx)),
            )
        )
    return recommended


def _scan_files(project_dir: Path) -> List[Path]:
    """
    Scan for candidate documents under known folders.
    """
    candidates: List[Path] = []
    for sub in ["core_docs", "pricing", "statutory", "attachments", "tender_output"]:
        folder = project_dir / sub
        if folder.exists():
            for p in folder.rglob("*"):
                if p.is_file():
                    candidates.append(p)
    return candidates


def _match_files(pattern: str, files: List[Path]) -> List[Path]:
    """
    Very simple pattern matcher using Path.match, assuming glob-style patterns.
    """
    matches: List[Path] = []
    for f in files:
        # Match against relative path from project root for flexibility
        rel = f.relative_to(PROJECTS_ROOT)
        if rel.match(pattern) or f.name.match(pattern):
            matches.append(f)
    return matches


def _build_readiness(project_id: str, project_dir: Path) -> ReadinessStatus:
    all_files = _scan_files(project_dir)
    recommended = _load_recommended_documents(project_dir)

    missing: List[str] = []
    warnings: List[str] = []
    envelope_summary: Dict[str, Dict[str, int]] = {}
    documents: List[Dict[str, Any]] = []

    # Initialize envelope counters
    for doc in recommended:
        envelope_summary.setdefault(doc.envelope, {"required": 0, "present": 0})
        envelope_summary[doc.envelope]["required"] += 1

    for doc in recommended:
        matches = _match_files(doc.file_pattern, all_files)
        if not matches:
            if doc.required:
                missing.append(doc.id)
            documents.append(
                {
                    "id": doc.id,
                    "status": "missing",
                    "envelope": doc.envelope,
                    "file_pattern": doc.file_pattern,
                    "files": [],
                }
            )
        elif len(matches) == 1:
            envelope_summary[doc.envelope]["present"] += 1
            documents.append(
                {
                    "id": doc.id,
                    "status": "present",
                    "envelope": doc.envelope,
                    "file_pattern": doc.file_pattern,
                    "files": [str(matches[0].relative_to(project_dir))],
                }
            )
        else:
            # Multiple matches – this is a warning but still considered present
            envelope_summary[doc.envelope]["present"] += 1
            warnings.append(
                f"Multiple matches for {doc.id} (pattern: {doc.file_pattern}): "
                + ", ".join(str(m.relative_to(project_dir)) for m in matches)
            )
            documents.append(
                {
                    "id": doc.id,
                    "status": "multiple_matches",
                    "envelope": doc.envelope,
                    "file_pattern": doc.file_pattern,
                    "files": [str(m.relative_to(project_dir)) for m in matches],
                }
            )

    if missing:
        status = "not_ready"
    elif warnings:
        status = "ready_with_warnings"
    else:
        status = "ready"

    return ReadinessStatus(
        project_id=project_id,
        status=status,
        missing=missing,
        warnings=warnings,
        envelope_summary=envelope_summary,
        documents=documents,
    )


def _zip_project_outputs(project_dir: Path, compiled_dir: Path) -> Path:
    """
    Simple zip packaging: include key folders and compiled manifest/readiness.
    """
    compiled_dir.mkdir(parents=True, exist_ok=True)
    zip_path = compiled_dir / "final_submission.zip"

    # Collect files from well-known folders
    include_folders = ["core_docs", "pricing", "statutory", "attachments", "tender_output"]
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for folder_name in include_folders:
            folder = project_dir / folder_name
            if not folder.exists():
                continue
            for path in folder.rglob("*"):
                if not path.is_file():
                    continue
                rel_path = Path(folder_name) / path.relative_to(folder)
                zf.write(path, rel_path.as_posix())

        # Also include compiled artifacts we may have created in this run
        if compiled_dir.exists():
            for path in compiled_dir.rglob("*"):
                if not path.is_file() or path == zip_path:
                    continue
                rel_path = Path("compiled") / path.relative_to(compiled_dir)
                zf.write(path, rel_path.as_posix())

    return zip_path


@mcp.tool
def dry_run_compile(project_id: str) -> Dict[str, Any]:
    """
    Analyze a Tri‑Tender project and return a readiness report without writing any artifacts.

    This checks:
    - That the project directory exists under ./projects/{project_id}
    - Which recommended documents are present / missing
    - Envelope coverage (technical / financial / other)
    """
    project_dir = _discover_project_dir(project_id)
    readiness = _build_readiness(project_id, project_dir)
    return asdict(readiness)


@mcp.tool
def get_compile_profiles(project_id: str) -> Dict[str, Any]:
    """
    Suggest suitable compile profiles for this project based on its manifest.

    For now this is a simple heuristic:
    - If any recommended document has envelope 'financial', we offer 'two_envelope'
    - Otherwise we just offer 'single_envelope'
    """
    project_dir = _discover_project_dir(project_id)
    recommended = _load_recommended_documents(project_dir)

    has_financial = any(doc.envelope.lower() == "financial" for doc in recommended)
    profiles: List[Dict[str, Any]] = [
        {
            "id": "single_envelope",
            "label": "Single Envelope – All in one bundle",
            "description": "Creates a single submission bundle plus a structured ZIP archive.",
        }
    ]

    if has_financial:
        profiles.append(
            {
                "id": "two_envelope",
                "label": "Two Envelope – Technical & Financial",
                "description": "Separates technical and financial documents into dedicated bundles.",
            }
        )

    return {"project_id": project_id, "profiles": profiles}


@mcp.tool
def compile_tender(
    project_id: str,
    compile_profile: str = "single_envelope",
    output_formats: Optional[List[str]] = None,
    options: Optional[Dict[str, Any]] = None,
    ctx: Optional[Context] = None,
) -> Dict[str, Any]:
    """
    Compile a Tri‑Tender project into final submission artifacts.

    This is the "close‑out" step that:
    - Re-runs a readiness check
    - Writes manifest + readiness report into ./projects/{project_id}/compiled/
    - Packages key folders into final_submission.zip

    NOTE: This skeleton does NOT implement real HTML→PDF or DOCX conversion yet.
    It focuses on structure and packaging. You can extend `_zip_project_outputs`
    and add PDF/DOCX generation as needed.
    """
    if output_formats is None:
        output_formats = ["zip"]
    options = options or {}

    project_dir = _discover_project_dir(project_id)

    # Report progress to client, if available
    if ctx is not None:
        ctx.run_background(ctx.info(f"Starting compile for project {project_id} with profile {compile_profile!r}"))

    compiled_dir = project_dir / "compiled"
    compiled_dir.mkdir(parents=True, exist_ok=True)

    # 1. Readiness
    readiness = _build_readiness(project_id, project_dir)
    readiness_path = compiled_dir / "readiness_report.json"
    readiness_path.write_text(json.dumps(asdict(readiness), indent=2), encoding="utf-8")

    # 2. Manifest
    manifest: Dict[str, Any] = {
        "project_id": project_id,
        "compile_profile": compile_profile,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "readiness": asdict(readiness),
        "output_formats": output_formats,
        "options": options,
    }
    manifest_path = compiled_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # 3. (Placeholder) handle other formats like PDF or DOCX
    format_warnings: List[str] = []
    for fmt in output_formats:
        if fmt.lower() not in {"zip"}:
            format_warnings.append(
                f"Output format {fmt!r} is not implemented in this skeleton. "
                "Extend compile_tender() to generate this format."
            )

    # 4. ZIP packaging
    zip_path = _zip_project_outputs(project_dir, compiled_dir)

    if ctx is not None:
        ctx.run_background(ctx.info(f"Packaging complete for project {project_id}. Final ZIP at {zip_path}"))

    return {
        "status": "success",
        "project_id": project_id,
        "compile_profile": compile_profile,
        "artifacts": {
            "zip_path": str(zip_path),
            "manifest_path": str(manifest_path),
            "readiness_path": str(readiness_path),
        },
        "warnings": readiness.warnings + format_warnings,
        "missing": readiness.missing,
    }


@mcp.tool
def inspect_manifest(project_id: str) -> Dict[str, Any]:
    """
    Read the last compile manifest for a project, if it exists.
    """
    project_dir = _discover_project_dir(project_id)
    manifest_path = project_dir / "compiled" / "manifest.json"
    manifest = _load_json(manifest_path)
    if manifest is None:
        raise FileNotFoundError(f"No manifest found at {manifest_path}")
    return manifest


@mcp.tool
def generate_submission_checklist(project_id: str) -> Dict[str, Any]:
    """
    Generate a human‑readable submission checklist based on readiness.

    Returns a simple JSON structure that the client can render as HTML or text.
    """
    project_dir = _discover_project_dir(project_id)
    readiness = _build_readiness(project_id, project_dir)

    checklist_items: List[Dict[str, Any]] = []
    for doc in readiness.documents:
        checklist_items.append(
            {
                "id": doc["id"],
                "envelope": doc.get("envelope", "technical"),
                "status": doc["status"],
                "file_pattern": doc["file_pattern"],
                "files": doc.get("files", []),
                "required": True if doc["id"] in readiness.missing else False,
            }
        )

    checklist = {
        "project_id": project_id,
        "status": readiness.status,
        "missing": readiness.missing,
        "warnings": readiness.warnings,
        "items": checklist_items,
    }
    return checklist


if __name__ == "__main__":
    # For local development: `python server.py`
    # On FastMCP Cloud, set entrypoint to `server.py:mcp`
    mcp.run()
