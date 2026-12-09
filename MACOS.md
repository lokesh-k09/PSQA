# PSQA Automation - macOS

## Running the Portable Application

Use the release corresponding to the Mac architecture:

- Apple Silicon: ARM64.
- Intel Mac: x86_64.

Once a compatible release is built and verified:

1. Download the approved macOS release.
2. Extract the ZIP archive.
3. Open PSQA_Automation.app.

A complete portable release must include its
required OCR dependencies.

## Running From Source

For development, use Python 3.13 with Tkinter support
and a compatible Tesseract installation.

On a development machine with Homebrew available:

```bash
brew install tesseract
```

Open Terminal inside the project directory.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
python -m tkinter
python app.py
```

## Building the Application

macOS applications must be built on macOS.

The packaging process must include compatible
OCR executables, dynamic libraries, language data,
RapidOCR models and drag-and-drop dependencies.

Separate ARM64 and x86_64 builds are recommended.

## GitHub Actions

Once the build workflow is configured:

1. Open the repository in GitHub.
2. Select Actions.
3. Select the PSQA build workflow.
4. Run the workflow.
5. Download the appropriate macOS build artifact.
6. Extract and launch the application.

## Security

macOS Gatekeeper and institutional security
policies may restrict unsigned applications.

Use approved code-signing and distribution procedures.

## Current Status

The macOS portable build requires native packaging
and testing. Compatibility has not yet been verified.
