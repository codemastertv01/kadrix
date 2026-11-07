FPS = 30


def size_for(fmt: str) -> tuple[int, int]:
    return (1080, 1920) if fmt == "short" else (1920, 1080)


def aspect_for(fmt: str) -> str:
    return "9:16" if fmt == "short" else "16:9"
