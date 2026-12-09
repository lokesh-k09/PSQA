from io import BytesIO
from decimal import Decimal
import re
import pymupdf

from PIL import Image
from pdf_extractor_legacy import engine

DICOM_FIELDS = [
    "DICOM Filename",
    "Beamset Name",
    "Field Name",
    "SWO"
]

DOSE_FIELDS = [
    "TPS",
    "Measured Output"
]


def read_image(image):

    result = engine(image.convert("RGB"))

    return "\n".join(result.txts or [])


def find_doses(text):

    pattern = (
        r"\bNormali?[sz]ation\s+Value\s*"
        r"A\s*:?\s*(\d+\.\d+)\s*Gy"
        r"\s*[/|]?\s*"
        r"B\s*:?\s*(\d+\.\d+)\s*Gy"
    )

    candidates = set()

    for a, b in re.findall(pattern, text, re.I):

        tps = Decimal(a)
        measured = Decimal(b)

        if tps > 0 and measured > 0:
            candidates.add((tps, measured))

    return candidates


def recover_missing(
    pdf_path, record, sources, conflicts, parse_dicom
):

    def missing(fields):

        return any(
            record[key] is None
            and key not in conflicts
            for key in fields
        )

    def required():

        return (
            missing(DICOM_FIELDS)
            or missing(DOSE_FIELDS)
        )

    if not required():
        return

    def process(texts, source):

        if missing(DICOM_FIELDS):

            candidates = set()

            for text in texts:

                values = parse_dicom(text)

                if all(v is not None for v in values):
                    candidates.add(tuple(values))

            apply_candidates(
                DICOM_FIELDS, candidates, source
            )

        if missing(DOSE_FIELDS):

            candidates = set()

            for text in texts:
                candidates.update(find_doses(text))

            apply_candidates(
                DOSE_FIELDS, candidates, source
            )

    def apply_candidates(fields, candidates, source):

        if not candidates:
            return

        unresolved = [
            key for key in fields
            if record[key] is None
        ]

        if len(candidates) != 1:
            conflicts.update(unresolved)
            return

        values = next(iter(candidates))

        if any(
            record[key] is not None
            and record[key] != value
            for key, value in zip(fields, values)
        ):
            conflicts.update(unresolved)
            return

        for key, value in zip(fields, values):

            if record[key] is None:
                record[key] = value
                sources[key] = source

    with pymupdf.open(pdf_path) as doc:

        images = []
        seen = set()

        # Discover every embedded image dynamically.

        for page in doc:

            for info in page.get_images(full=True):

                xref = info[0]

                if xref in seen:
                    continue

                seen.add(xref)

                data = doc.extract_image(xref)

                image = Image.open(
                    BytesIO(data["image"])
                ).convert("RGB")

                images.append(image)

        # Method 1: Original embedded images.

        texts = [read_image(img) for img in images]

        process(texts, "RapidOCR embedded text")

        # Method 2: Enlarged embedded images.

        if required():

            texts = []

            for image in images:

                enlarged = image.resize(
                    (
                        image.width * 2,
                        image.height * 2
                    ),
                    Image.Resampling.LANCZOS
                )

                texts.append(read_image(enlarged))

            process(texts, "RapidOCR enlarged text")

        # Method 3: Complete PDF pages.

        if required():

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

                texts.append(read_image(image))

            texts.append("\n".join(texts))

            process(texts, "RapidOCR full-page text")
