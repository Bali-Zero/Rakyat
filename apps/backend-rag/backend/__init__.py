"""ZANTARA RAG Backend Package"""

import os

# No environment variable can turn LangSmith tracing on in this package: when it is on, each graph run
# (questions, case data, memory) is serialized with orjson (CVE-2026-120506, no fixed release) and sent to a
# third party. langsmith reads this name before the other three. Code could still turn it on (a tracer, a
# tracing context): ours takes only `traceable` from langsmith, and a test holds that.
os.environ["LANGSMITH_TRACING_V2"] = "false"

# transformers 5.25 and later install `kernels` and, by default, download layer code from the Hugging Face Hub
# while loading a model. Our models run on the reference PyTorch layers, so no code is fetched at run time.
os.environ["USE_HUB_KERNELS"] = "0"

# Force rebuild 2025-12-03-v6-sanitizer-with-logging-FINAL
