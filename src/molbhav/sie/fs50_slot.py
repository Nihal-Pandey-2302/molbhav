"""One booking for the FS50 slot: FS51 judge-typed item probes first (warm container), then the FS50 pre-warm measurement
(which restarts the container for its cold arm). Run only in the booked slot, after eval's ping:

  MOLBHAV_SIE_MODE=live nice -n 10 uv run python -m molbhav.sie.fs50_slot [--rounds 3] [--idle 300]
"""

from __future__ import annotations

import sys

from molbhav.sie.book import booked


@booked("FS50 pre-warm measurement + FS51 judge-typed item probes")
def main(argv: list[str]) -> int:
    from molbhav.match import fs51_probes
    from molbhav.sie import prewarm_measure

    rc = fs51_probes.main(["--no-book"])
    rc2 = prewarm_measure.main.__wrapped__(argv)  # the undecorated body: this function already holds the booking
    return rc or rc2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
