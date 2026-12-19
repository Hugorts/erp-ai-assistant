import {$, api, button, el, icon, modal, search, select, tell, tool} from "./shared.js";

const page = $("knowledge");
let generation = 0;
const pathFor = (id) => {
  if (!id || id === ".." || id === "." || /[/#?]/.test(id)) throw new Error("Неверный номер статьи.");
  return "knowledge/" + encodeURIComponent(id);
};

function metadata(doc) {
  const state = el("span", doc.indexed ? "positive" : "caution",
    doc.indexed ? "В индексе" : "Вне индекса");
  return el("div", "meta", doc.category, " · версия ", doc.version, " · ", doc.date, " · ", state);
}

export async function readDocument(id, citation = null, edit = false) {
  const {body, dialog, heading} = modal("Документ", "reader");
  body.textContent = "Открываю документ…";
  try {
    const doc = await api(pathFor(id));
    if (!dialog.open) return;
    heading.textContent = doc.title;
    dialog.setAttribute("aria-label", doc.title);
    body.replaceChildren(metadata(doc));
    const active = citation && doc.sections.find(s => String(s.id) === String(citation.section));
    if (citation && (!active || doc.id !== citation.id || doc.version !== citation.version)) {
      body.replaceChildren(el("p", "warning", "Этот раздел изменился. Повторите поиск."));
      return;
    }
    for (const section of doc.sections) {
      const row = el("section", "excerpt", el("h3", "", section.title));
      const paragraph = el("p", "verbatim");
      const at = section === active ? section.text.indexOf(citation.quote) : -1;
      if (at >= 0) {
        const finish = at + citation.quote.length;
        paragraph.append(section.text.slice(0, at), el("mark", "", citation.quote), section.text.slice(finish));
      } else {
        paragraph.textContent = section.text;
      }
      row.append(paragraph);
      body.append(row);
      if (section === active) {
        row.tabIndex = -1;
        row.classList.add("current");
      }
    }
    if (edit && doc.editable) {
      body.append(el("div", "row wrap",
        button("Редактировать", "edit", () => manage("edit", doc, dialog)),
        button("Удалить", "trash", () => manage("delete", doc, dialog), "danger"),
      ));
    }
    const selected = body.querySelector(".current");
    if (selected) {
      selected.focus({preventScroll: true});
      body.scrollTop = selected.offsetTop - 48;
    }
  } catch (error) {
    body.replaceChildren(el("p", "warning", error.message),
      button("Повторить", "refresh", () => { dialog.close(); readDocument(id, citation, edit); }));
  }
}

function field(title, tag, value, maxLength) {
  const node = el(tag);
  node.required = true;
  node.value = value || "";
  node.maxLength = maxLength;
  node.autocomplete = "off";
  return el("label", "field", title, node);
}

function manage(action, doc, reader) {
  const labels = {
    add: ["Добавить документ", "Добавить"], edit: ["Редактировать документ", "Сохранить"],
    reindex: ["Обновить поисковый индекс?", "Обновить"], delete: ["Удалить документ?", "Удалить"],
  };
  const [title, confirm] = labels[action];
  const {dialog, body, close} = modal(title);
  const form = el("form", "stack");
  form.autocomplete = "off";
  const name = field("Название", "input", doc?.title, 100);
  const category = field("Категория", "input", doc?.category, 48);
  const text = field("Содержание · до 5 000 символов", "textarea", doc?.text, 5000);
  text.lastChild.rows = 7;
  if (action === "delete") {
    form.append(el("p", "", "Статья «" + doc.title + "» исчезнет из базы и поиска. Восстановить её из интерфейса нельзя."));
  } else if (action === "reindex") {
    form.append(el("p", "", "Поиск будет пересобран по текущим версиям статей."));
  } else {
    form.append(el("p", "muted", "Только разрешённые демонстрационные материалы. Обычный текст без ссылок, разметки и личных данных. Видят все читатели этой базы."),
      name, category, text);
  }
  const owner = field("Код владельца", "input", "", 128);
  const secret = owner.lastChild;
  secret.type = "password";
  secret.autocomplete = "off";
  secret.spellcheck = false;
  const error = el("p", "warning");
  error.hidden = true;
  error.setAttribute("role", "alert");
  const save = el("button", action === "delete" ? "danger" : "primary", confirm);
  save.type = "submit";
  const cancel = button("Отмена", null, () => dialog.close());
  form.append(owner, error, el("div", "row", save, cancel));
  body.append(form);
  form.querySelector("input").focus();
  dialog.addEventListener("close", () => { secret.value = ""; });
  dialog.addEventListener("cancel", e => { if (save.disabled) e.preventDefault(); });
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (save.disabled) return;
    const value = secret.value;
    secret.value = "";
    if (!/^[\x21-\x7e]+$/.test(value)) {
      error.hidden = false;
      error.textContent = "Проверьте код владельца: используйте латинские символы без пробелов.";
      secret.focus();
      return;
    }
    error.hidden = true;
    close.disabled = cancel.disabled = save.disabled = true;
    save.textContent = "Выполняется…";
    try {
      const path = action === "add" ? "knowledge" : action === "reindex" ? "reindex"
        : pathFor(doc.id) + (action === "edit" ? "/edit" : "");
      const data = action === "delete" || action === "reindex" ? {} : {
        title: name.lastChild.value.trim(), category: category.lastChild.value.trim(), text: text.lastChild.value.trim(),
      };
      await api(path, {method: action === "delete" ? "DELETE" : "POST", data, owner: value});
      dialog.close();
      reader?.close();
      tell(action === "delete" ? "Документ удалён" : action === "reindex" ? "Индекс обновлён" : "Документ сохранён");
      openLibrary(true);
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
      secret.focus();
    } finally {
      close.disabled = cancel.disabled = save.disabled = false;
      save.textContent = confirm;
    }
  };
}

export async function openLibrary(editable) {
  const ticket = ++generation;
  const root = el("div", "page");
  page.replaceChildren(root);
  const header = el("div", "row wrap split", el("h2", "", "Документы"));
  const status = el("p", "muted", "Загружаю список…");
  status.setAttribute("role", "status");
  root.append(header, status);
  try {
    const docs = await api("knowledge");
    if (ticket !== generation) return;
    const actions = el("div", "row wrap");
    if (editable) {
      actions.append(button("Добавить", "plus", () => manage("add"), "primary"),
        button("Переиндексировать", "refresh", () => manage("reindex")));
    }
    actions.append(tool("Обновить список", "refresh", () => openLibrary(editable)));
    header.append(actions);
    const categories = [...new Set(docs.map(doc => doc.category))].sort((a, b) => a.localeCompare(b, "ru"));
    const filter = select("Категория", [["", "Все категории"], ...categories.map(c => [c,c])], render);
    let query = "";
    const queryBox = search("Название или категория", q => { query = q; render(); });
    const list = el("div", "library");
    root.append(el("div", "row wrap filters", queryBox, filter), list);
    if (!editable) root.append(el("p", "muted", "Режим чтения. Управление документами отключено."));
    function render() {
      const results = docs.filter(doc => (!filter.value || doc.category === filter.value) &&
        (doc.title + " " + doc.category).toLocaleLowerCase("ru").includes(query));
      status.textContent = "Найдено: " + results.length + " из " + docs.length +
        " · В индексе всего: " + docs.filter(d => d.indexed).length;
      list.replaceChildren();
      for (const doc of results) {
        const row = button(null, "docs", () => readDocument(doc.id, null, editable), "entry");
        row.append(el("div", "", el("b", "", doc.title), metadata(doc)), icon("chevron"));
        list.append(row);
      }
      if (!results.length) list.append(el("p", "muted", docs.length ?
        "Совпадений нет. Измените запрос или выберите другую категорию." : "В базе пока нет документов."));
    }
    render();
  } catch (err) {
    status.textContent = err.message;
    root.append(button("Повторить", "refresh", () => openLibrary(editable)));
  }
}
