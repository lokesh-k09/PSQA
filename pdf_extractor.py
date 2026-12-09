from pathlib import Path
from decimal import Decimal
import argparse
import re

import pymupdf
from PIL import Image

from pdf_extractor_legacy import (
    tesseract_ocr,
    embedded_image,
    extract_doses
)

BASE_DIR = Path(__file__).resolve().parent
PDF_FOLDER = BASE_DIR / "Test PDFs"

NUMBER = r"\d+(?:\.\d+)?"
SEP = r"\s*[\^*’'‘`ˆ]\s*"
TOKEN = r"[\w.()-]+"

FIELDS = [
    "Institution",
    "Physicist",
    "Patient Name",
    "DICOM Filename",
    "Beamset Name",
    "Field Name",
    "SWO",
    "Gamma",
    "TPS",
    "Measured Output",
    "Point DD"
]

ADMIN_LABELS = (
    r"Institution|Physicist|Patient\s*Name|"
    r"Patient\s*ID|Administrative\s*Data|"
    r"Data\s*Set\s*[AB]|Statistics"
)


# ==================================================
# COMMON FUNCTIONS
# ==================================================

def unique(values):

    values = {v for v in values if v is not None}

    return next(iter(values)) if len(values) == 1 else None


def clean_text(text):

    return (
        text.replace("\u00a0", " ")
            .replace("\u200b", "")
            .replace("\r", "\n")
    )


# ==================================================
# ADMINISTRATIVE DATA
# ==================================================

def extract_admin(text, label):

    pattern = rf"\b{label}\b[ \t]*:?[ \t]*([^\n]*)"

    candidates = []

    for match in re.finditer(pattern, text, re.I):

        value = match.group(1).strip()

        if not value:
            remaining = text[match.end():].splitlines()

            value = next(
                (line.strip() for line in remaining
                 if line.strip()),
                ""
            )

        value = re.split(
            rf"\b(?:{ADMIN_LABELS})\b",
            value,
            maxsplit=1,
            flags=re.I
        )[0]

        value = re.sub(r"\s+", " ", value).strip(" :")

        if not value:
            continue

        if label == r"Patient\s*Name" and "," not in value:
            continue

        candidates.append(value)

    return unique(candidates)


# ==================================================
# DICOM FILENAME
# ==================================================

def extract_dicom(text):

    pattern = (
        rf"({TOKEN}){SEP}"
        rf"({TOKEN}){SEP}"
        rf"({TOKEN}){SEP}"
        rf"({TOKEN})\.dcm\b"
    )

    candidates = []

    for start in re.finditer(
        r"\bData\s*Set\s*A\b",
        text,
        re.I
    ):

        section = text[start.end():]

        section = re.split(
            r"\bData\s*Set\s*B\b",
            section,
            maxsplit=1,
            flags=re.I
        )[0]

        end = re.search(r"\.dcm\b", section, re.I)

        if not end:
            continue

        section = section[:end.end()]

        # Isolate filename from the full DICOM path.
        # Handle filenames wrapped across multiple lines.

        filename_part = re.split(
            r"[/\\]",
            section
        )[-1]

        filename_part = re.sub(
            r"\s+",
            "",
            filename_part
        ).strip(":")

        match = re.fullmatch(
            pattern,
            filename_part,
            re.I
        )

        if not match:

            match = re.search(
                pattern,
                section,
                re.I
            )

        if not match:
            continue

        filename = match.group()
        beamset = match.group(2)
        field = match.group(3)
        suffix = match.group(4)

        swo_match = re.fullmatch(
            r"sw[oO]?(\d+(?:\.\d+)?)"
            r"(?:\.[A-Za-z0-9_-]+)*",
            suffix,
            re.I
        )

        swo = (
            Decimal(swo_match.group(1))
            if swo_match else None
        )

        candidates.append(
            (filename, beamset, field, swo)
        )

    result = unique(candidates)

    return result if result else (
        None, None, None, None
    )


# ==================================================
# SWO FALLBACK
# ==================================================

def extract_swo(text):

    matches = re.findall(
        rf"^\s*SWO\s*[:=]?\s*({NUMBER})"
        rf"\s*(?:mm|cm)?\s*$",
        text,
        re.I | re.M
    )

    return unique(Decimal(v) for v in matches)


# ==================================================
# GAMMA PASSING RATE
# ==================================================

