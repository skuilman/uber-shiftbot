import uiautomator2 as u2
import time

WAIT_AFTER_DAY_CLICK = 0.47
WAIT_AFTER_SHIFT_CLICK = 0.05
FAST_XML_RETRY = 0.01
MAX_XML_WAIT = 0.55

script_start = time.perf_counter()

d = u2.connect()
d.implicitly_wait(0)

# mode kan zijn: "middag", "avond", "beide"
days = [
    # ("Vr", 77, 275, "beide"),
    # ("Za", 170, 275, "beide"),
    # ("Zo", 263, 275, "middag"),
    #("Ma", 356, 275, "beide"),
    ("Di", 449, 275, "beide"),
    #("Wo", 542, 275, "middag"),
    #("Do", 635, 275, "beide"),
    #("Vr", 728, 275, "beide"),
    #("Za", 821, 275, "beide"),
    #("Zo", 914, 275, "beide"),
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

all_shifts = avond_shifts + middag_shifts


def find_first_shift_in_xml(xml, shifts):
    for shift in shifts:
        if shift in xml:
            return shift
    return None


def get_expected_shifts(mode):
    if mode == "middag":
        return middag_shifts
    elif mode == "avond":
        return avond_shifts
    elif mode == "beide":
        return middag_shifts + avond_shifts
    else:
        raise ValueError(f"Onbekende mode: {mode}")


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


def click_shift_by_text(shift_text):
    if shift_text:
        d(text=shift_text).click()
        return True
    return False


def claim_current_open_day(name, mode):
    day_start = time.perf_counter()

    expected_shifts = get_expected_shifts(mode)
    xml = wait_and_get_xml(expected_shifts)

    if mode in ("avond", "beide"):
        avond_shift = find_first_shift_in_xml(xml, avond_shifts)
        if avond_shift:
            click_shift_by_text(avond_shift)
            time.sleep(WAIT_AFTER_SHIFT_CLICK)

    if mode in ("middag", "beide"):
        middag_shift = find_first_shift_in_xml(xml, middag_shifts)
        if middag_shift:
            click_shift_by_text(middag_shift)
            time.sleep(WAIT_AFTER_SHIFT_CLICK)

    day_elapsed = time.perf_counter() - day_start
    print(f"{name} ({mode}) verwerkt in {day_elapsed:.3f} seconden")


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