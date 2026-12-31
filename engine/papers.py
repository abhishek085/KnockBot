"""PDFs: makes them from Markdown, reads their text, and turns pages into pictures so nothing inside one runs."""
import io
import re
import threading
from pathlib import Path

import pypdfium2
from fpdf import FPDF
from fpdf.enums import XPos, YPos

FONTS = Path("/usr/share/fonts/truetype/dejavu")  # in the container; elsewhere only Western letters print
one_at_a_time = threading.Lock()  # the PDF reader can't do two things at once
MOST_PAGES = 200


def make_pdf(markdown):
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, 20)
    pdf.set_margins(20, 20)
    if (FONTS / "DejaVuSans.ttf").is_file():
        for style, name in (("", "DejaVuSans"), ("B", "DejaVuSans-Bold"), ("I", "DejaVuSans"), ("BI", "DejaVuSans-Bold")):
            pdf.add_font("body", style, FONTS / f"{name}.ttf")
        family, clean = "body", lambda t: t
    else:
        family, clean = "helvetica", lambda t: t.replace("•", "\xb7").encode("latin-1", "replace").decode("latin-1")
    pdf.add_page()

    def say(text, size=11, style="", indent=0, after=2):
        pdf.set_font(family, style, size)
        pdf.set_x(20 + indent)
        pdf.multi_cell(0, size * 0.52, clean(text), markdown=True, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(after)

    rows = []
    for line in markdown.replace("\r", "").split("\n") + [""]:
        if re.match(r"^\s*\|.*\|\s*$", line):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                rows.append(cells)
            continue
        if rows:
            pdf.set_font(family, "", 10)
            wide = max(map(len, rows))
            with pdf.table(markdown=True, line_height=6) as table:
                for cells in rows:
                    row = table.row()
                    for c in cells + [""] * (wide - len(cells)):
                        row.cell(clean(c))
            pdf.ln(4)
            rows = []
        if head := re.match(r"^(#{1,6})\s+(.*)", line):
            say(head[2].replace("**", ""), {1: 20, 2: 15, 3: 12.5}.get(len(head[1]), 11), "B", after=3)
        elif item := re.match(r"^(\s*)([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?(.*)", line):
            box = item[3] and (item[3][1] == " ", family == "body")
            mark = {(True, True): "☐", (False, True): "☑", (True, False): "[  ]", (False, False): "[x]"}[box] if box else "•" if item[2] in "-*+" else item[2]
            say(f"{mark}  {item[4]}", indent=4 + min(len(item[1]), 8) * 2, after=1)
        elif re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", line):
            pdf.line(20, pdf.get_y() + 1, 190, pdf.get_y() + 1)
            pdf.ln(5)
        elif line.strip():
            say(line.strip())
        else:
            pdf.ln(1.5)
    return bytes(pdf.output())


def _open(path):
    try:
        return pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError as e:
        raise ValueError("This PDF can't be opened. It may be damaged or locked with a password.") from e


def page_count(path):
    with one_at_a_time:
        pdf = _open(path)
        try:
            return len(pdf)
        finally:
            pdf.close()


def pdf_text(path):
    with one_at_a_time:
        pdf = _open(path)
        try:
            pages = [pdf[i].get_textpage().get_text_range() for i in range(min(len(pdf), MOST_PAGES))]
        finally:
            pdf.close()
    if not "".join(pages).strip():
        return "[This PDF has no text in it. It's probably a scan.]"
    return "\n\n".join(f"[Page {i}]\n{t.strip()}" for i, t in enumerate(pages, 1))


def page_picture(path, number, width=1100):
    with one_at_a_time:
        pdf = _open(path)
        try:
            if not 0 <= number < len(pdf):
                raise ValueError("There is no such page.")
            page = pdf[number]
            image = page.render(scale=min(width / max(page.get_width(), 1), 4000 / max(page.get_height(), 1))).to_pil()
        finally:
            pdf.close()
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
