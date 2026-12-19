"""Short verifiable observations derived solely from the visible typed report.

The model selects whole observations. It never writes a figure or an ERP link.
"""

from decimal import ROUND_HALF_UP, Decimal

from app.contracts import Result


def number(value):
    return format(value, ",").replace(",", " ").replace(".", ",")


def support(report: Result) -> list[str]:
    a = report.analysis
    if not a or report.status != "ok":
        return []
    items = []
    cols = report.columns
    rows = a.values
    if not rows:
        return []
    if report.route in ("sales", "orders") and cols[0] == "Заказ":
        eligible = [row for row in rows if isinstance(row[-1], int | float)]
        if len(eligible) > 1:
            biggest = max(eligible, key=lambda row: row[-1])
            total = sum(Decimal(str(row[-1])) for row in eligible)
            if total > 0:
                ratio = (Decimal(str(biggest[-1])) * 100 / total).quantize(
                    Decimal("0.1"), rounding=ROUND_HALF_UP
                )
                items.append(
                    f"На {biggest[0]} приходится {number(ratio)} % суммы в выборке "
                    f"({number(biggest[-1])} ₽ из {number(total)} ₽)."
                )
        if len(rows) > len(eligible):
            items.append(
                f"В выборке есть отменённые заказы: {len(rows) - len(eligible)}. "
                "Их номинал не увеличивает сумму или средний чек."
            )
    if report.route == "combined" and "Разница, ₽" in cols:
        col = cols.index("Разница, ₽")
        changing = [r for r in rows if r[col]]
        if changing:
            row = max(changing, key=lambda r: abs(r[col]))
            items.append(
                f"Ненулевой вклад в разницу дают {len(changing)} из {len(rows)} строк. "
                f"Пример: {row[0]}, {number(row[col])} ₽ ({row[-1].lower()})."
            )
        else:
            items.append("Все показанные заказы и продажи совпадают построчно, а не только по итогу.")
    if report.route == "compare" and "Вклад, ₽" in cols:
        row = max(rows, key=lambda r: abs(r[-1]))
        items.append(f"Вклад {row[0]} за {row[2]} в разницу периодов: {number(row[-1])} ₽.")
    elif report.route == "compare" and len(a.row_sources) == 2 and a.records:
        early, later = a.row_sources
        items.append(f"Записей в источнике за ранний период: {len(early)}, за поздний: {len(later)}.")
    if report.route == "stock" and "Склад" in cols and "Резерв" in cols:
        idx = cols.index("Резерв")
        if "Ед. изм." in cols:
            row = rows[0]
            unit = row[cols.index("Ед. изм.")]
            label = row[cols.index("Склад")]
            if "Товар" in cols:
                label += " · " + row[cols.index("Товар")]
            items.append(
                f"{label}: из {number(row[idx - 1])} {unit} вычитаем резерв "
                f"{number(row[idx])} {unit}. Доступно {number(row[idx + 1])} {unit} по данным среза."
            )
    if report.route == "customers" and "Заказов" in cols:
        row = max(rows, key=lambda r: r[cols.index("Заказов")])
        label = "Клиент" if "Клиент" in cols else "Город"
        if label in cols:
            items.append(
                f"{row[cols.index(label)]}: в справочнике учтено заказов всех статусов "
                f"{number(row[cols.index('Заказов')])}, в том числе возможные отмены."
            )
    if report.route == "moves" and "Документ" in cols:
        idx = cols.index("Документ")
        items.append(
            f"Строк в отчёте: {len(rows)}, уникальных номеров: {len({r[idx] for r in rows})}. "
            "Один документ может содержать несколько товаров."
        )
    if a.chart and report.route in ("orders", "sales", "stock") and len(a.chart.points) > 1:
        highest = max(a.chart.points, key=lambda p: p.value)
        if sum(p.value == highest.value for p in a.chart.points) == 1:
            items.append(f"Максимум на графике: {highest.label}, {number(highest.value)} {highest.unit}.")
    if a.definition:
        items.append(a.definition)
    return items
