import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()

import os
import sys

# PORTABLE RUNTIME SETTINGS

os.environ.setdefault("PSQA_FAST_LOCATOR", "0")
os.environ.setdefault("PSQA_LINE_ONLY", "1")
os.environ.setdefault("PSQA_WORKERS", "4")

# Windowed executables may not have console streams.

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")

if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")
import time
import queue
import threading
import subprocess

from pathlib import Path
from copy import deepcopy
from datetime import datetime

import tkinter as tk

from tkinter import (
    ttk,
    filedialog,
    messagebox,
    simpledialog
)

import ttkbootstrap as tb
from tkinterdnd2 import TkinterDnD, DND_FILES

from report_generator import (
    EDITABLE_FIELDS,
    collect_records,
    validate_records,
    export_approved,
    to_decimal
)

# ==================================================
# APPLICATION SETTINGS
# ==================================================

APP_NAME = "PSQA Automation"
APP_SUBTITLE = "Patient-Specific Quality Assurance"
# ==================================================
# APPLICATION SETTINGS
# ==================================================

if getattr(sys, "frozen", False):

    BASE_DIR = Path.home() / "Documents" / "PSQA"

else:

    BASE_DIR = Path(__file__).resolve().parent


def open_path(path):

    path = str(path)

    if sys.platform == "win32":

        os.startfile(path)

    elif sys.platform == "darwin":

        subprocess.Popen(["open", path])

    else:

        subprocess.Popen(["xdg-open", path])


def format_number(value, decimals=3):

    number = to_decimal(value)

    if number is None:

        return "" if value is None else str(value)

    return f"{number:.{decimals}f}"


# ==================================================
# MAIN APPLICATION
# ==================================================

APP_ICON = "app_icon.png"


