"""
In-process hand-off of raw PCM audio from the live-transcript WebSocket
(voice/websocket.py) to Track 2's batch analysis (called from
interview/service.py's HTTP answer-submission handlers).

These are two separate connections/request lifecycles in the same process —
the WebSocket handler's local buffer wouldn't survive past its own function
return, so it's flushed here once, keyed by session_id, and popped by
whichever HTTP handler finalizes that answer.
"""

import threading

_lock = threading.Lock()
_buffers: dict[str, bytes] = {}


def store_pcm(session_id: str, pcm_bytes: bytes) -> None:
    if not session_id or not pcm_bytes:
        return
    with _lock:
        _buffers[str(session_id)] = pcm_bytes


def take_pcm(session_id: str) -> bytes | None:
    """Pop-and-clear, not peek — each buffered recording is consumed once."""
    with _lock:
        return _buffers.pop(str(session_id), None)
