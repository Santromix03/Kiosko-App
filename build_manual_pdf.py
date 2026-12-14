# -*- coding: utf-8 -*-
"""Genera MANUAL.pdf a partir de MANUAL.md con Edge en modo headless.

Requiere: pip install markdown pymupdf
"""
import base64
import html
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "MANUAL.md"
OUTPUT = ROOT / "MANUAL.pdf"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

text = SOURCE.read_text(encoding="utf-8")
lines = text.splitlines()

# ---------- portada: título y tabla de datos ----------
title = "Manual del sistema"
subtitle = "Kiosko · pedidos, tickets e impresora"

meta_start = next(i for i, ln in enumerate(lines) if ln.strip() == "| Dato | Valor |")
meta_rows = []
i = meta_start + 2
while i < len(lines) and lines[i].startswith("|"):
    cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
    if len(cells) == 2:
        meta_rows.append(cells)
    i += 1

# la versión se lee de la tabla del manual para no quedar desincronizada
version = next(
    (value for key, value in meta_rows if key.lower().startswith("versión")),
    "",
).strip("* ")
version_label = f"v{version}" if version else ""

# quita el H1, el subtítulo y la tabla de metadatos del cuerpo
body_lines = []
skip_until = i
for idx, ln in enumerate(lines):
    if idx == 0 and ln.startswith("# "):
        continue
    if idx == 1 and ln.strip() == "":
        continue
    if ln.startswith("**Sistema de autoservicio"):
        continue
    if meta_start <= idx < skip_until:
        continue
    body_lines.append(ln)

# ---------- tareas y encabezados con ancla ----------
def slug(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^\w\s\-áéíóúüñ]", "", value, flags=re.UNICODE)
    value = value.replace("_", "-")
    return re.sub(r"\s+", "-", value)

processed = []
inside_code = False
for ln in body_lines:
    if ln.strip().startswith("```"):
        inside_code = not inside_code
        processed.append(ln)
        continue
    if not inside_code:
        ln = ln.replace("- [ ] ", "- ☐ ").replace("- [x] ", "- ☑ ")
        if ln.startswith("## "):
            name = ln[3:].strip()
            ln = f"## {name} {{: #{slug(name)} }}"
    processed.append(ln)

body_md = "\n".join(processed)
body_html = markdown.markdown(
    body_md,
    extensions=["extra", "sane_lists"],
    output_format="html5",
)

# ---------- estilos ----------
font_regular = (ROOT / "assets" / "fonts" / "Poppins-Regular.ttf").as_uri()
font_bold = (ROOT / "assets" / "fonts" / "Poppins-Bold.ttf").as_uri()
logo = base64.b64encode((ROOT / "assets" / "logo.png").read_bytes()).decode("ascii")

def clean_cover_value(value: str) -> str:
    value = re.sub(r"\*\*(.+?)\*\*", r"\1", value)
    value = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value)
    return value.strip()


cover_rows = "\n".join(
    f"<tr><th>{html.escape(label)}</th><td>{html.escape(clean_cover_value(value))}</td></tr>"
    for label, value in meta_rows
)

