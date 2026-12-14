"""ZANTARA RAG Backend Package"""

import os

# No environment variable can turn LangSmith tracing on in this package: when it is on, each graph run
# (questions, case data, memory) is serialized with orjson (CVE-2026-120506, no fixed release) and sent to a
# third party. langsmith reads this name before the other three. Code could still turn it on (a tracer, a
# tracing context): ours takes only `traceable` from langsmith, and a test holds that.
os.environ["LANGSMITH_TRACING_V2"] = "false"

# Force rebuild 2025-12-03-v6-sanitizer-with-logging-FINAL
