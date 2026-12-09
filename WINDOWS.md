# PSQA Automation - Windows

## Running the Portable Application

A packaged release is designed to run without
installing Python, VS Code or Tesseract separately.

1. Obtain the approved Windows release.
2. Extract the complete ZIP archive.
3. Open the PSQA_Automation folder.
4. Launch PSQA_Automation.exe.

Keep all accompanying folders with the executable.

## Running From Source

For development, use Python 3.13 and Tesseract OCR.

Open PowerShell inside the project directory.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe app.py
```

Tesseract must be available through PATH or a
supported installation location.

## Building the Application

A portable release requires:

- PyInstaller one-directory build.
- Windows application icon.
- Bundled Tesseract executable and dependencies.
- Bundled OCR language data.
- Bundled RapidOCR models.
- Drag-and-drop dependencies.

The application should use standard-user execution
permissions and must not request elevation.

## GitHub Actions

Once the build workflow is configured:

1. Open the repository in GitHub.
2. Select Actions.
3. Select the PSQA build workflow.
4. Run the workflow.
5. Download the Windows build artifact.
6. Extract and launch the application.

GitHub-hosted builds must use source code and
synthetic test data only.

## Security

The application is designed for standard-user execution.
Unsigned executables may be restricted by Windows
or institutional security policies.

Do not bypass workstation security restrictions.
