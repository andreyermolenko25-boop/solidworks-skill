"""Run f360_asm.py over many assemblies without letting one hang take the batch down.

Each assembly runs in its own process with a time limit. A row goes to the CSV as soon as an
assembly finishes.

After every assembly the batch closes what that process left open in SolidWorks. A process
closes only its own documents (swlib.Session), so one killed by the time limit or crashed left
its parts and assembly loaded, and nobody else would close them: the next runs of the same
assembly then failed to open parts of the same name from a new folder (OpenDoc6 error 65536,
"a document with that title is already open"), memory grew, and more runs hit the limit or
hung. That was why assemblies failed in long batches and passed when rerun alone.
Only documents saved under models/f360asm (and new assemblies made only of such parts) are
closed; the user's documents are never touched.

If SolidWorks stops responding, the batch stops, unless --restart is given: then it kills and
restarts SolidWorks, which loses unsaved work in it, so pass it only with the owner's consent.

Usage: python f360_asm_batch.py [--timeout 180] [--start N] [--script f360_mates.py] [--restart]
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


CLEANUP = r"""
import os, sys
import swlib as s
work = os.path.normcase(os.path.abspath(sys.argv[1]))
sw = s.connect()
def ours(d):
    p = d.GetPathName()
    if p:
        return os.path.normcase(os.path.abspath(p)).startswith(work)
    if d.GetType() != s.SW_DOC_ASSEMBLY:
        return False
    comps = d.GetComponents(False) or ()
    return bool(comps) and all(c.GetPathName() and
                               os.path.normcase(os.path.abspath(c.GetPathName())).startswith(work) for c in comps)
left = [d for d in s.open_docs(sw) if ours(d)]
left.sort(key=lambda d: {3: 0, 2: 1, 1: 2}.get(d.GetType(), 3))  # assemblies before their parts
for d in left:
    try:
        sw.CloseDoc(d.GetTitle())
    except Exception:
        pass
print(len(left))
"""


def close_leftovers():
    """Close documents a finished or killed run left in SolidWorks (see the module notes).
    Returns how many, or None if SolidWorks did not answer within a minute."""
    work = os.path.join(HERE, "..", "models", "f360asm")
    try:
        r = subprocess.run([sys.executable, "-c", CLEANUP, work], cwd=HERE, capture_output=True,
                           text=True, timeout=60)
        return int(r.stdout.strip().splitlines()[-1])
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return None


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
    may_restart = "--restart" in sys.argv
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
            left = close_leftovers()
            if left:
                last += f" | closed {left} left-over documents"
            if left is None or (status in ("TIMEOUT", "ERROR") and sw_responding() != "True"):
                if not may_restart:
                    w.writerow([name, status, parts, f"{time.time() - t0:.0f}", last[:300] + " | SolidWorks hung -> batch stopped"])
                    print(f"[{i}/{len(names)}] {status:8} {name} {last[:120]}", flush=True)
                    print("SolidWorks does not respond: batch stopped "
                          "(rerun with --start and --restart to kill and restart it)", flush=True)
                    break
                last += " | SolidWorks hung -> restarted"
                restart_sw()
            tally[status] = tally.get(status, 0) + 1
            w.writerow([name, status, parts, f"{time.time() - t0:.0f}", last[:300]])
            fh.flush()
            print(f"[{i}/{len(names)}] {status:8} {name} {last[:120]}", flush=True)
    print("\n", tally, "->", out)


if __name__ == "__main__":
    main()
