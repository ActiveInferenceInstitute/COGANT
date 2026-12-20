"""Store and read the most recent signal level."""


class Signal:
    def __init__(self) -> None:
        self.level = 0


def get_level(signal: Signal) -> int:
    return signal.level


def update_level(signal: Signal, level: int) -> Signal:
    signal.level = level
    return signal
