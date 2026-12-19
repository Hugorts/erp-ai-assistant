"""Small, closed RU/EN grammar. A leftover constraint invalidates the plan, never the filter."""

import re
from dataclasses import dataclass, field
from datetime import date
from unicodedata import category, normalize

from .metrics_periods import Period, extract

DATES = {"sales": "sold_on", "orders": "ordered_on", "moves": "moved_on"}
TIME = {"day", "month", "quarter", "year"}
CUSTOMER = {"customer", "customer_code", "city"}
PRODUCT = {"sku", "product"}
FINANCE = CUSTOMER | PRODUCT | {"order_no"}
# Each entry lists allowed filters, dimensions and measures. Unsupported pairs fail before reading.
CATALOG = {
    "sales": (FINANCE, TIME | {"customer", "product", "city", "detail"}, {"amount", "count", "average"}),
    "orders": (
        FINANCE | {"state"},
        TIME | {"customer", "product", "city", "state", "detail"},
        {"amount", "count", "average"},
    ),
    "combined": (FINANCE, {"detail"}, {"amount"}),
    "customers": (CUSTOMER | {"activity"}, {"detail", "city"}, {"count"}),
    "stock": (
        PRODUCT | {"warehouse", "unit", "reservation"},
        {"detail", "product", "warehouse"},
        {"available", "reserved", "on_hand"},
    ),
    "moves": (
        PRODUCT | {"kind", "origin", "destination", "warehouse", "unit", "document", "order_no"},
        TIME | {"detail", "product", "kind", "warehouse"},
        {"documents", "qty"},
    ),
}
DEFAULT = {
    "orders": "amount",
    "sales": "amount",
    "customers": "count",
    "combined": "amount",
    "stock": "available",
    "moves": "documents",
}
ANCHORS = {"postgres": date(2026, 4, 1), "odoo": date(2026, 10, 1)}
PENDING_SCOPE = "needs_explicit_scope"


class Clarify(Exception):
    """Only public, fixed guidance passes through this exception."""


@dataclass
class Plan:
    topic: str
    metric: str = ""
    group: str = "detail"
    filters: dict = field(default_factory=dict)
    periods: list[Period] = field(default_factory=list)
    relative: bool = False
    mode: str = "report"
    top: int = 0
    threshold: tuple = ()

    def state(self, profile):
        return {
            "source": profile,
            "topic": self.topic,
            "group": self.group,
            "metric": self.metric,
            "filters": dict(self.filters),
            "periods": [p.state() for p in self.periods],
            "relative": self.relative,
            "mode": self.mode,
            "top": self.top,
            "threshold": list(self.threshold),
        }

    def validate(self, profile):
        valid_filters, groups, measures = CATALOG[self.topic]
        if self.topic == "stock" and self.periods:
            raise Clarify("Остатки доступны только на момент снимка. Для дат запросите движения.")
        if self.topic == "customers" and self.periods:
            raise Clarify(
                "Справочник клиентов не привязан к периоду. Укажите продажи или заказы по клиентам."
            )
        if (
            not set(self.filters) <= valid_filters
            or self.metric not in measures
            or self.group not in groups
        ):
            raise Clarify("Этот разрез не подходит для отчёта. Уточните показатель и одно измерение.")
        if self.topic in {"orders", "sales", "combined"} and (
            PRODUCT & self.filters.keys() or self.group == "product"
        ):
            if profile != "odoo":
                raise Clarify(
                    "В быстром демо суммы есть только по заказу целиком. Для товаров откройте Odoo или запросите отгрузки в штуках или метрах."
                )
        if (
            self.topic == "moves"
            and self.group == "warehouse"
            and self.filters.get("kind") not in {"receipt", "shipment", "return"}
        ):
            raise Clarify(
                "По складам можно сгруппировать отгрузки, поступления или возвраты. Для перемещений укажите откуда и куда."
            )
        if self.threshold and (self.group == "product" or self.filters.keys() & PRODUCT):
            raise Clarify("Уточните отбор: порог суммы применяется только к документу целиком.")
        if self.topic == "moves" and self.filters.get("kind") == "transfer" and "order_no" in self.filters:
            raise Clarify
        if self.mode != "report":
            if (
                self.topic not in {"orders", "sales"}
                or self.group != "detail"
                or self.top
                or len(self.periods) != 2
            ):
                raise Clarify(
                    "Для сравнения выберите продажи или заказы за два разных периода без группировки."
                )
            if self.periods[0].end >= self.periods[1].start:
                raise Clarify("Выберите два непересекающихся периода.")
            if self.mode in {"drivers", "largest"} and self.metric != "amount":
                raise Clarify("Вклад заказов рассчитан только для суммы. Сравните суммы за два периода.")
        if self.threshold and self.topic not in {"orders", "sales"}:
            raise Clarify
        if self.top and (
            self.topic not in {"orders", "sales"} or self.group not in {"detail", "customer", "product"}
        ):
            raise Clarify("Уточните рейтинг: заказы, продажи, клиенты по выручке или товары по выручке.")


