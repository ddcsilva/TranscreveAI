import json

from app.core.config import Settings
from app.database.connection import get_connection
from app.settings.preferences import InterfacePreferences


def test_only_changed_choices_override_the_environment(tmp_db_path):
    conn = get_connection(tmp_db_path)
    prefs = InterfacePreferences.load(conn)
    assert prefs == InterfacePreferences()
    prefs.language = "pt"
    prefs.save(conn)
    settings = Settings(_env_file=None, model="small", language="en")
    loaded = InterfacePreferences.load(conn)
    assert loaded.resolve("model", settings.model) == "small"
    assert loaded.resolve("language", settings.language) == "pt"
    stored = conn.execute("SELECT value FROM settings WHERE key='interface'").fetchone()[0]
    assert json.loads(stored) == {"language": "pt"}


def test_automatic_language_is_a_choice(tmp_db_path):
    conn = get_connection(tmp_db_path)
    InterfacePreferences(language="").save(conn)
    assert InterfacePreferences.load(conn).resolve("language", "pt") == ""


def test_invalid_entries_are_ignored_one_by_one(tmp_db_path):
    conn = get_connection(tmp_db_path)
    conn.execute(
        "INSERT INTO settings VALUES('interface',?)",
        (json.dumps({"batch_size": 900, "theme": "neon", "model": "small", "futuro": 1}),),
    )
    prefs = InterfacePreferences.load(conn)
    assert (prefs.model, prefs.batch_size, prefs.theme) == ("small", None, "system")
    conn.execute("UPDATE settings SET value='{quebrado' WHERE key='interface'")
    assert InterfacePreferences.load(conn) == InterfacePreferences()
