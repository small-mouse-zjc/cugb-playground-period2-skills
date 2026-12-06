"""Execution trace + run log.

The trace is written by the pipeline as it runs; nothing in it is typed by hand.
Each record is one real action with a timestamp, wall-clock duration and the
artifact it produced, so a reviewer can replay the run from the JSONL alone.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone


class Tracer:
    def __init__(self, trace_path=None, log_path=None, run_id=None, echo=True):
        self.t0 = time.time()
        self.run_id = run_id or datetime.now().strftime("%Y%m%dT%H%M%S")
        self.seq = 0
        self.trace_path = trace_path
        self.log_path = log_path
        self.echo = echo
        self.records = []
        for p in (trace_path, log_path):
            if p:
                os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)

    def step(self, phase, action, status="ok", detail="", artifacts=None, error=None, **extra):
        self.seq += 1
        rec = {
            "run_id": self.run_id,
            "seq": self.seq,
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "t_rel_s": round(time.time() - self.t0, 3),
            "phase": phase,
            "action": action,
            "status": status,
        }
        if detail:
            rec["detail"] = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
        if artifacts:
            rec["artifacts"] = artifacts
        if error:
            rec["error"] = str(error)[:1200]
        if extra:
            rec["extra"] = extra
        self.records.append(rec)
        if self.trace_path:
            with open(self.trace_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if self.log_path:
            icon = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL"}.get(status, status.upper())
            line = f"[{rec['ts'][11:23]}] {icon} {phase:<14} {action}"
            if detail:
                line += f" :: {detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)}"
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(line[:2000] + "\n")
        if self.echo:
            icon = {"ok": "·", "warn": "!", "fail": "x"}.get(status, "·")
            msg = f"  {icon} [{phase}] {action}"
            if detail and isinstance(detail, str):
                msg += f" — {detail[:120]}"
            print(msg)
        return rec

    def error(self, phase, action, exc):
        return self.step(phase, action, "fail", error=repr(exc))

    def elapsed(self):
        return round(time.time() - self.t0, 2)

    def close(self, status="ok", summary=""):
        # one measurement, three consumers (trace record, run.log, result.json):
        # otherwise the manifest check "wall_time_s matches run.log" drifts
        total = self.elapsed()
        self.step("run", "finished", status, summary, extra={"wall_time_s": total})
        if self.log_path:
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(f"# wall_time_s={total}\n# status={status}\n")
        return total
