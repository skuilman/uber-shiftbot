import subprocess
import threading
import time
import sys
import json
import calendar
import random
from pathlib import Path
from datetime import datetime, timedelta, date
import tkinter as tk
from tkinter import ttk, messagebox

PACKAGE_NAME = "com.ubercab.driver"
SCRIPT_PATH = Path(__file__).with_name("shiftgrabber.py")
OPEN_UBER_PATH = Path(__file__).with_name("openuber.py")
SETTINGS_PATH = Path(__file__).with_name("shiftbot_settings.json")


class ShiftBotApp:
    DISPLAY_PRIORITY_MAP = {
        "zeer_hoog": "+++++",
        "hoog": "++++",
        "middel": "+++",
        "laag": "++",
        "zeer_laag": "+",
        "": ""
    }

    INTERNAL_PRIORITY_MAP = {
        "+++++": "zeer_hoog",
        "++++": "hoog",
        "+++": "middel",
        "++": "laag",
        "+": "zeer_laag",
        "": ""
    }

    WEEKDAY_MAP_NL = {
        0: "Ma",
        1: "Di",
        2: "Wo",
        3: "Do",
        4: "Vr",
        5: "Za",
        6: "Zo",
    }

    DEFAULT_RANDOM_PERCENT = 25

    PREFERRED_SHIFT_OPTIONS = [
        "11:00-16:00",
        "11:00-15:00",
        "11:00-14:00",
        "12:30-15:30",
        "17:00-22:00",
        "18:00-22:00",
        "17:30-21:30",
        "18:30-21:30",
        "19:00-22:00",
    ]

    LUNCH_SHIFTS = {
        "11:00-16:00",
        "11:00-15:00",
        "11:00-14:00",
        "12:30-15:30",
    }

    EVENING_SHIFTS = {
        "17:00-22:00",
        "18:00-22:00",
        "17:30-21:30",
        "18:30-21:30",
        "19:00-22:00",
    }

    TRACKED_STATUS_CLICKED = "Clicked"
    TRACKED_STATUS_RESERVED = "Reserved"

    def __init__(self, root):
        self.root = root
        self.root.title("Shiftgrabber - Shifts at the tap of a button")
        self.root.geometry("1800x720")

        self.running = False
        self.autosave_job = None
        self.pref_refresh_job = None
        self.current_shifts = []
        self.claim_preferences = {}
        self.preferred_shifts_by_day = {}

        self.tracked_clicked_shifts = {}
        self.day_reserved_counts = {}

        self.claim_editor = None
        self.claim_editor_item = None
        self.claim_editor_var = tk.StringVar()

        self.clock_var = tk.StringVar(value="")
        self.pref_vars = {}
        self.week_view_mode = tk.StringVar(value="this_week")
        self.week_label_var = tk.StringVar(value="")

        self.skip_open_app_var = tk.BooleanVar(value=False)
        self.skip_open_app_var.trace_add("write", self.schedule_autosave)

        self.open_app_process = None
        self.grabber_process = None
        self.process_lock = threading.Lock()

        self.build_ui()
        self.load_settings()
        self.refresh_preferred_shifts_panel()
        self.update_clock()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def build_ui(self):
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        top = ttk.Frame(main)
        top.pack(fill="x", pady=(0, 10))

        left_top = ttk.Frame(top)
        left_top.pack(side="left", fill="x", expand=True)

        right_top = ttk.Frame(top)
        right_top.pack(side="right", anchor="e")

        ttk.Label(left_top, text="Interval (minuten):").pack(side="left")

        self.interval_var = tk.StringVar(value="10")
        self.interval_var.trace_add("write", self.schedule_autosave)
        self.interval_entry = ttk.Entry(left_top, textvariable=self.interval_var, width=8)
        self.interval_entry.pack(side="left", padx=(8, 15))

        ttk.Label(left_top, text="Starttijd:").pack(side="left")

        self.start_time_var = tk.StringVar(value="")
        self.start_time_var.trace_add("write", self.schedule_autosave)
        self.start_time_entry = ttk.Entry(left_top, textvariable=self.start_time_var, width=12)
        self.start_time_entry.pack(side="left", padx=(8, 15))

        self.status_var = tk.StringVar(value="Status: Gestopt")
        self.status_label = ttk.Label(left_top, textvariable=self.status_var)
        self.status_label.pack(side="left", padx=(0, 10))

        self.canvas = tk.Canvas(left_top, width=16, height=16, highlightthickness=0)
        self.canvas.pack(side="left")
        self.indicator = self.canvas.create_oval(2, 2, 14, 14, fill="red")

        self.clock_label = ttk.Label(
            right_top,
            textvariable=self.clock_var,
            font=("Consolas", 30, "bold")
        )
        self.clock_label.pack(side="right")

        btn_frame = ttk.Frame(main)
        btn_frame.pack(fill="x", pady=(0, 10))

        self.start_btn = ttk.Button(btn_frame, text="Start", command=self.start_bot)
        self.start_btn.pack(side="left", padx=5)

        self.stop_btn = ttk.Button(btn_frame, text="Stop", command=self.stop_bot, state="disabled")
        self.stop_btn.pack(side="left", padx=5)

        self.kill_btn = ttk.Button(btn_frame, text="Kill", command=self.kill_bot, state="disabled")
        self.kill_btn.pack(side="left", padx=5)

        self.skip_open_app_checkbox = ttk.Checkbutton(
            btn_frame,
            text="Uber app is al open (skip openen)",
            variable=self.skip_open_app_var
        )
        self.skip_open_app_checkbox.pack(side="left", padx=(15, 5))

        days_frame = ttk.LabelFrame(main, text="Te scannen dagen", padding=10)
        days_frame.pack(fill="x", pady=(0, 10))

        self.days_var = tk.StringVar()
        self.days_var.trace_add("write", self.schedule_autosave)
        self.days_entry = ttk.Entry(days_frame, textvariable=self.days_var, width=60)
        self.days_entry.pack(fill="x", pady=(6, 8))

        self.repeat_mode_var = tk.BooleanVar(value=False)
        self.repeat_mode_var.trace_add("write", self.schedule_autosave)

        self.repeat_checkbox = ttk.Checkbutton(
            days_frame,
            text="Repeat mode",
            variable=self.repeat_mode_var
        )
        self.repeat_checkbox.pack(anchor="w", pady=(0, 4))

        paned = ttk.PanedWindow(main, orient="horizontal")
        paned.pack(fill="both", expand=True)

        log_frame = ttk.LabelFrame(paned, text="Log", padding=8)
        paned.add(log_frame, weight=1)

        self.log_box = tk.Text(log_frame, state="disabled", wrap="word")
        self.log_box.pack(side="left", fill="both", expand=True)

        log_scrollbar = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=log_scrollbar.set)
        log_scrollbar.pack(side="right", fill="y")

        shifts_frame = ttk.LabelFrame(paned, text="Geklikte reserveringen", padding=8)
        paned.add(shifts_frame, weight=1)

        columns = ("dag_raw", "shift", "status", "prio")
        self.shifts_tree = ttk.Treeview(
            shifts_frame,
            columns=columns,
            show="headings"
        )

        style = ttk.Style()
        style.configure("Treeview", rowheight=22)

        self.day_header_font = ("Segoe UI", 10, "bold")

        self.shifts_tree.heading("dag_raw", text="")
        self.shifts_tree.column("dag_raw", width=0, stretch=False)

        self.shifts_tree.heading("shift", text="")
        self.shifts_tree.heading("status", text="")
        self.shifts_tree.heading("prio", text="")

        self.shifts_tree.column("shift", width=220, anchor="w")
        self.shifts_tree.column("status", width=140, anchor="w")
        self.shifts_tree.column("prio", width=120, anchor="w")

        shifts_scrollbar = ttk.Scrollbar(shifts_frame, orient="vertical", command=self.shifts_tree.yview)
        self.shifts_tree.configure(yscrollcommand=shifts_scrollbar.set)

        self.shifts_tree.pack(side="left", fill="both", expand=True)
        shifts_scrollbar.pack(side="right", fill="y")

        self.shifts_tree.tag_configure("clicked", foreground="#005bbb", background="#eaf2ff")
        self.shifts_tree.tag_configure("reserved_confirmed", foreground="green")
        self.shifts_tree.tag_configure("onbekend", foreground="gray")
        self.shifts_tree.tag_configure("separator", foreground="#cfcfcf", background="#ffffff")
        self.shifts_tree.tag_configure("zeer_hoog", foreground="#b30000")
        self.shifts_tree.tag_configure("hoog", foreground="#d60000")
        self.shifts_tree.tag_configure("middel", foreground="#b26b00")
        self.shifts_tree.tag_configure("laag", foreground="#666666")
        self.shifts_tree.tag_configure("zeer_laag", foreground="#999999")
        self.shifts_tree.tag_configure("dagheader", foreground="#4a4a4a", font=self.day_header_font)

        self.shifts_tree.bind("<Button-1>", self.on_tree_click)

        pref_frame = ttk.LabelFrame(paned, text="Voorkeursshifts per dag", padding=8)
        paned.add(pref_frame, weight=1)

        pref_toolbar = ttk.Frame(pref_frame)
        pref_toolbar.pack(fill="x", pady=(0, 8))

        ttk.Button(
            pref_toolbar,
            text="Deze week",
            command=lambda: self.set_week_view("this_week")
        ).pack(side="left", padx=(0, 6))

        ttk.Button(
            pref_toolbar,
            text="Volgende week",
            command=lambda: self.set_week_view("next_week")
        ).pack(side="left", padx=(0, 12))

        ttk.Label(
            pref_toolbar,
            textvariable=self.week_label_var
        ).pack(side="left", padx=(8, 0))

        self.pref_canvas = tk.Canvas(pref_frame, highlightthickness=0)
        self.pref_canvas.pack(side="left", fill="both", expand=True)

        self.pref_scrollbar = ttk.Scrollbar(pref_frame, orient="vertical", command=self.pref_canvas.yview)
        self.pref_scrollbar.pack(side="right", fill="y")

        self.pref_canvas.configure(yscrollcommand=self.pref_scrollbar.set)

        self.pref_scrollable = ttk.Frame(self.pref_canvas)
        self.pref_canvas_window = self.pref_canvas.create_window(
            (0, 0),
            window=self.pref_scrollable,
            anchor="nw"
        )

        self.pref_scrollable.bind("<Configure>", self._on_pref_frame_configure)
        self.pref_canvas.bind("<Configure>", self._on_pref_canvas_configure)

        self.pref_canvas.bind_all("<MouseWheel>", self._on_mousewheel, add="+")
        self.pref_canvas.bind_all("<Button-4>", self._on_mousewheel_linux, add="+")
        self.pref_canvas.bind_all("<Button-5>", self._on_mousewheel_linux, add="+")

    def _on_pref_frame_configure(self, event=None):
        bbox = self.pref_canvas.bbox("all")
        if bbox:
            self.pref_canvas.configure(scrollregion=bbox)

    def _on_pref_canvas_configure(self, event):
        self.pref_canvas.itemconfigure(self.pref_canvas_window, width=event.width)

    def _is_widget_inside_pref_panel(self, widget):
        current = widget
        while current is not None:
            if current == self.pref_canvas or current == self.pref_scrollable:
                return True
            current = current.master
        return False

    def _on_mousewheel(self, event):
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        if widget is None:
            return
        if not self._is_widget_inside_pref_panel(widget):
            return

        delta = event.delta
        if delta == 0:
            return

        step = -1 if delta > 0 else 1
        self.pref_canvas.yview_scroll(step, "units")

    def _on_mousewheel_linux(self, event):
        widget = self.root.winfo_containing(event.x_root, event.y_root)
        if widget is None:
            return
        if not self._is_widget_inside_pref_panel(widget):
            return

        if event.num == 4:
            self.pref_canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self.pref_canvas.yview_scroll(1, "units")

    def update_clock(self):
        self.clock_var.set(datetime.now().strftime("%H:%M:%S"))
        self.root.after(1000, self.update_clock)

    def schedule_autosave(self, *args):
        if self.autosave_job is not None:
            self.root.after_cancel(self.autosave_job)
        self.autosave_job = self.root.after(500, self.save_settings)

        if self.pref_refresh_job is not None:
            self.root.after_cancel(self.pref_refresh_job)
        self.pref_refresh_job = self.root.after(300, self.refresh_preferred_shifts_panel)

    def normalize_claim_preferences(self, prefs):
        normalized = {}

        for key, value in (prefs or {}).items():
            if not isinstance(key, str):
                continue

            if not isinstance(value, str):
                value = str(value)

            value = value.strip()

            if value in ("zeer_hoog", "hoog", "middel", "laag", "zeer_laag", ""):
                normalized[key] = value
            elif value in self.INTERNAL_PRIORITY_MAP:
                normalized[key] = self.INTERNAL_PRIORITY_MAP[value]

        return normalized

    def normalize_preferred_shifts_by_day(self, data):
        normalized = {}

        if not isinstance(data, dict):
            return normalized

        for day, shifts in data.items():
            if not isinstance(shifts, list):
                continue

            clean_day = str(day).strip()
            clean_shifts = []

            for shift in shifts:
                shift = str(shift).strip()
                if shift in self.PREFERRED_SHIFT_OPTIONS and shift not in clean_shifts:
                    clean_shifts.append(shift)

            normalized[clean_day] = clean_shifts

        return normalized

    def normalize_tracked_clicked_shifts(self, data):
        normalized = {}

        if not isinstance(data, dict):
            return normalized

        for key, item in data.items():
            if not isinstance(item, dict):
                continue

            day = str(item.get("day", "")).strip()
            time_range = str(item.get("time_range", "")).strip()
            status = str(item.get("status", "")).strip()
            claim_level = str(item.get("claim_level", "")).strip()
            last_update = str(item.get("last_update", "")).strip()

            if not day or not time_range:
                continue

            if status not in (self.TRACKED_STATUS_CLICKED, self.TRACKED_STATUS_RESERVED):
                status = self.TRACKED_STATUS_CLICKED

            if claim_level not in ("zeer_hoog", "hoog", "middel", "laag", "zeer_laag", ""):
                claim_level = ""

            normalized[f"{day}|{time_range}"] = {
                "day": day,
                "time_range": time_range,
                "status": status,
                "claim_level": claim_level,
                "last_update": last_update,
            }

        return normalized

    def normalize_day_reserved_counts(self, data):
        normalized = {}

        if not isinstance(data, dict):
            return normalized

        for day, count in data.items():
            clean_day = str(day).strip()
            try:
                normalized[clean_day] = max(0, int(count))
            except Exception:
                normalized[clean_day] = 0

        return normalized

    def _shift_month(self, year, month, offset):
        month += offset
        while month < 1:
            month += 12
            year -= 1
        while month > 12:
            month -= 12
            year += 1
        return year, month

    def resolve_shift_date(self, day_number):
        today = date.today()
        candidates = []

        for month_offset in (-1, 0, 1):
            year, month = self._shift_month(today.year, today.month, month_offset)
            _, last_day = calendar.monthrange(year, month)

            if 1 <= day_number <= last_day:
                candidate = date(year, month, day_number)
                diff_days = abs((candidate - today).days)
                candidates.append((diff_days, candidate))

        if not candidates:
            return None

        candidates.sort(key=lambda x: x[0])
        return candidates[0][1]

    def format_day_with_weekday(self, day_value):
        try:
            day_number = int(str(day_value).strip())
        except Exception:
            return str(day_value)

        resolved = self.resolve_shift_date(day_number)
        if resolved is None:
            return str(day_value)

        weekday_nl = self.WEEKDAY_MAP_NL[resolved.weekday()]
        return f"{weekday_nl} {resolved.day:02d}-{resolved.month:02d}"

    def format_actual_date_with_weekday(self, dt: date):
        weekday_nl = self.WEEKDAY_MAP_NL[dt.weekday()]
        return f"{weekday_nl} {dt.day:02d}-{dt.month:02d}"

    def get_preference_date_range(self):
        today = date.today()

        start_this_week = today - timedelta(days=today.weekday())
        end_this_week = start_this_week + timedelta(days=6)

        if self.week_view_mode.get() == "next_week":
            start_date = start_this_week + timedelta(days=7)
            end_date = start_date + timedelta(days=6)
        else:
            start_date = start_this_week
            end_date = end_this_week

        dates = []
        current = start_date
        while current <= end_date:
            dates.append(current)
            current += timedelta(days=1)

        return dates

    def get_preference_panel_day_keys(self):
        return [str(d.day) for d in self.get_preference_date_range()]

    def set_week_view(self, mode):
        if mode not in ("this_week", "next_week"):
            return

        self.week_view_mode.set(mode)
        self.refresh_preferred_shifts_panel()

    def parse_days_input(self):
        raw = self.days_var.get().strip()

        if not raw:
            raise ValueError("Geen dagen ingevuld")

        parts = [p.strip() for p in raw.split(",") if p.strip()]
        if not parts:
            raise ValueError("Geen dagen ingevuld")

        cleaned = []
        for part in parts:
            if not part.isdigit():
                raise ValueError(f"Ongeldige dag: {part}")

            day = int(part)
            if day < 1 or day > 31:
                raise ValueError(f"Ongeldige dag: {part}")

            cleaned.append(str(day))

        return cleaned

    def get_selected_days_safe(self):
        try:
            return self.parse_days_input()
        except Exception:
            return []

    def get_days_raw_for_script(self):
        days = self.parse_days_input()
        return ",".join(days)

    def parse_start_time(self):
        raw = self.start_time_var.get().strip()
        if not raw:
            return None

        try:
            if "." in raw:
                parsed = datetime.strptime(raw, "%H:%M:%S.%f")
            else:
                parsed = datetime.strptime(raw, "%H:%M:%S")

            return parsed.time()
        except ValueError:
            raise ValueError("Ongeldige starttijd. Gebruik HH:MM:SS of HH:MM:SS.mmm")

    def get_next_start_datetime(self):
        user_time = self.parse_start_time()
        if user_time is None:
            return None

        now = datetime.now()
        target = now.replace(
            hour=user_time.hour,
            minute=user_time.minute,
            second=user_time.second,
            microsecond=0
        )

        if target <= now:
            target += timedelta(days=1)

        return target

    def wait_until_start_time(self):
        target = self.get_next_start_datetime()
        if target is None:
            return True

        self.log(f"Wachten tot starttijd: {target.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}")
        self.set_status("Wacht op starttijd", "orange")

        while self.running:
            now = datetime.now()
            diff = (target - now).total_seconds()

            if diff <= 0:
                return True

            if diff > 1:
                sleep_time = 0.2
            elif diff > 0.1:
                sleep_time = 0.01
            else:
                sleep_time = 0.001

            self.status_var_set_threadsafe(f"Status: Wachten ({diff:.3f}s)")
            time.sleep(sleep_time)

        return False

    def get_randomized_interval_minutes(self, base_interval):
        variation = base_interval * (self.DEFAULT_RANDOM_PERCENT / 100.0)
        randomized = random.uniform(base_interval - variation, base_interval + variation)
        return max(0.1, randomized)

    def save_settings(self):
        try:
            data = {
                "interval": self.interval_var.get().strip(),
                "days_raw": self.days_var.get().strip(),
                "start_time": self.start_time_var.get().strip(),
                "repeat_mode": self.repeat_mode_var.get(),
                "skip_open_app": self.skip_open_app_var.get(),
                "claim_preferences": self.normalize_claim_preferences(self.claim_preferences),
                "preferred_shifts_by_day": self.normalize_preferred_shifts_by_day(self.preferred_shifts_by_day),
                "tracked_clicked_shifts": self.normalize_tracked_clicked_shifts(self.tracked_clicked_shifts),
                "day_reserved_counts": self.normalize_day_reserved_counts(self.day_reserved_counts),
            }

            with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

            self.autosave_job = None
        except Exception as e:
            self.log(f"Kon instellingen niet opslaan: {e}")

    def load_settings(self):
        if not SETTINGS_PATH.exists():
            return

        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)

            self.interval_var.set(data.get("interval", "10"))
            self.days_var.set(data.get("days_raw", ""))
            self.start_time_var.set(data.get("start_time", ""))
            self.repeat_mode_var.set(bool(data.get("repeat_mode", False)))
            self.skip_open_app_var.set(bool(data.get("skip_open_app", False)))
            self.claim_preferences = self.normalize_claim_preferences(
                data.get("claim_preferences", {}) or {}
            )
            self.preferred_shifts_by_day = self.normalize_preferred_shifts_by_day(
                data.get("preferred_shifts_by_day", {}) or {}
            )

            self.tracked_clicked_shifts = self.normalize_tracked_clicked_shifts(
                data.get("tracked_clicked_shifts", {}) or {}
            )
            self.day_reserved_counts = self.normalize_day_reserved_counts(
                data.get("day_reserved_counts", {}) or {}
            )

            self.log("Instellingen geladen")
            self.update_shifts_table()
        except Exception as e:
            self.log(f"Kon instellingen niet laden: {e}")

    def remove_day_from_scan_list(self, day_to_remove):
        day_to_remove = str(day_to_remove).strip()
        if not day_to_remove:
            return

        current_days = [d.strip() for d in self.days_var.get().split(",") if d.strip()]
        new_days = [d for d in current_days if d != day_to_remove]

        if new_days != current_days:
            self.days_var.set(",".join(new_days))
            self.save_settings()
            self.log(f"Dag {day_to_remove} verwijderd uit te scannen dagen")

    def log(self, msg):
        timestamp = time.strftime("%H:%M:%S")
        line = f"[{timestamp}] {msg}\n"

        def write():
            self.log_box.config(state="normal")
            self.log_box.insert("end", line)
            self.log_box.see("end")
            self.log_box.config(state="disabled")

        self.root.after(0, write)

    def status_var_set_threadsafe(self, value):
        self.root.after(0, lambda: self.status_var.set(value))

    def set_status(self, text, color):
        def update():
            self.status_var.set(f"Status: {text}")
            self.canvas.itemconfig(self.indicator, fill=color)

        self.root.after(0, update)

    def _set_process(self, attr_name, process):
        with self.process_lock:
            setattr(self, attr_name, process)

    def _clear_process(self, attr_name, process):
        with self.process_lock:
            current = getattr(self, attr_name)
            if current is process:
                setattr(self, attr_name, None)

    def _terminate_process(self, process, name="proces"):
        if process is None:
            return

        try:
            if process.poll() is not None:
                return

            self.log(f"{name} stoppen...")
            process.terminate()

            try:
                process.wait(timeout=1.5)
                self.log(f"{name} gestopt")
            except subprocess.TimeoutExpired:
                self.log(f"{name} reageert niet, kill...")
                process.kill()
                process.wait(timeout=1.5)
                self.log(f"{name} geforceerd gestopt")
        except Exception as e:
            self.log(f"Kon {name} niet stoppen: {e}")

    def kill_active_processes(self):
        with self.process_lock:
            open_proc = self.open_app_process
            grabber_proc = self.grabber_process

        self._terminate_process(open_proc, "openuber.py")
        self._terminate_process(grabber_proc, "shiftgrabber.py")

    def destroy_claim_editor(self):
        if self.claim_editor is not None:
            try:
                self.claim_editor.destroy()
            except Exception:
                pass
        self.claim_editor = None
        self.claim_editor_item = None

    def on_tree_click(self, event):
        item_id = self.shifts_tree.identify_row(event.y)
        col_id = self.shifts_tree.identify_column(event.x)

        self.destroy_claim_editor()

        if not item_id:
            return

        if col_id != "#4":
            return

        item = self.shifts_tree.item(item_id)

        tags = item.get("tags", ())
        if "dagheader" in tags or "separator" in tags:
            return

        values = item.get("values")
        if not values:
            return

        day = str(values[0]).strip()
        time_range = str(values[1]).strip()

        if not day or not time_range or time_range == "Nog geen shifts":
            return

        bbox = self.shifts_tree.bbox(item_id, col_id)
        if not bbox:
            return

        x, y, width, height = bbox

        key = f"{day}|{time_range}"
        current_value = self.claim_preferences.get(key, "")

        display_value = self.DISPLAY_PRIORITY_MAP.get(current_value, "")
        self.claim_editor_var.set(display_value)

        self.claim_editor = ttk.Combobox(
            self.shifts_tree,
            textvariable=self.claim_editor_var,
            values=["", "+++++", "++++", "+++", "++", "+"],
            state="readonly"
        )
        self.claim_editor_item = item_id

        self.claim_editor.place(x=x, y=y, width=width, height=height)
        self.claim_editor.focus_set()

        self.claim_editor.bind(
            "<<ComboboxSelected>>",
            lambda e: self.apply_claim_editor(day, time_range)
        )
        self.claim_editor.bind("<FocusOut>", lambda e: self.destroy_claim_editor())
        self.claim_editor.bind("<Escape>", lambda e: self.destroy_claim_editor())

    def apply_claim_editor(self, day, time_range):
        display_value = self.claim_editor_var.get().strip()
        new_value = self.INTERNAL_PRIORITY_MAP.get(display_value, "")
        key = f"{day}|{time_range}"

        if new_value:
            self.claim_preferences[key] = new_value
        else:
            self.claim_preferences.pop(key, None)

        self.save_settings()

        for shift in self.current_shifts:
            if str(shift.get("day", "")) == day and str(shift.get("time_range", "")) == time_range:
                shift["claim_level"] = new_value

        if key in self.tracked_clicked_shifts:
            self.tracked_clicked_shifts[key]["claim_level"] = new_value

        self.update_shifts_table()
        self.destroy_claim_editor()

    def on_preferred_shift_toggle(self, day, shift, var):
        day = str(day)

        current = list(self.preferred_shifts_by_day.get(day, []))

        if var.get():
            if shift not in current:
                current.append(shift)
        else:
            current = [s for s in current if s != shift]

        self.preferred_shifts_by_day[day] = [
            s for s in self.PREFERRED_SHIFT_OPTIONS if s in current
        ]

        self.preferred_shifts_by_day = self.normalize_preferred_shifts_by_day(
            self.preferred_shifts_by_day
        )
        self.save_settings()

    def refresh_preferred_shifts_panel(self):
        if hasattr(self, "pref_refresh_job"):
            self.pref_refresh_job = None

        if not hasattr(self, "pref_scrollable"):
            return

        for child in self.pref_scrollable.winfo_children():
            child.destroy()

        self.pref_vars = {}
        date_range = self.get_preference_date_range()

        if not date_range:
            ttk.Label(
                self.pref_scrollable,
                text="Geen datums beschikbaar voor voorkeursshifts."
            ).pack(anchor="w", padx=6, pady=6)
            self._on_pref_frame_configure()
            return

        for dt in date_range:
            day_key = str(dt.day)

            frame = ttk.LabelFrame(
                self.pref_scrollable,
                text=self.format_actual_date_with_weekday(dt),
                padding=10
            )
            frame.pack(fill="x", pady=6, padx=4)

            existing = set(self.preferred_shifts_by_day.get(day_key, []))
            self.pref_vars[day_key] = {}

            content = ttk.Frame(frame)
            content.pack(fill="x")
            content.columnconfigure(0, weight=1)
            content.columnconfigure(1, weight=1)

            lunch = ttk.LabelFrame(content, text="Lunch", padding=8)
            lunch.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

            evening = ttk.LabelFrame(content, text="Avond", padding=8)
            evening.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

            for shift in self.PREFERRED_SHIFT_OPTIONS:
                var = tk.BooleanVar(value=shift in existing)
                self.pref_vars[day_key][shift] = var

                parent = lunch if shift in self.LUNCH_SHIFTS else evening
                ttk.Checkbutton(
                    parent,
                    text=shift,
                    variable=var,
                    command=lambda d=day_key, s=shift, v=var: self.on_preferred_shift_toggle(d, s, v)
                ).pack(anchor="w", pady=2)

        self.root.after(10, self._on_pref_frame_configure)

    def _merge_shift_updates_into_tracked_list(self, shifts):
        for item in shifts:
            if not isinstance(item, dict):
                continue

            if item.get("__type") == "day_summary":
                continue

            day = str(item.get("day", "")).strip()
            time_range = str(item.get("time_range", "")).strip()

            if not day or not time_range:
                continue

            key = f"{day}|{time_range}"
            chosen = bool(item.get("chosen", False))

            saved_claim = self.claim_preferences.get(key, "")
            claim_level = str(item.get("claim_level", "")).strip() or saved_claim

            existing = self.tracked_clicked_shifts.get(key)

            if chosen:
                if existing is None:
                    self.tracked_clicked_shifts[key] = {
                        "day": day,
                        "time_range": time_range,
                        "status": self.TRACKED_STATUS_CLICKED,
                        "claim_level": claim_level,
                        "last_update": item.get("last_update", ""),
                    }
                else:
                    existing["day"] = day
                    existing["time_range"] = time_range
                    if existing.get("status") != self.TRACKED_STATUS_RESERVED:
                        existing["status"] = self.TRACKED_STATUS_CLICKED
                    existing["claim_level"] = claim_level
                    existing["last_update"] = item.get("last_update", "")

            elif existing is not None:
                if claim_level:
                    existing["claim_level"] = claim_level
                if item.get("last_update"):
                    existing["last_update"] = item.get("last_update", "")

    def _extract_reserved_count_for_day(self, shifts):
        counts = {}

        for item in shifts:
            if not isinstance(item, dict):
                continue

            if item.get("__type") != "day_summary":
                continue

            day = str(item.get("day", "")).strip()
            if not day:
                continue

            try:
                counts[day] = int(item.get("reserved_count", 0))
            except Exception:
                counts[day] = 0

        return counts

    def _promote_clicked_shifts_by_day_count_delta(self, new_reserved_counts):
        all_days = set(self.day_reserved_counts.keys()) | set(new_reserved_counts.keys())

        for day in all_days:
            old_count = int(self.day_reserved_counts.get(day, 0))
            new_count = int(new_reserved_counts.get(day, 0))
            delta = new_count - old_count

            if delta <= 0:
                continue

            candidates = []
            for key, tracked in self.tracked_clicked_shifts.items():
                if str(tracked.get("day", "")).strip() != str(day):
                    continue
                if tracked.get("status") != self.TRACKED_STATUS_CLICKED:
                    continue
                candidates.append((key, tracked))

            candidates.sort(
                key=lambda kv: (
                    kv[1].get("last_update", ""),
                    kv[1].get("time_range", "")
                )
            )

            for key, tracked in candidates[:delta]:
                tracked["status"] = self.TRACKED_STATUS_RESERVED

        self.day_reserved_counts = dict(new_reserved_counts)

    def build_blocked_shifts_payload(self):
        blocked = {}

        for key, item in self.tracked_clicked_shifts.items():
            status = str(item.get("status", "")).strip()

            if status == self.TRACKED_STATUS_RESERVED:
                blocked[key] = "reserved"
            elif status == self.TRACKED_STATUS_CLICKED:
                blocked[key] = "clicked"

        return blocked

    def update_shifts_table(self):
        def refresh():
            self.destroy_claim_editor()

            for item in self.shifts_tree.get_children():
                self.shifts_tree.delete(item)

            tracked = list(self.tracked_clicked_shifts.values())

            if not tracked:
                self.shifts_tree.insert(
                    "",
                    "end",
                    values=("", "Nog geen shifts", "", ""),
                    tags=("onbekend",)
                )
                return

            sorted_shifts = sorted(
                tracked,
                key=lambda s: (
                    int(str(s.get("day", "999")) if str(s.get("day", "")).isdigit() else 999),
                    str(s.get("time_range", "")),
                )
            )

            previous_day = None

            for shift in sorted_shifts:
                current_day = str(shift.get("day", ""))

                if previous_day is not None and current_day != previous_day:
                    self.shifts_tree.insert(
                        "",
                        "end",
                        values=("", "", "", ""),
                        tags=("separator",)
                    )

                if current_day != previous_day:
                    full_display_day = self.format_day_with_weekday(shift.get("day", ""))

                    self.shifts_tree.insert(
                        "",
                        "end",
                        values=(
                            shift.get("day", ""),
                            full_display_day,
                            "Status",
                            "Claim/Prio"
                        ),
                        tags=("dagheader",)
                    )

                claim_level = shift.get("claim_level", "")
                display_claim = self.DISPLAY_PRIORITY_MAP.get(claim_level, claim_level)
                status_text = shift.get("status", self.TRACKED_STATUS_CLICKED)

                tags = []
                if status_text == self.TRACKED_STATUS_RESERVED:
                    tags.append("reserved_confirmed")
                else:
                    tags.append("clicked")

                if claim_level == "zeer_hoog":
                    tags.append("zeer_hoog")
                elif claim_level == "hoog":
                    tags.append("hoog")
                elif claim_level == "middel":
                    tags.append("middel")
                elif claim_level == "laag":
                    tags.append("laag")
                elif claim_level == "zeer_laag":
                    tags.append("zeer_laag")

                self.shifts_tree.insert(
                    "",
                    "end",
                    values=(
                        shift.get("day", ""),
                        shift.get("time_range", ""),
                        status_text,
                        display_claim
                    ),
                    tags=tuple(tags)
                )

                previous_day = current_day

        self.root.after(0, refresh)

    def open_app(self):
        self.log("Uber Driver app openen via openuber.py")

        if not OPEN_UBER_PATH.exists():
            raise FileNotFoundError(f"Bestand niet gevonden: {OPEN_UBER_PATH}")

        process = subprocess.Popen(
            [sys.executable, "-u", str(OPEN_UBER_PATH)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1
        )
        self._set_process("open_app_process", process)

        try:
            t_out = threading.Thread(
                target=self._stream_reader,
                args=(process.stdout, False),
                daemon=True
            )
            t_err = threading.Thread(
                target=self._stream_reader,
                args=(process.stderr, True),
                daemon=True
            )

            t_out.start()
            t_err.start()

            process.wait()
            t_out.join(timeout=1)
            t_err.join(timeout=1)

            if not self.running and process.returncode is not None:
                return

            if process.returncode != 0:
                raise RuntimeError(f"openuber.py stopte met code {process.returncode}")
        finally:
            self._clear_process("open_app_process", process)

    def prepare_for_start(self):
        try:
            self.set_status("Voorbereiden", "orange")

            if self.skip_open_app_var.get():
                self.log("Voorbereiden: Uber app openen overgeslagen (app is al open)")
            else:
                self.log("Voorbereiden: Uber app openen...")
                self.open_app()
                time.sleep(2.0)

            self.log("Voorbereiden voltooid, wacht op startmoment...")
            return True
        except Exception as e:
            self.set_status("Fout", "red")
            self.log(f"Fout tijdens voorbereiden: {e}")
            return False

    def _handle_shift_json(self, payload):
        try:
            data = json.loads(payload)

            if not isinstance(data, list):
                self.log("SHIFTBOT_JSON payload is geen lijst")
                return

            for item in data:
                if isinstance(item, dict) and item.get("__type") != "day_summary":
                    key = f"{item.get('day', '')}|{item.get('time_range', '')}"
                    saved_pref = self.claim_preferences.get(key, "")
                    if saved_pref and not item.get("claim_level"):
                        item["claim_level"] = saved_pref

            self.current_shifts = data
            self._merge_shift_updates_into_tracked_list(data)

            new_reserved_counts = self._extract_reserved_count_for_day(data)
            self._promote_clicked_shifts_by_day_count_delta(new_reserved_counts)

            self.update_shifts_table()
            self.save_settings()

            clicked_now = len([
                x for x in data
                if isinstance(x, dict)
                and x.get("__type") != "day_summary"
                and x.get("chosen", False)
            ])

            reserved_total = len([
                x for x in self.tracked_clicked_shifts.values()
                if x.get("status") == self.TRACKED_STATUS_RESERVED
            ])

            tracked_total = len(self.tracked_clicked_shifts)

            self.log(
                f"{clicked_now} nieuw geklikt | "
                f"{reserved_total}/{tracked_total} bevestigd"
            )

        except Exception as e:
            self.log(f"Kon shift JSON niet verwerken: {e}")

    def _stream_reader(self, stream, is_error=False):
        try:
            for line in iter(stream.readline, ''):
                line = line.rstrip()
                if not line:
                    continue

                if not is_error and line.startswith("SHIFTBOT_JSON:"):
                    payload = line[len("SHIFTBOT_JSON:"):]
                    self._handle_shift_json(payload)
                    continue

                if not is_error and line.startswith("SHIFTBOT_REMOVE_DAY:"):
                    day_to_remove = line[len("SHIFTBOT_REMOVE_DAY:"):].strip()
                    self.root.after(0, lambda d=day_to_remove: self.remove_day_from_scan_list(d))
                    continue

                if is_error:
                    self.log(f"ERR: {line}")
                else:
                    self.log(line)
        finally:
            stream.close()

    def run_grabber(self):
        days_raw = self.get_days_raw_for_script()
        normalized_prefs = self.normalize_claim_preferences(self.claim_preferences)
        normalized_preferred = self.normalize_preferred_shifts_by_day(self.preferred_shifts_by_day)
        blocked_shifts = self.build_blocked_shifts_payload()

        claim_json = json.dumps(normalized_prefs, ensure_ascii=False)
        preferred_json = json.dumps(normalized_preferred, ensure_ascii=False)
        blocked_json = json.dumps(blocked_shifts, ensure_ascii=False)

        self.log(
            f"Shiftgrabber starten | dagen: {days_raw} | "
            f"prioriteiten: {len(normalized_prefs)} | "
            f"voorkeurdagen: {len(normalized_preferred)} | "
            f"geblokkeerd: {len(blocked_shifts)}"
        )

        process = subprocess.Popen(
            [sys.executable, "-u", str(SCRIPT_PATH), days_raw, claim_json, preferred_json, blocked_json],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1
        )
        self._set_process("grabber_process", process)

        try:
            t_out = threading.Thread(
                target=self._stream_reader,
                args=(process.stdout, False),
                daemon=True
            )
            t_err = threading.Thread(
                target=self._stream_reader,
                args=(process.stderr, True),
                daemon=True
            )

            t_out.start()
            t_err.start()

            process.wait()
            t_out.join(timeout=1)
            t_err.join(timeout=1)

            if not self.running and process.returncode is not None:
                return

            if process.returncode != 0:
                raise RuntimeError(f"shiftgrabber.py stopte met code {process.returncode}")

            self.log("Shiftgrabber klaar")
        finally:
            self._clear_process("grabber_process", process)

    def run_once(self):
        try:
            self.set_status("Scannen", "orange")
            self.run_grabber()
            self.set_status("Actief", "green")
        except Exception as e:
            self.set_status("Fout", "red")
            self.log(f"Fout: {e}")

    def loop(self):
        self.log("Bot gestart")
        self.set_status("Actief", "green")

        try:
            has_start_time = self.parse_start_time() is not None
        except ValueError as e:
            self.set_status("Fout", "red")
            self.log(str(e))
            self.root.after(0, lambda: self.start_btn.config(state="normal"))
            self.root.after(0, lambda: self.stop_btn.config(state="disabled"))
            self.root.after(0, lambda: self.kill_btn.config(state="disabled"))
            self.running = False
            return

        if has_start_time:
            prepared = self.prepare_for_start()
            if not prepared:
                self.running = False
                self.root.after(0, lambda: self.start_btn.config(state="normal"))
                self.root.after(0, lambda: self.stop_btn.config(state="disabled"))
                self.root.after(0, lambda: self.kill_btn.config(state="disabled"))
                self.log("Bot gestopt")
                return

        should_continue = self.wait_until_start_time()
        if not should_continue:
            self.set_status("Gestopt", "red")
            self.root.after(0, lambda: self.start_btn.config(state="normal"))
            self.root.after(0, lambda: self.stop_btn.config(state="disabled"))
            self.root.after(0, lambda: self.kill_btn.config(state="disabled"))
            self.log("Bot gestopt")
            return

        while self.running:
            if not has_start_time and not self.skip_open_app_var.get():
                try:
                    self.set_status("Voorbereiden", "orange")
                    self.open_app()
                    time.sleep(2.0)
                except Exception as e:
                    self.set_status("Fout", "red")
                    self.log(f"Fout tijdens openen app: {e}")
                    break
            elif not has_start_time and self.skip_open_app_var.get():
                self.log("Uber app openen overgeslagen (app is al open)")

            if not self.running:
                break

            self.run_once()

            try:
                base_interval = float(self.interval_var.get())
                if base_interval <= 0:
                    raise ValueError
            except Exception:
                self.log("Ongeldig interval")
                break

            if self.repeat_mode_var.get():
                time.sleep(0.02)
                continue

            interval = self.get_randomized_interval_minutes(base_interval)

            self.log(
                f"Wachten {interval:.2f} minuten "
                f"(basis: {base_interval:.2f}, random: ±{self.DEFAULT_RANDOM_PERCENT}%)..."
            )

            total_sleep_seconds = max(1, int(interval * 60))

            for _ in range(total_sleep_seconds):
                if not self.running:
                    break
                time.sleep(1)

        self.set_status("Gestopt", "red")
        self.root.after(0, lambda: self.start_btn.config(state="normal"))
        self.root.after(0, lambda: self.stop_btn.config(state="disabled"))
        self.root.after(0, lambda: self.kill_btn.config(state="disabled"))
        self.log("Bot gestopt")

    def start_bot(self):
        if self.running:
            return

        try:
            val = float(self.interval_var.get())
            if val <= 0:
                raise ValueError("Ongeldig interval")

            self.parse_days_input()
            self.parse_start_time()
        except ValueError as e:
            msg = str(e)
            if "dag" in msg.lower() or "dagen" in msg.lower():
                messagebox.showerror("Fout", msg)
            elif "starttijd" in msg.lower():
                messagebox.showerror("Fout", msg)
            else:
                messagebox.showerror("Fout", "Ongeldig interval")
            return

        self.save_settings()

        self.running = True
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.kill_btn.config(state="normal")

        threading.Thread(target=self.loop, daemon=True).start()

    def stop_bot(self):
        if not self.running:
            return
        self.running = False
        self.log("Stop aangevraagd")

    def kill_bot(self):
        self.log("Kill aangevraagd")
        self.running = False

        def do_kill():
            self.kill_active_processes()
            self.root.after(0, lambda: self.start_btn.config(state="normal"))
            self.root.after(0, lambda: self.stop_btn.config(state="disabled"))
            self.root.after(0, lambda: self.kill_btn.config(state="disabled"))
            self.set_status("Geforceerd gestopt", "red")
            self.log("Bot geforceerd gestopt")

        threading.Thread(target=do_kill, daemon=True).start()

    def on_close(self):
        self.running = False

        if self.autosave_job is not None:
            try:
                self.root.after_cancel(self.autosave_job)
            except Exception:
                pass

        if self.pref_refresh_job is not None:
            try:
                self.root.after_cancel(self.pref_refresh_job)
            except Exception:
                pass

        self.kill_active_processes()
        self.save_settings()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = ShiftBotApp(root)
    root.mainloop()