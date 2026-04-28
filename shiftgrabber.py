import uiautomator2 as u2
import time
from datetime import datetime
import xml.etree.ElementTree as ET
import re
import sys
import json
from typing import Dict, Optional, Tuple

DAY_OPEN_TIMEOUT = 0.75
DAY_RETRY_TIMEOUT = 0.2
SECOND_CLICK_DELAY = 0.20
POST_DAY_DELAY = 0.02
DAY_SWITCH_EXTRA_TAP_DELAY = 0.05

SNACKBAR_TEXT = "Je mag geen opeenvolgende tijden plannen"
NO_AVAILABILITY_TEXT = "Geen beschikbaarheid in geselecteerde zones"

SNACKBAR_SWIPE_X = 504
SNACKBAR_SWIPE_START_Y = 500
SNACKBAR_SWIPE_END_Y = 340
SNACKBAR_SWIPE_DURATION = 0.06
SNACKBAR_POST_SWIPE_DELAY = 0.03

MINIMUM_GAP_MINUTES = 60
REMOVE_DAY_WHEN_RESERVED_COUNT_IS = 2

DAY_NUM_RE = re.compile(r"^\d{1,2}$")
RESERVED_MARKER_RE = re.compile(r"^Gereserveerd \((\d+)\)$")
TIME_RANGE_SEARCH_RE = re.compile(r"(\d{1,2}:\d{2})\s*[-–]\s*(\d{1,2}:\d{2})")

KNOWN_PREFERRED_SHIFTS = {
    "11:00-16:00",
    "11:00-15:00",
    "11:00-14:00",
    "12:30-15:30",
    "17:00-22:00",
    "18:00-22:00",
    "17:30-21:30",
    "18:30-21:30",
    "19:00-22:00",
}

DAY_STRIP_MIN_Y = 200
DAY_STRIP_MAX_Y = 420
DAY_MIN_WIDTH = 70
DAY_MAX_WIDTH = 140
DAY_MIN_HEIGHT = 80
DAY_MAX_HEIGHT = 160

CONTENT_MIN_Y = 541

WEEKDAY_LETTERS = {"M", "D", "W", "T", "F", "S", "Z"}

DEBUG_DAY_DETECTION = False
DEBUG_VERBOSE_DAY_FLOW = False

CONNECT_RETRIES = 3
CONNECT_RETRY_DELAY = 1.0
UI_DUMP_RETRIES = 3
UI_DUMP_RETRY_DELAY = 0.5
ACTION_RETRIES = 2
ACTION_RETRY_DELAY = 0.4

ALL_DAYS_VISIBLE_TIMEOUT = 3.0
ALL_DAYS_VISIBLE_POLL_INTERVAL = 0.05


def log(msg: str):
    print(msg, flush=True)


def emit_shifts_json(shifts):
    print("SHIFTBOT_JSON:" + json.dumps(shifts, ensure_ascii=False), flush=True)


def emit_remove_day(day_num: str):
    print("SHIFTBOT_REMOVE_DAY:" + str(day_num), flush=True)


def connect_device():
    last_error = None
    for attempt in range(1, CONNECT_RETRIES + 1):
        try:
            dev = u2.connect()
            try:
                dev.healthcheck()
            except Exception:
                pass
            return dev
        except Exception as e:
            last_error = e
            log(f"u2 connect mislukt (poging {attempt}/{CONNECT_RETRIES}): {e}")
            time.sleep(CONNECT_RETRY_DELAY)
    raise RuntimeError(f"Kon geen verbinding maken met apparaat: {last_error}")


d = connect_device()


def reconnect_device(reason=""):
    global d
    if reason:
        log(f"Herverbinden met apparaat: {reason}")
    d = connect_device()
    return d


def safe_click(x, y):
    global d
    last_error = None
    for attempt in range(1, ACTION_RETRIES + 1):
        try:
            d.click(x, y)
            return True
        except Exception as e:
            last_error = e
            log(f"Klik mislukt op ({x}, {y}) poging {attempt}/{ACTION_RETRIES}: {e}")
            reconnect_device("klik mislukt")
            time.sleep(ACTION_RETRY_DELAY)
    log(f"Klik definitief mislukt op ({x}, {y}): {last_error}")
    return False