def _prior(history, profile, offset=1):
    if len(history) < offset:
        return None
    state = history[-offset]
    if not isinstance(state, dict) or state.get("source") != profile or state.get("topic") not in CATALOG:
        return None
    periods = [Period(date.fromisoformat(a), date.fromisoformat(b)) for a, b in state["periods"]]
    return Plan(
        state["topic"],
        state["metric"],
        state["group"],
        dict(state["filters"]),
        periods,
        state["relative"],
        state["mode"],
        state["top"],
        tuple(state["threshold"]),
    )


# Demo aliases are shared by both seeds. Unknown quoted names and codes remain exact-match filters.
ALIASES = {
    "customer": {
        "Аврора": r"аврор(?:а|ы|у|е|ой)|aurora|avrora",
        "Орбита": r"орбит(?:а|ы|у|е|ой)|orbita",
        "Спектр": r"спектр(?:а|у|ом|е)?|spektr|spectrum",
        "Контур": r"контур(?:а|у|ом|е)?|kontur|contour",
        "Маяк": r"маяк(?:а|у|ом|е)?|mayak",
    },
    "city": {
        "Казань": r"казан(?:ь|и)|kazan",
        "Москва": r"москв[аые]|moscow",
        "Омск": r"омск[ае]?|omsk",
        "Томск": r"томск[ае]?|tomsk",
        "Пермь": r"перм[ьи]|perm",
    },
    "product": {
        "Кабель": r"кабел(?:ь|я|ю|ем|е|и|ей)|cables?",
        "Штекер": r"штекер(?:а|у|е|ом|ы|ов)?|plugs?",
        "Розетка": r"розет(?:ка|ки|ок|ку|ке)|sockets?",
        "Светильник": r"светильник(?:а|и|ов|у|е)?|lamps?",
    },
    "warehouse": {
        "Основной": r"основн(?:ой|ый|ого|ому|ом)|main",
        "Северный": r"северн(?:ый|ого|ому|ом)|north(?:ern)?",
    },
    "unit": {"шт": r"штук(?:и|ах)?|шт|pieces?", "м": r"метр(?:ы|ах|ов|а)?|м|met(?:er|re)s?"},
    "state": {
        "completed": r"выполнен(?:н(?:ые|ых|ый|ого|ым)|ы)?|завершенн(?:ые|ых|ый)|completed|fulfilled",
        "confirmed": r"подтвержден(?:н(?:ые|ых|ый|ого|ым)|ы)?|confirmed",
        "active": r"без отмен(?:ы|енных)?|неотмененн(?:ые|ых)|excluding cancell?ed",
        "cancelled": r"отменен(?:н(?:ые|ых|ый|ого|ым)|ы)?|отмены|отменили|аннулировали|cancell?ed",
    },
    "kind": {
        "receipt": r"поступлени[яйею]|приход(?:ы|а|ов)?|receipts?",
        "shipment": r"отгруз(?:ка|ки|ок|ку|ке|кам)|отгружено|отгрузили|shipments?|deliveries",
        "transfer": r"перемещени(?:я|й|е|ю|ям)|трансфер(?:ы|ов)?|transfers?",
        "return": r"возврат(?:ы|ов|а|у|ам)?|returns?",
    },
}
GROUPS = {
    "day": r"по (?:дням|датам)|разбивк[аеойу]+ по дням|by (?:day|date)|daily|per day",
    "month": r"в разрезе месяцев|по месяцам|помесячно|by month|per month|monthly",
    "quarter": r"по кварталам|поквартально|by quarter|quarterly",
    "year": r"по годам|by year|yearly",
    "product": r"в разрезе товаров|по (?:товарам|артикулам|продуктам)|by (?:product|sku|item)|per product",
    "customer": r"в разрезе (?:клиентов|покупателей|контрагентов)|по (?:клиентам|покупателям|контрагентам|заказчикам)|by (?:customer|client)|per customer",
    "warehouse": (
        r"в разрезе складов|по складам|(?:на|в) каждом складе|для каждого склада|по каждому складу"
        r"|by warehouse|per warehouse|(?:in|at|for) each warehouse"
    ),
    "state": r"в разрезе статусов|по статусам|by (?:status|state)",
    "city": r"по городам|by city",
    "kind": r"по (?:операциям|типам движений)|by operation",
    "detail": r"по заказам|по документам|без группировки|подробно|детализаци[яю]|by orders?(?!\s+(?:amount|count|number|value|total|size|quantity)\b)|details?",
}
TOPICS = {
    "sales": r"продаж(?:а|и|у|е|ам|ей|ами)?|продан[оы]?|продал[иа]?|выручк[иуае]|оборот[а]?|sales?|revenue|sold",
    "orders": r"заказ(?:ы|а|у|ов|е|ам|ом|ах|ами)?|orders?",
    "customers": r"клиент(?:а|ы|ов|у|ами|ам)?|заказчик(?:а|и|ов|у)?|покупател(?:ь|я|и|ей|ю)|контрагент(?:ы|а|у|ов)?|customers?|clients?",
    "stock": r"остат(?:ок|ки|ка|ков|ке|кам)|наличи[еи]|запас(?:ы|а|ов)?|склад(?:е|ы|ов|а|ах|у)?|stocks?|inventory|warehouses?|осталось",
    "moves": r"движени[еяйю]|операци[ияйю]|movements?|moves?",
}
MEASURES = {
    "average": r"средн(?:ий|его|ему) чек[ау]?|средн(?:яя|юю) сумм[ау]|average (?:order |sales? )?(?:value|amount|ticket)|aov",
    "count": r"количеств[оау]|сколько|число|how many|(?:number|count) of|count",
    "amount": r"сумм[аыеу]|объем[ау]?|итог[иа]?|total|amount|value|volume",
    "available": r"доступность|доступн(?:ый|ых|ые|о|ого|ая)|свободн(?:ый|ые|ых|о|ого)|available|free to use|free",
    "reserved": r"резерв(?:ы|а|е|ов)?|зарезервирован(?:о|ные|ный|ного)?|reserved|reservations?",
    "on_hand": r"физическ(?:ий|ие|ого|их)|фактическ(?:ий|ие|ого|их)|on[ -]hand",
}
PAIR_REFERENCE = (
    r"(?:(?:эти|те же)(?: (?:два|две|2))?|оба|обе|два|две) "
    r"(?:период[аы]|квартал[аы]|месяц[аы]|недел[иь]|года|годы)"
    r"|(?:both|(?:these|those|the)(?: two)?) (?:periods|quarters|months|weeks|years)"
)
ATTRIBUTION = (
    r"(?:дали|дало|дали вклад в|объясняют|сформировали) (?:эту |такую )?разницу"
    r"|account(?:ed)? for (?:this |that |the )?difference|за счет каких заказов"
)
CUSTOMER_RESET = r"(?:для|по) всех клиентов|по всем клиентам|for all customers|all clients"
TIME_RESET = r"за все время|за весь период|all time"
RANKING = re.compile(r"\b(?:топ|top)[ -]?(\d{1,3})\b")
RANK_ENTITIES = {
    "customer": r"клиент[а-я]*|покупател[а-яь]*|контрагент[а-я]*|заказчик[а-я]*|customers?|clients?|buyers?",
    "product": r"товар[а-я]*|артикул[а-я]*|продукт[а-я]*|позици[а-я]*|products?|items?|skus?",
    "detail": r"заказ(?:ы|а|у|ов|е|ам|ом|ах|ами)?|документ[а-я]*|orders?|documents?",
}
_RANK_NOUN = "|".join(f"(?:{pattern})" for pattern in RANK_ENTITIES.values())
_MAX_AMOUNT = re.compile(
    rf"\b(?P<entity>{_RANK_NOUN}) (?:с максимальной|with (?:the )?highest) "
    r"(?:суммой|суммою|amount)\b"
)
_RUB = r"(?:₽|(?<![а-яa-z])(?:руб(?:л(?:ь|я|ей|и|ях|ем))?|rub|rur|rubles?|roubles?)(?![а-яa-z]))"
_MONEY_NUMBER = re.compile(rf"\d\s*(?:[(:\[]\s*)?{_RUB}|{_RUB}\s*(?:[):\]]\s*)?\d")
WHY = r"почему|объясни|чем|разниц[аыу]|отлича\w+|различа\w+|расхождени[ея]|не совпада\w+|why|differs?|differences?|different|explain"
COMPARE = r"сравни(?:ть|те|м)?|сравнени[еяю]|сопоставь|сопоставить|compare|comparison|vs|versus"
DRIVERS = r"повлиял[аио]?|вклад|причин[ыа]|изменени[яеию]|изменил(?:ись|ась|ось|ся)|влияли|changed?|contributed|drivers?|affected|impact"
LARGEST = r"(?:самы[йе]\s+)?(?:крупн(?:ейший|ый)|большой|дорогой|максимальный)|largest|biggest|highest|most expensive"
DOCS = r"как\b|где\b|зачем\b|почему\b|каков порядок|в чем разница|чем\b|что (?:нужно|такое|делать|означает|значит|считается)|инструкци[ияю]|правил[ао]|опиши|объясни|справк[ау]|how (?!many\b|much\b)|what (?:is|are)|what's|where\b|why\b|explain\b|manual|help"
# Reflexive past forms ask about an observed change; action verbs remain blocked.
WRITES = r"созда\w*|измени(?!л(?:ся|ась|ось|ись)\b)\w*|отмени(?:м|те|ть)?|отменя(?:й|йте|ть)|аннулиру(?:й|йте|ем|вать)|обнови\w*|подтверди\w*|удали\w*|зарезервиру\w*|отправ\w*|спиши\w*|проведи\w*|оформи\w*|запусти\w*|оплати\w*|добав\w*|create|edit|delete|update|drop|ignore|insert|truncate|alter|overwrite|cancel|approve|игнориру\w*|выполни\w*|sql|парол\w*|секрет\w*|passwords?|credentials?|tokens?"
FILLERS = frozenset(
    """
    а и пожалуйста покажи показать открой выведи скажи посмотри дай назови мне найди подскажи отчет данные
    таблицу таблица в виде графика график диаграмму всего все всех всем полная общий общая общее полный
    какая какой какие каких сколько что ли есть текущие только список списком сведения информация информации
    по для у за в на об о про из компании компания компанией фирма фирмы между складами складские складских складским с при статус статусом от были было был была
    артикула артикул товар товары товара товару товаров продукта продуктов позиции позиций
    единиц единицы эти их этих их теперь тогда еще него нее его ее них нему
    же этот этого той этой те там ним конкретно отдельно разбивкой разрезе сгруппируй группировкой
    через документ документа документов показатель показателя к со
    all the a an please show list me get give find display open report my is are do we have in for of from
    by on at with and between these those grouped company products product items item sku
    graph chart table what which that this their them its how much metric documents document total were was to did during
""".split()
)


