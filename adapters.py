"""Exceptions shared by the embedded Douyin sender and the scheduler."""


class MissingSticker(RuntimeError):
    """The sticker was not found before submission. An optional fallback is safe."""
