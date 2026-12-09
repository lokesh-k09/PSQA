from pathlib import Path
from collections import defaultdict, Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
from tempfile import TemporaryDirectory
from copy import deepcopy

import hashlib
import logging
import os
import shutil
import sys

from openpyxl import Workbook
from openpyxl.styles import (
    Font, PatternFill, Alignment, Border, Side
)
from openpyxl.comments import Comment


BASE_DIR = Path(__file__).resolve().parent

GREEN = "C6EFCE"
RED = "FFC7CE"
GRAY = "D9E1F2"

HEADERS = [
    "Beam ID",
    "Field Name",
    "Plane",
    "3%/3mm Gamma [%]",
    "TPS [Gy]",
    "Measured Output [Gy]",
    "Point DD [%]"
]

EDITABLE_FIELDS = [
    "Date",
    "Institution",
    "Physicist",
    "Patient Name",
    "Beamset Name",
    "DICOM Filename",
    "Field Name",
    "SWO",
    "Gamma",
    "TPS",
    "Measured Output"
]

NUMERIC_FIELDS = [
    "SWO",
    "Gamma",
    "TPS",
    "Measured Output"
]

REQUIRED = [
    field for field in EDITABLE_FIELDS
    if field != "Date"
]

BORDER = Border(
    left=Side(style="thin", color="808080"),
    right=Side(style="thin", color="808080"),
    top=Side(style="thin", color="808080"),
    bottom=Side(style="thin", color="808080")
)


# ==================================================
# CROSS-PLATFORM OCR CONFIGURATION
# ==================================================

def find_tesseract():

    # BUNDLED TESSERACT

    if getattr(sys, "frozen", False):

        if sys.platform == "darwin":
            bundle = (
                Path(sys.executable).parent.parent
                / "Frameworks" / "Tesseract-OCR"
            )
        else:
            bundle = (
                Path(sys.executable).parent
                / "Tesseract-OCR"
            )

        executable = bundle / (
            "tesseract.exe"
            if os.name == "nt"
            else "tesseract"
        )

        if sys.platform == "darwin":
            language_data = (
                Path(sys.executable).parent.parent
                / "Resources" / "Tesseract-OCR" / "tessdata"
            )
        else:
            language_data = bundle / "tessdata"

        if not executable.is_file():

            raise RuntimeError(
                "Bundled OCR executable is missing."
            )

        if not (language_data / "eng.traineddata").is_file():

            raise RuntimeError(
                "Bundled OCR language data is missing."
            )

        os.environ["TESSDATA_PREFIX"] = str(
            language_data
        )

        return str(executable)


    executable = (
        "tesseract.exe"
        if os.name == "nt"
        else "tesseract"
    )

    candidates = [
        os.environ.get("TESSERACT_CMD"),
        shutil.which("tesseract")
    ]

    if getattr(sys, "frozen", False):

        candidates.append(
            Path(sys.executable).parent
            / "Tesseract-OCR" / executable
        )

        candidates.append(
            Path(getattr(sys, "_MEIPASS", BASE_DIR))
            / "Tesseract-OCR" / executable
        )

    if os.name == "nt":

        candidates.extend([
            Path(os.environ.get(
                "LOCALAPPDATA", ""
            )) / "Programs" / "Tesseract-OCR" / executable,

            Path(os.environ.get(
                "PROGRAMFILES", r"C:\Program Files"
            )) / "Tesseract-OCR" / executable,

            Path(os.environ.get(
                "PROGRAMFILES(X86)", r"C:\Program Files (x86)"
            )) / "Tesseract-OCR" / executable
        ])

    else:

        candidates.extend([
            Path("/opt/homebrew/bin/tesseract"),
            Path("/usr/local/bin/tesseract"),
            Path("/usr/bin/tesseract")
        ])

    for candidate in candidates:

        if candidate and Path(candidate).is_file():
            return str(candidate)

    raise RuntimeError(
        "Tesseract OCR was not found. "
        "Install Tesseract before processing PDFs."
    )


class EmptyDetectionFilter(logging.Filter):

    def filter(self, record):

        return (
            "The text detection result is empty"
            not in record.getMessage()
        )


