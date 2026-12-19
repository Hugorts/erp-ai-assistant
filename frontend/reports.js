import {button, copy, el, eyebrow, fact, icon, modal, money, search, select, sourceName, timestamp, tool} from "./shared.js";
import {visual} from "./charts.js";
import {readDocument} from "./knowledge.js";

const paths = {"res.partner":"customers", "sale.order":"orders", "stock.quant":"stock", "stock.picking":"moves"};
const routes = {
  sales: "Продажи", orders: "Заказы", moves: "Перемещения", customers: "Клиенты", stock: "Остатки",
  compare: "Сравнение", combined: "Данные и правила", docs: "База знаний",
  clarify: "Нужно уточнение", unsupported: "Ограничение запроса",
};

function objectView(record) {
  const section = paths[record.model];
  const expected = "http://127.0.0.1:18069/odoo/erp-demo-" + section + "/" + record.id;
  const valid = section && Number.isSafeInteger(record.id) && record.id > 0 && record.url === expected;
  const row = el(valid ? "a" : "div", "record",
    el("div", "", el("b", "", record.name), el("small", "", record.model, " · ID ", record.id)));
  if (valid) {
    row.href = expected;
    row.target = "_blank";
    row.rel = "noopener noreferrer";
    row.title = "Открыть в Odoo в новой вкладке";
    row.append(icon("open"));
  }
  return row;
}

function objectList(records) {
  const panel = el("div", "record-list");
  const controls = el("div", "records", eyebrow("Записи Odoo · " + records.length));
  if (records.length > 6) {
    controls.append(search("Найти запись", query => {
      const current = records.filter(r =>
        (r.model + " " + r.id + " " + r.name).toLocaleLowerCase("ru").includes(query));
      panel.replaceChildren(...current.map(objectView));
      if (!current.length) panel.append(el("p", "muted", "Нет подходящих записей."));
    }));
  }
  panel.append(...records.map(objectView));
  controls.append(panel);
  return controls;
}

function quote(citation, compact = false) {
  const open = button(null, null, () => readDocument(citation.id, citation), "quote");
  open.append(el("b", "row", icon("docs"), citation.title), el("span", "", citation.heading));
  if (!compact) open.append(el("q", "verbatim", citation.quote));
  open.append(el("span", "link", "Открыть раздел · версия ", citation.version, icon("chevron")));
  return open;
}

const provider = data => data.generated ? "Пояснение: " + data.model : "Без генерации";

export function proof({question, data}) {
  const container = el("div", "proof", eyebrow(routes[data.route]), el("p", "original", question));
  const {analysis: a} = data;
  if (a) {
    container.append(el("div", "proof-block", eyebrow("Как считали"), el("p", "", a.definition),
      el("dl", "facts",
        fact("Источник", sourceName(data.source)), fact("Период", a.period || "Не задан"),
        fact("Фильтры", a.filters.join(" · ") || "Нет"),
        a.currency && fact("Валюта", a.currency), a.unit && fact("Единица", a.unit),
        fact("Выборка", a.truncated ? "Неполная" : "Строк: " + data.rows.length),
        fact("Получено", timestamp(a.retrieved_at)))));
  }
  if (data.citations.length) {
    container.append(el("div", "proof-block", eyebrow("Документы"), ...data.citations.map(c => quote(c, true))));
  }
  if (!a && !data.citations.length) {
    container.append(el("p", "muted", "В этом ответе нет отчёта или цитат."));
  }
  const processing = el("dl", "facts",
    fact("Ответ", provider(data)), fact("Время запроса", money(data.latency_ms) + " мс"));
  container.append(el("div", "proof-block", eyebrow("Обработка"), processing));
  if (a?.records.length && data.source === "odoo") {
    container.append(objectList(a.records));
  } else if (a && data.source === "postgres") {
    container.append(el("p", "muted", "В демонстрации PostgreSQL нет ссылок на карточки Odoo."));
  }
  return container;
}

// Text cells are quoted and neutralised before they reach a spreadsheet.
// Negative numbers stay numbers, not text, and sorting uses the API's raw types.
function cell(value) {
  if (typeof value === "number") return String(value).replace(".", ",");
  let text = String(value ?? "").replace(/[\r\n\t]/g, " ");
  if (/^[\p{C}\p{Z}]*[=+@\-＝＋－＠]/u.test(text)) text = "'" + text;
  return '"' + text.replaceAll('"', '""') + '"';
}