def extract_gamma(text):

    # Require statistics or gamma context.
    # Avoid unrelated percentages elsewhere in reports.

    if not re.search(
        r"\b(?:Statistics|Gamma)\b",
        text,
        re.I
    ):
        return None

    label_pattern = (
        r"\b(?:"
        r"(?:Gamma\s+)?Pass(?:ing)?\s*Rate|"
        r"Passing\s*Percentage|"
        r"Points\s*Passed|"
        r"Pixels\s*Passed|"
        r"Passed(?:\s*(?:Points|Pixels))?|"
        r"Passing"
        r")\b"
    )

    candidates = []

    for match in re.finditer(label_pattern, text, re.I):

        remainder = text[match.end():]

        lines = remainder.splitlines()

        if not lines:
            continue

        segment = lines[0]

        # Support a value located below its label.

        if len(lines) > 1:

            following = lines[1].strip()

            if re.match(r"^[\d(]", following):
                segment += " " + following

        # Exclude the gamma criterion itself.

        segment = re.sub(
            r"\d+(?:\.\d+)?\s*%\s*/\s*"
            r"\d+(?:\.\d+)?\s*mm",
            "",
            segment,
            flags=re.I
        )

        segment = re.split(
            r"\b(?:Failed|Total|Maximum|Minimum|Mean)\b",
            segment,
            maxsplit=1,
            flags=re.I
        )[0]

        percentages = re.findall(
            rf"(?<![\d.])({NUMBER})\s*%",
            segment
        )

        # Support a percentage indicated in the row label.

        if not percentages and re.search(
            r"\[\s*%\s*\]|\(\s*%\s*\)",
            segment
        ):
            numbers = re.findall(NUMBER, segment)

            if len(numbers) == 1:
                percentages = numbers

        if len(percentages) == 1:

            value = Decimal(percentages[0])

            if 0 <= value <= 100:
                candidates.append(value)

    return unique(candidates)


# ==================================================
# NORMALIZATION VALUES FROM SEARCHABLE TEXT
# ==================================================

def extract_native_doses(text):

    pattern = (
        r"\bNormali?zation\s+Value\s*"
        r"A\s*:?\s*(\d+\.\d+)\s*Gy"
        r"\s*/?\s*"
        r"B\s*:?\s*(\d+\.\d+)\s*Gy"
    )

    candidates = []

    for a, b in re.findall(pattern, text, re.I):

        tps = Decimal(a)
        measured = Decimal(b)

        if tps > 0 and measured > 0:
            candidates.append((tps, measured))

    result = unique(candidates)

    return result if result else (None, None)


# ==================================================
# PARSE AVAILABLE TEXT
# ==================================================

def parse_text(text, include_doses=False):

    text = clean_text(text)

    filename, beamset, field, swo = extract_dicom(text)

    if swo is None:
        swo = extract_swo(text)

    record = {
        "Institution": extract_admin(text, "Institution"),
        "Physicist": extract_admin(text, "Physicist"),
        "Patient Name": extract_admin(text, r"Patient\s*Name"),
        "DICOM Filename": filename,
        "Beamset Name": beamset,
        "Field Name": field,
        "SWO": swo,
        "Gamma": extract_gamma(text)
    }

    if include_doses:

        tps, measured = extract_native_doses(text)

        record["TPS"] = tps
        record["Measured Output"] = measured

    return record


# ==================================================
# MAIN EXTRACTION
# ==================================================