css = f"""
@font-face {{
  font-family: 'Poppins';
  src: url('{font_regular}');
  font-weight: 400;
}}
@font-face {{
  font-family: 'Poppins';
  src: url('{font_bold}');
  font-weight: 700;
}}
@page {{
  size: A4;
  margin: 18mm 16mm 20mm 16mm;
}}
@page :first {{
  margin: 0;
}}
* {{ box-sizing: border-box; }}
html {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
body {{
  margin: 0;
  font-family: 'Poppins', 'Segoe UI', sans-serif;
  font-size: 10.2pt;
  line-height: 1.5;
  color: #2B2B2B;
}}
a {{ color: #B0171C; text-decoration: none; }}
p {{ margin: 0 0 8pt; orphans: 3; widows: 3; }}
strong {{ color: #1F1F1F; }}
ul, ol {{ margin: 0 0 9pt 18pt; padding: 0; }}
li {{ margin: 0 0 3pt; }}
li::marker {{ color: #C21A1F; }}
hr {{ border: none; border-top: 1px solid #E8C9CB; margin: 14pt 0; }}

h1, h2, h3, h4 {{
  font-weight: 700;
  color: #A41419;
  page-break-after: avoid;
  break-after: avoid;
}}
h2 {{
  font-size: 17pt;
  line-height: 1.2;
  margin: 20pt 0 9pt;
  padding-bottom: 4pt;
  border-bottom: 2px solid #E8C9CB;
}}
h2[id^="1-"] {{
  page-break-before: always;
  break-before: page;
}}
h3 {{
  font-size: 12.5pt;
  margin: 14pt 0 5pt;
  color: #7E0F13;
}}
h4 {{ font-size: 11pt; margin: 10pt 0 4pt; }}

table {{
  width: 100%;
  border-collapse: collapse;
  margin: 6pt 0 12pt;
  font-size: 8.9pt;
  line-height: 1.4;
}}
thead {{ display: table-header-group; }}
tr {{ page-break-inside: avoid; break-inside: avoid; }}
th, td {{
  border: 1px solid #E8C9CB;
  padding: 5pt 6pt;
  text-align: left;
  vertical-align: top;
}}
th {{ background: #F7E7E8; color: #7E0F13; font-weight: 700; }}
thead th {{ background: #C21A1F; color: #FFFFFF; }}
tbody tr:nth-child(even) td {{ background: #FCF8F8; }}

code {{
  font-family: 'Cascadia Mono', 'Consolas', monospace;
  font-size: 8.8pt;
  background: #F4EEEE;
  color: #7E0F13;
  padding: 1pt 3pt;
  border-radius: 3pt;
}}
pre {{
  background: #F7F2F1;
  border-left: 4px solid #C21A1F;
  border-radius: 4pt;
  padding: 8pt 10pt;
  margin: 7pt 0 11pt;
  white-space: pre-wrap;
  word-wrap: break-word;
  page-break-inside: avoid;
  break-inside: avoid;
  line-height: 1.42;
}}
pre code {{
  background: transparent;
  color: #2B2B2B;
  padding: 0;
  font-size: 8.5pt;
}}
blockquote {{
  margin: 8pt 0 11pt;
  padding: 8pt 11pt;
  border-left: 4px solid #C21A1F;
  background: #FCF4F4;
  color: #5A3436;
}}
blockquote p:last-child {{ margin-bottom: 0; }}
img {{ max-width: 100%; }}

/* ---------- portada ---------- */
.cover {{
  position: relative;
  height: 297mm;
  page-break-after: always;
  break-after: page;
  padding: 26mm 22mm 20mm;
  background: #FFFFFF;
  overflow: hidden;
}}
.cover::before {{
  content: '';
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 13mm;
  background: #C21A1F;
}}
.cover .logo {{
  width: 42mm;
  max-height: 42mm;
  object-fit: contain;
  display: block;
  margin-bottom: 20mm;
}}
.cover .kicker {{
  font-size: 10pt;
  font-weight: 700;
  letter-spacing: 2.4pt;
  color: #C21A1F;
  text-transform: uppercase;
  margin-bottom: 5mm;
}}
.cover h1 {{
  font-size: 38pt;
  line-height: 1.05;
  color: #2B2B2B;
  margin: 0 0 5mm;
}}
.cover .sub {{
  font-size: 14pt;
  color: #6B6B6B;
  margin: 0 0 16mm;
}}
.cover .rule {{
  width: 34mm;
  height: 2.2mm;
  background: #C21A1F;
  margin-bottom: 14mm;
}}
.cover table {{
  width: 150mm;
  max-width: 100%;
  table-layout: fixed;
  font-size: 9.2pt;
  margin: 0;
}}
.cover table th {{
  width: 41mm;
  background: transparent;
  color: #8A8A8A;
  font-weight: 400;
  border: none;
  border-bottom: 1px solid #EFE0E1;
  padding: 4pt 6pt 4pt 0;
}}
.cover table td {{
  border: none;
  border-bottom: 1px solid #EFE0E1;
  color: #2B2B2B;
  font-weight: 700;
  padding: 4pt 0;
  overflow-wrap: anywhere;
  word-break: break-word;
}}
.cover .foot {{
  position: absolute;
  left: 22mm;
  bottom: 18mm;
  font-size: 8.6pt;
  color: #9A9A9A;
}}
"""