def safe_swipe(x1, y1, x2, y2, duration):
    global d
    last_error = None
    for attempt in range(1, ACTION_RETRIES + 1):
        try:
            d.swipe(x1, y1, x2, y2, duration)
            return True
        except Exception as e:
            last_error = e
            log(f"Swipe mislukt poging {attempt}/{ACTION_RETRIES}: {e}")
            reconnect_device("swipe mislukt")
            time.sleep(ACTION_RETRY_DELAY)
    log(f"Swipe definitief mislukt: {last_error}")
    return False


def get_selected_days_from_args(args):
    if len(args) > 0:
        raw = args[0]
        return [x.strip() for x in raw.split(",") if x.strip()]
    return []


def get_claim_preferences_from_args(args):
    if len(args) > 1:
        raw = args[1]
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def get_preferred_shifts_by_day_from_args(args):
    if len(args) > 2:
        raw = args[2]
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                normalized = {}
                for day, shifts in data.items():
                    if isinstance(shifts, list):
                        clean = []
                        for x in shifts:
                            s = normalize_time_range(str(x).strip())
                            if s and s in KNOWN_PREFERRED_SHIFTS and s not in clean:
                                clean.append(s)
                        normalized[str(day)] = clean
                return normalized
        except Exception:
            pass
    return {}


def get_blocked_shifts_from_args(args):
    if len(args) > 3:
        raw = args[3]
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                normalized = {}
                for k, v in data.items():
                    key = str(k).strip()
                    value = str(v).strip().lower()
                    if key and value in ("clicked", "reserved"):
                        normalized[key] = value
                return normalized
        except Exception:
            pass
    return {}


def parse_bounds(bounds_str: str) -> Optional[Tuple[int, int, int, int]]:
    m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds_str or "")
    if not m:
        return None
    x1, y1, x2, y2 = map(int, m.groups())
    return x1, y1, x2, y2


def center_of_bounds(bounds_str: str) -> Optional[Tuple[int, int]]:
    parsed = parse_bounds(bounds_str)
    if not parsed:
        return None
    x1, y1, x2, y2 = parsed
    return (x1 + x2) // 2, (y1 + y2) // 2


def bounds_bottom(bounds_str: str) -> int:
    parsed = parse_bounds(bounds_str)
    return parsed[3] if parsed else -1


def dump_xml_root():
    global d
    last_error = None

    for attempt in range(1, UI_DUMP_RETRIES + 1):
        try:
            xml = d.dump_hierarchy()
            root = ET.fromstring(xml)
            return xml, root
        except Exception as e:
            last_error = e
            log(f"dump_hierarchy mislukt (poging {attempt}/{UI_DUMP_RETRIES}): {e}")
            reconnect_device("dump_hierarchy mislukt")
            time.sleep(UI_DUMP_RETRY_DELAY)

    raise RuntimeError(f"Kon UI hierarchy niet ophalen: {last_error}")


def normalize_time_range(text: str) -> Optional[str]:
    text = (text or "").strip()
    m = TIME_RANGE_SEARCH_RE.search(text)
    if not m:
        return None
    return f"{m.group(1)}-{m.group(2)}"


def xml_has_snackbar(xml_text: str) -> bool:
    return SNACKBAR_TEXT in xml_text or "snackbar" in xml_text.lower()


def dismiss_snackbar():
    try:
        ok = safe_swipe(
            SNACKBAR_SWIPE_X,
            SNACKBAR_SWIPE_START_Y,
            SNACKBAR_SWIPE_X,
            SNACKBAR_SWIPE_END_Y,
            SNACKBAR_SWIPE_DURATION,
        )
        if ok:
            time.sleep(SNACKBAR_POST_SWIPE_DELAY)
        return ok
    except Exception:
        return False


