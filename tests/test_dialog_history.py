# erp-assistant/tests/test_dialog_history.py
"""Тесты хранилища истории диалога."""

from core.dialog_history import DialogHistory


def test_add_and_get():
    h = DialogHistory(max_size=10)
    h.add_message("s1", "user", "Привет")
    h.add_message("s1", "assistant", "Здравствуйте")
    history = h.get_history("s1")
    assert len(history) == 2
    assert history[0]["role"] == "user"
    assert history[1]["content"] == "Здравствуйте"


def test_max_size_eviction():
    h = DialogHistory(max_size=3)
    for i in range(5):
        h.add_message("s1", "user", f"msg{i}")
    history = h.get_history("s1")
    assert len(history) == 3
    assert history[0]["content"] == "msg2"


def test_empty_session():
    h = DialogHistory()
    assert h.get_history("nonexistent") == []


def test_clear():
    h = DialogHistory()
    h.add_message("s1", "user", "test")
    h.clear("s1")
    assert h.get_history("s1") == []


def test_multiple_sessions():
    h = DialogHistory()
    h.add_message("s1", "user", "сессия 1")
    h.add_message("s2", "user", "сессия 2")
    assert len(h.get_history("s1")) == 1
    assert len(h.get_history("s2")) == 1
    assert h.get_history("s1")[0]["content"] == "сессия 1"


def test_max_sessions_evicts_least_recently_used():
    h = DialogHistory(max_size=10, max_sessions=2)
    h.add_message("s1", "user", "первая")
    h.add_message("s2", "user", "вторая")
    # Обращение к s1 делает её «свежей» — вытеснена должна быть s2
    h.add_message("s1", "assistant", "ответ")
    h.add_message("s3", "user", "третья")
    assert h.session_count() == 2
    assert h.get_history("s2") == []
    assert len(h.get_history("s1")) == 2
    assert len(h.get_history("s3")) == 1


def test_clear_unknown_session_is_noop():
    h = DialogHistory()
    h.clear("never-existed")
    assert h.session_count() == 0
