"""Retired: it wrote days that nobody had read anywhere.

In spring 2026 it gave completed practices without one an expiry 365 days (30 for tax) after they were
completed or opened, a renewal day 30 days before it, and every practice an expected completion of 15, 30
or 45 days. The client portal then told the expiry as the end of a stay. The day a permit ends comes from
its document (``backend/services/crm/client_attention.py``), never from the day a practice was opened.
"""

import sys

if __name__ == "__main__":
    sys.exit(
        "Retired: this script invented dates. The end of a permit is read from its document. Nothing was written."
    )
