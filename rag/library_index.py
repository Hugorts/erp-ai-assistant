"""Local retrieval over short passages: lexical BM25 + a sparse ERP vocabulary.

This is a dictionary-based concept channel, not a neural embedding model.
Condition coverage is checked before ranking. No query is a command or path.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from .embeddings import _CONCEPTS
from .library_store import Guide, Section, normalize

Method = Literal["lexical", "concept", "hybrid"]
_STOP = frozenset(
    """
    как какой какие каков какая какое каких какого чем что кто где когда почему зачем из
    в на по между с за до про при об от для со мне пожалуйста нужно нужен делать если
    этот это там ли чтобы значит такое такая означает новый новую нового один одного другой
    разных верно правильно могу можно найти посмотреть увидеть объясни опиши расскажи
    подскажи подскажите покажи о инструкции инструкция работе системе erp odoo
    the what and of with in a i can is between does do my when how why to on where you an
    """.split()
)
# Ordered aliases; keep the existing distinction between заказчик and заказ.
_GROUPS = {
    **_CONCEPTS,
    "заказ": ("заказ", "order"),
    "клиент": ("клиент", "покупател", "заказчик", "контрагент", "customer", "client"),
    "создать": (*_CONCEPTS["создать"], "create", "add"),
    "подтвердить": (*_CONCEPTS["подтвердить"], "confirm"),
    "отменить": (*_CONCEPTS["отменить"], "cancel"),
    "возврат": (*_CONCEPTS["возврат"], "return"),
    "расчёт": (*_CONCEPTS["расчёт"], "рассчит", "рассчитыв", "вычисл", "счита", "calcula"),
    "остаток": (*_CONCEPTS["остаток"], "stock", "inventory"),
    "физический": ("физическ", "physical"),
    "доступный": (*_CONCEPTS["доступный"], "available", "free"),
    "резерв": (*_CONCEPTS["резерв"], "резервир", "reserve", "reservation"),
    "перемещение": (*_CONCEPTS["перемещение"], "перевести", "перенести", "transfer", "move"),
    "склад": ("склад", "warehouse"),
    "товар": (*_CONCEPTS["товар"], "product", "item"),
    "продажи": (*_CONCEPTS["продажи"], "sales", "revenue"),
    "отгрузка": (*_CONCEPTS["отгрузка"], "shipment", "delivery"),
    "роль": ("роли", "роль", "ролей", "role"),
    "оплата": ("оплат", "платеж", "payment"),
    "деньги": ("деньг", "денег", "cash"),
    "различие": ("отлич", "различ", "разниц", "расхожд", "сопостав", "difference", "differ"),
    "сумма": ("сумм", "стоимост", "amount", "total"),
    "объём": ("объем", "volume"),
    "валюта": ("валют", "currency"),
    "средний": ("средн", "average"),
    "чек": ("чек",),
    "статус": ("статус", "состоян", "status"),
    "предложение": ("предложен", "quotation", "quote"),
    "приход": ("поступлен", "приход", "receipt"),
    "поставка": ("поставк", "supply"),
    "поставщик": ("поставщик", "supplier", "vendor"),
    "закупка": ("закуп", "purchase"),
    "артикул": ("артикул", "sku"),
    "код": ("код", "code"),
    "период": ("период", "period"),
    "данные": ("данны", "данн", "data"),
    "открыть": ("откр", "open"),
    "единица": ("единиц", "unit"),
    "измерение": ("измерен",),
    "штуки": ("штук",),
    "метры": ("метр",),
    "дата": ("дата", "дате", "дату", "даты", "date"),
    "счет": ("счет", "invoice"),
    "отчет": ("отчет", "report"),
    "частично": ("частичн", "partial"),
    "снять": ("сня", "сним", "освобо", "разрезервир", "release"),
    "уменьшение": ("уменьша", "снижа"),
    "влияние": ("влия", "повлия", "affect", "impact"),
    "недопоставка": ("недопостав", "недовоз"),
    "совпадение": ("совпад", "совпал", "совпаст", "coincid"),
}
_ACTIONS = {
    "создать",
    "подтвердить",
    "отменить",
    "расчёт",
    "проверить",
    "открыть",
    "различие",
    "снять",
    "не",
}
_WORDS = re.compile(r"[^\W_]+")
_FORMS = tuple((name, forms) for name, forms in _GROUPS.items())


def _words(text: str) -> list[str]:
    return [w for w in _WORDS.findall(normalize(text)) if (len(w) > 1 or w.isdecimal()) and w not in _STOP]


def _concept(word: str) -> str:
    for name, forms in _FORMS:
        if word.startswith(forms):
            return name
    # A conservative single-ending fallback for inflected local terms.
    return re.sub(r"[аяыиюуе]$", "", word) if len(word) >= 6 else word


_RELEASE = frozenset({"снять", "резерв"})
_PARTIAL = frozenset({"частично", "отгрузка"})
_DELIVERED = re.compile(r"(?:привез(?:ли|ла|ен[оы]?)?|доставил[аи]?|поставил[аи]?|поступило)")
_EXPECTED = re.compile(r"(?:заказан[оы]?|ожидал[ио]?|ожидалось|заказывали)")


def _query_terms(tokens: list[str]) -> frozenset[str]:
    """Normalize domain phrases, never discard an unrelated condition or SKU."""
    words = [w for w in tokens if w not in {"узнать", "узнаю", "узнавать"}]
    terms = set(map(_concept, words))

    # Cancelling a reservation is not cancelling the underlying order.
    if {"отменить", "резерв"} <= terms:
        if "заказ" in terms:
            return frozenset()  # Ambiguous target: do not propose cancelling an order.
        terms.remove("отменить")
        terms.add("снять")
    # Releasing stock and removing an order are different operations.
    if {"убрать", "резерв"} <= terms and "заказ" not in terms:
        terms.remove("убрать")
        terms.add("снять")
    # The guide uses gross sales volume in RUB. Keep negation, returns,
    # and additional conditions: the rule does not apply to cash or net sales.
    if {"возврат", "продажи", "сумма"} <= terms and {"влияние", "уменьшение"} & terms:
        terms.remove("сумма")
        terms.add("объём")
    if _RELEASE <= terms or _PARTIAL <= terms:
        # In this corpus both operations refer to goods by definition.
        terms.discard("товар")

    # "Arrived short": require both a delivery event and a quantity shortfall.
    # A lower price or an excess shipment is not a short delivery.
    delivered = {w for w in words if _DELIVERED.fullmatch(w)}
    if delivered and terms & {"поставщик", "товар", "поставка"}:
        for i, word in enumerate(words):
            if word == "не" and i + 1 < len(words) and words[i + 1] in {"весь", "все", "всю"}:
                words[i : i + 2] = ["меньше"]
                break
        if "меньше" in words and "не" not in words:
            terms = {_concept(w) for w in words if w not in delivered and not _EXPECTED.fullmatch(w)}
            terms.remove(_concept("меньше"))
            terms.add("недопоставка")
    if "недопоставка" in terms:
        terms -= {"поставщик", "поставка", "товар"}
    return frozenset(terms)


@dataclass(frozen=True)
class _Entry:
    guide: Guide
    section: Section
    words: Counter
    concepts: Counter
    heading: frozenset
    focus: str | None
    length: int


def _entry(guide: Guide, section: Section) -> _Entry:
    # Title-only matches across every section of a long local document can
    # produce an irrelevant quote. Use the title for a one-section addition.
    title = section.title if guide.text is None else guide.title if len(guide.sections) == 1 else ""
    head = _words(title)
    body = _words(section.text)
    words = Counter(body + head * 3)
    concepts = Counter(map(_concept, body + head * 3))
    topic = tuple(map(_concept, head))
    focus = next((w for w in topic if w not in _ACTIONS | {"карточка", "внутреннее"}), None)
    return _Entry(guide, section, words, concepts, frozenset(topic), focus, len(body) + len(head))


class Index:
    """One bounded in-memory index. Keep curated and owner statistics separate."""

    def __init__(self, guides: tuple[Guide, ...]):
        self.entries = tuple(_entry(g, s) for g in guides for s in g.sections)
        n = len(self.entries)
        self.mean = sum(e.length for e in self.entries) / max(1, n) or 1
        word_df = Counter(w for e in self.entries for w in e.words)
        concept_df = Counter(t for e in self.entries for t in e.concepts)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in word_df.items()}
        self.weights = {t: 1 + math.log((n + 1) / (f + 1)) for t, f in concept_df.items()}
        self.norms = tuple(
            math.sqrt(sum(((1 + math.log(freq)) * self.weights[t]) ** 2 for t, freq in e.concepts.items()))
            for e in self.entries
        )

    def retrieve(
        self, question: str, *, category: str | None = None, method: Method = "hybrid"
    ) -> list[dict]:
        if not isinstance(question, str) or not 1 <= len(question) <= 1024:
            return []
        tokens = _words(question)
        words = sorted(set(tokens))
        terms = _query_terms(tokens) if method == "hybrid" else frozenset(map(_concept, words))
        if not terms - _ACTIONS or len(terms) > 24 or not terms <= self.weights.keys():
            return []
        query_norm = math.sqrt(sum(self.weights[t] ** 2 for t in sorted(terms)))
        best_possible = sum(self.idf.get(w, 0) * 2.2 for w in words)
        ranked = []
        for i, entry in enumerate(self.entries):
            if category is not None and category != entry.guide.category:
                continue
            if method == "lexical":
                if not all(w in entry.words for w in words):
                    continue
            elif not terms <= entry.concepts.keys():
                continue
            if method == "hybrid" and _RELEASE <= terms and not _RELEASE <= entry.heading:
                # A side effect in another procedure is not a release instruction.
                continue
            # BM25, k1=1.2 and b=0.75. Normalize against the theoretical
            # upper bound on this query, not against an unrelated query.
            penalty = 1.2 * (0.25 + 0.75 * entry.length / self.mean)
            lexical = sum(
                self.idf[w] * 2.2 * entry.words[w] / (entry.words[w] + penalty)
                for w in words
                if w in entry.words
            ) / (best_possible or 1)
            cosine = sum(
                (1 + math.log(entry.concepts[t])) * self.weights[t] ** 2 for t in sorted(terms)
            ) / (query_norm * self.norms[i])
            overlap = len(terms & entry.heading) / len(terms | entry.heading)
            if method == "lexical":
                score = lexical
            elif method == "concept":
                score = cosine
            else:
                score = 0.20 * lexical + 0.50 * cosine + 0.30 * overlap
                if entry.focus in terms:
                    score += 0.20
            if score >= 0.065:
                ranked.append((score, i))
        if not ranked:
            return []
        ranked.sort(key=lambda hit: (-hit[0], hit[1]))
        floor = ranked[0][0] * 0.80
        return [
            self.entries[i].guide.citation(self.entries[i].section)
            for score, i in ranked[:3]
            if score >= floor
        ]
