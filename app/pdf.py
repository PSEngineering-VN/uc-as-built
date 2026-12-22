"""Renders the parsed data model to a PDF using Jinja2 + WeasyPrint."""
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from weasyprint import HTML

from .parsing import device_pool_summary

TEMPLATES_DIR = Path(__file__).parent / "templates"
_env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)))


def render_pdf(data: dict, customer_name: str, engineer_name: str) -> bytes:
    css = (TEMPLATES_DIR / "style.css").read_text()
    template = _env.get_template("pdf.html")
    html_str = template.render(
        css=css,
        customer_name=customer_name,
        engineer_name=engineer_name,
        generated_date=date.today().isoformat(),
        chapters=data["chapters"],
        device_pool_summary=device_pool_summary(data),
    )
    return HTML(string=html_str, base_url=str(TEMPLATES_DIR)).write_pdf()