class PSQAApp:

    def __init__(self, root):

        self.root = root

        self.root.title(APP_NAME)

        icon_path = (
            Path(__file__).resolve().parent
            / "assets"
            / APP_ICON
        )

        if icon_path.is_file():

            self.application_icon = tk.PhotoImage(
                master=self.root,
                file=str(icon_path)
            )

            self.root.iconphoto(
                True,
                self.application_icon
            )


        width = min(
            1450,
            root.winfo_screenwidth() - 60
        )

        height = min(
            850,
            root.winfo_screenheight() - 100
        )

        self.root.geometry(f"{width}x{height}")
        self.root.minsize(900, 580)

        self.make_fullscreen(self.root, modal=False)



        self.records = []

        self.approved_records = None
        self.approval = None
        self.validated = False
        self.busy = False

        self.events = queue.Queue()
        self.cancel_event = threading.Event()
        self.processing_job = None
        self.job_id = 0

        self.started = None

        self.input_folder = tk.StringVar(
            value=str(BASE_DIR / "Test PDFs")
        )

        self.last_save_folder = Path.home() / "Documents"

        if not self.last_save_folder.is_dir():
            self.last_save_folder = Path.home()

        self.status = tk.StringVar(value="Ready")
        self.progress_text = tk.StringVar(value="0/0")
        self.elapsed = tk.StringVar(value="Elapsed: 0.0 s")

        self.total_text = tk.StringVar(value="0")
        self.pass_text = tk.StringVar(value="0")
        self.fail_text = tk.StringVar(value="0")
        self.review_text = tk.StringVar(value="0")

        self.approval_text = tk.StringVar(
            value="Not approved"
        )

        self.build_ui()

        self.update_buttons()

        self.root.after(100, self.poll_events)

        self.root.protocol(
            "WM_DELETE_WINDOW",
            self.close_app
        )


    # ==============================================
    # BUILD USER INTERFACE
    # ==============================================

    def build_ui(self):

        main = ttk.Frame(
            self.root,
            padding=18
        )

        main.pack(fill="both", expand=True)

        ttk.Label(
            main,
            text=APP_NAME,
            font=("Arial", 24, "bold")
        ).pack(anchor="w")

        ttk.Label(
            main,
            text=APP_SUBTITLE,
            font=("Arial", 11)
        ).pack(anchor="w", pady=(0, 14))

        # Folder settings

        folders = ttk.LabelFrame(
            main,
            text="Report Settings",
            padding=10
        )

        folders.pack(fill="x")

        folders.columnconfigure(1, weight=1)

        ttk.Label(
            folders,
            text="Input Report Folder"
        ).grid(
            row=0,
            column=0,
            sticky="w",
            padx=5,
            pady=6
        )

        ttk.Entry(
            folders,
            textvariable=self.input_folder,
            state="readonly"
        ).grid(
            row=0,
            column=1,
            sticky="ew",
            padx=8
        )

        self.input_button = ttk.Button(
            folders,
            text="Browse",
            command=self.select_input
        )

        self.input_button.grid(
            row=0,
            column=2
        )

        self.drop_zone = tk.Label(
            folders,
            text=(
                "Drag and drop report folder here\n"
                "or use Browse to select a folder"
            ),
            font=("Arial", 11),
            background="#F1F5F9",
            foreground="#475569",
            relief="groove",
            borderwidth=1,
            padx=15,
            pady=18,
            cursor="hand2"
        )

        self.drop_zone.grid(
            row=1,
            column=0,
            columnspan=3,
            sticky="ew",
            padx=5,
            pady=(10, 5)
        )

        self.drop_zone.drop_target_register(DND_FILES)

        self.drop_zone.dnd_bind(
            "<<Drop>>",
            self.handle_folder_drop
        )

        self.drop_zone.bind(
            "<Button-1>",
            lambda event: self.select_input()
            if not self.busy else None
        )

        ttk.Label(
            folders,
            text=(
                "The selected folder must contain only "
                "the reports intended for validation."
            ),
            foreground="#B91C1C",
            font=("Arial", 11, "bold"),
            wraplength=1000
        ).grid(
            row=2,
            column=0,
            columnspan=3,
            sticky="w",
            padx=5,
            pady=(5, 8)
        )


        # Processing controls

        actions = ttk.Frame(main)

        actions.pack(
            fill="x",
            pady=(14, 6)
        )

        self.process_button = tb.Button(
            actions,
            text="Process Reports",
            bootstyle="primary",
            command=self.start_processing
        )

        self.process_button.pack(
            side="left",
            padx=(0, 6)
        )

        self.cancel_button = tb.Button(
            actions,
            text="Cancel",
            bootstyle="danger-outline",
            command=self.cancel_processing
        )

        self.cancel_button.pack(
            side="left",
            padx=6
        )

        self.edit_button = tb.Button(
            actions,
            text="Edit Selected",
            bootstyle="secondary-outline",
            command=self.edit_selected
        )

        self.edit_button.pack(
            side="left",
            padx=6
        )

        # Progress information

        progress_header = ttk.Frame(main)

        progress_header.pack(fill="x")

        ttk.Label(
            progress_header,
            textvariable=self.status
        ).pack(side="left")

        ttk.Label(
            progress_header,
            textvariable=self.progress_text
        ).pack(side="right")

        self.progress = ttk.Progressbar(
            main,
            mode="determinate",
            maximum=100
        )

        self.progress.pack(
            fill="x",
            pady=6
        )

        ttk.Label(
            main,
            textvariable=self.elapsed
        ).pack(anchor="e")

        # Summary metrics

        summary = ttk.Frame(main)

        summary.pack(fill="x", pady=10)

        metrics = [
            (
                "Measurements",
                self.total_text,
                "#334155"
            ),
            (
                "Point DD Passed",
                self.pass_text,
                "#198754"
            ),
            (
                "Point DD Failed",
                self.fail_text,
                "#DC3545"
            ),
            (
                "Reports to Review",
                self.review_text,
                "#B91C1C"
            )
        ]

        for col, (label, variable, color) in enumerate(
            metrics
        ):

            summary.columnconfigure(
                col,
                weight=1
            )

            frame = ttk.LabelFrame(
                summary,
                text=label,
                padding=10
            )

            frame.grid(
                row=0,
                column=col,
                sticky="ew",
                padx=4
            )

            ttk.Label(
                frame,
                textvariable=variable,
                font=("Arial", 20, "bold"),
                foreground=color
            ).pack()

        # Measurements table

        table_frame = ttk.LabelFrame(
            main,
            text="Extracted Measurements",
            padding=8
        )

        table_frame.pack(
            fill="both",
            expand=True
        )

        columns = [
            ("pdf", "Report", 65),
            ("beam", "Beam ID", 65),
            ("field", "Field Name", 105),
            ("plane", "Plane", 100),
            ("swo", "SWO", 65),
            ("gamma", "Gamma (%)", 95),
            ("tps", "TPS (Gy)", 90),
            ("measured", "Measured (Gy)", 110),
            ("dd", "Point DD (%)", 105),
            ("result", "Result", 80),
            ("review", "Review", 95),
            ("patient", "Patient Name", 180),
            ("beamset", "Beamset", 150)
        ]

        self.tree = ttk.Treeview(
            table_frame,
            columns=[item[0] for item in columns],
            show="headings",
            selectmode="browse"
        )

        for key, title, width in columns:

            self.tree.heading(
                key,
                text=title
            )

            self.tree.column(
                key,
                width=width,
                minwidth=45,
                anchor="center"
            )

        vertical = ttk.Scrollbar(
            table_frame,
            orient="vertical",
            command=self.tree.yview
        )

        horizontal = ttk.Scrollbar(
            table_frame,
            orient="horizontal",
            command=self.tree.xview
        )

        self.tree.configure(
            yscrollcommand=vertical.set,
            xscrollcommand=horizontal.set
        )

        self.tree.grid(
            row=0,
            column=0,
            sticky="nsew"
        )

        vertical.grid(
            row=0,
            column=1,
            sticky="ns"
        )

        horizontal.grid(
            row=1,
            column=0,
            sticky="ew"
        )

        table_frame.columnconfigure(
            0,
            weight=1
        )

        table_frame.rowconfigure(
            0,
            weight=1
        )

        self.tree.tag_configure(
            "PASS",
            background="#E8F5E9",
            foreground="#155724"
        )

        self.tree.tag_configure(
            "FAIL",
            background="#FDE8E8",
            foreground="#842029"
        )

        self.tree.tag_configure(
            "REVIEW",
            background="#FFF3CD",
            foreground="#856404"
        )

        self.tree.bind(
            "<Double-1>",
            self.double_click
        )

        self.review_detail = tk.StringVar(
            value="Select a measurement to view review details."
        )

        self.tree.bind(
            "<<TreeviewSelect>>",
            self.show_review_details
        )

        review_frame = ttk.LabelFrame(
            main,
            text="Review Details",
            padding=10
        )

        review_frame.pack(
            fill="x",
            pady=(8, 0)
        )

        ttk.Label(
            review_frame,
            textvariable=self.review_detail,
            foreground="#334155",
            wraplength=1050,
            justify="left"
        ).pack(anchor="w")

        ttk.Label(
            main,
            text=(
                "Double-click a measurement to edit its values "
                "or review administrative information."
            )
        ).pack(anchor="w", pady=(6, 0))

        # Export controls

        exports = ttk.Frame(main)

        exports.pack(
            fill="x",
            pady=(3, 0)
        )


        self.both_button = tb.Button(
            exports,
            text="Report",
            bootstyle="primary",
            command=lambda: self.start_export("pdf")
        )

        self.both_button.pack(
            side="right",
            padx=5
        )

        self.excel_button = tb.Button(
            exports,
            text="Spreadsheet",
            bootstyle="success-outline",
            command=lambda: self.start_export("excel")
        )

        self.excel_button.pack(
            side="right",
            padx=5
        )

        self.validated_button = tb.Button(
            exports,
            text="Validated All Reports",
            bootstyle="success",
            command=self.validate_all_reports,
            state="disabled"
        )

        self.validated_button.pack(
            side="right",
            padx=5
        )


    # ==============================================
    # FOLDER SELECTION
    # ==============================================

    def select_input(self):

        initial = Path(self.input_folder.get())

        if not initial.is_dir():
            initial = Path.home()

        folder = filedialog.askdirectory(
            parent=self.root,
            title="Select Report Folder",
            initialdir=str(initial),
            mustexist=True
        )

        if folder:

            self.input_folder.set(folder)

            self.clear_results()

            self.status.set("Ready")






    # ==============================================
    # APPROVAL AND BUTTON STATE
    # ==============================================

    def invalidate_approval(self):

        self.validated = False
        self.approved_records = None
        self.approval = None

        self.approval_text.set("Not approved")

        self.update_buttons()


    def update_buttons(self):

        idle = not self.busy
        has_records = bool(self.records)

        state = "normal" if idle else "disabled"

        self.process_button.configure(state=state)
        self.input_button.configure(state=state)

        self.edit_button.configure(
            state=(
                "normal"
                if idle and has_records
                else "disabled"
            )
        )

        confirmed = self.approved_records is not None

        self.validated_button.configure(
            state=(
                "normal"
                if idle and has_records and not confirmed
                else "disabled"
            ),
            text=(
                "All Reports Validated"
                if confirmed
                else "Validated All Reports"
            )
        )

        export_state = (
            "normal"
            if idle and confirmed
            else "disabled"
        )

        self.excel_button.configure(
            state=export_state
        )

        self.both_button.configure(
            state=export_state
        )

        if idle:
            self.cancel_button.configure(
                state="disabled"
            )


    def clear_results(self):

        self.records = []

        self.invalidate_approval()

        for item in self.tree.get_children():

            self.tree.delete(item)

        self.total_text.set("0")
        self.pass_text.set("0")
        self.fail_text.set("0")
        self.review_text.set("0")

        self.progress["value"] = 0
        self.progress_text.set("0/0")
        self.elapsed.set("Elapsed: 0.0 s")


    # ==============================================
    # PDF PROCESSING
    # ==============================================

    def start_processing(self):

        folder = Path(
            self.input_folder.get()
        )

        if not folder.is_dir():

            self.show_notice("warning", 
                "Input Folder",
                "Select a valid report folder."
            )

            return

        files = [
            path for path in folder.iterdir()
            if path.is_file()
            and path.suffix.lower() == ".pdf"
        ]

        if not files:

            self.show_notice("warning", 
                "No Reports",
                "No reports were found."
            )

            return

        self.clear_results()

        self.busy = True

        self.cancel_event.clear()

        self.started = time.perf_counter()

        self.update_buttons()

        self.cancel_button.configure(
            state="normal"
        )

        self.status.set(
            "Initializing extraction engine..."
        )

        from report_generator import run_processing_job

        ctx = multiprocessing.get_context("spawn")

        receiver, sender = ctx.Pipe(duplex=False)

        self.job_id += 1

        process = ctx.Process(
            target=run_processing_job,
            args=(folder, sender)
        )

        try:
            process.start()

        except Exception as exc:
            receiver.close()
            sender.close()
            self.busy = False
            self.update_buttons()
            self.show_notice("error", "Processing Error", str(exc))
            return

        sender.close()

        self.processing_job = process

        threading.Thread(
            target=self.process_worker,
            args=(receiver, self.job_id, process),
            daemon=True
        ).start()


    def process_worker(self, receiver, job_id, process):

        terminal_event = None

        try:

            while True:

                event = receiver.recv()

                if event[0] in ("processed", "error", "cancelled"):
                    terminal_event = event
                    break

                self.events.put(
                    ("processing", job_id, event)
                )

        except (EOFError, OSError):

            terminal_event = (
                "error",
                "Processing stopped unexpectedly."
            )

        finally:

            receiver.close()

            process.join(timeout=0.5)

            if terminal_event is not None:
                self.events.put(
                    ("processing", job_id, terminal_event)
                )


    def cancel_processing(self):

        import signal

        process = self.processing_job

        self.status.set("Cancelling...")

        try:

            if process is not None and process.is_alive():

                if os.name == "nt":

                    result = subprocess.run(
                        [
                            "taskkill",
                            "/PID", str(process.pid),
                            "/T", "/F"
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                        timeout=5
                    )

                    if result.returncode != 0 and process.is_alive():
                        raise RuntimeError("Unable to stop processing.")

                else:

                    try:
                        if os.getpgid(process.pid) == process.pid:
                            os.killpg(process.pid, signal.SIGKILL)
                        else:
                            process.kill()
                    except ProcessLookupError:
                        pass

                process.join(timeout=0.5)

                if process.is_alive():
                    raise RuntimeError("Processing has not stopped.")

        except Exception as exc:

            self.status.set("Unable to cancel. Please retry.")
            self.show_notice("error", "Cancel", str(exc))
            return False

        self.job_id += 1
        self.processing_job = None
        self.cancel_event.set()

        self.busy = False
        self.clear_results()
        self.status.set("Processing cancelled.")
        self.update_buttons()

        return True


    # ==============================================
    # DISPLAY MEASUREMENTS
    # ==============================================

    def refresh_table(self, processing=False):

        selected = self.tree.selection()
        selected_id = selected[0] if selected else None

        for item in self.tree.get_children():
            self.tree.delete(item)

        if self.records and not processing:
            validate_records(self.records)

        passed = 0
        failed = 0
        review = 0

        plane_order = {
            "Proximal": 0,
            "Middle": 1,
            "Distal": 2
        }

        display_records = self.records

        if not processing:
            display_records = sorted(
                self.records,
                key=lambda r: (
                    r.get("Patient Name") or "",
                    r.get("Beamset Name") or "",
                    r.get("Beam ID") if r.get("Beam ID") is not None else 999999,
                    plane_order.get(r.get("Plane"), 9),
                    r.get("Field Name") or "",
                    r["PDF Number"]
                )
            )
        else:
            display_records = sorted(
                self.records,
                key=lambda r: r["PDF Number"]
            )

        for display_number, record in enumerate(display_records, start=1):

            dd_result = record["Point DD Result"]

            if dd_result == "PASS":
                passed += 1
            elif dd_result == "FAIL":
                failed += 1

            needs_review = (
                bool(record.get("Problems"))
                or (
                    bool(record.get("Issues"))
                    and not record.get("Reviewed")
                )
            )

            if needs_review:
                review += 1

            result = record["Result"]

            review_status = (
                "Required"
                if needs_review
                else "Reviewed"
                if record.get("Reviewed")
                else "Ready"
            )

            row_tag = (
                "REVIEW"
                if needs_review
                else result
            )

            values = (
                (display_number if not processing else record["PDF Number"]),
                record.get("Beam ID") or "",
                record.get("Field Name") or "",
                (
                    "Pending"
                    if processing
                    else record.get("Plane") or ""
                ),
                record.get("SWO") or "",
                format_number(record.get("Gamma"), 2),
                format_number(record.get("TPS"), 3),
                format_number(record.get("Measured Output"), 3),
                format_number(record.get("Point DD"), 4),
                result,
                review_status,
                record.get("Patient Name") or "",
                record.get("Beamset Name") or ""
            )

            self.tree.insert(
                "",
                "end",
                iid=str(record["PDF Number"]),
                values=values,
                tags=(row_tag,)
            )

        self.total_text.set(str(len(self.records)))
        self.pass_text.set(str(passed))
        self.fail_text.set(str(failed))
        self.review_text.set(str(review))

        if selected_id and self.tree.exists(selected_id):
            self.tree.selection_set(selected_id)


    def show_review_details(self, event=None):

        selection = self.tree.selection()

        if not selection:

            self.review_detail.set(
                "Select a measurement to view review details."
            )

            return

        record = next(
            (
                r for r in self.records
                if str(r["PDF Number"]) == selection[0]
            ),
            None
        )

        if record is None:
            return

        problems = record.get("Problems", [])

        issues = (
            record.get("Issues", [])
            if not record.get("Reviewed")
            else []
        )

        details = list(
            dict.fromkeys(problems + issues)
        )

        number = record["PDF Number"]

        if not details:

            self.review_detail.set(
                f"Report {number}: No outstanding review issues."
            )

            return

        text = f"Report {number}:\n"

        text += "\n".join(
            f"- {issue}" for issue in details
        )

        self.review_detail.set(text)


    def focus_review(self):

        for record in self.records:

            needs_review = (
                bool(record.get("Problems"))
                or (
                    bool(record.get("Issues"))
                    and not record.get("Reviewed")
                )
            )

            if needs_review:

                row_id = str(record["PDF Number"])

                self.tree.selection_set(row_id)
                self.tree.focus(row_id)
                self.tree.see(row_id)

                self.show_review_details()

                return


    def get_selected_record(self):

        selection = self.tree.selection()

        if not selection:

            self.show_notice("warning", 
                "Select Measurement",
                "Select a measurement first."
            )

            return None

        pdf_number = int(selection[0])

        return next(
            (
                r for r in self.records
                if r["PDF Number"] == pdf_number
            ),
            None
        )


    def open_selected_source(self):

        record = self.get_selected_record()

        if record is not None:

            self.open_source(record)


    def open_source(self, record):

        try:

            source = Path(record["Source Path"])

            if not source.is_file():

                raise FileNotFoundError()

            open_path(source)

        except Exception:

            self.show_notice("error", 
                "Original Report",
                "Unable to open the original report."
            )


    def double_click(self, event):

        if self.busy:
            return

        row = self.tree.identify_row(event.y)

        if row:

            self.tree.selection_set(row)

            self.edit_selected()


    # ==============================================
    # MANUAL DATA EDITOR
    # ==============================================

    def edit_selected(self):

        if self.busy:
            return

        record = self.get_selected_record()

        if record is None:
            return

        dialog = tk.Toplevel(self.root)
        dialog.title(f"Edit Measurement - Report {record['PDF Number']}")
        self.make_fullscreen(dialog)

        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)

        ttk.Label(
            frame,
            text=f"Report {record['PDF Number']}",
            font=("Arial", 14, "bold")
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        ttk.Button(
            frame,
            text="Open Original Report",
            command=lambda: self.open_source(record)
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 12))

        variables = {}

        for row, field in enumerate(EDITABLE_FIELDS, start=2):

            value = record.get(field)

            variable = tk.StringVar(
                value="" if value is None else str(value)
            )

            variables[field] = variable

            ttk.Label(
                frame,
                text=field
            ).grid(
                row=row,
                column=0,
                sticky="w",
                pady=5,
                padx=(0, 10)
            )

            ttk.Entry(
                frame,
                textvariable=variable
            ).grid(
                row=row,
                column=1,
                sticky="ew",
                pady=5
            )

        next_row = len(EDITABLE_FIELDS) + 2

        issues = list(
            dict.fromkeys(
                record.get("Issues", [])
                + record.get("Problems", [])
            )
        )

        if issues:
            ttk.Label(
                frame,
                text="\n".join(issues[:5]),
                foreground="#9C6500",
                wraplength=650
            ).grid(
                row=next_row,
                column=0,
                columnspan=2,
                sticky="w",
                pady=8
            )
            next_row += 1

        def save():

            changed = []

            for field, variable in variables.items():

                new_value = variable.get().strip()

                old_value = record.get(field)
                old_text = "" if old_value is None else str(old_value)

                if new_value != old_text:
                    changed.append(field)

                record[field] = new_value

            if changed:
                record["Issues"].append(
                    "Manual edits: " + ", ".join(changed)
                )

            # Saving this row means the user reviewed it.
            record["Reviewed"] = True

            self.invalidate_approval()
            self.refresh_table()
            self.show_review_details()

            self.status.set(
                "Values updated. Validate all reports."
            )

            dialog.destroy()

        buttons = ttk.Frame(frame)
        buttons.grid(
            row=next_row + 1,
            column=0,
            columnspan=2,
            sticky="ew",
            pady=12
        )

        tb.Button(
            buttons,
            text="Save Changes",
            bootstyle="success",
            command=save
        ).pack(side="right", padx=5)

        ttk.Button(
            buttons,
            text="Cancel",
            command=dialog.destroy
        ).pack(side="right")


    # ==============================================
    # VALIDATION
    # ==============================================



    # ==============================================
    # USER APPROVAL
    # ==============================================



    # ==============================================
    # REPORT EXPORT
    # ==============================================

    def validate_all_reports(self):

        validation_started = time.perf_counter()

        if self.busy or not self.records:
            return

        groups, errors = validate_records(self.records)

        self.refresh_table()
        self.show_review_details()

        pending_reviews = [
            record for record in self.records
            if record.get("Issues") and not record.get("Reviewed")
        ]

        if errors:

            self.focus_review()

            self.status.set(
                "Correct the highlighted reports first."
            )

            details = "\n".join(errors[:15]).replace("PDF ", "Report ")

            if len(errors) > 15:
                details += f"\n\nAdditional issues: {len(errors) - 15}"

            self.show_notice(
                "warning",
                "Review Required",
                details
            )
            return

        if pending_reviews:

            self.focus_review()

            self.status.set(
                "Open each flagged report and save changes after review."
            )

            details = (
                "Some flagged reports are still not reviewed.\n\n"
                "Open the highlighted report, review it, and click Save Changes."
            )

            self.show_notice(
                "warning",
                "Review Required",
                details
            )
            return

        self.validated = True

        self.approved_records = deepcopy(self.records)

        self.approval = {
            "Review Confirmed": True,
            "Approved At": datetime.now()
                .astimezone()
                .isoformat(timespec="seconds")
        }

        self.update_buttons()

        self.status.set(
            f"All reports validated in {time.perf_counter() - validation_started:.2f}s. Ready to export."
        )


    def start_export(self, mode):

        if self.busy or self.approved_records is None:
            return

        if mode not in ("excel", "pdf"):
            return

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        if mode == "excel":

            extension = ".xlsx"
            filename = f"PSQA_Spreadsheet_{timestamp}.xlsx"

            filetypes = [
                ("Excel Spreadsheet", "*.xlsx")
            ]

            title = "Save Spreadsheet"

        else:

            extension = ".pdf"
            filename = f"PSQA_Report_{timestamp}.pdf"

            filetypes = [
                ("Report", "*.pdf")
            ]

            title = "Save Report"

        selected = filedialog.asksaveasfilename(
            parent=self.root,
            title=title,
            initialdir=str(self.last_save_folder),
            initialfile=filename,
            defaultextension=extension,
            filetypes=filetypes
        )

        # Closing or cancelling the dialog does nothing.

        if not selected:
            return

        output = Path(selected)

        if output.suffix.lower() != extension:

            self.show_notice(
                "warning",
                "Invalid File Type",
                f"Please use the {extension} file extension."
            )

            return

        self.last_save_folder = output.parent

        self.busy = True
        self.started = time.perf_counter()

        self.update_buttons()

        self.cancel_button.configure(
            state="disabled"
        )

        self.status.set(
            "Saving spreadsheet..."
            if mode == "excel"
            else "Generating report..."
        )

        records = deepcopy(self.approved_records)
        approval = deepcopy(self.approval)

        threading.Thread(
            target=self.export_worker,
            args=(
                records,
                approval,
                output,
                mode
            ),
            daemon=True
        ).start()


    def export_worker(
        self,
        records,
        approval,
        output,
        mode
    ):

        try:

            files = export_approved(
                records=records,
                approval=approval,
                output_folder=output.parent,
                mode=mode,
                output_file=output
            )

            self.events.put(
                ("exported", files)
            )

        except Exception as exc:

            self.events.put(
                ("error", str(exc))
            )


    # ==============================================
    # THREAD-SAFE GUI EVENTS
    # ==============================================

    def poll_events(self):

        if self.busy and self.started is not None:

            elapsed = (
                time.perf_counter() - self.started
            )

            self.elapsed.set(
                f"Elapsed: {elapsed:.1f} s"
            )

        try:

            while True:

                event = self.events.get_nowait()

                if event[0] == "processing":

                    _, job_id, event = event

                    if job_id != self.job_id:
                        continue

                    if event[0] in ("processed", "error", "cancelled"):
                        self.processing_job = None

                        if event[0] == "error":
                            self.clear_results()

                kind = event[0]

                if kind == "progress":

                    current, total = event[1:]

                    self.progress["value"] = (
                        current / total
                    ) * 100

                    self.progress_text.set(
                        f"{current}/{total}"
                    )

                    if not self.cancel_event.is_set():

                        self.status.set(
                            f"Processed {current} of {total} reports"
                        )

                elif kind == "record":

                    record = event[1]

                    self.records.append(record)

                    self.records.sort(
                        key=lambda r: r["PDF Number"]
                    )

                    self.refresh_table(processing=True)

                elif kind == "processed":

                    self.records = event[1]

                    self.busy = False

                    self.refresh_table()

                    self.focus_review()

                    self.progress["value"] = 100

                    self.status.set(
                        "Processing complete. Review flagged reports, then validate."
                    )

                    self.update_buttons()

                elif kind == "cancelled":

                    self.busy = False

                    self.clear_results()

                    self.status.set(
                        "Processing cancelled."
                    )

                    self.update_buttons()

                elif kind == "exported":

                    self.busy = False

                    self.status.set(
                        "Files saved successfully."
                    )

                    self.update_buttons()

                    names = "\n".join(
                        path.name for path in event[1]
                    )

                    self.show_saved(event[1])

                elif kind == "error":

                    self.busy = False

                    self.status.set(
                        "Operation failed."
                    )

                    self.update_buttons()

                    self.show_notice("error", 
                        "PSQA Automation",
                        event[1]
                    )

        except queue.Empty:

            pass

        self.draw_review_outlines()

        self.root.after(
            100,
            self.poll_events
        )


    # ==============================================
    # CLOSE APPLICATION
    # ==============================================


    def make_fullscreen(self, window, modal=True):

        # Use a maximized window, not borderless fullscreen.

        window.attributes("-fullscreen", False)
        window.resizable(True, True)

        window.update_idletasks()

        try:

            window.state("zoomed")

        except tk.TclError:

            try:

                window.attributes("-zoomed", True)

            except tk.TclError:

                width = window.winfo_screenwidth() - 30
                height = window.winfo_screenheight() - 100

                window.geometry(
                    f"{width}x{height}+10+30"
                )

        if modal:

            window.bind(
                "<Escape>",
                lambda event: window.destroy()
            )

            window.update_idletasks()

            window.grab_set()


    def show_notice(self, level, title, message):

        previous_grab = self.root.grab_current()

        dialog = tk.Toplevel(self.root)
        dialog.title(title)

        self.make_fullscreen(dialog)

        frame = ttk.Frame(
            dialog,
            padding=35
        )

        frame.place(
            relx=0.5,
            rely=0.5,
            anchor="center"
        )

        color = {
            "warning": "#B91C1C",
            "error": "#B91C1C",
            "info": "#198754"
        }.get(level, "#334155")

        ttk.Label(
            frame,
            text=title,
            font=("Arial", 24, "bold"),
            foreground=color
        ).pack(pady=(0, 20))

        text = str(message).replace(
            "PDF ", "Report "
        )

        ttk.Label(
            frame,
            text=text,
            font=("Arial", 12),
            wraplength=max(
                400,
                dialog.winfo_screenwidth() - 180
            ),
            justify="left"
        ).pack(pady=20)

        tb.Button(
            frame,
            text="OK",
            bootstyle="primary",
            command=dialog.destroy
        ).pack(pady=15)

        dialog.bind(
            "<Return>",
            lambda event: dialog.destroy()
        )

        self.root.wait_window(dialog)

        if previous_grab is not None:

            if previous_grab.winfo_exists():

                previous_grab.grab_set()


    def draw_review_outlines(self):

        if not self.tree.winfo_ismapped():
            return

        width = self.tree.winfo_width()
        height = self.tree.winfo_height()

        visible = []

        # Outline only rows that require review.

        for row_id in self.tree.tag_has("REVIEW"):

            bounds = self.tree.bbox(row_id)

            if not bounds:
                continue

            x, y, w, h = bounds

            left = max(1, x)
            right = min(width - 1, x + w)

            top = max(1, y)
            bottom = min(height - 1, y + h)

            if right <= left or bottom <= top:
                continue

            visible.append((
                row_id,
                left,
                top,
                right - left,
                bottom - top
            ))

        signature = tuple(visible)

        if signature == getattr(
            self,
            "_review_outline_signature",
            None
        ):
            return

        self._review_outline_signature = signature

        for widget in getattr(
            self, "_review_outlines", []
        ):

            widget.destroy()

        self._review_outlines = []

        thickness = 2

        def select_row(row_id):

            self.tree.selection_set(row_id)
            self.tree.focus(row_id)
            self.show_review_details()

        for row_id, x, y, w, h in visible:

            edges = [
                (x, y, w, thickness),
                (x, y + h - thickness, w, thickness),
                (x, y, thickness, h),
                (x + w - thickness, y, thickness, h)
            ]

            for left, top, ew, eh in edges:

                edge = tk.Frame(
                    self.tree,
                    background="#DC2626",
                    borderwidth=0,
                    highlightthickness=0
                )

                edge.place(
                    x=left,
                    y=top,
                    width=ew,
                    height=eh
                )

                edge.bind(
                    "<Button-1>",
                    lambda event, rid=row_id:
                        select_row(rid)
                )

                edge.lift()

                self._review_outlines.append(edge)




    def handle_folder_drop(self, event):

        if self.busy:
            return "refuse_drop"

        try:

            dropped = self.root.tk.splitlist(
                event.data
            )

            if len(dropped) != 1:

                self.show_notice(
                    "warning",
                    "Select Report Folder",
                    "Please drop one report folder at a time."
                )

                return "refuse_drop"

            folder = Path(dropped[0])

            if not folder.is_dir():

                self.show_notice(
                    "warning",
                    "Select Report Folder",
                    "Please drop a folder containing reports, "
                    "rather than individual files."
                )

                return "refuse_drop"

            self.input_folder.set(
                str(folder.resolve())
            )

            self.clear_results()

            self.status.set(
                "Report folder selected. Ready to process."
            )

            return "copy"

        except Exception:

            self.show_notice(
                "error",
                "Folder Selection",
                "Unable to access the selected folder."
            )

            return "refuse_drop"


    # ==================================================
    # SAVE SUCCESS DIALOG
    # ==================================================

    def show_saved(self, files):

        if not files:
            return

        saved_file = Path(files[0])

        dialog = tk.Toplevel(self.root)
        dialog.title("Saved Successfully")

        self.make_fullscreen(dialog)

        frame = ttk.Frame(
            dialog,
            padding=35
        )

        frame.place(
            relx=0.5,
            rely=0.5,
            anchor="center"
        )

        ttk.Label(
            frame,
            text="Saved Successfully",
            font=("Arial", 24, "bold"),
            foreground="#198754"
        ).pack(pady=(0, 18))

        ttk.Label(
            frame,
            text=saved_file.name,
            font=("Arial", 13, "bold")
        ).pack(pady=5)

        ttk.Label(
            frame,
            text=str(saved_file.parent),
            font=("Arial", 11),
            wraplength=900,
            justify="center"
        ).pack(pady=(0, 20))

        feedback = tk.StringVar(value="")

        def open_saved(target):

            try:

                if not target.exists():
                    feedback.set("The selected location no longer exists.")
                    return

                open_path(target)

                feedback.set("")

            except Exception:

                feedback.set(
                    "Unable to open the selected file or folder."
                )

        buttons = ttk.Frame(frame)
        buttons.pack(pady=12)

        tb.Button(
            buttons,
            text="Open Output Folder",
            bootstyle="secondary-outline",
            command=lambda: open_saved(saved_file.parent)
        ).pack(
            side="left",
            padx=6
        )

        tb.Button(
            buttons,
            text="Open File",
            bootstyle="success-outline",
            command=lambda: open_saved(saved_file)
        ).pack(
            side="left",
            padx=6
        )

        tb.Button(
            buttons,
            text="OK",
            bootstyle="primary",
            command=dialog.destroy,
            width=12
        ).pack(
            side="left",
            padx=6
        )

        ttk.Label(
            frame,
            textvariable=feedback,
            foreground="#B91C1C",
            wraplength=800
        ).pack(pady=8)

        dialog.bind(
            "<Return>",
            lambda event: dialog.destroy()
        )

        self.root.wait_window(dialog)

    def close_app(self):

        if self.processing_job is not None:

            if not self.cancel_processing():
                return

        elif self.busy:

            self.status.set("Finishing report export...")
            return

        self.root.destroy()