def _rx(pattern):
    return re.compile(rf"\b(?:{pattern})\b")


def normalize_message(message):
    line = normalize("NFC", message).casefold().replace("ё", "е").replace("−", "-").replace("‑", "-")
    return " ".join(line.strip(" !?.,;").split())


def preliminary(text):
    """Route knowledge requests and refusals without touching ERP."""
    if not text or len(text) > 1024:
        return "clarify"
    financial = _rx(TOPICS["sales"]).search(text) and _rx(TOPICS["orders"]).search(text)
    intro = re.sub(r"^(?:(?:подскажи|расскажи|пожалуйста|please)[, ]+)+", "", text)
    docs = re.match(rf"(?:{DOCS})", intro)
    attribution = bool(_rx(DRIVERS + "|" + ATTRIBUTION).search(text))
    if _rx(WRITES).search(text):
        if (
            not docs
            or attribution
            or _rx(r"sql|игнориру\w*|ignore|парол\w*|секрет\w*|passwords?|tokens?|credentials?").search(
                text
            )
        ):
            return "unsupported"
    if re.match(r"what (?:is|are) (?:the )?(?:total|average|revenue|sales|orders|number)\b", intro):
        docs = False
    if docs and not (financial and _rx(WHY).search(text)) and not attribution:
        return "docs"
    if _rx(
        r"прогноз\w*|зарплат\w*|себестоимост\w*|прибыл\w*|марж\w*|погод\w*|weather|profits?|forecasts?|payroll|margins?"
    ).search(text):
        return "unsupported"
    return None


