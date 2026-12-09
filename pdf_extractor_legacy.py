from pathlib import Path
from io import BytesIO
from collections import defaultdict
from difflib import SequenceMatcher
from decimal import Decimal
import argparse
import re

import pymupdf
import pytesseract
from PIL import Image, ImageOps
from rapidocr import RapidOCR

BASE_DIR = Path(r"C:\Users\lxk048\Documents\UW_K\PSQA")
PDF_FOLDER = BASE_DIR / "Test PDFs"

pass  # OCR configured centrally



def portable_ocr_params(existing):

    import sys
    from pathlib import Path

    params = dict(existing)

    if getattr(sys, "frozen", False):

        if sys.platform == "darwin":
            folder = (
                Path(sys.executable).parent.parent
                / "Resources" / "OCR-Models"
            )
        else:
            folder = (
                Path(sys.executable).parent
                / "OCR-Models"
            )

        for section in ("Det", "Cls", "Rec"):

            model = folder / (
                section.lower() + ".onnx"
            )

            if not model.is_file():

                raise RuntimeError(
                    "Required bundled OCR model is missing."
                )

            params[section + ".model_path"] = str(model)

    return params


engine = RapidOCR(params=portable_ocr_params({'EngineConfig.onnxruntime.intra_op_num_threads': 1, 'EngineConfig.onnxruntime.inter_op_num_threads': 1}))

SEP = r"\s*[\^*’'‘`]\s*"


# --------------------------------------------------
# OCR FUNCTIONS
# --------------------------------------------------

def tesseract_ocr(image, mode):
    return pytesseract.image_to_string(
        image,
        lang="eng",
        config=f"--psm {mode}"
    )


def embedded_image(doc, images, number):
    data = doc.extract_image(images[number - 1][0])
    return Image.open(
        BytesIO(data["image"])
    ).convert("RGB")


# --------------------------------------------------
# ADMINISTRATIVE DATA
# --------------------------------------------------

def extract_admin(text, label):

    match = re.search(
        rf"\b{label}\s*:?[ \t]*([^\n]+)",
        text,
        re.IGNORECASE
    )

    if not match:
        return None

    value = match.group(1).strip()

    return value if value else None


# --------------------------------------------------
# DICOM FILENAME AND FIELD INFORMATION
# --------------------------------------------------

def extract_dicom(text):

    path_match = re.search(
        r"Data\s*Set\s*A[\s\S]*?\.dcm\b",
        text,
        re.IGNORECASE
    )

    if not path_match:
        return None, None, None, None

    pattern = (
        r"([\w.-]+)" + SEP +
        r"([\w.-]+)" + SEP +
        r"([\w.-]+)" + SEP +
        r"([\w.-]+)\.dcm"
    )

    match = re.search(
        pattern,
        path_match.group(),
        re.IGNORECASE
    )

    if not match:
        return None, None, None, None

    filename = match.group()
    beamset = match.group(2)
    field_name = match.group(3)

    swo_match = re.fullmatch(
        r"sw[oO]?(\d+(?:\.\d+)?)",
        match.group(4),
        re.IGNORECASE
    )

    swo = (
        float(swo_match.group(1))
        if swo_match else None
    )

    return filename, beamset, field_name, swo


# --------------------------------------------------
# GAMMA PASSING RATE
# --------------------------------------------------

def extract_gamma(text):

    matches = re.findall(
        r"(?:Passed|Passing|Pass\s*Rate)"
        r"[^\n]{0,100}?(\d+(?:\.\d+)?)\s*%",
        text,
        re.IGNORECASE
    )

    values = {
        Decimal(value) for value in matches
        if 0 <= Decimal(value) <= 100
    }

    return next(iter(values)) if len(values) == 1 else None


# --------------------------------------------------
# LOCATE NORMALIZATION TEXT
# --------------------------------------------------

