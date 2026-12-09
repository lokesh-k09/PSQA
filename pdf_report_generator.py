from pathlib import Path
from io import BytesIO
from xml.sax.saxutils import escape
import os

import pymupdf
import reportlab

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT

from reportlab.platypus import (
    SimpleDocTemplate,
    Table,
    TableStyle,
    Paragraph,
    Spacer,
    PageBreak
)

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from report_generator import (
    HEADERS,
    report_metadata,
    measurement_values,
    ordered_records,
    overall_result,
    result_color
)


# ==================================================
# PAGE SETTINGS
# ==================================================

PAGE_WIDTH = 612
PAGE_HEIGHT = 792

PAGE_RECT = pymupdf.Rect(
    0, 0, PAGE_WIDTH, PAGE_HEIGHT
)


# ==================================================
# CROSS-PLATFORM FONT CONFIGURATION
# ==================================================

FONT = "Helvetica"
BOLD_FONT = "Helvetica-Bold"

windows_fonts = (
    Path(os.environ.get("WINDIR", r"C:\Windows"))
    / "Fonts"
)

mac_fonts = Path(
    "/System/Library/Fonts/Supplemental"
)

bundled_fonts = (
    Path(reportlab.__file__).resolve().parent
    / "fonts"
)

font_candidates = [
    (
        windows_fonts / "arial.ttf",
        windows_fonts / "arialbd.ttf"
    ),
    (
        mac_fonts / "Arial.ttf",
        mac_fonts / "Arial Bold.ttf"
    ),
    (
        bundled_fonts / "Vera.ttf",
        bundled_fonts / "VeraBd.ttf"
    )
]

for normal, bold in font_candidates:

    if normal.exists() and bold.exists():

        try:

            pdfmetrics.registerFont(
                TTFont("PSQAFont", str(normal))
            )

            pdfmetrics.registerFont(
                TTFont("PSQABold", str(bold))
            )

            FONT = "PSQAFont"
            BOLD_FONT = "PSQABold"

            break

        except Exception:

            continue


# ==================================================
# TEXT STYLES
# ==================================================

NORMAL_STYLE = ParagraphStyle(
    "Normal",
    fontName=FONT,
    fontSize=9,
    leading=12,
    alignment=TA_LEFT
)

CENTER_STYLE = ParagraphStyle(
    "Centered",
    parent=NORMAL_STYLE,
    alignment=TA_CENTER
)

BOLD_STYLE = ParagraphStyle(
    "Bold",
    parent=NORMAL_STYLE,
    fontName=BOLD_FONT
)

HEADER_STYLE = ParagraphStyle(
    "Header",
    parent=CENTER_STYLE,
    fontName=BOLD_FONT,
    fontSize=8,
    leading=10
)

TITLE_STYLE = ParagraphStyle(
    "Title",
    fontName=BOLD_FONT,
    fontSize=16,
    leading=21,
    alignment=TA_CENTER
)


def paragraph(value, style=NORMAL_STYLE):

    value = "" if value is None else str(value)

    return Paragraph(
        escape(value).replace("\n", "<br/>"),
        style
    )


def hex_color(value):

    return colors.HexColor("#" + value)


# ==================================================
# GENERATE PORTRAIT SUMMARY
# ==================================================