# ==================================================
# APPLICATION ENTRY POINT
# ==================================================



def portable_self_test():

    try:

        from PIL import Image, ImageDraw, ImageFont

        import pytesseract

        from report_generator import configure_ocr

        configure_ocr()

        from pdf_extractor_legacy import engine

        image = Image.new(
            "RGB", (850, 160), "white"
        )

        draw = ImageDraw.Draw(image)

        if sys.platform == "darwin":
            font = ImageFont.load_default(size=60)
        else:
            font = ImageFont.truetype(
                str(
                    Path(os.environ.get("WINDIR", r"C:\\Windows"))
                    / "Fonts"
                    / "arial.ttf"
                ),
                60
            )

        draw.text(
            (25, 35),
            "TEST 12345",
            fill="black",
            font=font
        )

        tesseract_result = pytesseract.image_to_string(
            image,
            lang="eng",
            config="--psm 7"
        )

        if "12345" not in tesseract_result:
            return 11

        result = engine(
            image,
            use_det=True,
            use_cls=True,
            use_rec=True
        )

        recognized = " ".join(result.txts or [])

        if "12345" not in recognized:
            return 12

        return 0

    except Exception:

        return 13


if __name__ == "__main__":

    if "--self-test" in sys.argv:

        sys.exit(portable_self_test())

    root = TkinterDnD.Tk()
    style = tb.Style(theme="flatly")

    app = PSQAApp(root)

    root.mainloop()