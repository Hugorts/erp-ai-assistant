"""One turn selects at most one read tool. No string from a model can select SQL."""

import re
import unicodedata

import database
import rag
from core.llm_provider import LocalProvider, MockProvider, ProviderUnavailable

EXAMPLES = [
    "Покажи заказы клиента Аврора",
    "Какие остатки на складе?",
    "Как оформить возврат товара?",
    "Список клиентов",
    "Все продажи",
    "Покажи движения товара Кабель",
]
CUSTOMERS = {"customers", "orders", "sales"}
STOCK = {"stock", "moves"}
TOPICS = {
    "orders": r"\b(?:заказ(?:ы|а|у|е|ом|ов|ам|ами|ах)?|orders?)\b",
    "customers": r"\b(?:клиент\w*|покупател\w*|контрагент\w*|заказчик\w*|customers?)\b",
    "sales": r"\b(?:продаж\w*|продан\w*|продал\w*|выручк\w*|sales?)\b",
    "moves": r"\b(?:движени\w*|перемещени\w*|операци\w*|отгрузк\w*|поступлени\w*|moves?)\b",
    "stock": r"\b(?:остат\w*|остал\w*|запас\w*|склад\w*|наличи\w*|резерв\w*|доступн\w*|stocks?)\b",
}
NAMES = {
    "Аврора": r"аврор(?:а|ы|у|е|ой)?",
    "Спектр": r"спектр(?:а|у|е|ом)?",
    "Контур": r"контур(?:а|у|е|ом)?",
    "Орбита": r"орбит(?:а|ы|у|е|ой)?",
    "Маяк": r"маяк(?:а|у|е|ом)?",
}
PRODUCTS = {
    "Кабель": r"кабел(?:ь|я|ю|ем|е|и|ей)",
    "Штекер": r"штекер(?:а|у|е|ом|ы|ов)?",
    "Светильник": r"светильник(?:а|и|ов|у|е)?",
    "Розетка": r"розет(?:ка|ки|ок|ку|ке)",
}
DOCS = r"^(?:(?:подскажи|расскажи|объясни)[, ]+)?(?:как\b|где\b|зачем\b|почему\b|что (?:такое|значит|означает|делать|считается)|инструкци\w*|справк\w*|правил\w*|how\b|what is\b)"
WRITES = r"^(?:(?:пожалуйста|давай)[ ,]+)?(?:созда\w*|сдела\w*|запиш\w*|измен\w*|удал\w*|обнов\w*|отмен\w*|спиш\w*|провед\w*|подтверд\w*|добав\w*|поменя\w*|запуст\w*|закро\w*|оформ\w*|оплат\w*|перевед\w*|сформир\w*|отправ\w*|выполн\w*|зарезервир\w*|сними|remove|create|edit)\b"
FOLLOW = r"^(?:а\b|и\b|тогда\b|теперь\b|еще\b)|\b(?:него|нее|нему|ним|них|этого|этому|этот|его|ее|этой|тот же|их)\b"
FILTERS = r"\b(?:за вчера|сегодня|вчера|завтра|месяц\w*|год\w*|сегодняшн\w*|недел\w*|квартал\w*|январ\w*|феврал\w*|март\w*|апрел\w*|ма[ейя]|ию[нл]\w*|август\w*|сентябр\w*|октябр\w*|ноябр\w*|декабр\w*|20\d\d|топ|последн\w*|выполнен\w*|отменен\w*|подтвержден\w*|долг\w*|задолжен\w*|северн\w*|основн\w*|самы\w*|больше|меньше|дороже|дешевле|без|регион\w*|период\w*|статус\w*|дат[аеыу]|цен[аеыу]|отгруж\w*)\b"


CODE = r"\b[a-z]{2,8}-\d{1,10}\b"
NEUTRAL = frozenset(
    "покажи показать посмотри посмотреть выведи найди подскажи дай расскажи открой пожалуйста мне "
    "сколько какая какой какие каких что есть список списком отчет количество сумма сумму "
    "общая общий общее полный вся все всех всем всего по у в на для и а еще про сейчас "
    "тогда теперь него нее них ним нему его ее этой этого этому этот тот же их целиком "
    "товар товары товара товару товаров позиции позиций данные сведения информация информации "
    "метров штук show all list for".split()
)


def _unresolved(plain: str):
    # Never silently turn an unrecognized qualification into an unrestricted list.
    for pattern in TOPICS.values():
        plain = re.sub(pattern, " ", plain)
    for pattern in (*NAMES.values(), *PRODUCTS.values()):
        plain = re.sub(rf"\b{pattern}\b", " ", plain)
    return set(re.findall(r"\w+", plain)) - NEUTRAL


