# uc-as-built

A lab web app that turns a Cisco UCM (CallManager) 15 SU3 bulk/CLI export
`.tar` file into an As-Built Documentation PDF: cover page (customer +
engineer name), table of contents, and the full configuration broken out
by the CUCM Admin top-nav menus (System, Call Routing, Media Resources,
Advanced Features, Device, Application, User Management, Bulk
Administration), each subdivided per the Admin dropdown sections.

Lets you upload the export, pick a customer/engineer name, preview each
section in the browser, then generate and download the final PDF.

## How it works

1. Upload page (`/`): pick a `.tar` file, enter Customer Name and Engineer
   Name.
2. `POST /upload` parses the tar server-side (stdlib `tarfile` + `csv`, no
   pandas) into chapters/subsections per `app/mapping.py`, stores it
   in-memory under a job id, and renders the preview page.
3. Preview page: left nav lists all chapters/subsections; clicking one
   fetches `/preview/{job_id}/{chapter}/{subsection}`, rendered from the
   same Jinja2 fragment (`app/templates/subsection.html`) used in the final
   PDF, so preview and PDF are guaranteed to match.
4. "Generate PDF" (`POST /generate/{job_id}`) renders the cover page, TOC,
   and all chapters via WeasyPrint and streams the PDF back as a download.

### Mapping CSVs to chapters/subsections

`app/mapping.py` has one entry per CSV (or `.lua` script) filename found in
the current sample export, mapping it to `(chapter, subsection)`. This is a
best-effort interpretation of CUCM 15's Admin dropdown structure — a few
files don't have an exact 1:1 Admin menu item (e.g. several LDAP-related
CSVs are grouped under "LDAP", several security-related CSVs under
"Security"); each such judgment call has a one-line comment in the mapping
file itself. Any filename not in the mapping falls into an appendix
chapter, "Appendix: Uncategorized Data" (not Bulk Administration), so new
export files from a different CUCM build won't silently get lost.

A subsection with 0 configured rows (or an empty CSV) still shows its
heading, with body text "None configured."

### Value add: Device Pool phone-count summary

The System / Device Pool subsection shows one extra small table — phone
counts per Device Pool, computed from `phone.csv` + `devicepool.csv` — as a
demonstration of what richer as-built content could look like beyond flat
CSV tables. It's skipped gracefully (no crash) if either source file is
missing or empty.

### Large tables

Some CUCM exports (notably `phone.csv`) carry 1000+ columns (one group of
columns per line/speed-dial/BLF button, etc.) and/or thousands of rows.
To keep the PDF a sane size and generation time reasonable, each table caps
displayed **rows** at 500 and displayed **columns** at 40, with a
"... N more rows/columns, see export" note when truncated. The original
export always has the full data.

## Local run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Then open `http://127.0.0.1:8000/`.

WeasyPrint needs its native Pango/Cairo/GDK-Pixbuf libraries installed on
the host (macOS: `brew install pango gdk-pixbuf libffi`; Linux: see
Dockerfile for the apt packages). If PDF generation fails locally with a
library-loading error, use Docker instead (see below) — it bundles them.

## Docker

```bash
docker build -t uc-as-built .
docker run -p 8086:8000 uc-as-built
```

### Compose snippet for ps-tools-frontend

Add this service to `ps-tools-frontend/docker-compose.yml` once this repo
exists on the lab server (port 8086, next free port after `exam-simulator`
on 8085):

```yaml
  uc-as-built:
    build: ../uc-as-built
    container_name: uc-as-built
    restart: unless-stopped
    ports:
      - "8086:8000"
    networks:
      - proxy
```

## Known limitations / future enhancements

- **TOC has no page numbers.** WeasyPrint can do running page counters with
  CSS `target-counter()`, but wiring that up cleanly for a two-level nested
  TOC was out of scope for this pass — the TOC is a clean ordered list of
  chapters/subsections instead.
- **No diagrams.** Visual diagrams (e.g. dial plan flow, device pool
  topology) were discussed as a possible future value-add but not built in
  this pass — the one implemented value-add is the Device Pool phone-count
  summary table.
- **In-memory job store only.** Jobs live in a plain `dict` in process
  memory — restarting the app loses all in-progress jobs. Fine for a
  single-user lab tool; would need a real store (Redis/DB) for multi-user
  or persistent use.
- **No auth.** Anyone who can reach the app can upload/generate. Fine
  behind the lab's internal network; would need auth before any wider
  exposure.
- **Mapping is best-effort.** A handful of CSVs don't have a 1:1 CUCM Admin
  menu item and were grouped by judgment call (see comments in
  `app/mapping.py`). Unrecognized filenames from a different CUCM
  build/version land in an "Appendix: Uncategorized Data" chapter rather
  than being silently dropped.