def locate_normalization(image):

    data = pytesseract.image_to_data(
        image,
        lang="eng",
        config="--psm 3",
        output_type=pytesseract.Output.DICT
    )

    lines = defaultdict(list)

    for i, word in enumerate(data["text"]):

        if not word.strip():
            continue

        key = (
            data["block_num"][i],
            data["par_num"][i],
            data["line_num"][i]
        )

        lines[key].append(i)

    candidates = []

    for indices in lines.values():

        words = [data["text"][i] for i in indices]

        score = max(
            SequenceMatcher(
                None,
                re.sub(r"[^a-z]", "", word.lower()),
                "normalization"
            ).ratio()
            for word in words
        )

        if score >= 0.80:
            candidates.append(indices)

    if len(candidates) != 1:
        return None

    indices = candidates[0]

    x1 = min(data["left"][i] for i in indices)
    y1 = min(data["top"][i] for i in indices)

    x2 = max(
        data["left"][i] + data["width"][i]
        for i in indices
    )

    y2 = max(
        data["top"][i] + data["height"][i]
        for i in indices
    )

    padding = max(5, (y2 - y1) // 2)

    return image.crop((
        max(0, x1 - padding),
        max(0, y1 - padding),
        min(image.width, x2 + padding * 3),
        min(image.height, y2 + padding)
    ))


# --------------------------------------------------
# TPS AND MEASURED OUTPUT
# --------------------------------------------------

def extract_doses(image):

    crop = locate_normalization(image)

    if crop is None:
        return None, None

    crop = crop.resize(
        (crop.width * 3, crop.height * 3),
        Image.Resampling.LANCZOS
    )

    crop = ImageOps.grayscale(crop)

    text = read_normalization_line(crop)

    def get_value(label):

        matches = re.findall(
            rf"\b{label}\s*:?\s*(\d+\.\d+)\s*Gy",
            text,
            re.IGNORECASE
        )

        values = {
            Decimal(value) for value in matches
            if Decimal(value) > 0
        }

        return (
            next(iter(values))
            if len(values) == 1 else None
        )

    return get_value("A"), get_value("B")


# --------------------------------------------------
# COMPLETE PDF EXTRACTION
# --------------------------------------------------

def extract_pdf(pdf_path):

    with pymupdf.open(pdf_path) as doc:

        page = doc[0]
        images = page.get_images(full=True)

        if len(doc) != 1 or len(images) < 3:
            raise ValueError("Unexpected PDF structure")

        pix = page.get_pixmap(dpi=400, alpha=False)

        full_image = Image.frombytes(
            "RGB",
            (pix.width, pix.height),
            pix.samples
        )

        full_text = tesseract_ocr(full_image, 3)

        admin_image = embedded_image(doc, images, 1)
        gamma_image = embedded_image(doc, images, 2)

        dicom_text = tesseract_ocr(admin_image, 3)
        gamma_text = tesseract_ocr(gamma_image, 6)

        institution = extract_admin(
            full_text, "Institution"
        )

        physicist = extract_admin(
            full_text, "Physicist"
        )

        patient = extract_admin(
            full_text, r"Patient\s*Name"
        )

        if patient and "," not in patient:
            patient = None

        filename, beamset, field, swo = extract_dicom(
            dicom_text
        )

        gamma = extract_gamma(gamma_text)

        tps, measured = extract_doses(full_image)

    point_dd = None
    point_result = "REVIEW"
    gamma_result = "REVIEW"

    if tps is not None and measured is not None:

        point_dd = ((measured - tps) / tps) * 100

        point_result = (
            "PASS" if abs(point_dd) <= 3 else "FAIL"
        )

    if gamma is not None:
        gamma_result = (
            "PASS" if gamma >= 90 else "FAIL"
        )

    return {
        "Institution": institution,
        "Physicist": physicist,
        "Patient Name": patient,
        "DICOM Filename": filename,
        "Beamset Name": beamset,
        "Field Name": field,
        "SWO": swo,
        "Gamma": gamma,
        "TPS": tps,
        "Measured Output": measured,
        "Point DD": point_dd,
        "Point DD Result": point_result,
        "Gamma Result": gamma_result
    }


# --------------------------------------------------
# LOCAL VALIDATION
# --------------------------------------------------

if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--show-values",
        action="store_true"
    )

    args = parser.parse_args()

    pdf_files = sorted(PDF_FOLDER.glob("*.pdf"))

    print(f"Total PDFs found: {len(pdf_files)}")

    for index, path in enumerate(pdf_files, start=1):

        print("\n" + "=" * 70)
        print(f"PDF {index}")
        print("=" * 70)

        try:
            result = extract_pdf(path)

            fields = [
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

            detected = 0

            for field in fields:

                value = result[field]
                status = (
                    "FOUND" if value is not None
                    else "MISSING"
                )

                if value is not None:
                    detected += 1

                if args.show_values:
                    if field == "Point DD" and value is not None:
                        value = f"{value:.2f}%"

                    print(f"{field:<25}{status:<12}{value}")

                else:
                    print(f"{field:<25}{status}")

            print("-" * 70)

            print(f"Detection Summary: {detected}/{len(fields)}")
            print(f"Point DD Result: {result['Point DD Result']}")
            print(f"Gamma Result: {result['Gamma Result']}")

            print("Verification: REQUIRED")

        except Exception as exc:
            print(f"Extraction error: {type(exc).__name__}")

    print("\nExtraction completed.")




# ==================================================
# FAST NORMALIZATION TEXT LOCATION
# ==================================================

_original_extract_doses = extract_doses


def extract_doses(image):

    import os

    if os.environ.get("PSQA_FAST_LOCATOR", "0") != "1":
        return _original_extract_doses(image)

    scale = 0.625

    reduced = image.resize(
        (
            int(image.width * scale),
            int(image.height * scale)
        ),
        Image.Resampling.LANCZOS
    )

    data = pytesseract.image_to_data(
        reduced,
        lang="eng",
        config="--psm 3",
        output_type=pytesseract.Output.DICT
    )

    lines = defaultdict(list)

    for i, word in enumerate(data["text"]):

        if not word.strip():
            continue

        key = (
            data["block_num"][i],
            data["par_num"][i],
            data["line_num"][i]
        )

        lines[key].append(i)

    candidates = []

    for indices in lines.values():

        words = [data["text"][i] for i in indices]

        text = " ".join(words)

        score = max(
            SequenceMatcher(
                None,
                re.sub(r"[^a-z]", "", word.lower()),
                "normalization"
            ).ratio()
            for word in words
        )

        if (
            score >= 0.80
            and re.search(r"\bA\b", text, re.I)
            and re.search(r"\bB\b", text, re.I)
        ):
            candidates.append(indices)

    if len(candidates) != 1:
        return _original_extract_doses(image)

    indices = candidates[0]

    x1 = min(data["left"][i] for i in indices)
    y1 = min(data["top"][i] for i in indices)

    x2 = max(
        data["left"][i] + data["width"][i]
        for i in indices
    )

    y2 = max(
        data["top"][i] + data["height"][i]
        for i in indices
    )

    padding = max(4, (y2 - y1) // 2)

    sx = image.width / reduced.width
    sy = image.height / reduced.height

    crop = image.crop((
        max(0, int((x1 - padding) * sx)),
        max(0, int((y1 - padding) * sy)),
        min(image.width, int((x2 + padding * 3) * sx)),
        min(image.height, int((y2 + padding) * sy))
    ))

    crop = crop.resize(
        (crop.width * 3, crop.height * 3),
        Image.Resampling.LANCZOS
    )

    crop = ImageOps.grayscale(crop)

    text = read_normalization_line(crop)

    pattern = (
        r"\bNormali?zation\s+Value\s*"
        r"A\s*:?\s*(\d+\.\d+)\s*Gy"
        r"\s*/?\s*"
        r"B\s*:?\s*(\d+\.\d+)\s*Gy"
    )

    matches = set(
        re.findall(pattern, text, re.I)
    )

    if len(matches) == 1:

        a, b = next(iter(matches))

        tps = Decimal(a)
        measured = Decimal(b)

        if tps > 0 and measured > 0:
            return tps, measured

    return _original_extract_doses(image)



# ==================================================
# FAST SINGLE-LINE RECOGNITION
# ==================================================

def read_normalization_line(crop):

    import os

    image = crop.convert("RGB")

    if os.environ.get("PSQA_LINE_ONLY", "0") == "1":

        previous = {
            key: getattr(engine, key, True)
            for key in ["use_det", "use_cls", "use_rec"]
        }

        try:

            result = engine(
                image,
                use_det=False,
                use_cls=False,
                use_rec=True
            )

            parts = result.txts or []

            text = " ".join(
                item if isinstance(item, str)
                else str(item[0])
                for item in parts
            )

            pattern = (
                r"\bNormali?zation\s+Value\s*"
                r"A\s*:?\s*(\d+\.\d+)\s*Gy"
                r"\s*/?\s*"
                r"B\s*:?\s*(\d+\.\d+)\s*Gy"
            )

            matches = set(
                re.findall(pattern, text, re.I)
            )

            scores = getattr(result, "scores", None)

            confident = (
                scores is not None
                and len(scores) > 0
                and min(float(s) for s in scores) >= 0.90
            )

            if len(matches) == 1 and confident:

                a, b = next(iter(matches))

                if Decimal(a) > 0 and Decimal(b) > 0:
                    return text

        except Exception:

            # Use the original OCR method if fast
            # recognition is unsuccessful.
            pass

        finally:

            for key, value in previous.items():
                setattr(engine, key, value)

    # Original full OCR pipeline.

    result = engine(
        image,
        use_det=True,
        use_cls=True,
        use_rec=True
    )

    return " ".join(result.txts or [])

