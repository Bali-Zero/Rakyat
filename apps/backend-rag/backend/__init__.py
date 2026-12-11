"""ZANTARA RAG Backend Package"""

import os

# LangSmith stays off in every process of this package, whatever the environment says: when it is on, each
# graph run (questions, case data, memory) is serialized with orjson (CVE-2026-120506, no fixed release) and
# sent to a third party. langsmith reads this name before every other.
os.environ["LANGSMITH_TRACING_V2"] = "false"

# Force rebuild 2025-12-03-v6-sanitizer-with-logging-FINAL
