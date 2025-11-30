
# Tender Doc Compiler MCP

This MCP server is the **final packaging and close‑out engine** for Tri‑Tender projects.

It inspects a Tri‑Tender project workspace, validates that all recommended documents
are present, and then packages the outputs into a final ZIP archive along with a
machine‑readable manifest and readiness report.

> **Note:** This is a *skeleton implementation* focused on structure and FastMCP
> integration. It does **not** yet generate real PDFs or DOCX files – those are
> left for you to extend.

---

## Features

- Discover project data under `./projects/{project_id}`
- Read recommended documents from `orchestrator_manifest.json`
- Run a **readiness check** (present / missing / warnings)
- Suggest suitable **compile profiles** (single vs two‑envelope)
- Compile a project into:
  - `compiled/readiness_report.json`
  - `compiled/manifest.json`
  - `compiled/final_submission.zip`
- Generate a **submission checklist** for the user interface

All functionality is exposed as MCP tools via the `fastmcp` framework. citeturn2view0turn3view0

---

## Project Layout

When running on FastMCP Cloud, the server expects a project structure like:

```text
.
├── server.py
├── requirements.txt
├── README.md
└── projects/
    └── <project_id>/
        ├── project.json
        ├── orchestrator_manifest.json
        ├── core_docs/
        ├── pricing/
        ├── statutory/
        ├── attachments/
        ├── tender_output/
        └── compiled/          # created by this server
```

The **Tender Documents Core MCP**, **Brand MCP**, and **Pricing MCP** should write
their outputs into `core_docs/`, `pricing/`, `tender_output/`, and related folders.
This compiler MCP only **reads** those folders and writes into `compiled/`.

---

## Tools

### `dry_run_compile`

Analyze a project and return a readiness report without writing any new files.

**Input:**

```json
{
  "project_id": "BID2490S_SANPARKS"
}
```

**Output (example):**

```json
{
  "project_id": "BID2490S_SANPARKS",
  "status": "ready_with_warnings",
  "missing": ["environmental_policy"],
  "warnings": ["Multiple matches for pricing_schedule"],
  "envelope_summary": {
    "technical": {"required": 8, "present": 8},
    "financial": {"required": 2, "present": 1}
  },
  "documents": [ ... ]
}
```

---

### `get_compile_profiles`

Suggest compile profiles (single / two‑envelope) for the project.

---

### `compile_tender`

Run the full compile & packaging step.

- Rebuilds the readiness report
- Writes `manifest.json`
- Creates `compiled/final_submission.zip`

**Input:**

```json
{
  "project_id": "BID2490S_SANPARKS",
  "compile_profile": "two_envelope",
  "output_formats": ["zip"],
  "options": {
    "page_size": "A4",
    "include_toc": true
  }
}
```

**Output (simplified):**

```json
{
  "status": "success",
  "project_id": "BID2490S_SANPARKS",
  "compile_profile": "two_envelope",
  "artifacts": {
    "zip_path": "projects/BID2490S_SANPARKS/compiled/final_submission.zip",
    "manifest_path": "projects/BID2490S_SANPARKS/compiled/manifest.json",
    "readiness_path": "projects/BID2490S_SANPARKS/compiled/readiness_report.json"
  },
  "warnings": [],
  "missing": []
}
```

> PDF and DOCX generation are intentionally **not implemented** in this skeleton.
> Extend `compile_tender()` and `_zip_project_outputs()` to add those capabilities.

---

### `inspect_manifest`

Return the last compile manifest for a project as JSON.

### `generate_submission_checklist`

Return a checklist structure that your Tri‑Tender UI can render as a step‑by‑step
submission list for your users.

---

## Running Locally

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Create a sample project under `./projects/<project_id>/`.

3. Run the server:

```bash
python server.py
```

or with the FastMCP CLI:

```bash
fastmcp run server.py:mcp
```

You can then connect with any MCP‑compatible client (Claude, Cursor, custom
FastMCP client, etc.). citeturn4view0turn3view0

---

## Deploying to FastMCP Cloud

1. Push this repository to GitHub.
2. Go to **FastMCP Cloud** and create a new project from your repo.
3. Set the **entrypoint** to:

```text
server.py:mcp
```

FastMCP Cloud will build and deploy your server and expose it at a URL like:

```text
https://your-project-name.fastmcp.app/mcp
```

You can then register this URL as **Tender Doc Compiler MCP** inside Tri‑Tender
and call its tools from your orchestrator when you are ready for **close‑out & packaging**. citeturn4view0turn3view0