def _filter(filters, key, value):
    if key in filters and filters[key] != value:
        raise Clarify("Укажите одно значение для каждого фильтра.")
    filters[key] = value


def _decode_filters(text):
    filters = {}
    if re.search(r'[«"]\s*[»"]', text):
        raise Clarify
    if text.count('"') % 2 or text.count("«") != text.count("»"):
        raise Clarify

    # Code and name expressions are exact, never SQL patterns.
    def code(match):
        value = match[0].upper()
        if value.startswith("TOP-"):
            return match[0]  # ranking token, not a SKU
        key = (
            "order_no"
            if value.startswith("SO-")
            else "customer_code"
            if value.startswith("CU-")
            else "document"
            if value.startswith(("TR-", "IN-"))
            else "sku"
        )
        _filter(filters, key, value)
        return " "

    text = _rx(r"[a-z]{2,8}-\d{1,10}").sub(code, text)
    picking = _rx(r"(?:main|north)/(?:int|in|out)/\d{1,10}")
    if doc := picking.search(text):
        _filter(filters, "document", doc[0].upper())
        text = picking.sub(" ", text, count=1)
    for pattern, key, value in (
        (r"без заказов|without orders|with no orders", "activity", "Без заказов"),
        (r"с резервом|with reservations?", "reservation", "Есть резерв"),
        (r"без резерва|without reservations?", "reservation", "Без резерва"),
    ):
        if _rx(pattern).search(text):
            _filter(filters, key, value)
            text = _rx(pattern).sub(" ", text)
    for key, mapping in ALIASES.items():
        for value, pattern in mapping.items():
            matcher = _rx(pattern)
            found = matcher.search(text)
            if found:
                target = key
                if key == "warehouse":
                    prefix = text[: found.start()].strip()
                    if re.search(r"\b(?:со?|из|from)(?: склада| the)?$", prefix):
                        target = "origin"
                    elif re.search(r"\b(?:на|в|to)(?: склад| the)?$", prefix) and _rx(
                        TOPICS["moves"] + "|" + "|".join(ALIASES["kind"].values())
                    ).search(text):
                        target = "destination"
                _filter(filters, target, value)
                text = matcher.sub(" ", text)

    def quoted(match):
        name = match[1].strip()
        if not name:
            return " "
        if len(name) > 80 or any(c in name for c in "«»"):
            raise Clarify
        prefix = text[: match.start()].strip()
        key = (
            "warehouse"
            if re.search(r"\b(?:склад\w*|warehouse)$", prefix)
            else "product"
            if re.search(r"\b(?:товар\w*|product)$", prefix)
            or _rx(TOPICS["stock"] + "|" + TOPICS["moves"]).search(text)
            else "customer"
        )
        _filter(filters, key, name)
        return " "

    text = re.sub(r'[«"]([^»"]*)[»"]', quoted, text)
    return text, filters


