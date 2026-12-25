"""
What a log line may say of an exception: its class and where it was raised.

Never its text: a database error quotes the row's values, a parser error what it read.
"""

import traceback

TRACE_FRAMES = 15
TRACE_CAUSES = 3


def exception_kind(exc: BaseException) -> str:
    """The class of an exception, with the SQLSTATE of a database error."""
    sqlstate = getattr(exc, "sqlstate", None)
    name = f"{type(exc).__module__}.{type(exc).__qualname__}"
    return f"{name} (SQLSTATE {sqlstate})" if isinstance(sqlstate, str) else name


def _own_frames(exc: BaseException) -> str:
    """The frames outside the installed libraries and the one that raised, innermost last."""
    frames = traceback.extract_tb(exc.__traceback__)
    kept = [
        frame for frame in frames if frame is frames[-1] or "site-packages" not in frame.filename
    ]
    return "".join(traceback.format_list(kept[-TRACE_FRAMES:]))


def exception_place(exc: BaseException) -> str:
    """Where an exception and what caused it come from, the first cause last.

    Frames only: the exception's text is left out because it can carry row values.
    """
    parts: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen and len(parts) < TRACE_CAUSES:
        seen.add(id(current))
        members = current.exceptions if isinstance(current, BaseExceptionGroup) else ()  # noqa: F821
        # The server puts a route's exception in a group and takes it out again: that
        # group shows up as the context of its own member and says nothing.
        if not any(id(member) in seen for member in members):
            parts.append(f"{exception_kind(current)}\n{_own_frames(current)}")
            if members:
                current = members[0]
                continue
        current = current.__cause__ or (
            None if current.__suppress_context__ else current.__context__
        )
    return "caused by ".join(parts)