def configure_ocr():

    import pytesseract

    executable = find_tesseract()

    # Import the existing extractor without changing
    # its recognition methods.

    from pdf_extractor import extract_pdf

    # Override the old machine-specific Tesseract path.

    pytesseract.pytesseract.tesseract_cmd = executable

    # Suppress only the known recoverable warning.

    logger = logging.getLogger("RapidOCR")

    if not any(
        isinstance(f, EmptyDetectionFilter)
        for f in logger.filters
    ):
        logger.addFilter(EmptyDetectionFilter())

    for handler in logger.handlers:

        if not any(
            isinstance(f, EmptyDetectionFilter)
            for f in handler.filters
        ):
            handler.addFilter(EmptyDetectionFilter())

    return extract_pdf


# ==================================================
# SOURCE FILE VERIFICATION
# ==================================================

def file_hash(path):

    digest = hashlib.sha256()

    with open(path, "rb") as stream:

        for chunk in iter(
            lambda: stream.read(1024 * 1024), b""
        ):
            digest.update(chunk)

    return digest.hexdigest()


def verify_sources(records):

    for record in records:

        source = Path(record["Source Path"])

        if not source.is_file():
            raise RuntimeError(
                f"Source PDF {record['PDF Number']} is missing."
            )

        if file_hash(source) != record["Source Hash"]:

            raise RuntimeError(
                f"Source PDF {record['PDF Number']} "
                "has changed since extraction. Process it again."
            )


# ==================================================
# NUMERICAL VALIDATION AND CALCULATIONS
# ==================================================

def to_decimal(value):

    if value is None:
        return None

    try:

        number = Decimal(
            str(value).strip().rstrip("%").strip()
        )

        if number.is_finite():
            return number

    except (InvalidOperation, ValueError):

        pass

    return None


def calculate_record(record):

    tps = to_decimal(record.get("TPS"))
    measured = to_decimal(record.get("Measured Output"))
    gamma = to_decimal(record.get("Gamma"))

    record["Point DD"] = None
    record["Point DD Result"] = "REVIEW"
    record["Gamma Result"] = "REVIEW"
    record["Result"] = "REVIEW"

    if (
        tps is not None
        and measured is not None
        and tps > 0
        and measured >= 0
    ):

        difference = (
            (measured - tps) / tps
        ) * 100

        record["Point DD"] = difference

        # Compare against the exact tolerance,
        # without rounding the displayed result.

        record["Point DD Result"] = (
            "PASS"
            if abs(measured - tps) * 100 <= 3 * tps
            else "FAIL"
        )

    if gamma is not None and 0 <= gamma <= 100:

        record["Gamma Result"] = (
            "PASS" if gamma >= 90 else "FAIL"
        )

    statuses = (
        record["Point DD Result"],
        record["Gamma Result"]
    )

    if "FAIL" in statuses:

        record["Result"] = "FAIL"

    elif statuses == ("PASS", "PASS"):

        record["Result"] = "PASS"

    return record


# ==================================================
# FIELD NAME RECONCILIATION
# ==================================================

def suggest_field_corrections(records):

    import re
    from pathlib import Path

    def normalize_field_name(value):
        if not value:
            return None

        text = str(value).strip().upper()

        # Remove unwanted characters but keep underscore
        text = re.sub(r"[^A-Z0-9_]+", "", text)

        # If there is an underscore suffix like RAO_1,
        # only normalize the main field part.
        if "_" in text:
            head, tail = text.split("_", 1)
            head = head.replace("0", "O")
            text = f"{head}_{tail}"
        else:
            text = text.replace("0", "O")

        return text

    def parse_from_dicom(filename):

        if not filename:
            return None, None

        text = str(filename).strip()

        text = (
            text.replace("’", "^")
                .replace("‘", "^")
                .replace("'", "^")
                .replace("`", "^")
        )

        text = Path(text).name
        text = re.sub(r"\.dcm$", "", text, flags=re.I)

        if "^" in text and "*" in text:
            parts = [
                p.strip()
                for p in re.split(r"[\^*]", text)
            ]

            if (
                len(parts) != 4
                or not all(parts)
                or not re.fullmatch(
                    r"sw[o0]?\d+(?:\.\d+)?",
                    parts[3],
                    re.I
                )
            ):
                return None, None

        elif "^" in text:
            parts = [p.strip() for p in text.split("^") if p.strip()]
        elif "*" in text:
            parts = [p.strip() for p in text.split("*") if p.strip()]
        else:
            parts = [p.strip() for p in re.split(r"[\^*]", text) if p.strip()]

        beamset = None
        field = None

        # Example:
        # Naso_PRO_R1A1^Naso_PRO_R1A1^LAO^sw01.o.dcm
        # parts[1] = beamset
        # parts[2] = field
        if len(parts) >= 2:
            beamset = parts[1]

        if len(parts) >= 3:
            field = normalize_field_name(parts[2])

        return beamset, field

    for record in records:

        dicom_beamset, dicom_field = parse_from_dicom(
            record.get("DICOM Filename")
        )

        current_field = normalize_field_name(
            record.get("Field Name")
        )

        if dicom_beamset:
            record["Beamset Name"] = dicom_beamset

        # Prefer DICOM-derived field if available
        if dicom_field:
            record["Field Name"] = dicom_field
        elif current_field:
            record["Field Name"] = current_field

        # Remove old fake correction warnings
        cleaned_issues = []
        for issue in record.get("Issues", []):
            text = str(issue).lower()
            if "field correction" in text:
                continue
            if "suggested field correction" in text:
                continue
            cleaned_issues.append(issue)

        record["Issues"] = cleaned_issues