def find_day_positions_from_root(root) -> Dict[str, Tuple[int, int]]:
    day_positions = {}

    for node in root.iter("node"):
        attrs = node.attrib

        if attrs.get("class") != "android.view.View":
            continue
        if attrs.get("clickable") != "true":
            continue
        if attrs.get("checkable") != "true":
            continue

        bounds = attrs.get("bounds", "")
        parsed = parse_bounds(bounds)
        if not parsed:
            continue

        x1, y1, x2, y2 = parsed
        width = x2 - x1
        height = y2 - y1

        if y1 < DAY_STRIP_MIN_Y or y2 > DAY_STRIP_MAX_Y:
            continue
        if width < DAY_MIN_WIDTH or width > DAY_MAX_WIDTH:
            continue
        if height < DAY_MIN_HEIGHT or height > DAY_MAX_HEIGHT:
            continue

        child_texts = []
        for child in node.findall("node"):
            text = (child.attrib.get("text") or "").strip()
            if text:
                child_texts.append(text)

        day_num = None
        weekday_letter_found = False

        for text in child_texts:
            if DAY_NUM_RE.fullmatch(text):
                day_num = text
            elif text in WEEKDAY_LETTERS:
                weekday_letter_found = True

        if not day_num or not weekday_letter_found:
            continue

        point = center_of_bounds(bounds)
        if point:
            day_positions[day_num] = point
            if DEBUG_DAY_DETECTION:
                log(
                    f"DAG GEVONDEN {day_num} -> bounds={bounds} "
                    f"point={point} child_texts={child_texts}"
                )

    return day_positions


def wait_for_planner_xml(timeout=5):
    start = time.time()
    while time.time() - start < timeout:
        try:
            _, root = dump_xml_root()
            if find_day_positions_from_root(root):
                return True
        except Exception as e:
            log(f"wait_for_planner_xml fout: {e}")
        time.sleep(0.1)
    return False


def get_fresh_day_positions() -> Dict[str, Tuple[int, int]]:
    _, root = dump_xml_root()
    return find_day_positions_from_root(root)


def click_day_raw(day_num: str):
    last_positions = {}

    for attempt in range(1, 4):
        try:
            last_positions = get_fresh_day_positions()
        except Exception as e:
            log(f"Dagposities verversen mislukt ({attempt}/4): {e}")
            time.sleep(0.1)
            continue

        if day_num not in last_positions:
            if DEBUG_VERBOSE_DAY_FLOW:
                log(f"Dag {day_num} niet zichtbaar in actuele dagstrip (attempt {attempt}/4)")
            time.sleep(0.1)
            continue

        x, y = last_positions[day_num]

        if y < DAY_STRIP_MIN_Y or y > DAY_STRIP_MAX_Y:
            if DEBUG_VERBOSE_DAY_FLOW:
                log(f"Onveilige dagpositie geweigerd voor dag {day_num}: ({x}, {y})")
            time.sleep(0.1)
            continue

        ok = safe_click(x, y)
        if ok:
            time.sleep(DAY_SWITCH_EXTRA_TAP_DELAY)
            return True

        time.sleep(0.1)

    if DEBUG_VERBOSE_DAY_FLOW:
        log(f"Geen bruikbare dagpositie gevonden voor dag {day_num}; laatst gezien: {last_positions}")
    return False


def prepare_day_strip_by_opening_first_day(selected_days, stop_after_seconds=None):
    if not selected_days:
        return False

    first_day = str(selected_days[0]).strip()
    selected_set = {str(day).strip() for day in selected_days if str(day).strip()}
    start = time.time()
    attempt = 0
    last_seen = {}

    while True:
        attempt += 1

        if stop_after_seconds is not None:
            elapsed = time.time() - start
            if elapsed >= stop_after_seconds:
                log(
                    f"Niet alle geselecteerde dagen zichtbaar na {elapsed:.2f}s. "
                    f"Gevraagd: {sorted(selected_set)} | zichtbaar: {sorted(last_seen.keys())}"
                )
                return False

        if not click_day_raw(first_day):
            log(f"Eerste dag {first_day} kon niet geopend worden tijdens voorbereiden (poging {attempt})")
            time.sleep(0.20)
            continue

        time.sleep(DAY_SWITCH_EXTRA_TAP_DELAY)

        try:
            positions = get_fresh_day_positions()
            last_seen = positions
            visible_days = set(positions.keys())

            if selected_set.issubset(visible_days):
                log(f"Alle geselecteerde dagen zichtbaar na {attempt} voorbereidingspogingen")
                return True

            missing = sorted(selected_set - visible_days)
            log(
                f"Voorbereiden: nog niet alle dagen zichtbaar. "
                f"Ontbrekend: {missing} | zichtbaar: {sorted(visible_days)}"
            )

        except Exception as e:
            log(f"Controle zichtbare dagen mislukt: {e}")

        time.sleep(0.10)