def create_summary_pdf(groups):

    buffer = BytesIO()

    story = []

    for group_index, records in enumerate(
        groups.values()
    ):

        if group_index > 0:

            story.append(PageBreak())

        story.append(
            paragraph(
                "Patient-Specific Quality Assurance",
                TITLE_STYLE
            )
        )

        story.append(Spacer(1, 16))

        # Administrative information

        metadata = [
            [
                paragraph(label, BOLD_STYLE),
                paragraph(value)
            ]
            for label, value in report_metadata(records)
        ]

        metadata_table = Table(
            metadata,
            colWidths=[108, 430]
        )

        metadata_table.setStyle(
            TableStyle([
                (
                    "VALIGN",
                    (0, 0),
                    (-1, -1),
                    "MIDDLE"
                ),
                (
                    "TOPPADDING",
                    (0, 0),
                    (-1, -1),
                    5
                ),
                (
                    "BOTTOMPADDING",
                    (0, 0),
                    (-1, -1),
                    5
                ),
                (
                    "BACKGROUND",
                    (1, 5),
                    (1, 5),
                    hex_color(
                        result_color(
                            overall_result(records)
                        )
                    )
                )
            ])
        )

        story.append(metadata_table)
        story.append(Spacer(1, 15))

        # Measurement table

        data = [[
            paragraph(header, HEADER_STYLE)
            for header in HEADERS
        ]]

        commands = [
            (
                "BACKGROUND",
                (0, 0),
                (-1, 0),
                colors.HexColor("#D9E1F2")
            ),
            (
                "GRID",
                (0, 0),
                (-1, -1),
                0.5,
                colors.HexColor("#808080")
            ),
            (
                "VALIGN",
                (0, 0),
                (-1, -1),
                "MIDDLE"
            ),
            (
                "TOPPADDING",
                (0, 0),
                (-1, -1),
                5
            ),
            (
                "BOTTOMPADDING",
                (0, 0),
                (-1, -1),
                5
            ),
            (
                "LEFTPADDING",
                (0, 0),
                (-1, -1),
                3
            ),
            (
                "RIGHTPADDING",
                (0, 0),
                (-1, -1),
                3
            )
        ]

        for record in ordered_records(records):

            values = measurement_values(record)

            values[3] = f"{values[3]:.2f}%"
            values[4] = f"{values[4]:.3f}"
            values[5] = f"{values[5]:.3f}"
            values[6] = f"{values[6]:.2f}%"

            row_number = len(data)

            data.append([
                paragraph(value, CENTER_STYLE)
                for value in values
            ])

            commands.append((
                "BACKGROUND",
                (3, row_number),
                (3, row_number),
                hex_color(
                    result_color(
                        record["Gamma Result"]
                    )
                )
            ))

            commands.append((
                "BACKGROUND",
                (6, row_number),
                (6, row_number),
                hex_color(
                    result_color(
                        record["Point DD Result"]
                    )
                )
            ))

        measurement_table = Table(
            data,
            colWidths=[
                45, 83, 77, 85, 66, 95, 87
            ],
            repeatRows=1
        )

        measurement_table.setStyle(
            TableStyle(commands)
        )

        story.append(measurement_table)

    document = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=30,
        leftMargin=30,
        topMargin=35,
        bottomMargin=35,
        title="PSQA Summary Report"
    )

    document.build(story)

    return buffer.getvalue()


# ==================================================
# PORTRAIT PAGE NORMALIZATION
# ==================================================

def is_letter_portrait(page):

    return (
        page.rotation == 0
        and abs(page.rect.width - PAGE_WIDTH) < 0.01
        and abs(page.rect.height - PAGE_HEIGHT) < 0.01
        and abs(page.mediabox.width - PAGE_WIDTH) < 0.01
        and abs(page.mediabox.height - PAGE_HEIGHT) < 0.01
    )


def append_original_pdf(combined, source_path):

    with pymupdf.open(source_path) as source:

        if source.needs_pass:

            raise RuntimeError(
                "A source PDF is password protected."
            )

        source_pages = len(source)

        # Preserve already correctly sized original pages.

        if all(
            is_letter_portrait(page)
            for page in source
        ):

            combined.insert_pdf(source)

            return source_pages

        # Resize other documents proportionally.

        for page_number, source_page in enumerate(source):

            target_page = combined.new_page(
                width=PAGE_WIDTH,
                height=PAGE_HEIGHT
            )

            # Preserve the visible appearance of annotations
            # and form fields by rendering these pages.

            has_annotations = (
                source_page.first_annot is not None
                or source_page.first_widget is not None
            )

            if has_annotations:

                pixmap = source_page.get_pixmap(
                    dpi=300,
                    alpha=False,
                    annots=True
                )

                target_page.insert_image(
                    PAGE_RECT,
                    pixmap=pixmap,
                    keep_proportion=True
                )

            elif source_page.get_contents():

                # Preserve vector content and searchable text
                # where possible.

                target_page.show_pdf_page(
                    PAGE_RECT,
                    source,
                    page_number,
                    keep_proportion=True
                )

            # Truly blank source pages remain blank.

        return source_pages


# ==================================================
# CREATE FINAL COMBINED PDF
# ==================================================

def write_combined_pdf(groups, output_path):

    summary_bytes = create_summary_pdf(groups)

    expected_pages = 0

    with pymupdf.open() as combined:

        # Add all summary pages first.

        with pymupdf.open(
            stream=summary_bytes,
            filetype="pdf"
        ) as summary:

            expected_pages += len(summary)

            combined.insert_pdf(summary)

        # Append original PDFs in the same order
        # as the measurement table.

        for records in groups.values():

            for record in ordered_records(records):

                source_path = Path(
                    record["Source Path"]
                )

                if not source_path.is_file():

                    raise RuntimeError(
                        "An original PDF is missing."
                    )

                expected_pages += append_original_pdf(
                    combined,
                    source_path
                )

        combined.save(
            str(output_path),
            garbage=3,
            deflate=True
        )

    # Verify the complete PDF.

    with pymupdf.open(output_path) as check:

        if len(check) != expected_pages:

            raise RuntimeError(
                "Combined PDF page count mismatch."
            )

        for page in check:

            if (
                abs(page.rect.width - PAGE_WIDTH) > 0.01
                or abs(page.rect.height - PAGE_HEIGHT) > 0.01
            ):

                raise RuntimeError(
                    "Combined PDF page size mismatch."
                )

    return output_path