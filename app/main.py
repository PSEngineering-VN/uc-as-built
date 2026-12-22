"""
uc-as-built: FastAPI app that turns a Cisco UCM bulk-export .tar into
an As-Built PDF. Single-user lab tool: jobs are held in an in-memory dict,
no DB, no auth.
"""
import io
import uuid
from pathlib import Path

from fastapi import FastAPI, UploadFile, Form, File, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from jinja2 import Environment, FileSystemLoader

from .parsing import parse_tar, device_pool_summary
from .pdf import render_pdf
from . import dialplan as dp

TEMPLATES_DIR = Path(__file__).parent / "templates"
env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)))

app = FastAPI(title="uc-as-built")

# job_id -> {"data": {...}, "customer_name": str, "engineer_name": str}
JOBS: dict[str, dict] = {}


@app.get("/", response_class=HTMLResponse)
def upload_form():
    return env.get_template("upload.html").render()


@app.post("/upload", response_class=HTMLResponse)
async def upload(
    tar_file: UploadFile = File(...),
    customer_name: str = Form(...),
    engineer_name: str = Form(...),
):
    raw = await tar_file.read()
    try:
        data = parse_tar(io.BytesIO(raw))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse tar file: {exc}")

    job_id = uuid.uuid4().hex
    JOBS[job_id] = {
        "data": data,
        "customer_name": customer_name,
        "engineer_name": engineer_name,
        # Raw tar bytes, kept so the Dial Plan Explorer can re-parse CSVs
        # (directorynumber.csv etc.) without parsing.py's preview-oriented
        # MAX_ROWS/MAX_COLS truncation. "dialplan_model" is filled in lazily
        # on first access (see _get_dialplan_model) and cached here too.
        "raw_tar": raw,
        "dialplan_model": None,
    }

    css = (TEMPLATES_DIR / "style.css").read_text()
    return env.get_template("preview.html").render(
        job_id=job_id,
        customer_name=customer_name,
        chapters=data["chapters"],
        css=css,
    )


@app.get("/preview/{job_id}/{chapter_name}/{sub_title}", response_class=HTMLResponse)
def preview_subsection(job_id: str, chapter_name: str, sub_title: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Unknown job id (server restarted?)")
    data = job["data"]

    chapter = next((c for c in data["chapters"] if c["name"] == chapter_name), None)
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")
    sub = next((s for s in chapter["subsections"] if s["title"] == sub_title), None)
    if not sub:
        raise HTTPException(status_code=404, detail="Subsection not found")

    return env.get_template("subsection.html").render(
        sub=sub,
        device_pool_summary=device_pool_summary(data),
    )


@app.get("/preview/{job_id}", response_class=HTMLResponse)
def reopen_preview(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Unknown job id (server restarted?)")
    css = (TEMPLATES_DIR / "style.css").read_text()
    return env.get_template("preview.html").render(
        job_id=job_id,
        customer_name=job["customer_name"],
        chapters=job["data"]["chapters"],
        css=css,
    )


def _get_job(job_id: str) -> dict:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Unknown job id (server restarted?)")
    return job


def _get_dialplan_model(job: dict) -> dict:
    if job["dialplan_model"] is None:
        job["dialplan_model"] = dp.build_model(job["raw_tar"])
    return job["dialplan_model"]


@app.get("/dialplan/{job_id}", response_class=HTMLResponse)
def dialplan_home(job_id: str):
    return dialplan_css(job_id)


@app.get("/dialplan/{job_id}/css", response_class=HTMLResponse)
def dialplan_css(job_id: str, highlight: str | None = None):
    job = _get_job(job_id)
    model = _get_dialplan_model(job)
    including_css = dp.which_css_include(model, highlight) if highlight else []
    return env.get_template("dialplan_css.html").render(
        job_id=job_id, customer_name=job["customer_name"], active="css",
        css=model["css"], partitions=model["partitions"],
        highlight_partition=highlight, including_css=including_css,
    )


@app.get("/dialplan/{job_id}/dns", response_class=HTMLResponse)
def dialplan_dns(job_id: str):
    job = _get_job(job_id)
    model = _get_dialplan_model(job)
    flat = [rec for recs in model["dns"].values() for rec in recs]
    flat.sort(key=lambda r: r["dn"])
    return env.get_template("dialplan_dns.html").render(
        job_id=job_id, customer_name=job["customer_name"], active="dns", dns=flat,
    )


@app.get("/dialplan/{job_id}/patterns", response_class=HTMLResponse)
def dialplan_patterns(job_id: str):
    job = _get_job(job_id)
    model = _get_dialplan_model(job)

    route_patterns = model["route_patterns"]
    manipulations = [
        dp.describe_manipulation(
            discard_digits=rp["discard_digits"], prefix_called=rp["prefix_called"],
            prefix_calling=rp["prefix_calling"], called_mask=rp["called_mask"],
            calling_mask=rp["calling_mask"],
        ) for rp in route_patterns
    ]
    rl_chains = [dp.resolve_route_list_chain(model, rp["route_list"]) for rp in route_patterns]

    translation_patterns = model["translation_patterns"]
    tp_manipulations = [
        dp.describe_manipulation(
            discard_digits=tp["discard_digits"], prefix_called=tp["prefix_called"],
            prefix_calling=tp["prefix_calling"], called_mask=tp["called_mask"],
            calling_mask=tp["calling_mask"], css_after=tp["css_after"],
        ) for tp in translation_patterns
    ]

    hunt_pilots = model["hunt_pilots"]
    hp_manipulations = [
        dp.describe_manipulation(discard_digits=hp["discard_digits"], called_mask=hp["called_mask"])
        for hp in hunt_pilots
    ]
    hl_chains = [dp.resolve_hunt_list_chain(model, hp["hunt_list"]) for hp in hunt_pilots]

    return env.get_template("dialplan_patterns.html").render(
        job_id=job_id, customer_name=job["customer_name"], active="patterns",
        route_patterns=route_patterns, manipulations=manipulations, rl_chains=rl_chains,
        translation_patterns=translation_patterns, tp_manipulations=tp_manipulations,
        hunt_pilots=hunt_pilots, hp_manipulations=hp_manipulations, hl_chains=hl_chains,
        excluded=dp.excluded_pattern_counts(model),
    )


@app.get("/dialplan/{job_id}/trace", response_class=HTMLResponse)
def dialplan_trace_form(job_id: str):
    job = _get_job(job_id)
    model = _get_dialplan_model(job)
    return env.get_template("dialplan_trace.html").render(
        job_id=job_id, customer_name=job["customer_name"], active="trace",
        css_names=sorted(model["css"].keys()), selected_css=None, dialed_digits=None,
        result=None, excluded=dp.excluded_pattern_counts(model),
    )


@app.post("/dialplan/{job_id}/trace", response_class=HTMLResponse)
def dialplan_trace_run(job_id: str, css_name: str = Form(...), digits: str = Form(...)):
    job = _get_job(job_id)
    model = _get_dialplan_model(job)
    result = dp.simulate_call(model, css_name, digits.strip())
    return env.get_template("dialplan_trace.html").render(
        job_id=job_id, customer_name=job["customer_name"], active="trace",
        css_names=sorted(model["css"].keys()), selected_css=css_name, dialed_digits=digits,
        result=result, excluded=dp.excluded_pattern_counts(model),
    )


@app.post("/generate/{job_id}")
def generate_pdf(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Unknown job id (server restarted?)")

    pdf_bytes = render_pdf(job["data"], job["customer_name"], job["engineer_name"])
    filename = f"as-built-{job['customer_name'].replace(' ', '_')}.pdf"
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
