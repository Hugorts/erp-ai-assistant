"""Sparse TF-IDF vectors and a small, explicit ERP concept vocabulary."""

import math
import re
import unicodedata
from collections import Counter, defaultdict

from .document_loader import Passage

_STOP = frozenset(
    """
    как каков где куда какой какие что чем такое это значит означает зачем есть
    в на из и у до к по об от для с за при а между про во со мне пожалуйста
    нужно нужен нужна подскажите подскажи расскажи объясни можно правильно новый новую нового инструкция пошаговая
    найти посмотреть увидеть работает находится находятся системе erp odoo
""".split()
)
# Ordered prefixes: a customer ("заказчик") is not an order ("заказ").
_CONCEPTS = {
    "клиент": ("клиент", "покупател", "заказчик", "контрагент"),
    "заказ": ("заказ",),
    "создать": ("созд", "оформ", "завес", "завед", "добав", "сделат"),
    "подтвердить": ("подтверд", "подтвержд"),
    "отменить": ("отмен", "аннулир"),
    "возврат": ("возврат", "верну"),
    "остаток": ("остат", "запас"),
    "доступный": ("доступн", "свободн"),
    "резерв": ("резерв", "зарезерв", "бронь", "брони", "броню"),
    "перемещение": ("перемещ", "перемест"),
    "продажи": ("продаж", "выручк"),
    "расчёт": ("расчет", "рассчит", "посчит", "считат"),
    "товар": ("товар", "продукци"),
    "карточка": ("карточ",),
    "склад": ("склад",),
    "история": ("истори",),
    "проверить": ("провер",),
    "внутреннее": ("внутренн",),
    "движение": ("движени",),
    "статус": ("статус",),
    "отгрузка": ("отгруз", "отгруж"),
    "физический": ("физическ",),
}
_ACTIONS = {"создать", "подтвердить", "отменить", "расчёт", "проверить"}
MIN_COVERAGE = 0.8
MIN_COSINE = 0.12


def _terms(text: str):
    clean = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    for word in re.findall(r"[^\W_]+", clean):
        if word in _STOP or len(word) == 1:
            continue
        yield next((name for name, forms in _CONCEPTS.items() if word.startswith(forms)), word)


class Index:
    """An inverted index of unit-length sparse passage vectors."""

    def __init__(self, passages: list[Passage]):
        self.passages = passages
        counts = [Counter(_terms(p.body)) for p in passages]
        self.headings = [set(_terms(p.heading)) for p in passages]
        df = Counter()
        for terms, heading in zip(counts, self.headings, strict=True):
            if not terms:
                raise ValueError("Passage without searchable text")
            df.update(terms.keys() | heading)
        self.idf = {t: 1 + math.log((len(passages) + 1) / (n + 1)) for t, n in df.items()}
        self.postings = defaultdict(list)
        for i, (terms, heading) in enumerate(zip(counts, self.headings, strict=True)):
            vector = {t: 1 + math.log(n) for t, n in terms.items()}
            for t in sorted(heading):
                vector[t] = vector.get(t, 0) + 3
            weights = {t: tf * self.idf[t] for t, tf in vector.items()}
            length = math.sqrt(sum(w * w for w in weights.values()))
            for t, w in weights.items():
                self.postings[t].append((i, w / length))

    def best(self, question: str) -> Passage | None:
        query = set(_terms(question))
        if not query - _ACTIONS:
            return None
        scores = Counter()
        matches = Counter()
        norm = 0.0
        for t in sorted(query):
            weight = self.idf.get(t, 1 + math.log(len(self.passages) + 1))
            norm += weight**2
            for i, w in self.postings.get(t, ()):
                matches[i] += 1
                scores[i] += weight * w
        best = None
        highest = 0.0
        for i, score in scores.items():
            cosine = score / math.sqrt(norm)
            if matches[i] / len(query) < MIN_COVERAGE or cosine < MIN_COSINE:
                continue
            # Prefer the actual subject of a section over incidental mentions.
            heading = self.headings[i]
            overlap = len(query & heading) / len(query | heading)
            rank = cosine + 0.2 * overlap
            if rank > highest:
                best = self.passages[i]
                highest = rank
        return best