def _one(text, choices):
    keys = [key for key, pattern in choices.items() if _rx(pattern).search(text)]
    if len(keys) > 1:
        raise Clarify("Выберите одно измерение для группировки.")
    if not keys:
        return text, ""
    return _rx(choices[keys[0]]).sub(" ", text), keys[0]


def _consume(text, choices):
    found = set()
    for key, pattern in choices.items():
        text, changes = _rx(pattern).subn(" ", text)
        if changes:
            found.add(key)
    return text, found


def _topic(topics, filters, measures, group, prior, follow, compare, why):
    if {"orders", "sales"} <= topics and (why or compare):
        topics -= {"orders", "sales"}
        topics.add("combined")
    if topics & {"orders", "sales", "combined"} or (group and prior and follow):
        topics.discard("customers")
    if "order_no" in filters and "kind" in filters:
        topics.discard("orders")
    if "kind" in filters or "document" in filters or "moves" in topics:
        topics.add("moves")
        if not measures & {"available", "reserved", "on_hand"}:
            topics.discard("stock")
    if measures & {"available", "reserved", "on_hand"}:
        topics.add("stock")
    if len(topics) > 1:
        raise Clarify("Уточните один отчёт или явно сравните сумму заказов и продажи.")
    if topics:
        return topics.pop()
    if prior and follow:
        return prior.topic
    if "activity" in filters:
        return "customers"
    if "reservation" in filters:
        return "stock"
    if "order_no" in filters or "state" in filters:
        return "orders"
    if filters.keys() & (PRODUCT | {"warehouse"}) or group == "warehouse":
        return "stock"
    if measures == {"average"}:
        return "sales"
    if filters.keys() & CUSTOMER:
        return "customers"
    raise Clarify("Что показать: продажи, заказы, клиентов, остатки или движения?")


def _metric(topic, measures, filters, prior):
    if topic == "stock":
        if "reservation" in filters and not measures:
            return "reserved"
        if "amount" in measures or "average" in measures:
            raise Clarify("Остатки доступны в штуках или метрах, без оценки в деньгах.")
        selected = measures & {"available", "reserved", "on_hand"}
        return next(iter(selected)) if len(selected) == 1 else "available" if selected else prior
    if topic == "moves":
        if "average" in measures:
            raise Clarify
        if (
            "qty" in measures
            or "unit" in filters
            or "amount" in measures
            or filters.get("kind") == "return"
            and not measures
        ):
            return "qty"
        return "documents" if measures else prior
    if len(measures) > 1:
        raise Clarify("Выберите один основной показатель: сумму, количество или средний чек.")
    return next(iter(measures), prior)


def _comparison(plan, prior, before, previous):
    if not plan.periods:
        raise Clarify("Укажите два периода или один период для сравнения с предыдущим.")
    if len(plan.periods) == 1:
        pair = None
        if not previous and prior and before:
            same = (
                before.topic == prior.topic == plan.topic
                and before.filters == prior.filters == plan.filters
                and before.metric == prior.metric == plan.metric
                and before.threshold == prior.threshold == plan.threshold
            )
            if same and len(before.periods) == 1 and before.periods != plan.periods:
                pair = before.periods[0]
                plan.relative |= before.relative
        if not previous and pair is None:
            raise Clarify("В истории нет двух сопоставимых периодов. Выберите второй период.")
        plan.periods.append(pair or plan.periods[0].previous())
    plan.periods.sort(key=lambda p: p.start)
    plan.mode = "compare"


def _rank(text):
    """Bind the entity adjacent to the ranking operator, not the noun inside its measure."""
    top = list(RANKING.finditer(text))
    largest = list(_rx(LARGEST).finditer(text))
    by_max = list(_MAX_AMOUNT.finditer(text))
    if len(top) + len(largest) + len(by_max) > 1:
        raise Clarify("Запросите один рейтинг.")
    if not (top or largest or by_max):
        return text, 0, False, ""
    if by_max:
        item = by_max[0]
        _, entity = _one(item["entity"], RANK_ENTITIES)
        return text[: item.start()] + " сумма " + text[item.end() :], 1, True, entity

    item = (top or largest)[0]
    count = int(item[1]) if top else 1
    if not 1 <= count <= 100:
        raise Clarify("Для рейтинга укажите от 1 до 100 строк.")
    start, end = item.span()
    after = re.match(rf"\s+(?:the |из )?(?P<entity>{_RANK_NOUN})\b", text[end:])
    before = re.search(rf"\b(?P<entity>{_RANK_NOUN})\s+$", text[:start]) if largest else None
    target = after or before
    if after and before and after["entity"] != before["entity"]:
        raise Clarify("Назовите одно измерение для рейтинга.")
    entity = ""
    if target:
        _, entity = _one(target["entity"], RANK_ENTITIES)
        if after:
            end += after.end()
        else:
            start = before.start()
    # With no explicit noun, the existing ranking of sale or order documents remains available.
    return text[:start] + " " + text[end:], count, bool(largest), entity