function csv(data, order) {
  const rows = [data.columns, ...order.map(i => data.analysis.values[i])];
  const file = new Blob(["\ufeff" + rows.map(row => row.map(cell).join(";")).join("\r\n") + "\r\n"],
    {type:"text/csv;charset=utf-8"});
  const link = el("a");
  link.href = URL.createObjectURL(file);
  link.download = "ERP-" + data.route + ".csv";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

function lineQuery(data, i) {
  const at = label => data.rows[i][data.columns.indexOf(label)];
  const period = at("Период");
  if (period && /^\d{4}-(?:Q[1-4]|\d\d(?:-\d\d)?)$/.test(period)) return "А за " + period + "?";
  if (at("Заказ") && data.route !== "moves") return "Заказ " + at("Заказ");
  if (at("Клиент") && ["orders","sales"].includes(data.route)) {
    const clients = data.analysis.refinements?.find(group => group.label === "Клиент");
    return clients?.options.find(([,label]) => label === at("Клиент"))?.[0] || null;
  }
  return null;
}

function detailsFor(data, index, follow) {
  const {body,dialog} = modal("Подробности строки");
  const values = data.rows[index];
  const records = data.analysis.row_sources[index].map(i => data.analysis.records[i]);
  body.append(el("h3", "", data.analysis.title),
    el("p", "muted", data.analysis.period), el("dl", "facts", ...data.columns.map((c,i) => fact(c, values[i]))));
  const question = follow && lineQuery(data, index);
  if (question) {
    body.append(button("Уточнить: " + question, "chat", () => { dialog.close(); follow(question); }, "link-action"));
  }
  if (records.length && data.source === "odoo") body.append(objectList(records));
}

const compareText = new Intl.Collator("ru", {numeric:true, sensitivity:"base"});
function tableFor(data, order, open) {
  const wrap = el("div", "table-wrap");
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", "Таблица: " + data.analysis.title);
  const table = el("table");
  const columns = el("tr");
  const body = el("tbody");
  table.append(el("caption", "sr", data.analysis.title), el("thead", "", columns), body);
  wrap.append(table);
  let current = null, direction = 1;
  const isNumeric = data.columns.map((_, j) => data.analysis.values.some(row => typeof row[j] === "number"));
  const draw = () => {
    body.replaceChildren();
    for (const index of order) {
      const cells = data.rows[index].map((value, j) => {
        const cell = el("td", isNumeric[j] ? "numeric" : "");
        cell.append(j ? value : button(value || "Подробнее", null, () => open(index), "cell-button"));
        return cell;
      });
      const more = tool("Подробности строки " + (index + 1), "chevron", () => open(index));
      const row = el("tr", "", ...cells, el("td", "", more));
      row.onclick = e => {
        if (!e.target.closest("button") && !window.getSelection()?.toString()) open(index);
      };
      body.append(row);
    }
  };
  data.columns.forEach((column, j) => {
    const numeric = isNumeric[j];
    const head = el("th", numeric ? "numeric" : "");
    head.scope = "col";
    const indicator = el("span", "sort", "↕");
    indicator.setAttribute("aria-hidden", true);
    const sort = button(column, null, () => {
      direction = current === j ? -direction : 1;
      current = j;
      order.sort((l,r) => {
        const a = data.analysis.values[l][j], b = data.analysis.values[r][j];
        if (a == null || b == null) return Number(a == null) - Number(b == null);
        const delta = typeof a === "number" && typeof b === "number" ? a-b : compareText.compare(a,b);
        return (delta * direction) || l-r;
      });
      columns.querySelectorAll("th").forEach(th => th.removeAttribute("aria-sort"));
      columns.querySelectorAll(".sort").forEach(s => { s.textContent = "↕"; });
      head.setAttribute("aria-sort", direction === 1 ? "ascending" : "descending");
      indicator.textContent = direction === 1 ? "↑" : "↓";
      draw();
    }, "head");
    sort.append(indicator);
    head.append(sort);
    columns.append(head);
  });
  columns.append(el("th", "sr", "Подробнее"));
  draw();
  return wrap;
}

function filtersFor(data, follow) {
  const filters = el("div", "row wrap filters");
  function ask(value, select) {
    select.selectedIndex = 0;
    if (value) follow(value);
  }
  function options(label, pairs) {
    const choice = select(label, [["",label], ...pairs], ask);
    choice.options[0].disabled = true;
    filters.append(choice);
  }
  for (const group of data.analysis.refinements || []) options(group.label, group.options);
  return filters.childElementCount ? filters : null;
}

function result(data, follow, expanded = false) {
  const a = data.analysis;
  const block = el("section", "analysis");
  const header = el("header", "report-head", el("h3", "", a.title));
  if (a.period || a.filters.length) header.append(el("div", "meta", [a.period, ...a.filters].filter(Boolean).join(" · ")));
  block.append(header);
  if (a.truncated || a.values.length !== data.rows.length) {
    block.append(el("p", "warning", "Выборка неполная. Уточните период или фильтр; график и экспорт недоступны."));
    return block;
  }
  if (a.kpis.length) {
    const items = el("dl", "kpi");
    for (const kpi of a.kpis) {
      items.append(el("div", "", el("dt", "", kpi.label), el("dd", "", money(kpi.value), " ", el("span", "", kpi.unit))));
    }
    block.append(items);
  }
  if (data.rows.length) {
    const order = data.rows.map((_,i) => i);
    const open = index => detailsFor(data, index, follow);
    const graphic = visual(data, (indexes, point) => {
      if (indexes.length === 1 && data.route !== "combined") return open(indexes[0]);
      const {body} = modal(point.label + " · " + money(point.value) + " " + point.unit, "wide");
      body.append(el("p", "muted", "Строк в расчёте: " + indexes.length),
        tableFor(data, indexes, open));
    });
    const matrix = tableFor(data, order, open);
    const controls = el("div", "report-actions");
    const views = el("div", "switch");
    const graph = button("График", a.chart?.kind === "bar" ? "compare" : "flow", () => choose(true));
    const grid = button("Таблица", "table", () => choose(false));
    const caption = el("span", "meta");
    function choose(bars) {
      if (graphic) graphic.hidden = !bars;
      matrix.hidden = bars;
      graph.setAttribute("aria-pressed", String(bars));
      grid.setAttribute("aria-pressed", String(!bars));
      caption.textContent = bars ? (a.chart.kind === "line" ? "Только интервалы с данными. Выберите точку для детализации." : "Выберите столбец для детализации.") :
        "Строк: " + order.length + ". Выберите строку для просмотра деталей.";
    }
    if (graphic) views.append(graph, grid);
    else views.append(el("span", "meta", "Строк: ", data.rows.length));
    const actions = el("div", "row");
    const exportCsv = button("CSV", "save", () => csv(data, order));
    exportCsv.title = "Выгрузить всю таблицу в CSV";
    actions.append(exportCsv);
    if (!expanded) {
      actions.append(tool("Развернуть отчёт", "expand", () => {
        const {body} = modal("Отчёт", "wide");
        body.append(result(data, null, true));
        if (graphic && graphic.hidden) {
          const tabs = body.querySelectorAll(".switch button");
          tabs[1]?.click();
        }
      }));
    }
    controls.append(views,actions);
    choose(Boolean(graphic));
    block.append(controls);
    if (graphic) block.append(graphic);
    block.append(matrix, el("footer", "report-foot", caption));
  }
  if (follow) {
    const filters = filtersFor(data, follow);
    if (filters) block.append(filters);
  }
  return block;
}

export function message(turn, showProof, follow) {
  const {question, data} = turn;
  const item = el("article", "turn measure");
  const prompt = el("div", "prompt", el("span", "", "Вы"), el("b", "verbatim", question));
  const trace = button("Источники", "source", () => showProof(turn));
  const reply = el("div", "reply-head",
    el("div", "row", el("span", "route", routes[data.route]), el("span", "meta", provider(data))),
    el("div", "row", trace, tool("Копировать ответ", "copy", () => {
      const a = data.analysis;
      const parts = [data.response, data.explanation, a?.definition, a?.period,
        a?.filters.join(", "), ...(data.citations.map(c => c.title + ", " + c.heading + ": " + c.quote))];
      copy(parts.filter(Boolean).join("\n\n"));
    })));
  const response = el("p", "response verbatim", data.response.replace(/(\d) (?=\d{3}\b|₽|%)/g, "$1\u00a0"));
  item.append(prompt, reply, response);
  if (data.notice) item.append(el("p", "warning", data.notice));
  if (data.analysis) item.append(result(data, follow));
  if (data.generated && data.explanation) {
    item.append(el("div", "explanation", eyebrow("Модель выбрала пояснение · " + data.model),
      el("p", "verbatim", data.explanation)));
  }
  if (data.citations.length) item.append(el("div", "quotes", ...data.citations.map(c => quote(c, data.response === c.quote))));
  if (follow && data.suggestions.length) {
    item.append(el("div", "row wrap suggestions",
      ...data.suggestions.map(text => button(text, null, () => follow(text), "chip"))));
  }
  return item;
}