def get_selected_day_from_root(root) -> Optional[str]:
    for node in root.iter("node"):
        attrs = node.attrib

        if attrs.get("class") != "android.view.View":
            continue
        if attrs.get("clickable") != "true":
            continue
        if attrs.get("checkable") != "true":
            continue
        if attrs.get("checked") != "true":
            continue

        bounds = attrs.get("bounds", "")
        parsed = parse_bounds(bounds)
        if not parsed:
            continue

        x1, y1, x2, y2 = parsed
        if y1 < DAY_STRIP_MIN_Y or y2 > DAY_STRIP_MAX_Y:
            continue

        day_num = None
        weekday_letter_found = False

        for child in node.findall("node"):
            text = (child.attrib.get("text") or "").strip()
            if DAY_NUM_RE.fullmatch(text):
                day_num = text
            elif text in WEEKDAY_LETTERS:
                weekday_letter_found = True

        if day_num and weekday_letter_found:
            return day_num

    return None


def get_reserved_marker_count(root) -> Optional[int]:
    for node in root.iter("node"):
        text = (node.attrib.get("text") or "").strip()
        m = RESERVED_MARKER_RE.fullmatch(text)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                return None
    return None


def day_has_no_availability_marker(root) -> bool:
    for node in root.iter("node"):
        text = (node.attrib.get("text") or "").strip()
        if text == NO_AVAILABILITY_TEXT:
            return True
    return False


def debug_dump_candidate_texts(root, day_num):
    candidates = []

    for node in root.iter("node"):
        attrs = node.attrib
        text = (attrs.get("text") or "").strip()
        klass = attrs.get("class", "")
        bounds = attrs.get("bounds", "")

        if not text:
            continue
        if bounds_bottom(bounds) < CONTENT_MIN_Y:
            continue

        normalized = normalize_time_range(text)
        candidates.append({
            "text": text,
            "class": klass,
            "bounds": bounds,
            "normalized_time": normalized,
        })

    log(f"Dag {day_num} | content texts >= {CONTENT_MIN_Y}: {candidates}")


def read_all_slots_from_root(root):
    records = []
    seen = set()

    for node in root.iter("node"):
        attrs = node.attrib
        text = (attrs.get("text") or "").strip()
        bounds = attrs.get("bounds", "")

        if not text:
            continue
        if bounds_bottom(bounds) < CONTENT_MIN_Y:
            continue

        normalized = normalize_time_range(text)
        if not normalized:
            continue

        key = (normalized, bounds)
        if key in seen:
            continue
        seen.add(key)

        records.append({
            "time_range": normalized,
            "state": "Beschikbaar",
            "bounds": bounds,
            "zone": "",
        })

    records.sort(key=lambda r: time_range_sort_key(r["time_range"]))
    return records


def wait_for_shifts(day_num: str, timeout: float):
    start = time.time()
    last_xml = ""
    last_root = None

    while time.time() - start < timeout:
        xml, root = dump_xml_root()
        last_xml = xml
        last_root = root

        if get_reserved_marker_count(root) is not None:
            return xml, root

        if day_has_no_availability_marker(root):
            return xml, root

        found = read_all_slots_from_root(root)
        if found:
            return xml, root

        time.sleep(0.08)

    if last_root is None:
        last_xml, last_root = dump_xml_root()
    return last_xml, last_root


def slots_signature(records):
    return tuple(sorted((r["time_range"], r["state"]) for r in records))


def get_claim_level(day_num, time_range, claim_preferences):
    key = f"{day_num}|{time_range}"
    value = claim_preferences.get(key, "")
    return str(value).strip().lower()


def time_range_sort_key(time_range: str):
    m = re.match(r"^\s*(\d{1,2}):(\d{2})", str(time_range))
    if not m:
        return (99, 99, str(time_range))
    return (int(m.group(1)), int(m.group(2)), str(time_range))


def parse_time_range(time_range: str):
    m = TIME_RANGE_SEARCH_RE.search(str(time_range))
    if not m:
        return None

    start_h, start_m = map(int, m.group(1).split(":"))
    end_h, end_m = map(int, m.group(2).split(":"))

    start_minutes = start_h * 60 + start_m
    end_minutes = end_h * 60 + end_m
    return start_minutes, end_minutes