def extract_pdf(pdf_path):

    record = {field: None for field in FIELDS}
    sources = {}
    conflicts = set()

    def merge(candidates, source):

        for key in record:

            if record[key] is not None or key in conflicts:
                continue

            values = {
                item.get(key)
                for item in candidates
                if item.get(key) is not None
            }

            if len(values) == 1:

                record[key] = next(iter(values))
                sources[key] = source

            elif len(values) > 1:

                conflicts.add(key)

    def missing():

        return [
            key for key in FIELDS
            if key != "Point DD"
            and record[key] is None
            and key not in conflicts
        ]

    with pymupdf.open(pdf_path) as doc:

        # ------------------------------------------
        # 1. SEARCHABLE TEXT FROM ALL PAGES
        # ------------------------------------------

        native_texts = [
            "\n".join(
                page.get_text("text", sort=sort)
                for page in doc
            )
            for sort in [False, True]
        ]

        merge(
            [
                parse_text(text, include_doses=True)
                for text in native_texts
                if text.strip()
            ],
            "Native PDF text"
        )

        # ------------------------------------------
        # 2. FULL-PAGE OCR WHEN REQUIRED
        # ------------------------------------------

        non_dose_missing = [
            key for key in missing()
            if key not in ["TPS", "Measured Output"]
        ]

        if non_dose_missing:

            texts = []

            for page in doc:

                pix = page.get_pixmap(
                    dpi=400,
                    alpha=False
                )

                image = Image.frombytes(
                    "RGB",
                    (pix.width, pix.height),
                    pix.samples
                )

                texts.append(tesseract_ocr(image, 3))

            merge(
                [parse_text("\n".join(texts))],
                "Full-page OCR"
            )

        # ------------------------------------------
        # 3. EXISTING RAPIDOCR DOSE EXTRACTION
        # ------------------------------------------

        if any(
            key in missing()
            for key in ["TPS", "Measured Output"]
        ):

            dose_candidates = []

            for page in doc:

                pix = page.get_pixmap(
                    dpi=400,
                    alpha=False
                )

                image = Image.frombytes(
                    "RGB",
                    (pix.width, pix.height),
                    pix.samples
                )

                tps, measured = extract_doses(image)

                dose_candidates.append({
                    "TPS": tps,
                    "Measured Output": measured
                })

            merge(
                dose_candidates,
                "RapidOCR normalization line"
            )

        # ------------------------------------------
        # 4. EMBEDDED IMAGE FALLBACK
        # ------------------------------------------

        # Identify required content by its labels.
        # Do not assume any specific image position.

        non_dose_missing = [
            key for key in missing()
            if key not in ["TPS", "Measured Output"]
        ]

        if non_dose_missing:

            for mode in [3, 6]:

                image_candidates = []
                seen = set()

                for page in doc:

                    images = page.get_images(full=True)

                    for number, info in enumerate(images, 1):

                        xref = info[0]

                        if xref in seen:
                            continue

                        seen.add(xref)

                        image = embedded_image(
                            doc, images, number
                        )

                        text = tesseract_ocr(image, mode)

                        image_candidates.append(
                            parse_text(text)
                        )

                merge(
                    image_candidates,
                    f"Embedded image OCR mode {mode}"
                )

                if not any(
                    key not in ["TPS", "Measured Output"]
                    for key in missing()
                ):
                    break

    # ----------------------------------------------
    # 5. POINT DOSE DIFFERENCE
    # ----------------------------------------------

    from ocr_recovery import recover_missing

    recover_missing(
        pdf_path,
        record,
        sources,
        conflicts,
        extract_dicom
    )

    tps = record["TPS"]
    measured = record["Measured Output"]
    gamma = record["Gamma"]

    record["Point DD Result"] = "REVIEW"
    record["Gamma Result"] = "REVIEW"

    if tps is not None and measured is not None:

        record["Point DD"] = (
            (measured - tps) / tps
        ) * 100

        record["Point DD Result"] = (
            "PASS"
            if abs(record["Point DD"]) <= 3
            else "FAIL"
        )

        sources["Point DD"] = "Calculated"

    if gamma is not None:

        record["Gamma Result"] = (
            "PASS" if gamma >= 90 else "FAIL"
        )

    record["_sources"] = sources
    record["_conflicts"] = sorted(conflicts)

    return record


# ==================================================
# EXTRACTION CHECKLIST
# ==================================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--show-values",
        action="store_true"
    )

    args = parser.parse_args()

    pdf_files = sorted(PDF_FOLDER.glob("*.pdf"))

    print(f"Total PDFs found: {len(pdf_files)}")

    complete = 0

    for index, path in enumerate(pdf_files, 1):

        print("\n" + "=" * 85)
        print(f"PDF {index}")
        print("=" * 85)

        try:

            record = extract_pdf(path)

            detected = 0

            for key in FIELDS:

                value = record.get(key)

                if key in record["_conflicts"]:
                    status = "CONFLICT"

                elif value is None:
                    status = "MISSING"

                else:
                    status = "FOUND"
                    detected += 1

                source = record["_sources"].get(key, "")

                print(
                    f"{key:<25}"
                    f"{status:<12}"
                    f"{source}"
                )

                if args.show_values:
                    print(f"    Value: {value}")

            print("-" * 85)

            print(
                f"Detection Summary: "
                f"{detected}/{len(FIELDS)}"
            )

            print(
                f"Point DD Result: "
                f"{record['Point DD Result']}"
            )

            print(
                f"Gamma Result: "
                f"{record['Gamma Result']}"
            )

            print("Verification: REQUIRED")

            if detected == len(FIELDS):
                complete += 1

        except Exception as exc:

            print(
                f"Extraction error: "
                f"{type(exc).__name__}"
            )

    print("\n" + "=" * 85)

    print(
        f"Complete extraction: "
        f"{complete}/{len(pdf_files)} PDFs"
    )

    print("Extraction completed.")

