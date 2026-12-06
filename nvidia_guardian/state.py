"""In-memory app state (carried over from the archived ``daemon/state.py``).

Per the rebuild plan, real state is derived from ``signed-nvidia`` output each
time; this store only holds the last derived value for the UI.
"""

from dataclasses import dataclass

from nvidia_guardian.constants import STATE_IDLE


@dataclass
class AppState:
    state: str = STATE_IDLE
    message: str = "Ready"
    progress_percent: int = 0


class StateStore:
    def __init__(self) -> None:
        self._state = AppState()

    @property
    def state(self) -> AppState:
        return self._state

    def set_state(self, state: str, message: str, progress_percent: int = 0) -> None:
        self._state = AppState(state=state, message=message, progress_percent=progress_percent)
