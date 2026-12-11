"""The one door to the `qdrant_client` library's client.

The library parses every REST answer with orjson whenever orjson is installed, and orjson.loads can swap one
object key for another (CVE-2026-111182, no fixed release). Importing the client from here points it at
pydantic_core's parser, the one the library itself uses when orjson is absent.
"""

from pydantic_core import from_json
from qdrant_client import QdrantClient
from qdrant_client.common import response_parsing

if not hasattr(response_parsing, "_loads"):
    raise ImportError(
        "qdrant_client no longer exposes its JSON parser: re-check what it parses with"
    )
response_parsing._loads = from_json

__all__ = ["QdrantClient"]