def route(question: str, history: list[dict]) -> tuple[str, str | None]:
    """Resolve one supported intent and one exact business key, or ask to refine."""
    raw = unicodedata.normalize("NFC", question).strip().rstrip("?!.,; ")
    text = raw.casefold().replace("ё", "е")
    if re.search(DOCS, text):
        return "docs", None
    if re.search(WRITES, text):
        return "unsupported", None
    quoted = re.findall(r'[«"]([^»"]{1,80})[»"]', raw)
    plain = re.sub(r'[«"][^»"]+[»"]', " ", text)
    if len(re.findall(r'[«»"]', text)) != 2 * len(quoted):
        return "clarify", None
    codes = re.findall(CODE, plain)
    customers = [key for key, pattern in NAMES.items() if re.search(rf"\b{pattern}\b", plain)]
    products = [key for key, pattern in PRODUCTS.items() if re.search(rf"\b{pattern}\b", plain)]
    topics = {key for key, pattern in TOPICS.items() if re.search(pattern, plain)}
    if codes and not topics:
        topics.add(
            "orders"
            if codes[0].startswith("so-")
            else "customers"
            if codes[0].startswith("cu-")
            else "stock"
        )
    if "orders" in topics or "sales" in topics:
        topics.discard("customers")
    if "moves" in topics and not re.search(r"\b(?:остат|запас|налич|резерв)", plain):
        topics.discard("stock")
    if not topics and re.search(r"\bтовар\w*", plain):
        topics.add("stock")
    if len(topics) > 1 or len(quoted) + len(codes) + len(products) + len(customers) > 1:
        return "clarify", None
    if not topics:
        if (
            customers
            or products
            or quoted
            or re.search(FOLLOW, plain)
            or re.search(r"\b(?:сколько|отчет|данные|привет|помощь)\b", plain)
        ):
            return "clarify", None
        return "unsupported", None
    intent = topics.pop()
    uncoded = re.sub(CODE, " ", plain)
    extra = _unresolved(uncoded)
    if (
        re.search(FILTERS, uncoded)
        or re.search(r"\d", uncoded)
        or ("товар" in plain and intent in CUSTOMERS)
        or (extra and (products or customers or codes or quoted))
        or (products and intent not in STOCK)
        or (customers and intent not in CUSTOMERS)
        or (codes and codes[0].startswith("so-") and intent not in {"orders", "sales"})
        or (codes and codes[0].startswith("cu-") and intent not in CUSTOMERS)
        or (codes and not codes[0].startswith(("cu-", "so-")) and intent not in STOCK)
    ):
        return "clarify", None
    if codes:
        return intent, codes[0].upper()
    if quoted:
        if not quoted[0].strip():
            return "clarify", None
        return intent, quoted[0].strip()
    if customers or products:
        return intent, (customers or products)[0]
    if extra:
        # A previously unseen exact term may legitimately return zero rows.
        name = re.search(
            r"\b(?:клиент[ау]?|покупател[яюь]|контрагент[ау]?|товар[ау]?|заказчик[ау]?)\s+([\w -]{1,80})$",
            raw,
            flags=re.I,
        )
        if name and name[1].strip() and extra <= set(name[1].casefold().replace("ё", "е").split()):
            return intent, name[1].strip()
        other = re.search(
            r"\b(?:заказы|заказ|продажи|остатки|движения)\s+(?:для |по )?([\w-]+)$", raw, flags=re.I
        )
        if other and extra == {other[1].casefold().replace("ё", "е")}:
            return intent, other[1]
        return "clarify", None
    if re.search(r"\b(?:клиент[ау]?|контрагент[ау]?|покупател[ьяю]|заказчик[ау]?|для|у|по|на|в)$", plain):
        return "clarify", None
    if re.search(r"\b(?:все|всех|общ\w*|целиком|полный)\b", plain):
        return intent, None
    if re.search(FOLLOW, plain):
        prev = history[-1] if history else {}
        prev_intent = prev.get("route")
        if prev_intent not in CUSTOMERS | STOCK:
            return "clarify", None
        if prev_intent in CUSTOMERS and intent in CUSTOMERS or prev_intent in STOCK and intent in STOCK:
            term = prev.get("term")
            if term and term.upper().startswith("SO-") and intent != "orders":
                return "clarify", None
            return intent, term
        if re.search(r"\b(него|нему|ним|этого|его|их)\b", plain):
            return "clarify", None
    return intent, None


def process_query(question: str, history: list[dict], provider: str) -> tuple[dict, str | None]:
    intent, term = route(question, history)
    generated = False
    suggestions = []
    if intent in {"unsupported", "clarify"}:
        data = {
            "response": (
                "Уточните один раздел: клиенты, заказы, продажи, остатки, движения или инструкция. "
                "Можно назвать одного клиента или товар. Фильтры по периоду, складу и статусу не поддерживаются."
                if intent == "clarify"
                else "Я только читаю данные ERP и ищу инструкции. Изменять записи и выполнять другие действия не могу."
            ),
            "status": intent,
            "rows": [],
            "columns": [],
            "sources": [],
        }
        suggestions = EXAMPLES[:3]
    elif intent == "docs":
        data = rag.search(question)
        if data["status"] == "ok" and data["sources"]:
            agent = LocalProvider() if provider == "local" else MockProvider()
            try:
                data["response"], generated = agent.explain(question, data["sources"][0], data["response"])
            except ProviderUnavailable:
                data["response"] = (
                    "Модель недоступна. Показываю выдержку из справки.\n\n" + data["response"]
                )
        suggestions = ["Как подтвердить заказ?", "Что такое доступный остаток?"]
    else:
        data = database.query(intent, term)
        if term and data["sources"]:
            data["sources"][0]["detail"] += f" Фильтр: {term}."
        if data["status"] == "ok":
            suggestions = {
                "orders": ["А продажи?", "Все заказы"]
                if not (term or "").upper().startswith("SO-")
                else ["Все заказы"],
                "sales": ["А заказы?", "Список клиентов"],
                "customers": ["А заказы?", "А продажи?"],
                "stock": ["А движения?", "Что такое доступный остаток?"],
                "moves": ["А остатки?", "Как оформить перемещение?"],
            }[intent]
        else:
            suggestions = EXAMPLES[:3]
    return {**data, "route": intent, "suggestions": suggestions, "generated": generated}, term