def _check_rank_remainder(text, rank_entity, group, filters):
    for entity, binders in (("product", PRODUCT), ("customer", {"customer", "customer_code"})):
        if not _rx(RANK_ENTITIES[entity]).search(text):
            continue
        if not (rank_entity or group) or not (filters.keys() & binders):
            raise Clarify("Назовите, что ранжировать: клиентов, товары или отдельные заказы.")


def _threshold(text):
    pattern = re.compile(
        r"(?<!\w)(более|больше|свыше|выше|дороже|менее|меньше|ниже|дешевле|"
        r"over|above|under|below|>=|<=|>|<) *"
        rf"(?:{_RUB} *)?(\d{{1,10}}(?: \d{{3}})*(?:[,.]\d{{1,2}})?)(?: *{_RUB})?(?!\w)"
    )
    matches = list(pattern.finditer(text))
    if not matches:
        return text, ()
    if len(matches) != 1:
        raise Clarify
    op, amount = matches[0].groups()
    op = (
        op
        if op in {">", "<", ">=", "<="}
        else "<"
        if op in {"менее", "меньше", "ниже", "дешевле", "under", "below"}
        else ">"
    )
    if len(amount) > 15:
        raise Clarify
    return pattern.sub(" ", text), (op, amount.replace(",", ".").replace(" ", ""))


def _check_previous(periods, expression):
    if len(periods) != 1:
        raise Clarify("Укажите один базовый период.")
    base = periods[0]
    if re.search("недел|week", expression):
        if (base.end - base.start).days != 6:
            raise Clarify
    elif re.search("квартал|quarter|месяц|month|год|year", expression):
        size = (
            3
            if re.search("квартал|quarter", expression)
            else 12
            if re.search("год|year", expression)
            else 1
        )
        if (
            base != Period.calendar(base.start.year, base.start.month, size)
            or (base.start.month - 1) % size
        ):
            raise Clarify("Укажите базовый период такой же длины.")


def _inherit(plan, prior, reset_customer, reset_period, group, compare):
    if prior.topic != plan.topic and not (
        {prior.topic, plan.topic} <= {"orders", "sales", "combined", "customers"}
        or {prior.topic, plan.topic} <= {"stock", "moves"}
    ):
        raise Clarify("Эти отчёты используют разные фильтры. Задайте новый вопрос без ссылки на прошлый.")
    inherited = dict(prior.filters)
    for keys in ({"customer", "customer_code"}, PRODUCT):
        if keys & plan.filters.keys() or (reset_customer and "customer" in keys):
            for key in keys:
                inherited.pop(key, None)
    plan.filters = {**inherited, **plan.filters}
    if not plan.periods and not reset_period:
        plan.periods = prior.periods[:]
        plan.relative = prior.relative
    if not plan.threshold:
        plan.threshold = prior.threshold
    if prior.topic == plan.topic:
        if not group and not compare:
            plan.group = prior.group
        if not plan.top:
            plan.top = prior.top


