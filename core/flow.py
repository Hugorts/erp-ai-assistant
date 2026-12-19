"""Acyclic business pipeline. The only model call is after the evidence is fixed."""

import os
from collections.abc import Callable
from threading import Event
from typing import Protocol

from app.contracts import Result
from core import gateway, metrics
from core.evidence import support
from rag import library

SOURCE = os.environ.get("ERP_SOURCE", "postgres")
if SOURCE not in {"postgres", "odoo"}:
    raise ValueError("Unknown ERP_SOURCE")


class Interrupted(Exception):
    pass


class KnowledgeUnavailable(Exception):
    pass


class Orchestrator(Protocol):
    def run(self, question: str, history: list[dict], cancel: Event) -> tuple[Result, dict]: ...


def refinements(state: dict, suggestions: list[str]) -> tuple[list[dict], list[str]]:
    """Offer only transitions accepted by this turn's plan; never fetch more data here."""
    source = state["source"]

    def available(text: str) -> bool:
        try:
            candidate = metrics.plan_query(metrics.normalize_message(text), [state], source)
        except (metrics.Clarify, ValueError, OverflowError):
            return False
        if candidate.top and candidate.group == "detail" and candidate.metric != "amount":
            return False
        return candidate.state(source) != state

    menus = []

    def menu(label, pairs):
        options = [(query, title) for query, title in pairs if available(query)]
        if options:
            menus.append({"label": label, "options": options})

    if state["topic"] in ("orders", "sales") and state["mode"] == "report":
        months = ("июль", "август", "сентябрь") if source == "odoo" else ("март",)
        periods = [
            ("А за последний квартал?", "Последний квартал"),
            ("А за весь период?", "Весь период"),
            *((f"А за {month} 2026?", f"{month} 2026") for month in months),
        ]
        if state["periods"]:
            periods.insert(0, ("А за предыдущий период?", "Предыдущий период"))
        menu("Период", periods)
        menu(
            "Группировка",
            [(f"А по {s}?", f"По {s}") for s in ("клиентам", "месяцам", "дням", "заказам", "товарам")],
        )
        customers = [
            (f"А для «{form}»?", name)
            for name, form in (
                ("Аврора", "Авроры"),
                ("Орбита", "Орбиты"),
                ("Спектр", "Спектра"),
                ("Контур", "Контура"),
                ("Маяк", "Маяка"),
            )
        ]
        menu("Клиент", [*customers, ("А для всех клиентов?", "Все клиенты")])
    elif state["topic"] == "stock":
        menu("Группировка", [("А по складам?", "По складам"), ("А по товарам?", "По товарам")])

    return menus, [text for text in suggestions if available(text)]


def evidence(message: str, history: list[dict]) -> tuple[dict, dict]:
    data, ctx = metrics.answer(message, history)
    data = {**data, "source": SOURCE, "citations": []}
    try:
        if data["route"] == "docs":
            citations = library.search(message)
            data.update(
                citations=citations,
                response=citations[0]["quote"]
                if citations
                else "В базе знаний нет подтверждённого ответа. Переформулируйте вопрос или откройте список инструкций.",
                status="ok" if citations else "empty",
                suggestions=[
                    "Как оформить возврат товара?",
                    "Что такое доступный остаток?",
                    "Как рассчитываются продажи?",
                ],
            )
        elif data["route"] == "combined":
            data["citations"] = [library.rule("metrics", "orders-vs-sales")]
    except (RuntimeError, ValueError, OSError, KeyError):
        if data["route"] == "combined":
            data["notice"] = "Справочник недоступен. Показаны только расчёты по ERP."
        else:
            raise KnowledgeUnavailable from None
    if data["analysis"] is not None and ctx.get("topic"):
        menus, suggestions = refinements(ctx, data["suggestions"])
        data["analysis"]["refinements"] = menus
        data["suggestions"] = suggestions
    return data, ctx


def facts(report: Result) -> list[str]:
    """Fail closed for edited documentation; never send raw documents to the model."""
    if any(not library.is_builtin(c.id) for c in report.citations):
        return []
    if len(report.response) > 500:
        return [report.response]
    parts = [report.response]
    parts.extend(support(report))
    parts.extend(c.quote for c in report.citations)
    out = []
    for phrase in parts:
        phrase = phrase.strip()
        if not phrase or phrase in out or len(phrase) > 500:
            continue
        if len(out) == 10 or sum(map(len, out)) + len(phrase) > 2200:
            break
        out.append(phrase)
    return out


class ReadPipeline:
    """Two deterministic business tools; at most one optional, bounded explanation."""

    def __init__(self, read: Callable = evidence):
        self.read = read

    def run(self, question: str, history: list[dict], cancel: Event) -> tuple[Result, dict]:
        if cancel.is_set():
            raise Interrupted
        data, context = self.read(question, history)
        result = Result.model_validate(data)
        if cancel.is_set():
            raise Interrupted
        if result.status != "ok" or result.notice:
            return result, context
        ai = gateway.status()
        approved = facts(result) if ai["state"] != "off" else []
        alternatives = [fact for fact in approved[1:] if fact not in result.response]
        if (
            ai.get("reason") == "idle"
            and ai.get("profile") == "auto"
            and result.analysis
            and len(alternatives) >= 2
            and len(question) <= 500
        ):
            ai = gateway.resume_idle(cancel)
            if cancel.is_set():
                raise Interrupted
        if ai["state"] != "off":
            model = ai["active"]
            if ai["state"] != "ready" or not model:
                messages = {
                    "loading": "Модель загружается.",
                    "busy": "Модель занята.",
                    "memory": "Модель выгружена для защиты памяти устройства.",
                    "idle": "Модель выгружена после простоя.",
                    "config": "Файлы модели или настройки недоступны.",
                    "startup": "Не удалось запустить локальную модель.",
                    "stopped": "Сервер модели остановлен.",
                }
                result.notice = (
                    messages.get(ai.get("reason") or ai["state"], "Модель недоступна.")
                    + " Ответ без генерации."
                )
            elif len(question) > 500:
                result.notice = "Длинный запрос обработан без генерации."
            else:
                if not approved:
                    result.notice = "Для локальных дополнений доступна только точная цитата."
                elif not alternatives:
                    result.notice = (
                        "Ответ — точная цитата из инструкции."
                        if result.citations
                        else "Ответ приведён без дополнительной генерации."
                    )
                elif len(alternatives) == 1:
                    # No selection to make. Do not spend a token on a forced answer.
                    result.notice = "Без генерации: " + alternatives[0]
                else:
                    try:
                        generated = gateway.generate(question, approved, cancel)
                    except (TimeoutError, ValueError, RuntimeError, OSError):
                        generated = None
                    if cancel.is_set():
                        raise Interrupted
                    if generated and gateway.status()["active"] == model:
                        result.generated = True
                        result.model = model
                        result.explanation = generated
                    else:
                        result.notice = (
                            "Пояснение модели не прошло проверку или недоступно. Факты сохранены."
                        )
        return result, context


pipeline: Orchestrator = ReadPipeline()