def has_minimum_gap(candidate_range: str, chosen_ranges, required_gap_minutes=60):
    candidate = parse_time_range(candidate_range)
    if not candidate:
        return False

    cand_start, cand_end = candidate

    for chosen_range in chosen_ranges:
        chosen = parse_time_range(chosen_range)
        if not chosen:
            return False

        chosen_start, chosen_end = chosen

        if cand_end <= chosen_start:
            gap = chosen_start - cand_end
        elif chosen_end <= cand_start:
            gap = cand_start - chosen_end
        else:
            return False

        if gap < required_gap_minutes:
            return False

    return True


def is_shift_blocked(day_num, time_range, blocked_shifts):
    key = f"{day_num}|{time_range}"
    return key in blocked_shifts


def get_existing_blocked_ranges_for_day(day_num, blocked_shifts):
    ranges = []

    for key, status in blocked_shifts.items():
        try:
            day, time_range = key.split("|", 1)
        except ValueError:
            continue

        if str(day).strip() != str(day_num).strip():
            continue

        if status in ("reserved", "clicked"):
            tr = normalize_time_range(time_range.strip()) or time_range.strip()
            if tr not in ranges:
                ranges.append(tr)

    return ranges


def open_day_dump_and_handle_snackbar(day_num):
    if not click_day_raw(day_num):
        return None, None

    xml, root = wait_for_shifts(day_num, DAY_OPEN_TIMEOUT)

    if xml_has_snackbar(xml):
        if DEBUG_VERBOSE_DAY_FLOW:
            log(f"Snackbar gevonden bij openen dag {day_num} -> swipe + retry")
        dismiss_snackbar()

        if not click_day_raw(day_num):
            return None, None

        xml, root = wait_for_shifts(day_num, DAY_RETRY_TIMEOUT)

    return xml, root


def read_day_slots_with_fallback(day_num, previous_signature=None):
    xml, root = open_day_dump_and_handle_snackbar(day_num)
    if root is None:
        return {
            "status": "not_clickable",
            "records": None,
            "reserved_count": 0,
        }

    selected_day = get_selected_day_from_root(root)
    if selected_day and str(selected_day) != str(day_num):
        if DEBUG_VERBOSE_DAY_FLOW:
            log(f"Waarschuwing: geselecteerde dag is {selected_day} in plaats van {day_num}")
        return {
            "status": "not_clickable",
            "records": None,
            "reserved_count": 0,
        }

    reserved_count = get_reserved_marker_count(root)
    if reserved_count is not None:
        if reserved_count >= REMOVE_DAY_WHEN_RESERVED_COUNT_IS:
            return {
                "status": "reserved_full",
                "records": [],
                "reserved_count": reserved_count,
            }
        return {
            "status": "reserved",
            "records": [],
            "reserved_count": reserved_count,
        }

    if day_has_no_availability_marker(root):
        return {
            "status": "no_availability",
            "records": [],
            "reserved_count": 0,
        }

    records = read_all_slots_from_root(root)

    if DEBUG_VERBOSE_DAY_FLOW:
        log(f"Dag {day_num} | gevonden slots: {records}")

    if not records:
        if DEBUG_VERBOSE_DAY_FLOW:
            debug_dump_candidate_texts(root, day_num)
        return {
            "status": "no_valid_slots",
            "records": [],
            "reserved_count": 0,
        }

    return {
        "status": "ok",
        "records": records,
        "reserved_count": 0,
    }


def get_claimable_records_for_day(day_num, records, claim_preferences):
    very_high = []
    high = []
    medium = []
    low = []
    very_low = []

    for r in records:
        if r["state"] != "Beschikbaar":
            continue

        claim_level = get_claim_level(day_num, r["time_range"], claim_preferences)

        if claim_level == "zeer_hoog":
            very_high.append(r)
        elif claim_level == "hoog":
            high.append(r)
        elif claim_level == "middel":
            medium.append(r)
        elif claim_level == "laag":
            low.append(r)
        elif claim_level == "zeer_laag":
            very_low.append(r)

    very_high.sort(key=lambda r: time_range_sort_key(r["time_range"]))
    high.sort(key=lambda r: time_range_sort_key(r["time_range"]))
    medium.sort(key=lambda r: time_range_sort_key(r["time_range"]))
    low.sort(key=lambda r: time_range_sort_key(r["time_range"]))
    very_low.sort(key=lambda r: time_range_sort_key(r["time_range"]))

    return very_high + high + medium + low + very_low


