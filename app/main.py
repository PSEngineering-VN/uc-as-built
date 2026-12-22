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
