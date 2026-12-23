"""
Progress page for a Rattle bootstrap in $RATTLE_SRC, by default ~/src/rattle (read-only: it never touches the build).

    python3 tools/progress/progress.py [--port 8070] [--no-browser]

Counts come from the build's own log and the files each step leaves behind. There is no overall percentage,
since the stages cost very different amounts.
"""
import argparse
import json
import os
import re
import subprocess
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("RATTLE_SRC") or os.path.expanduser("~/src/rattle")
LOG = os.path.join(SRC, "bootstrap.log")
REPO = os.path.join(SRC, "rattle")
BUILD = os.path.join(REPO, "build")
WORK = os.path.join(BUILD, "stage1/bootstrap.work")
STAGES = ["Proof checker (antt), built with Rust", "First, slow Rattle compiler", "Full compiler, built by stage 1",
          "Faster build of the same", "Optimised build", "Rebuild, must match stage 4 byte for byte"]
_cache = {}


def cached(key, ttl, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    value = fn()
    _cache[key] = (time.time(), value)
    return value


def run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def files(folder):
    """name -> mtime of the plain files in a folder (skips any that vanish while reading)."""
    out = {}
    try:
        with os.scandir(folder) as it:
            for e in it:
                try:
                    if e.is_file(follow_symlinks=False):
                        out[e.name] = e.stat().st_mtime
                except OSError:
                    pass
    except OSError:
        pass
    return out


def sleeps(start):
    """[(from, to)] while the laptop was suspended, from the kernel log."""
    text = run("journalctl", "_TRANSPORT=kernel", "--no-pager", "-o", "short-unix", "-g", "PM: suspend (entry|exit)", "--since", f"@{int(start)}")
    out, entered = [], None
    for line in text.splitlines():
        m = re.match(r"(\d+\.\d+) .*PM: suspend (entry|exit)", line)
        if m and m[2] == "entry":
            entered = float(m[1])
        elif m and entered:
            out.append((entered, float(m[1])))
            entered = None
    # From the end of a run that was cut off until the next one started, nothing was built either.
    return out + [(a, b) for a, b in gaps() if b > start]


def started(line):
    m = re.match(r"started \w+ (\w+ +\d+ [\d:]+ [AP]M) \w+ (\d+)", line)
    return datetime.strptime(f"{m[1]} {m[2]}", "%b %d %I:%M:%S %p %Y").timestamp() if m else None


def gaps():
    """[(from, to)] between runs: from the end of the boot that a run died in to the next run's start."""
    with open(LOG, errors="replace") as f:
        starts = [t for t in map(started, f) if t]
    if len(starts) < 2:
        return []
    ends = []
    try:
        ends = [b["last_entry"] / 1e6 for b in json.loads(run("journalctl", "--list-boots", "-o", "json"))[:-1]]
    except (ValueError, KeyError):
        pass
    return [(max((e for e in ends if a < e < b), default=b), b) for a, b in zip(starts, starts[1:])]


def awake(a, b, naps):
    return max(0, b - a - sum(max(0, min(b, y) - max(a, x)) for x, y in naps))


def processes(root):
    """The build's working processes: everything below its shell except the shells and wrappers."""
    rows = [l.split(None, 5) for l in run("ps", "-eo", "pid=,ppid=,rss=,etimes=,comm=,args=").splitlines()]
    kids = {}
    for r in rows:
        if len(r) == 6:
            kids.setdefault(int(r[1]), []).append(r)
    out, todo = [], [root]
    while todo:
        for r in kids.get(todo.pop(), []):
            todo.append(int(r[0]))
            if not r[4].endswith(".sh") and r[4] not in ("bash", "sh", "time", "nice", "xargs", "sed", "awk", "cat", "env", "sleep"):
                target = re.search(r"src/(\S+)\.antt|--crate-name (\S+)", r[5])
                out.append({"name": r[4], "on": (target[1] or target[2]) if target else "", "gb": int(r[2]) / 2**20, "seconds": int(r[3])})
    return sorted(out, key=lambda p: -p["gb"])


def crate_count():
    """How many crates stages 2-5 compile: the same walk as bootstrap/steps.sh:crates."""
    seen, todo = set(), ["compiler/cli/rattle"]
    while todo:
        label = todo.pop()
        if label in seen:
            continue
        seen.add(label)
        if label != "library/core":
            todo.append("library/core")
        try:
            with open(os.path.join(REPO, label.split(":")[0], "BUILD.bazel")) as f:
                todo += re.findall(r'^ *(?:deps = \[)?"//([^"]*)"', f.read(), re.M)
        except OSError:
            pass
    return len(seen)


def crate_sizes():
    """Source bytes per crate in stage 1, since crates differ hugely in size."""
    out = {}
    try:
        for e in os.scandir(os.path.join(WORK, "pieces")):
            name = e.name.split(".")[0]
            out[name] = out.get(name, 0) + e.stat().st_size
    except OSError:
        pass
    return out


def step(name, done, total, unit, detail="", share=None):
    if share is None and total:
        share = done / total
    return {"name": name, "done": done, "total": total, "unit": unit, "detail": detail, "share": share}


def stage1_steps(log):
    work, src = files(WORK), files(os.path.join(WORK, "src"))
    last = lambda pattern: (re.findall(pattern, log, re.M) or [None])[-1]
    try:
        with open(os.path.join(BUILD, "stage1/bootstrap.crates")) as f:
            crates = [l.split()[0] for l in f if l.strip()]
    except OSError:
        crates = []
    sizes = cached("sizes", 300, crate_sizes)
    named = [c for c in crates if f"Crate_{c}" in work]
    total_bytes = sum(sizes.get(c, 0) for c in crates)
    share = sum(sizes.get(c, 0) for c in named) / total_bytes if total_bytes else None
    now = last(r"^names: (\S+)")
    lists = sum(1 for n in work if n.startswith("Syntax") and n.endswith(".list"))
    parsed = sum(1 for n in src if re.fullmatch(r"Syntax\d+_\w+\.antt", n))
    mir_total, code_total = last(r"^MIR: (\d+) batches"), last(r"^code: (\d+) pieces")
    surveyed = [int(n) for n in re.findall(r"^survey: (\d+) items", log, re.M)]
    return [
        step("Read the source", parsed, lists or None, "batches"),
        step("Work out names", len(named), len(crates) or None, "crates",
             f"on “{now}”; bar is by source size" if now and len(named) < len(crates) else "", share),
        step("Translate to Rattle's mid-level code", sum(1 for n in work if re.fullmatch(r"Mir\d+", n)),
             int(mir_total) if mir_total else None, "batches"),
        step("Find what the program needs", sum(surveyed), None, "items", "ends when a round finds nothing new" if surveyed else ""),
        step("Write machine code", sum(1 for n in work if re.fullmatch(r"Piece\d+", n)),
             int(code_total) if code_total else None, "pieces"),
    ], work


def later_steps(n):
    made = files(os.path.join(BUILD, f"stage{n}"))
    total = cached("crates", 3600, crate_count)
    count = lambda ext: sum(1 for f in made if f.endswith(ext))
    out = [step("Compile crates", count(".object"), total, "crates")]
    if n > 2:
        out.insert(0, step("Prepare crates", count(".bodies"), total, "crates"))
    out.append(step("Link the compiler", int("rattle" in made), 1, "file"))
    return out, made


def snapshot():
    try:
        with open(LOG, errors="replace") as f:
            log = f.read()
    except OSError:
        return {"error": f"No build log at {LOG}"}
    now = time.time()
    start = next(filter(None, map(started, log.splitlines())), os.path.getctime(LOG))
    log = log[max(log.rfind("\nstarted "), 0):]    # the last run; it goes on from the ones before
    pids = run("pgrep", "-f", r"^/bin/bash \S*run-bootstrap\.sh").split()
    ended = re.search(r"^exit (\d+) at", log, re.M)
    state = "running" if pids else "done" if ended and ended[1] == "0" else "failed"
    end = now if pids else os.path.getmtime(LOG)
    naps = cached("naps", 20, lambda: sleeps(start))
    stage = max([int(n) for n in re.findall(r"^Stage (\d)$", log, re.M)] or [0])

    if stage == 0:
        built = len(re.findall(r"^ +Compiling ", log, re.M))
        steps, made = [step("Compile Rust packages", built, None, "started")], {}
    elif stage == 1:
        steps, made = stage1_steps(log)
    else:
        steps, made = later_steps(stage)
    # The current step is the one after the last that has started; earlier ones are finished.
    begun = [i for i, s in enumerate(steps) if s["done"]]
    current = begun[-1] if begun else 0
    while current < len(steps) - 1 and steps[current]["total"] and steps[current]["done"] >= steps[current]["total"]:
        current += 1
    for i, s in enumerate(steps):
        s["state"] = "done" if i < current or state == "done" else "now" if i == current else "waiting"

    outputs = {n: t for n, t in made.items() if not re.search(r"\.(log|out|new|list|lines)$|^(calls|again|errors|new|seen|items)$", n)}
    recent = sorted(outputs.items(), key=lambda x: -x[1])[:8]
    mem = {l.split(":")[0]: int(l.split()[1]) / 2**20 for l in open("/proc/meminfo")}
    inhibitors = cached("inhibit", 20, lambda: run("systemd-inhibit", "--list", "--no-legend", "--no-pager"))
    return {
        "state": state, "stage": stage, "stages": STAGES, "steps": steps, "start": start, "now": now,
        "awake": awake(start, end, naps), "asleep": sum(b - a for a, b in naps),
        "naps": naps[-5:], "sleep_blocked": any(re.search(r"\bsleep\b.*\sblock\s*$", l) for l in inhibitors.splitlines()),
        "processes": processes(int(pids[0]))[:6] if pids else [],
        "memory": {"total": mem["MemTotal"], "free": mem["MemAvailable"],
                   "swap_total": mem["SwapTotal"], "swap_used": mem["SwapTotal"] - mem["SwapFree"]},
        "recent": [{"name": n, "ago": awake(t, now, naps)} for n, t in recent],
        "log": [l[:300] for l in log.splitlines()[-14:]],
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        code, kind = 200, "application/json"
        if self.path == "/":
            kind = "text/html; charset=utf-8"
            with open(os.path.join(HERE, "progress.html"), "rb") as f:
                body = f.read()
        elif self.path == "/api/progress":
            try:
                body = json.dumps(cached("snapshot", 2, snapshot)).encode()
            except Exception as e:
                body = json.dumps({"error": f"{type(e).__name__}: {e}"}).encode()
        else:
            code, body = 404, b"{}"
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Progress page for the Rattle compiler build")
    ap.add_argument("--port", type=int, default=8070)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}"
    print(f"Build progress at {url}  (Ctrl+C to stop; stopping it does not stop the build)", flush=True)
    if not args.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
