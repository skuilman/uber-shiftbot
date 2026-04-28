import time
import uiautomator2 as u2

WAIT_AFTER_DAY_CLICK = 0.5
WAIT_AFTER_SHIFT_CLICK = 0.05
FAST_XML_RETRY = 0.01
MAX_XML_WAIT = 0.55

script_start = time.perf_counter()

d = u2.connect()
d.implicitly_wait(0)

# vaste locatie van het EERSTE shift-vakje op het scherm
FIRST_SHIFT_X = 504
FIRST_SHIFT_Y = 638

# mode kan zijn: "middag", "avond", "beide"
days = [
    # ("Vr", 77, 275, "beide"),
    # ("Za", 170, 275, "beide"),
    # ("Zo", 263, 275, "middag"),
    ("Ma", 356, 275, "beide"),
    ("Di", 449, 275, "beide"),
    ("Wo", 542, 275, "middag"),
    #("Do", 635, 275, "beide"),
    ("Vr", 728, 275, "beide"),
    ("Za", 821, 275, "beide"),
    ("Zo", 914, 275, "beide"),
]

middag_shifts = [
    "11:00-16:00",
    "11:00-15:00",
    "11:00-14:00",
    "12:30-15:30",
]

avond_shifts = [
    "17:00-22:00",
    "18:00-22:00",
    "17:30-21:30",
    "18:30-21:30",
    "19:00-22:00",
]


def wait_and_get_xml(expected_shifts):
    deadline = time.perf_counter() + MAX_XML_WAIT
    last_xml = ""

    while time.perf_counter() < deadline:
        xml = d.dump_hierarchy()
        last_xml = xml

        for shift in expected_shifts:
            if shift in xml:
                return xml

        time.sleep(FAST_XML_RETRY)

    return last_xml


def find_first_shift_in_xml(xml, shifts, exclude=None):
    exclude = exclude or set()

    for shift in shifts:
        if shift in xml and shift not in exclude:
            return shift

    return None


def click_shift_by_text(shift_text):
    if not shift_text:
        return False

    obj = d(text=shift_text)
    if obj.exists:
        obj.click()
        return True

    return False


def click_first_shift_slot():
    """
    Klik direct op het eerste shift-vakje.
    Geen XML, geen beoordeling, geen tekstcheck.
    """
    d.click(FIRST_SHIFT_X, FIRST_SHIFT_Y)
    time.sleep(WAIT_AFTER_SHIFT_CLICK)


def pick_evening_shift_from_xml(already_clicked=None):
    """
    Zoek NA de eerste klik via XML de eerste passende avonddienst
    volgens de volgorde in avond_shifts.
    """
    already_clicked = already_clicked or set()

    xml = wait_and_get_xml(avond_shifts)
    evening_shift = find_first_shift_in_xml(xml, avond_shifts, exclude=already_clicked)

    if evening_shift and click_shift_by_text(evening_shift):
        time.sleep(WAIT_AFTER_SHIFT_CLICK)
        return evening_shift

    return None


def claim_current_open_day(name, mode):
    day_start = time.perf_counter()

    first_click_done = False
    evening_shift = None
    clicked_shifts = set()

    # 1. Meteen blind op het eerste shift-vakje klikken
    if mode in ("middag", "beide"):
        click_first_shift_slot()
        first_click_done = True

    # 2. Daarna via XML een passende avonddienst zoeken
    if mode in ("avond", "beide"):
        evening_shift = pick_evening_shift_from_xml(already_clicked=clicked_shifts)
        if evening_shift:
            clicked_shifts.add(evening_shift)

    day_elapsed = time.perf_counter() - day_start

    print(
        f"{name} ({mode}) verwerkt in {day_elapsed:.3f} seconden | "
        f"eerste klik: {'ja' if first_click_done else 'nee'} | "
        f"avond: {evening_shift or '-'}"
    )


def claim_day(name, x, y, mode):
    d.click(x, y)
    time.sleep(WAIT_AFTER_DAY_CLICK)
    claim_current_open_day(name, mode)


print("Script staat klaar.")
input("Druk op ENTER zodra shifts live zijn... ")

claim_start = time.perf_counter()

for name, x, y, mode in days:
    claim_day(name, x, y, mode)

claim_elapsed = time.perf_counter() - claim_start
total_elapsed = time.perf_counter() - script_start

print("\nKlaar.")
print(f"Claimfase: {claim_elapsed:.3f} seconden")
print(f"Totale looptijd: {total_elapsed:.3f} seconden")