# PSQA Automation

Patient-Specific Quality Assurance report extraction,
validation and consolidation application.

## Overview

PSQA Automation extracts relevant measurements from
existing quality assurance reports and generates
structured spreadsheets and consolidated reports.

Processing is performed locally.

## Platform Guides

- [Windows Setup](WINDOWS.md)
- [macOS Setup](MACOS.md)

## How to Use

1. Launch PSQA Automation.
2. Select a report folder using Browse or drag and drop.
3. Ensure the folder contains only reports intended
   for validation.
4. Click **Process Reports**.
5. Review the extracted measurements as they appear.
6. Select highlighted reports to view review details.
7. Correct or confirm flagged values using
   **Edit Selected** and **Save Changes**.
8. Review the complete dataset and click
   **Validated All Reports**.
9. Select **Spreadsheet** or **Report**.
10. Choose the filename and destination.

## Export Options

- **Spreadsheet:** Structured Excel spreadsheet.
- **Report:** Combined portrait PDF containing the
  measurement summary followed by the original reports.

After saving, the application provides options to
open the file or its containing folder.

## Measurement Calculations

Point Dose Difference (%) =
((Measured Output - TPS) / TPS) * 100

Current configured criteria:

- Point Dose Difference: absolute difference <= 3%.
- Gamma passing rate: >= 90%.

Measurements are grouped by beam and classified
as Proximal, Middle and Distal using SWO values.

These criteria must be verified against the applicable
institutional QA protocol.

## Validation

Reports with extraction discrepancies require review.

Validation confirms the reviewed dataset and unlocks
export. It does not override failed measurements
or constitute clinical treatment authorization.

## Data Privacy

Keep patient reports and generated outputs within
institution-approved storage.

Never upload patient data, report screenshots, logs
containing identifiers or generated reports to GitHub
or other unauthorized external services.

## Application Configuration

The application name and subtitle can be modified
through APP_NAME and APP_SUBTITLE in app.py.

## Deployment Status

Windows and macOS require separate native builds.
Each release must undergo platform-specific testing
before clinical deployment.