cover = f"""
<section class="cover">
  <img class="logo" src="data:image/png;base64,{logo}" alt="Kiosko">
  <div class="kicker">Sistema de autoservicio</div>
  <h1>Manual del<br>sistema</h1>
  <p class="sub">{html.escape(subtitle)}</p>
  <div class="rule"></div>
  <table>{cover_rows}</table>
  <div class="foot">Manual del sistema · Kiosko {version_label}</div>
</section>
"""

doc = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>Manual del sistema · Kiosko</title>
<style>{css}</style>
</head>
<body>
{cover}
<main>
{body_html}
</main>
</body>
</html>
"""

html_path = Path(tempfile.gettempdir()) / "kiosko_manual.html"
html_path.write_text(doc, encoding="utf-8")

if not EDGE.exists():
    raise SystemExit("No encontré Microsoft Edge para generar el PDF")

profile = Path(tempfile.gettempdir()) / "edge-kiosko-pdf-profile"
shutil.rmtree(profile, ignore_errors=True)

cmd = [
    str(EDGE),
    "--headless=new",
    "--disable-gpu",
    "--no-sandbox",
    "--no-pdf-header-footer",
    "--run-all-compositor-stages-before-draw",
    "--virtual-time-budget=15000",
    f"--user-data-dir={profile}",
    f"--print-to-pdf={OUTPUT}",
    html_path.as_uri(),
]
print("Generando PDF…")
result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
if result.returncode != 0 or not OUTPUT.exists():
    print(result.stdout)
    print(result.stderr)
    raise SystemExit("No se pudo generar el PDF")

print("PDF:", OUTPUT)
print("Tamaño:", round(OUTPUT.stat().st_size / 1024), "KB")
print("HTML temporal:", html_path)

# ---------- pie de página con numeración ----------
try:
    import pymupdf
except ImportError:
    pymupdf = None

if pymupdf is not None:
    tmp = OUTPUT.with_suffix(".tmp.pdf")
    doc = pymupdf.open(str(OUTPUT))
    doc.set_metadata({
        "title": "Manual del sistema · Kiosko",
        "author": "Santromix03",
        "subject": f"Manual de operación, instalación y mantenimiento · Kiosko {version_label}",
        "keywords": "Kiosko, manual, Raspberry Pi, Supabase, tickets, impresora",
        "creator": "Kiosko",
    })
    total = doc.page_count
    footer = f"Manual del sistema · Kiosko {version_label}"
    size = 7.6
    for index, page in enumerate(doc):
        if index == 0:
            continue
        width, height = page.rect.width, page.rect.height
        page.draw_line((45, height - 38), (width - 45, height - 38),
                       color=(0.91, 0.79, 0.80), width=0.6)
        page.insert_text((45, height - 25), footer, fontsize=size,
                         fontname="helv", color=(0.55, 0.55, 0.55))
        number = f"{index + 1} / {total}"
        number_width = pymupdf.get_text_length(number, fontname="helv", fontsize=size)
        page.insert_text((width - 45 - number_width, height - 25), number,
                         fontsize=size, fontname="helv", color=(0.55, 0.55, 0.55))
    doc.save(str(tmp), garbage=4, deflate=True)
    doc.close()
    tmp.replace(OUTPUT)
    print("Páginas:", total)
