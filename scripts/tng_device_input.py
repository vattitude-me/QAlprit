"""Type a value from the onboarding dataset, or the newest SMS code, into the focused field on the phone.

Never prints the value. Set TNG_SERIAL to the adb serial (see `adb devices`) and
TNG_DATASET to the onboarding CSV (default: ~/Documents/QAlpritWorkspace/datasets/flows/tng-nonprod/onboarding.csv).
TNG_DATASET_ROW picks the row by its `dataset` column (default: sample). Set ADB if adb lives somewhere else. Usage:
  tng_device_input.py col COLUMN            type that column of the 'sample' row
  tng_device_input.py sms SINCE_EPOCH_MS    wait up to 90 s for an SMS newer than SINCE, type its code
  tng_device_input.py now                   print the phone's current time in ms (to pass to sms)
"""
import csv, os, re, subprocess, sys, time

ADB = os.environ.get("ADB") or os.path.expanduser("~/Library/Application Support/QAlprit/android-sdk/platform-tools/adb")
SERIAL = os.environ.get("TNG_SERIAL") or sys.exit("set TNG_SERIAL to the phone serial")
CSV = os.path.expanduser(os.environ.get("TNG_DATASET", "~/Documents/QAlpritWorkspace/datasets/flows/tng-nonprod/onboarding.csv"))
ROW = os.environ.get("TNG_DATASET_ROW", "sample")


def adb(*a):
    return subprocess.run([ADB, "-s", SERIAL, *a], capture_output=True, text=True).stdout


def type_text(v):
    v = v.replace("\\", "\\\\").replace(" ", "%s")
    for ch in "()&;<>|'\"$`*#?!":
        v = v.replace(ch, "\\" + ch)
    adb("shell", "input", "text", v)


def row():
    with open(CSV, newline="") as f:
        for r in csv.DictReader(f):
            if r["dataset"] == ROW:
                return r
    sys.exit(f"no {ROW} row")


cmd = sys.argv[1]
if cmd == "col":
    v = row().get(sys.argv[2], "")
    if not v:
        sys.exit("column empty or missing")
    type_text(v)
    print(f"typed {sys.argv[2]} ({len(v)} chars)")
elif cmd == "now":
    print(adb("shell", "date", "+%s").strip() + "000")
elif cmd == "sms":
    since = int(sys.argv[2])
    end = time.time() + 90
    while time.time() < end:
        out = adb("shell", "content", "query", "--uri", "content://sms/inbox",
                  "--projection", "date:body", "--sort", "date\\ DESC")
        for line in out.splitlines():
            m = re.search(r"date=(\d+), body=(.*)", line)
            if m and int(m.group(1)) > since:
                c = re.search(r"\b(\d{4,8})\b", m.group(2))
                if c:
                    type_text(c.group(1))
                    print(f"typed SMS code ({len(c.group(1))} digits)")
                    sys.exit(0)
            break
        time.sleep(3)
    sys.exit("no new SMS code within 90 s")