def get_preferred_records_for_day(day_num, records, preferred_shifts_by_day):
    preferred_times = preferred_shifts_by_day.get(str(day_num), [])
    if not preferred_times:
        return []

    by_time = {}
    for r in records:
        if r["state"] == "Beschikbaar":
            by_time[r["time_range"]] = r

    ordered = []
    for shift in preferred_times:
        normalized = normalize_time_range(shift) or shift
        if normalized in by_time:
            ordered.append(by_time[normalized])

    return ordered


def click_record(record, label, day_num):
    point = center_of_bounds(record["bounds"])
    if not point:
        if DEBUG_VERBOSE_DAY_FLOW:
            log(f"Geen klikpunt voor {label} op dag {day_num}")
        return False

    x, y = point
    if DEBUG_VERBOSE_DAY_FLOW:
        log(
            f"SHIFTKLIK {record['time_range']} dag {day_num} "
            f"-> ({x}, {y}) | bounds={record['bounds']}"
        )

    return safe_click(x, y)


def mark_record_reserved(records, time_range):
    updated = []
    for r in records:
        new_r = dict(r)
        if new_r["time_range"] == time_range and new_r["state"] == "Beschikbaar":
            new_r["state"] = "Gereserveerd"
        updated.append(new_r)
    return updated


def try_click_claimed_shifts_from_single_read(
    day_num,
    records,
    claim_preferences,
    preferred_shifts_by_day,
    blocked_shifts,
    max_claims=2
):
    working_records = [dict(r) for r in records]
    existing_blocked_ranges = get_existing_blocked_ranges_for_day(day_num, blocked_shifts)

    preferred_candidates = get_preferred_records_for_day(
        day_num,
        working_records,
        preferred_shifts_by_day
    )

    if preferred_candidates:
        candidates = preferred_candidates
    else:
        candidates = get_claimable_records_for_day(
            day_num,
            working_records,
            claim_preferences
        )

    if not candidates:
        return {
            "claimed": [],
            "expected_post_click_signature": slots_signature(working_records),
            "reason": "no_matching_candidates",
        }

    claimed_ranges = []

    for record in candidates:
        if len(claimed_ranges) >= max_claims:
            break

        time_range = record["time_range"]

        if time_range in claimed_ranges:
            continue

        if is_shift_blocked(day_num, time_range, blocked_shifts):
            log(f"Dag {day_num}: shift {time_range} overgeslagen (al clicked/reserved)")
            continue

        if not has_minimum_gap(
            time_range,
            claimed_ranges + existing_blocked_ranges,
            required_gap_minutes=MINIMUM_GAP_MINUTES,
        ):
            log(
                f"Dag {day_num}: shift {time_range} overgeslagen "
                f"(overlap / minder dan {MINIMUM_GAP_MINUTES} min tussenruimte)"
            )
            continue

        claim_level = get_claim_level(day_num, time_range, claim_preferences)
        label = f"shift ({claim_level})" if claim_level else "preferred shift"

        if click_record(record, label, day_num):
            claimed_ranges.append(time_range)
            working_records = mark_record_reserved(working_records, time_range)
            time.sleep(SECOND_CLICK_DELAY)

    return {
        "claimed": claimed_ranges,
        "expected_post_click_signature": slots_signature(working_records),
        "reason": "claimed" if claimed_ranges else "no_claimed_after_filtering",
    }


def build_ui_payload_for_day(day_num, records, result, claim_preferences, preferred_shifts_by_day):
    chosen_ranges = set(result.get("claimed", []))
    preferred_set = set(preferred_shifts_by_day.get(str(day_num), []))
    payload = []
    now_str = datetime.now().strftime("%H:%M:%S")

    for rec in records:
        time_range = rec.get("time_range", "")
        chosen = time_range in chosen_ranges
        claim_level = get_claim_level(day_num, time_range, claim_preferences)

        payload.append({
            "__type": "shift",
            "day": str(day_num),
            "time_range": time_range,
            "state": rec.get("state", "Beschikbaar"),
            "chosen": chosen,
            "preferred": time_range in preferred_set,
            "claim_level": claim_level,
            "zone": rec.get("zone", ""),
            "last_update": now_str,
        })

    return payload


