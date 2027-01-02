"""The copy of our own articles inside the news collection: no search reads it.

`scripts/index_mdx_to_balizero_news.py` copied 303 articles of the site on 2026-03-07 and nothing has refreshed them since.
On 2027-01-01 about a third of the passages with amounts had an amount that the live article no longer has, so the owner
decided that no answer reads the copy. Nothing is deleted: the passages stay in the store, and the news beside them are
read as before. The price list and the laws answer in their place.
"""

from __future__ import annotations

from typing import Final

# The physical name on purpose: `intel_authoritative_sources` has the same canonical name and holds no copy.
NEWS_COLLECTION: Final[str] = "balizero_news"
COPY_FIELD: Final[str] = "collection_type"
COPY_VALUE: Final[str] = "editorial_mdx"
