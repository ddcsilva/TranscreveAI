"""Textos de tela para tempo, data, idioma e estado. Um único formato em todo o app."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

_MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
_MONTHS_LONG = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]

LANGUAGES = {
    "pt": "Português",
    "en": "Inglês",
    "es": "Espanhol",
    "fr": "Francês",
    "de": "Alemão",
    "it": "Italiano",
    "ja": "Japonês",
    "zh": "Chinês (mandarim)",
    "ar": "Árabe",
    "ru": "Russo",
    "ko": "Coreano",
    "hi": "Hindi",
}

STATUS = {
    "pending": "Na fila",
    "running": "Em andamento",
    "completed": "Concluída",
    "finished": "Concluída",
    "failed": "Falhou",
    "cancelled": "Cancelada",
    "partial": "Incompleta",
}

STAGES = {
    "queued": "Na fila",
    "probing": "Lendo o arquivo",
    "extracting_audio": "Extraindo o áudio",
    "vad": "Procurando fala",
    "transcribing": "Transcrevendo",
    "aligning": "Alinhando palavras",
    "diarizing": "Separando as vozes",
    "exporting": "Exportando",
    "persisting": "Salvando",
    "done": "Salvando",
}


def plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def duration(seconds: float | None) -> str:
    """3:12 ou 1:02:05."""
    minutes, secs = divmod(int(seconds or 0), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def length(seconds: float | None) -> str:
    """Duração por extenso. Ao lado de um horário, 1:02:05 pareceria outra hora."""
    total = round(seconds or 0)
    if total < 60:
        return f"{total} s"
    hours, minutes = divmod(round(total / 60), 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


def parse_time(value: str | None) -> datetime | None:
    """Aceita data ISO com fuso e data do SQLite, que é UTC. Devolve o horário local."""
    if not value:
        return None
    try:
        instant = datetime.fromisoformat(value)
    except ValueError:
        return None
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=UTC)
    return instant.astimezone()


def when(instant: datetime | None) -> str:
    if instant is None:
        return "Sem data"
    return f"{instant.day} {_MONTHS[instant.month - 1]} {instant.year}, {instant:%H:%M}"


def day_group(instant: datetime | None, today: date | None = None) -> str:
    if instant is None:
        return "Sem data"
    today = today or date.today()
    day = instant.date()
    if day >= today:
        return "Hoje"
    if day == today - timedelta(days=1):
        return "Ontem"
    if day > today - timedelta(days=7):
        return "Últimos 7 dias"
    month = _MONTHS_LONG[day.month - 1].capitalize()
    return month if day.year == today.year else f"{month} de {day.year}"


def language(code: str | None) -> str:
    return LANGUAGES.get(code or "", (code or "").upper())


def session_title(kind: str, title: str, started: str | None) -> str:
    """Arquivos usam o próprio nome. Gravações usam a data, que é como são lembradas."""
    if kind == "batch":
        return Path(title).name or title
    instant = parse_time(started)
    if instant is None:
        return "Gravação"
    month = _MONTHS[instant.month - 1]
    return f"Gravação de {instant.day} {month}, {instant:%H:%M}"


def file_stem(kind: str, title: str, started: str | None) -> str:
    """Nome de arquivo sugerido na exportação."""
    if kind == "batch":
        return Path(title).stem or "transcricao"
    instant = parse_time(started)
    return f"gravacao-{instant:%Y-%m-%d-%Hh%M}" if instant else "gravacao"