# ==================================================
# PROCESS PDF FILES ONCE
# ==================================================

def initialize_worker():

    global worker_extractor

    # Prevent CPU oversubscription.

    os.environ["OMP_THREAD_LIMIT"] = "1"
    os.environ["OMP_NUM_THREADS"] = "1"

    # Initialize OCR only once per worker.

    worker_extractor = configure_ocr()


def process_single_report(index, path):

    import time

    started = time.perf_counter()

    path = Path(path)

    issues = []

    record = {
        field: None
        for field in EDITABLE_FIELDS
    }

    record["Date"] = ""

    source_digest = file_hash(path)

    try:

        extracted = worker_extractor(path)

        for field in EDITABLE_FIELDS:

            if field in extracted:
                record[field] = extracted[field]

        for field in extracted.get("_conflicts", []):

            issues.append(
                f"Conflicting extraction: {field}"
            )

    except Exception as exc:

        issues.append(
            f"Extraction error: {type(exc).__name__}"
        )

    for field in REQUIRED:

        value = record.get(field)

        if value is None or str(value).strip() == "":

            issues.append(
                f"Missing value: {field}"
            )

    record["Original Values"] = deepcopy({
        field: record.get(field)
        for field in EDITABLE_FIELDS
    })

    record["Source PDF"] = path.name
    record["Source Path"] = str(path.resolve())
    record["Source Hash"] = source_digest
    record["PDF Number"] = index

    record["Issues"] = issues
    record["Reviewed"] = False

    calculate_record(record)

    elapsed = time.perf_counter() - started

    return index, record, elapsed


