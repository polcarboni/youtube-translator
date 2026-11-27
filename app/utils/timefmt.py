def srt_time(seconds: float) -> str:
    """12.5 -> '00:00:12,500'"""
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def parse_time(text: str) -> float:
    """'90', '12.5', '1:30', '1:02:30' -> seconds. Raises ValueError if invalid."""
    parts = text.strip().split(":")
    if not 1 <= len(parts) <= 3:
        raise ValueError(text)
    seconds = 0.0
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        valid = part.replace(".", "", 1).isdigit() if last else part.isdigit()
        if not valid or (i > 0 and float(part) >= 60):
            raise ValueError(text)
        seconds = seconds * 60 + float(part)
    return seconds
