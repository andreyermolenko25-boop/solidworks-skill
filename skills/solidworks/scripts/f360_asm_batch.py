"""Run f360_asm.py over many assemblies without letting one hang take the batch down.

Each assembly runs in its own process with a time limit. A row goes to the CSV as soon as an
assembly finishes. If SolidWorks stops responding, it is killed and restarted (only processes
this batch depends on; the user agreed to automatic restarts for batch runs).

Usage: python f360_asm_batch.py [--timeout 180] [--start N] [--script f360_mates.py]
"""
import csv
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "f360asm")
RESULTS = os.path.join(HERE, "..", "results")
SW_EXE = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\SLDWORKS.exe"


def arg(name, default):
    return int(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def sw_responding():
    ps = ("$p = Get-Process SLDWORKS -ErrorAction SilentlyContinue; "
          "if ($p) { [string]$p[0].Responding } else { 'none' }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
    return out.stdout.strip()


def restart_sw():
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Stop-Process -Name SLDWORKS -Force -ErrorAction SilentlyContinue"])
    time.sleep(5)
    subprocess.Popen([SW_EXE])
    for _ in range(60):  # wait up to ~5 min for the API
        time.sleep(5)
        r = subprocess.run([sys.executable, "-c", "import swlib; swlib.connect().RevisionNumber()"],
                           cwd=HERE, capture_output=True)
        if r.returncode == 0:
            time.sleep(20)  # the API answers before SolidWorks is fully ready
            return True
    return False


def main():
    timeout, start = arg("--timeout", 180), arg("--start", 0)
    script = sys.argv[sys.argv.index("--script") + 1] if "--script" in sys.argv else "f360_asm.py"
    names = json.load(open(os.path.join(DATA, "pick.json")))[start:]
    os.makedirs(RESULTS, exist_ok=True)
    out = os.path.join(RESULTS, f"{os.path.splitext(script)[0]}_{time.strftime('%Y%m%d_%H%M%S')}.csv")
    tally = {}
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["assembly", "status", "parts", "seconds", "detail"])
        for i, name in enumerate(names, 1):
            t0 = time.time()
            try:
                p = subprocess.run([sys.executable, script, os.path.join(DATA, "a", name)],
                                   cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
                lines = [l for l in p.stdout.splitlines() if l.strip()]
                parts = sum(1 for l in lines if l.lstrip().startswith("+"))
                last = lines[-1] if lines else ""
                if last.startswith("OK"):
                    status = "OK"
                elif last.startswith("MISMATCH"):
                    status = "MISMATCH"
                else:
                    status = "ERROR"
                    err = [l for l in (p.stderr or "").splitlines() if l.strip()]
                    last = err[-1] if err else last
            except subprocess.TimeoutExpired:
                status, parts, last = "TIMEOUT", "", f"over {timeout}s"
            if status in ("TIMEOUT", "ERROR") and sw_responding() != "True":
                last += " | SolidWorks hung -> restarted"
                restart_sw()
            tally[status] = tally.get(status, 0) + 1
            w.writerow([name, status, parts, f"{time.time() - t0:.0f}", last[:300]])
            fh.flush()
            print(f"[{i}/{len(names)}] {status:8} {name} {last[:120]}", flush=True)
    print("\n", tally, "->", out)


if __name__ == "__main__":
    main()