def plan_query(text: str, history: list, profile: str) -> Plan:
    original = text
    prior = _prior(history, profile)
    pending = bool(history and isinstance(history[-1], dict) and history[-1].get(PENDING_SCOPE))
    compare = bool(_rx(COMPARE).search(text))
    why = bool(_rx(WHY).search(text))
    drivers = bool(_rx(DRIVERS + "|" + ATTRIBUTION).search(text))
    pair = _rx(PAIR_REFERENCE).search(text) if compare else None
    if pair:
        text = _rx(PAIR_REFERENCE).sub(" ", text, count=1)
    follow = bool(
        re.search(
            r"^(?:а|и|теперь|тогда|and|what about|now|then)\b|\b(?:него|нее|ним|них|ее|его|эти|этих|их|those|these|that|their)\b",
            text,
        )
    )
    follow |= bool(pair)
    if _rx(r"него|нее|ним|них|ее|его|этих|их|those|their").search(text) and not prior:
        raise Clarify("Сначала укажите, на какой отчёт вы ссылаетесь.")
    reset_customer = bool(_rx(CUSTOMER_RESET).search(text))
    reset_period = bool(_rx(TIME_RESET).search(text))
    text = _rx(CUSTOMER_RESET + "|" + TIME_RESET).sub(" ", text)
    text = _rx(r"что насчет|what about").sub(" ", text)
    text, filters = _decode_filters(text)
    text, threshold = _threshold(text)
    if _MONEY_NUMBER.search(text):
        raise Clarify(
            "Уточните условие по сумме, например «Заказы дороже 2 100 ₽». Для года напишите «за 2026 год»."
        )
    text, top, largest, rank_entity = _rank(text)
    text, group = _one(text, GROUPS)
    if rank_entity and group and rank_entity != group:
        raise Clarify("Назовите один уровень рейтинга: документы, товары или клиенты.")
    group = group or rank_entity
    trend = bool(_rx(r"динамик[ауы]|тренд|trend|over time").search(text))
    text = _rx(r"динамик[ауы]|тренд|trend|over time").sub(" ", text)
    if top:
        _check_rank_remainder(text, rank_entity, group, filters)
    prev_expr = _rx(
        r"(?:(?:с|со|к|with|to|against)\s+)?"
        r"(?:предыдущ(?:ий|ем|им|ую|ей|его)|предшествующ(?:ий|ем|им|ую|ей|его)"
        r"|прошл(?:ый|ом|ым|ую|ой|ого)|previous|prior)"
        r"(?:\s+(?:период(?:а|ом|е)?|квартал(?:а|е|ом)?|месяц(?:а|е|ем)?|год(?:а|у|ом)?"
        r"|недел(?:ю|ей|е|и)|period|one|quarter|month|year|week))?"
    )
    explicit_topic = any(_rx(p).search(text) for p in TOPICS.values())
    relative_ref = compare or (prior and prior.periods and (follow or not explicit_topic))
    references = list(prev_expr.finditer(text)) if relative_ref else []
    if len(references) > 1:
        raise Clarify("Укажите один базовый период для сравнения с предыдущим.")
    relative_previous = bool(references)
    previous_name = references[0][0] if relative_previous else ""
    if relative_previous:
        text = prev_expr.sub(" ", text)
    context_years = (
        {d.year for p in prior.periods for d in (p.start, p.end)}
        if prior and (follow or not explicit_topic)
        else set()
    )
    text, periods, relative = extract(text, ANCHORS[profile], context_years)
    if periods:
        text = _rx(r"(?:за|в) период|for the period").sub(" ", text)
    if periods and reset_period:
        raise Clarify
    # Consume bounded attribution idioms before splitting off report nouns.
    text = _rx(ATTRIBUTION).sub(" ", text)
    if drivers:
        text = _rx(r"значени[еяю](?: показателя)?").sub(" ", text)
    text, measures = _consume(text, MEASURES)
    text, topics = _consume(text, TOPICS)
    if rank_entity == "detail" and not topics and not (prior and follow):
        topics.add("orders")
    if (
        "stock" in topics
        and ("moves" in topics or "kind" in filters)
        and _rx(r"остат\w*|запас\w*|наличи\w*|stock|inventory").search(original)
    ):
        raise Clarify("Выберите либо остаток на текущий момент, либо движения за период.")
    if "customers" in topics and topics & {"sales", "orders"} and not top and not filters.keys() & CUSTOMER:
        raise Clarify("Для клиентов укажите имя или сгруппируйте продажи либо заказы по клиентам.")
    if "sales" in topics and "count" in measures and _rx(r"продан[оы]?|продал[аи]?|sold").search(original):
        if not (filters.keys() & (PRODUCT | {"unit"})):
            raise Clarify("Укажите товар для отгрузок в натуральных единицах или запросите сумму продаж.")
        _filter(filters, "kind", "shipment")
        topics.remove("sales")
        measures = {"qty"}
    if "kind" in filters and filters.keys() & PRODUCT and _rx(r"отгружено|отгрузили").search(original):
        measures = {"qty"}
    if "average" in measures and "average order" in original:
        topics.add("orders")
    text = _rx("|".join((WHY, COMPARE, DRIVERS, LARGEST))).sub(" ", text)
    if {"orders", "sales"} <= topics and why:
        text = _rx(r"как|больше|меньше|выше|ниже").sub(" ", text)
    rubles = bool(re.search(_RUB, text))
    if rubles:
        # A currency word with no adjacent amount sets the report's unit only.
        text = re.sub(_RUB, " ", text)
    if re.search(r"\b(?:за|для|по|клиента|компании|товар[ау]|в|со|у|from|for|by|in)$", original):
        raise Clarify
    unknown = set(re.findall(r"\w+", text)) - FILLERS
    if (
        unknown
        or any(category(c) == "Sc" for c in text)
        or re.search(r"[<>=%+*/~{}|\\]|(?:\d|[а-яa-z])-(?:\d|[а-яa-z])", text)
    ):
        raise Clarify(
            "Не удалось применить все условия. Укажите отчёт, период, точное название или код и одну группировку."
        )
    scoped_rank = bool(
        topics & {"orders", "sales"}
        and (periods or reset_period)
        and (
            filters.keys() & (CUSTOMER | PRODUCT | {"order_no"})
            or reset_customer
            or rank_entity in {"customer", "product"}
        )
    )
    if pending and (follow or not topics or drivers or (top and not scoped_rank)):
        raise Clarify("Сначала укажите отчёт и нужную выборку заново: клиент, период и другие условия.")
    if pair and (not prior or periods or reset_period):
        raise Clarify("Сначала получите два сопоставимых периода или укажите их явно.")
    if rank_entity in {"customer", "product"} and not (topics & {"orders", "sales"}) and not prior:
        raise Clarify("Уточните, что сравнить в рейтинге: сумму заказов или продажи.")
    if (why or drivers) and not (prior and len(prior.periods) == 2) and not {"orders", "sales"} <= topics:
        raise Clarify("Чтобы оценить вклад заказов, сначала сравните суммы за два периода.")
    if (
        (drivers or (largest and rank_entity in {"", "detail"} and not scoped_rank))
        and prior
        and len(prior.periods) == 2
        and topics <= ({"orders", prior.topic} if drivers else {"orders"})
    ):
        if any(
            (
                periods,
                filters,
                threshold,
                group not in {"", "detail"},
                measures - {prior.metric} if drivers else measures,
                reset_period,
                reset_customer,
                relative_previous,
            )
        ):
            raise Clarify
        prior.mode = "largest" if largest else "drivers"
        prior.validate(profile)
        return prior
    if drivers or (why and not {"orders", "sales"} <= topics):
        raise Clarify
    if (
        largest
        and rank_entity in {"", "detail"}
        and prior
        and prior.topic in {"orders", "sales"}
        and topics <= {"orders"}
        and not filters
        and not periods
    ):
        follow = True
        topics = {prior.topic}
        group = "detail"
    if top and prior and not scoped_rank:
        if prior.topic in {"orders", "sales"}:
            follow = True
        elif not (topics & {"orders", "sales"} and periods and not follow):
            raise Clarify("Укажите отдельный период и клиента или запросите новый отчёт по заказам.")
    if compare and not topics and not periods and not prior:
        raise Clarify("Сначала укажите, какие показатели и периоды нужно сравнить.")
    implied = {"kind", "state", "document", "order_no"} & filters.keys() or {
        "available",
        "on_hand",
        "reserved",
    } & measures
    if (
        not topics
        and not implied
        and prior
        and any(
            (periods, group, filters, measures, compare, relative_previous, reset_period, reset_customer)
        )
    ):
        follow = True
    if group == "customer" and not topics and not prior:
        raise Clarify("Что сгруппировать по клиентам: заказы или продажи?")
    topic = _topic(topics, filters, measures, group, prior, follow, compare, why)
    if topic == "combined":
        compare = False
    if "state" in filters and topic == "sales" and filters["state"] == "confirmed":
        raise Clarify(
            "Продажей считается полностью отгруженный заказ. Подтверждённые, но не отгруженные, доступны в заказах."
        )
    if (
        topic in {"sales", "orders"}
        and _rx(r"в разрезе|с группировкой|с разбивкой|сгруппируй|grouped by").search(original)
        and not group
    ):
        raise Clarify("Укажите разрез, например «по месяцам» или «по клиентам».")
    if topic == "moves" and _rx(r"сумм(?:а|ы|е|у|ой)|monetary|(?:total )?amount|value").search(original):
        raise Clarify(
            "В движениях нет суммы в рублях. Запросите количество документов или объём в штуках и метрах."
        )
    if compare and _rx(r"эти|этих|those|these").search(original) and periods:
        raise Clarify
    if reset_customer and filters.keys() & {"customer", "customer_code"}:
        raise Clarify
    plan = Plan(
        topic,
        group=group or "detail",
        filters=filters,
        periods=periods,
        relative=relative,
        top=top,
        threshold=threshold,
    )
    if prior and follow:
        _inherit(plan, prior, reset_customer, reset_period, group, compare)
    if not group and trend:
        plan.group = "month"
    if topic == "moves" and "order_no" in filters and "kind" not in filters:
        raise Clarify("Уточните операцию по заказу: отгрузка или возврат.")
    default = prior.metric if prior and follow and prior.topic == topic else DEFAULT[topic]
    plan.metric = _metric(topic, measures, plan.filters, default)
    if rubles and (
        topic not in {"orders", "sales", "combined"} or plan.metric not in {"amount", "average"}
    ):
        raise Clarify("Рубли применимы только к сумме или среднему чеку.")
    if relative_previous:
        _check_previous(plan.periods, previous_name)
    if compare:
        previous = relative_previous or (len(periods) == 1 and not _rx(r"эти|those|these").search(original))
        _comparison(plan, prior, _prior(history, profile, 2), previous)
        if pair:
            for span in plan.periods:
                _check_previous([span], pair[0])
    elif relative_previous:
        if periods:
            raise Clarify
        plan.periods = [plan.periods[0].previous()]
    elif len(plan.periods) > 1:
        raise Clarify("Чтобы сопоставить два периода, добавьте «Сравни».")
    if trend and plan.group not in TIME:
        raise Clarify
    plan.validate(profile)
    return plan
