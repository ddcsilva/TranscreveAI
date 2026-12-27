"""Formatação de tempo compartilhada entre SRT e WebVTT."""


def format_timestamp_srt(seconds: float) -> str:
    minutes, ms = divmod(max(0, round(seconds * 1000)), 60_000)
    hours, minutes = divmod(minutes, 60)
    seconds_int, milliseconds = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{seconds_int:02},{milliseconds:03}"
