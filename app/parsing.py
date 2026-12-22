"""
Parses a CUCM bulk-export tar file into the chapter/subsection data model
used by both the preview UI and the PDF renderer.
"""
import csv
import io
import tarfile

from .mapping import CHAPTERS, APPENDIX_CHAPTER, MAPPING, SKIP_FILES

MAX_ROWS = 500
# Some CUCM exports (e.g. phone.csv) carry 1000+ columns (one group of
# columns per line/speed-dial/busy-lamp-field button etc.). Rendering that
# many columns per row makes for a pathologically wide, slow-to-lay-out PDF
# table, so displayed columns are capped too; full data is still in the
# original export.
MAX_COLS = 40

# Column headers (matched case-insensitively, as a substring) whose values
# are credentials/secrets and must never appear in the as-built document.
# The column itself is still shown so the reader knows the setting exists;
# only the cell value is replaced with REDACTED_VALUE.
SENSITIVE_COLUMN_KEYWORDS = [
    "password",
    "credential",
    "secret",
    "pin",
    "auth string",
    "authentication string",
    "shared secret",
    "community string",
    "passphrase",
]
REDACTED_VALUE = "\u2022\u2022\u2022\u2022\u2022\u2022 (redacted)"


def _redact_sensitive_columns(header: list[str], data_rows: list[list[str]]) -> list[list[str]]:
    sensitive_idx = {
        i for i, col in enumerate(header)
        if any(kw in col.strip().lower() for kw in SENSITIVE_COLUMN_KEYWORDS)
    }
    if not sensitive_idx:
        return data_rows
    redacted_rows = []
    for row in data_rows:
        new_row = list(row)
        for i in sensitive_idx:
            if i < len(new_row) and new_row[i].strip():
                new_row[i] = REDACTED_VALUE
        redacted_rows.append(new_row)
    return redacted_rows


def _read_csv_text(fileobj) -> tuple[list[str], list[list[str]]]:
    raw = fileobj.read()
    text = raw.decode("utf-8", errors="replace")
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return [], []
    header, data_rows = rows[0], rows[1:]
    # drop fully-blank trailing rows
    data_rows = [r for r in data_rows if any(cell.strip() for cell in r)]
    return header, data_rows


def parse_tar(fileobj) -> dict:
    """
    Returns a dict:
    {
      "chapters": [
        {"name": "System", "subsections": [
            {"title": "Server", "tables": [
                {"filename": "server.csv", "header": [...], "rows": [...],
                 "truncated_count": int or None}
            ]},
            ...
        ]},
        ...
      ]
    }
    Chapter/subsection order matches mapping.CHAPTERS; subsections appear in
    the order their first CSV is encountered, except each chapter also gets
    any mapped subsection even if no file for it was present? -- no: a
    subsection only appears if at least one mapped file exists for it.
    """
    tf = tarfile.open(fileobj=fileobj, mode="r:*")

    # chapter -> subsection -> list of table dicts
    structure: dict[str, dict[str, list[dict]]] = {c: {} for c in CHAPTERS}
    structure[APPENDIX_CHAPTER] = {}

    members = [m for m in tf.getmembers() if m.isfile()]

    for member in members:
        name = member.name.split("/")[-1]
        if name in SKIP_FILES:
            continue
        if name.endswith(".lua"):
            pass  # still mappable, handled like csv name below
        elif not name.endswith(".csv"):
            continue

        mapped = MAPPING.get(name)
        if mapped:
            chapter, subsection = mapped
        else:
            chapter, subsection = APPENDIX_CHAPTER, "Unmapped Files"

        f = tf.extractfile(member)
        if f is None:
            continue

        if name.endswith(".lua"):
            text = f.read().decode("utf-8", errors="replace")
            table = {
                "filename": name,
                "header": ["Script Contents"],
                "rows": [[line] for line in text.splitlines()[:MAX_ROWS]],
                "truncated_count": None,
                "truncated_cols": None,
                "is_script": True,
            }
        else:
            header, data_rows = _read_csv_text(f)
            data_rows = _redact_sensitive_columns(header, data_rows)
            truncated_count = None
            if len(data_rows) > MAX_ROWS:
                truncated_count = len(data_rows) - MAX_ROWS
                data_rows = data_rows[:MAX_ROWS]
            truncated_cols = None
            if len(header) > MAX_COLS:
                truncated_cols = len(header) - MAX_COLS
                header = header[:MAX_COLS]
                data_rows = [row[:MAX_COLS] for row in data_rows]
            table = {
                "filename": name,
                "header": header,
                "rows": data_rows,
                "truncated_count": truncated_count,
                "truncated_cols": truncated_cols,
                "is_script": False,
            }

        structure[chapter].setdefault(subsection, []).append(table)

    tf.close()

    # Build ordered chapters list
    chapters_out = []
    for chapter in CHAPTERS + [APPENDIX_CHAPTER]:
        subs = structure.get(chapter, {})
        if not subs:
            # still include the chapter shell so TOC/nav is complete,
            # except skip an empty appendix entirely
            if chapter == APPENDIX_CHAPTER:
                continue
            chapters_out.append({"name": chapter, "subsections": []})
            continue
        subsections_out = []
        for title, tables in subs.items():
            subsections_out.append({"title": title, "tables": tables})
        chapters_out.append({"name": chapter, "subsections": subsections_out})

    return {"chapters": chapters_out}


def device_pool_summary(data: dict) -> list[dict] | None:
    """
    Value-add: counts of phones per Device Pool, computed from phone.csv +
    devicepool.csv. Returns None if either source is missing/empty so the
    caller can skip rendering it gracefully.
    """
    phone_table = None
    devicepool_table = None
    for chapter in data["chapters"]:
        for sub in chapter["subsections"]:
            for table in sub["tables"]:
                if table["filename"] == "phone.csv":
                    phone_table = table
                if table["filename"] == "devicepool.csv":
                    devicepool_table = table

    if not phone_table or not devicepool_table:
        return None
    if not phone_table["rows"] or not devicepool_table["rows"]:
        return None

    try:
        dp_idx = phone_table["header"].index("Device Pool")
    except ValueError:
        return None

    counts: dict[str, int] = {}
    for row in phone_table["rows"]:
        if dp_idx < len(row):
            pool = row[dp_idx].strip() or "(unassigned)"
            counts[pool] = counts.get(pool, 0) + 1

    if not counts:
        return None

    pool_names = {row[0] for row in devicepool_table["rows"] if row}
    summary = []
    for pool, count in sorted(counts.items(), key=lambda x: -x[1]):
        summary.append({
            "device_pool": pool,
            "phone_count": count,
            "configured": pool in pool_names,
        })
    return summary
