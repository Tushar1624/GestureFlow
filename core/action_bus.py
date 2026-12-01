import queue
from dataclasses import dataclass
from typing import Literal, Union


@dataclass(frozen=True)
class MoveAction:
    x: int
    y: int


@dataclass(frozen=True)
class ClickAction:
    button: Literal["left", "right"] = "left"
    count: int = 1
    source: Literal["gesture", "voice"] = "gesture"


@dataclass(frozen=True)
class MouseHoldAction:
    button: Literal["left", "right"] = "left"
    pressed: bool = True


@dataclass(frozen=True)
class ScrollAction:
    dx: int = 0
    dy: int = 0

@dataclass
class KeyPressAction:
    key: str

@dataclass(frozen=True)
class TypeAction:
    text: str

@dataclass(frozen=True)
class KeyAction:
    key: Literal["backspace", "enter", "tab", "delete_word"]
    count: int = 1


Action = Union[MoveAction, ClickAction, MouseHoldAction, ScrollAction, TypeAction, KeyAction]

Action = Union[MoveAction, ClickAction, MouseHoldAction, ScrollAction, TypeAction]


class ActionBus:
    def __init__(self, maxsize: int = 200):
        self._queue: queue.Queue[Action] = queue.Queue(maxsize=maxsize)

    def publish(self, action: Action) -> None:
        try:
            self._queue.put_nowait(action)
        except queue.Full:
            # Drop oldest event if consumer falls behind
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(action)
            except queue.Empty:
                pass

    def consume(self, timeout: float = 0.1) -> Action | None:
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None