def build_day_summary_payload(day_num, reserved_count):
    return {
        "__type": "day_summary",
        "day": str(day_num),
        "reserved_count": int(reserved_count),
        "last_update": datetime.now().strftime("%H:%M:%S"),
    }


def format_day_result(day_num, read_result, click_result):
    status = read_result["status"]
    reserved_count = int(read_result.get("reserved_count", 0) or 0)

    if status == "not_clickable":
        return f"Dag {day_num}: openen mislukt"

    if status == "reserved_full":
        return f"Dag {day_num}: overgeslagen en verwijderd uit scanlijst (Gereserveerd ({reserved_count}))"

    if status == "reserved":
        return f"Dag {day_num}: overgeslagen (al gereserveerd: {reserved_count})"

    if status == "no_availability":
        return f"Dag {day_num}: overgeslagen (geen beschikbaarheid)"

    if status == "no_valid_slots":
        return f"Dag {day_num}: geen geldige slots gevonden"

    claimed = click_result.get("claimed", [])

    if claimed:
        if len(claimed) == 1:
            return f"Dag {day_num}: 1 shift geclaimd ({claimed[0]})"
        return f"Dag {day_num}: {len(claimed)} shifts geclaimd ({', '.join(claimed)})"

    reason = click_result.get("reason", "")
    if reason == "no_matching_candidates":
        return f"Dag {day_num}: geen passende shifts gevonden"
    if reason == "no_claimed_after_filtering":
        return f"Dag {day_num}: geen shift geclaimd"
    return f"Dag {day_num}: geen resultaat"


def main():
    args = sys.argv[1:]

    selected_days = get_selected_days_from_args(args)
    claim_preferences = get_claim_preferences_from_args(args)
    preferred_shifts_by_day = get_preferred_shifts_by_day_from_args(args)
    blocked_shifts = get_blocked_shifts_from_args(args)

    if not selected_days:
        log("Geen dagen meegegeven")
        emit_shifts_json([])
        return

    if not wait_for_planner_xml():
        log("Planner dagstrip niet zichtbaar in XML")
        emit_shifts_json([])
        return

    ready = prepare_day_strip_by_opening_first_day(selected_days, stop_after_seconds=None)
    if not ready:
        log("Niet alle dagen zichtbaar; script stopt")
        emit_shifts_json([])
        return

    click_start_actual = datetime.now()
    previous_signature = None
    all_ui_shifts = []

    for day in selected_days:
        log(f"Dag {day} openen...")

        read_result = read_day_slots_with_fallback(day_num=day, previous_signature=previous_signature)

        all_ui_shifts.append(
            build_day_summary_payload(day, read_result.get("reserved_count", 0))
        )

        if read_result["status"] == "reserved_full":
            emit_remove_day(day)
            log(format_day_result(day, read_result, {"claimed": [], "reason": ""}))
            continue

        records = read_result["records"]

        if records is None:
            log(format_day_result(day, read_result, {"claimed": [], "reason": ""}))
            continue

        click_result = try_click_claimed_shifts_from_single_read(
            day_num=day,
            records=records,
            claim_preferences=claim_preferences,
            preferred_shifts_by_day=preferred_shifts_by_day,
            blocked_shifts=blocked_shifts,
            max_claims=2,
        )

        log(format_day_result(day, read_result, click_result))

        final_records = [dict(r) for r in records]
        for claimed_range in click_result["claimed"]:
            final_records = mark_record_reserved(final_records, claimed_range)

        all_ui_shifts.extend(
            build_ui_payload_for_day(
                day,
                final_records,
                click_result,
                claim_preferences,
                preferred_shifts_by_day
            )
        )

        previous_signature = click_result["expected_post_click_signature"]
        time.sleep(POST_DAY_DELAY)

    elapsed = (datetime.now() - click_start_actual).total_seconds()
    mins = int(elapsed // 60)
    secs = elapsed % 60

    emit_shifts_json(all_ui_shifts)
    log(f"Klaar | Sinds start: {mins}m {secs:.3f}s")


if __name__ == "__main__":
    main()