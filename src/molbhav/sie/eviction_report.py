"""Count what the SIE server's own memory manager did, from `docker logs`.

Why: with SIE_MEMORY_PRESSURE_THRESHOLD_PERCENT=50 the server compared the HOST's RAM use (which
includes the server's own models) against 50% and evicted models, even mid-request. This reports
how often, from the container log since a given UTC time. Writes bench/results/sie-eviction-<date>.md.
Run: uv run python -m molbhav.sie.eviction_report 2026-12-02T12:30:00Z
"""

from __future__ import annotations

import re
import subprocess
import sys
from datetime import date
from pathlib import Path


def main(since: str) -> None:
    log = subprocess.run(["docker", "logs", "--since", since, "precedent-sie"], capture_output=True,
                         text=True, check=False)  # fmt: skip
    text = log.stdout + log.stderr
    pct = sorted(float(x) for x in re.findall(r"pressure ([0-9.]+)%", text))
    pre = sorted(float(x) for x in re.findall(r"([0-9.]+)% used \(threshold", text))
    med = lambda v: v[len(v) // 2] if v else None
    env = subprocess.run(["docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", "precedent-sie"],
                         capture_output=True, text=True, check=False).stdout  # fmt: skip
    L = [f"# SIE server evictions since {since} (from docker logs)", "",
         "Container env: " + ", ".join(e for e in env.split() if e.startswith(("SIE_MEM", "SIE_IDLE"))), "",
         f"- memory-monitor evictions: {len(pct)} (pressure min {pct[0] if pct else None}, median {med(pct)}, max {pct[-1] if pct else None})",
         f"- pre-load evictions: {len(pre)} (pressure median {med(pre)})",
         f"- idle evictions: {text.count('Idle eviction')}",
         f"- whisper unloaded by the server: {len(re.findall(r"evicting 'openai/whisper|Unloading model 'openai/whisper", text))}",
         f"- in-flight requests killed by an eviction ('drain failed'): {text.count('drain failed')}",
         f"- server shutdowns (restarts): {text.count('Shutting down, unloading models')}"]  # fmt: skip
    p = Path(f"bench/results/sie-eviction-{date.today().isoformat()}.md")
    p.write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "2026-12-02T12:30:00Z")