def collect_records(
    pdf_folder,
    progress=None,
    cancel_event=None,
    record_ready=None
):

    import time
    import multiprocessing

    from concurrent.futures import (
        ProcessPoolExecutor,
        wait,
        FIRST_COMPLETED
    )

    started = time.perf_counter()

    pdf_folder = Path(pdf_folder)

    files = sorted(
        path for path in pdf_folder.iterdir()
        if path.is_file()
        and path.suffix.lower() == ".pdf"
    )

    if not files:
        raise RuntimeError("No reports found.")

    # Confirm the OCR installation before spawning.

    find_tesseract()

    cpu_count = os.cpu_count() or 2

    default_workers = min(
        4,
        max(1, cpu_count // 2)
    )

    requested = int(
        os.environ.get(
            "PSQA_WORKERS",
            default_workers
        )
    )

    workers = max(
        1,
        min(requested, 4, len(files), cpu_count)
    )

    print(f"Reports found: {len(files)}")
    print(f"Parallel workers: {workers}")

    results = {}

    pending = {}

    completed = 0

    jobs = iter(
        enumerate(files, start=1)
    )

    pool = ProcessPoolExecutor(
        max_workers=workers,
        mp_context=multiprocessing.get_context("spawn"),
        initializer=initialize_worker
    )

    def submit_next():

        try:

            index, path = next(jobs)

        except StopIteration:

            return False

        future = pool.submit(
            process_single_report,
            index,
            path
        )

        pending[future] = index

        return True

    try:

        # Keep only the required number of jobs active.

        for _ in range(workers):
            submit_next()

        while pending:

            if cancel_event and cancel_event.is_set():

                raise InterruptedError(
                    "Processing cancelled."
                )

            finished, _ = wait(
                tuple(pending),
                timeout=0.2,
                return_when=FIRST_COMPLETED
            )

            for future in finished:

                pending.pop(future)

                index, record, elapsed = future.result()

                results[index] = record

                completed += 1

                if record_ready:
                    record_ready(record)

                status = (
                    "Review required"
                    if record["Issues"]
                    else "Extraction successful"
                )

                print(
                    f"Report {index}: "
                    f"{status} ({elapsed:.1f}s)"
                )

                if progress:

                    progress(
                        completed,
                        len(files)
                    )

                if cancel_event and cancel_event.is_set():

                    raise InterruptedError(
                        "Processing cancelled."
                    )

                submit_next()

    finally:

        for future in pending:
            future.cancel()

        pool.shutdown(
            wait=True,
            cancel_futures=True
        )

    # Preserve the original report ordering.

    records = [
        results[index]
        for index in sorted(results)
    ]

    suggest_field_corrections(records)

    elapsed = time.perf_counter() - started

    print("=" * 65)
    print(f"Total reports: {len(records)}")
    print(f"Total processing time: {elapsed:.2f} seconds")
    print("=" * 65)

    return records


# ==================================================
# VALIDATE EDITED RECORDS
# ==================================================

def validate_records(records):

    # SWO beamset fallback
    import re

    for record in records:
        beamset = str(record.get("Beamset Name") or "").strip()
        filename = str(record.get("DICOM Filename") or "").strip()

        if re.fullmatch(r"sw[o0]?\d+(?:\.\d+)?", beamset, re.I):

            parts = re.split(r"[\^*\u2019\u2018'`\u02c6]", filename)
            parts = [part.strip() for part in parts]

            if len(parts) == 4:

                candidate = parts[1]
                field = parts[2]
                swo = re.sub(r"\.dcm$", "", parts[3], flags=re.I)

                if (
                    candidate
                    and parts[0] == candidate
                    and field == str(record.get("Field Name") or "").strip()
                    and swo.casefold() == beamset.casefold()
                    and not re.fullmatch(
                        r"sw[o0]?\d+(?:\.\d+)?", candidate, re.I
                    )
                ):
                    record["Beamset Name"] = candidate

    errors = []
    groups = defaultdict(list)

    if not records:

        return {}, ["No records available."]

    for record in records:

        record["Beam ID"] = None
        record["Plane"] = "Unclassified"
        record["Problems"] = []

        problems = record["Problems"]

        for field in EDITABLE_FIELDS:

            if field not in NUMERIC_FIELDS:

                value = record.get(field)

                record[field] = (
                    "" if value is None
                    else str(value).strip()
                )

        for field in REQUIRED:

            value = record.get(field)

            if value is None or str(value).strip() == "":
                problems.append(f"Missing {field}")

        for field in NUMERIC_FIELDS:

            value = to_decimal(record.get(field))

            if value is None:

                problems.append(f"Invalid {field}")

            else:

                record[field] = value

        patient = record.get("Patient Name", "")

        if patient and "," not in patient:

            problems.append(
                "Patient Name must include a comma"
            )

        filename = record.get("DICOM Filename", "")

        if filename and not filename.lower().endswith(".dcm"):

            problems.append(
                "Invalid DICOM filename extension"
            )

        tps = to_decimal(record.get("TPS"))
        measured = to_decimal(record.get("Measured Output"))
        gamma = to_decimal(record.get("Gamma"))

        if tps is not None and tps <= 0:
            problems.append("TPS must be greater than zero")

        if measured is not None and measured < 0:
            problems.append("Measured Output cannot be negative")

        if gamma is not None and not 0 <= gamma <= 100:
            problems.append("Gamma must be between 0 and 100")

        calculate_record(record)

        for problem in dict.fromkeys(problems):

            errors.append(
                f"PDF {record['PDF Number']}: {problem}"
            )

        if (
            record.get("Patient Name")
            and record.get("Beamset Name")
        ):

            key = (
                record["Patient Name"],
                record["Beamset Name"]
            )

            groups[key].append(record)

    # Validate each patient/beamset separately.

    for group_id, items in enumerate(
        groups.values(), start=1
    ):

        for field in [
            "Date",
            "Institution",
            "Physicist"
        ]:

            if len({r[field] for r in items}) != 1:

                errors.append(
                    f"Report {group_id}: inconsistent {field}"
                )

                for record in items:

                    record["Problems"].append(
                        f"Inconsistent {field}"
                    )

        beams = defaultdict(list)

        for record in items:

            if record.get("Field Name"):

                beams[record["Field Name"]].append(
                    record
                )

        for beam_id, beam_records in enumerate(
            beams.values(), start=1
        ):

            swo_values = [
                to_decimal(r.get("SWO"))
                for r in beam_records
            ]

            valid_planes = (
                len(beam_records) in (2, 3)
                and None not in swo_values
                and len(set(swo_values)) == len(beam_records)
            )

            for record in beam_records:

                record["Beam ID"] = beam_id

            if not valid_planes:

                errors.append(
                    f"Report {group_id}, Beam {beam_id}: "
                    "requires two or three distinct SWO measurements"
                )

                for record in beam_records:

                    record["Problems"].append(
                        "Incomplete or duplicate planes"
                    )

                continue

            ordered = sorted(
                beam_records,
                key=lambda r: to_decimal(r["SWO"])
            )

            if len(ordered) == 2:
                plane_names = ["Proximal", "Distal"]
            else:
                plane_names = ["Proximal", "Middle", "Distal"]

            for record, plane in zip(
                ordered,
                plane_names
            ):

                record["Plane"] = plane

    if sum(map(len, groups.values())) != len(records):

        errors.append(
            "One or more measurements could not be grouped."
        )

    return dict(groups), errors


# ==================================================
# SHARED REPORT INFORMATION
# ==================================================

def ordered_records(records):

    plane_order = {
        "Proximal": 0,
        "Middle": 1,
        "Distal": 2
    }

    return sorted(
        records,
        key=lambda r: (
            r["Beam ID"],
            plane_order[r["Plane"]]
        )
    )


def overall_result(records):

    if any(
        r["Result"] == "FAIL"
        for r in records
    ):
        return "Fail"

    if all(
        r["Result"] == "PASS"
        for r in records
    ):
        return "Pass"

    return "Review"


def report_metadata(records):

    first = records[0]

    return [
        ("Date", first.get("Date", "")),
        ("Institution", first["Institution"]),
        ("Physicist", first["Physicist"]),
        ("Patient Name", first["Patient Name"]),
        ("Beamset Name", first["Beamset Name"]),
        ("Result", overall_result(records))
    ]


def measurement_values(record):

    return [
        record["Beam ID"],
        record["Field Name"],
        record["Plane"],
        float(record["Gamma"]),
        float(record["TPS"]),
        float(record["Measured Output"]),
        float(record["Point DD"])
    ]


def result_color(result):

    return GREEN if result.upper() == "PASS" else RED


def solid_fill(color):

    return PatternFill("solid", fgColor=color)


def write_text(cell, value):

    cell.value = "" if value is None else str(value)
    cell.data_type = "s"


# ==================================================
# CLEAN APPROVED EXCEL EXPORT
# ==================================================

def write_excel(groups, output_path):

    wb = Workbook()
    wb.remove(wb.active)

    try:

        for group_id, records in enumerate(
            groups.values(), start=1
        ):

            ws = wb.create_sheet(
                f"PSQA_{group_id}"
            )

            ws.sheet_view.showGridLines = False

            # Administrative information

            for row, (label, value) in enumerate(
                report_metadata(records), start=1
            ):

                ws.cell(row, 1, label).font = Font(
                    bold=True,
                    size=10
                )

                ws.merge_cells(
                    start_row=row,
                    start_column=2,
                    end_row=row,
                    end_column=7
                )

                cell = ws.cell(row, 2)

                write_text(cell, value)

                cell.alignment = Alignment(
                    vertical="center",
                    wrap_text=True
                )

                ws.row_dimensions[row].height = 23

            ws["B6"].fill = solid_fill(
                result_color(overall_result(records))
            )

            ws["B6"].font = Font(bold=True)

            # Measurement table headers

            for col, header in enumerate(
                HEADERS, start=1
            ):

                cell = ws.cell(8, col, header)

                cell.font = Font(
                    bold=True,
                    size=10
                )

                cell.fill = solid_fill(GRAY)
                cell.border = BORDER

                cell.alignment = Alignment(
                    horizontal="center",
                    vertical="center",
                    wrap_text=True
                )

            ws.row_dimensions[8].height = 35

            # Measurement values

            row = 9

            for record in ordered_records(records):

                values = measurement_values(record)

                for col, value in enumerate(
                    values, start=1
                ):

                    cell = ws.cell(row, col)

                    if isinstance(value, str):
                        write_text(cell, value)
                    else:
                        cell.value = value

                    cell.border = BORDER

                    cell.font = Font(size=10)

                    cell.alignment = Alignment(
                        horizontal="center",
                        vertical="center",
                        wrap_text=True
                    )

                ws.cell(row, 4).number_format = '0.00"%"'
                ws.cell(row, 5).number_format = "0.000"
                ws.cell(row, 6).number_format = "0.000"
                ws.cell(row, 7).number_format = '0.00"%"'

                ws.cell(row, 4).fill = solid_fill(
                    result_color(record["Gamma Result"])
                )

                ws.cell(row, 7).fill = solid_fill(
                    result_color(record["Point DD Result"])
                )

                # Keep source tracking without visible warnings.

                ws.cell(row, 1).comment = Comment(
                    f"Source PDF: {record['Source PDF']}\n"
                    f"SWO: {record['SWO']}",
                    "PSQA Automation"
                )

                ws.row_dimensions[row].height = 23

                row += 1

            widths = {
                "A": 17,
                "B": 19,
                "C": 16,
                "D": 18,
                "E": 12,
                "F": 20,
                "G": 15
            }

            for col, width in widths.items():

                ws.column_dimensions[col].width = width

            ws.freeze_panes = "A9"

            ws.page_setup.orientation = "portrait"
            ws.page_setup.paperSize = ws.PAPERSIZE_LETTER

            ws.sheet_properties.pageSetUpPr.fitToPage = True

            ws.page_setup.fitToWidth = 1
            ws.page_setup.fitToHeight = 0

            ws.print_options.horizontalCentered = True

            ws.print_title_rows = "8:8"

            ws.page_margins.left = 0.25
            ws.page_margins.right = 0.25
            ws.page_margins.top = 0.35
            ws.page_margins.bottom = 0.35

            ws.print_area = f"A1:G{row - 1}"

        wb.save(output_path)

    finally:

        wb.close()


# ==================================================
# LOCAL AUDIT FILE
# ==================================================



# ==================================================
# EXPORT APPROVED DATA
# ==================================================

def export_approved(
    records,
    approval,
    output_folder,
    mode="both",
    output_file=None
):

    if mode not in ("excel", "pdf", "both"):
        raise ValueError("Invalid export mode.")

    if not approval or not approval.get("Review Confirmed"):

        raise RuntimeError(
            "Validate all reports before exporting."
        )

    records = deepcopy(records)

    if any(
        r.get("Issues") and not r.get("Reviewed")
        for r in records
    ):

        raise RuntimeError(
            "Review the flagged reports before exporting."
        )

    groups, errors = validate_records(records)

    if errors:

        raise RuntimeError(
            "Validation failed. Export blocked."
        )

    verify_sources(records)

    output_folder = Path(output_folder)

    if output_file is not None:

        output_file = Path(output_file)

        if mode == "both":
            raise ValueError("Select one export format.")

        expected = ".xlsx" if mode == "excel" else ".pdf"

        if output_file.suffix.lower() != expected:
            raise ValueError("Incorrect file extension.")

        output_folder = output_file.parent

    output_folder.mkdir(
        parents=True,
        exist_ok=True
    )

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    files = []

    with TemporaryDirectory(
        prefix="psqa_",
        dir=output_folder
    ) as temporary:

        temp = Path(temporary)

        if mode in ("excel", "both"):

            destination = (
                output_file
                if output_file is not None
                else output_folder / f"PSQA_Spreadsheet_{timestamp}.xlsx"
            )

            staged = temp / destination.name

            write_excel(groups, staged)

            files.append((staged, destination))

        if mode in ("pdf", "both"):

            from pdf_report_generator import write_combined_pdf

            destination = (
                output_file
                if output_file is not None
                else output_folder / f"PSQA_Report_{timestamp}.pdf"
            )

            staged = temp / destination.name

            write_combined_pdf(groups, staged)

            files.append((staged, destination))

        verify_sources(records)

        output_files = []

        for staged, destination in files:

            staged.replace(destination)

            output_files.append(destination)

    return output_files

def run_processing_job(folder, connection):

    try:

        if os.name != "nt":
            os.setsid()

        def progress(current, total):
            connection.send(("progress", current, total))

        def record_ready(record):
            connection.send(("record", record))

        records = collect_records(
            pdf_folder=folder,
            progress=progress,
            record_ready=record_ready
        )

        connection.send(("processed", records))

    except Exception as exc:

        try:
            connection.send(("error", str(exc)))
        except (BrokenPipeError, OSError):
            pass

    finally:
        connection.close()

