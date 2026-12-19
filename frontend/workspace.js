import {$, api, button, el, icon, modal, sourceName, tell} from "./shared.js";
import {message, proof} from "./reports.js";
import {openLibrary} from "./knowledge.js";
import {modelLabel, modes, showControl} from "./models.js";

const compact = matchMedia("(max-width: 930px)");
const wide = matchMedia("(min-width: 1270px)");
const draft = $("messageInput");
const makeChat = () => ({draft: "", turns: [], id: null, error: "", selected: null});
const dialogs = [makeChat()];
let current = dialogs[0], view = "chat", status = null, pending = null;
let healthPoll = null;
let healthTicket = 0, hiddenRail = false, hiddenProof = false, resetting = false;
const latest = () => current.turns.at(-1);
const mobileMenu = $("navDialog"), mobileProof = $("sourceDialog");
const titles = {chat: "Ассистент", knowledge: "База знаний", models: "Модели и сервисы"};

function theme(dark) {
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  const toggle = $("theme");
  toggle.title = dark ? "Светлая тема" : "Тёмная тема";
  toggle.setAttribute("aria-label", toggle.title);
  toggle.replaceChildren(icon(dark ? "sun" : "moon"));
}

function layout() {
  const hasProof = view === "chat" && Boolean(current.selected);
  if (!compact.matches && mobileMenu.open) mobileMenu.close();
  if ((!hasProof || wide.matches) && mobileProof.open) mobileProof.close();
  if (compact.matches && !mobileMenu.contains($("rail"))) mobileMenu.append($("rail"));
  if (!compact.matches && !$("shell").contains($("rail"))) $("shell").prepend($("rail"));
  if (wide.matches && !$("shell").contains($("sourcePane"))) $("shell").append($("sourcePane"));
  if (!wide.matches && !mobileProof.contains($("sourcePane"))) mobileProof.append($("sourcePane"));
  $("rail").hidden = !compact.matches && hiddenRail;
  $("navBtn").setAttribute("aria-expanded", String(compact.matches ? mobileMenu.open : !hiddenRail));
  $("sourceBtn").hidden = !hasProof;
  $("sourcePane").hidden = !hasProof || (wide.matches && hiddenProof);
  $("sourceBtn").setAttribute("aria-expanded", String(hasProof && (wide.matches ? !hiddenProof : mobileProof.open)));
}

function selectTurn(turn, open = false) {
  current.selected = turn;
  const panel = $("sources");
  panel.replaceChildren(...(turn ? [proof(turn)] : []));
  panel.scrollTop = 0;
  if (open) hiddenProof = false;
  layout();
  if (open && turn) {
    if (!wide.matches) mobileProof.showModal();
    panel.focus();
    layout();
  }
}

function hideProof() {
  if (mobileProof.open) mobileProof.close();
  if (wide.matches) hiddenProof = true;
  layout();
  $("sourceBtn").focus();
}

function history() {
  const list = $("history");
  list.replaceChildren();
  for (const chat of dialogs.filter(chat => chat.turns.length || chat.draft || pending?.chat === chat)) {
    const title = chat.turns[0]?.question || (pending?.chat === chat ? "Запрос выполняется…" : "Черновик");
    const row = button(title, null, () => {
      current = chat;
      switchView("chat");
    }, "history-link");
    row.title = title;
    if (chat === current && view === "chat") row.setAttribute("aria-current", "true");
    list.append(row);
  }
  $("historyCount").textContent = list.childElementCount || "";
}

function inputs() {
  const waiting = pending?.chat === current;
  draft.disabled = !status || waiting || resetting;
  $("sendButton").disabled = !status || !draft.value.trim() || Boolean(pending) || resetting;
  $("sendButton").hidden = waiting;
  $("stop").hidden = !waiting;
  $("clearChatBtn").hidden = view !== "chat" || !(current.turns.length || draft.value);
  $("clearChatBtn").disabled = waiting || resetting;
  $("newChatBtn").disabled = resetting;
  $("counter").textContent = draft.value.length > 830 ? draft.value.length + "/1000" : "";
  $("errorBox").hidden = !current.error;
  $("errorBox").textContent = current.error;
}

function renderChat() {
  const waiting = pending?.chat === current;
  const empty = !current.turns.length && !waiting;
  $("chat").classList.toggle("welcome", empty);
  $("pageTitle").textContent = titles.chat;
  draft.placeholder = empty ? "Например, покажи заказы клиента Аврора" : "Уточните вопрос…";
  const list = $("messages");
  list.replaceChildren();
  for (const turn of current.turns) {
    if (turn === latest() && !waiting) {
      list.append(message(turn, t => selectTurn(t, true), ask));
    } else {
      const earlier = el("details", "previous measure", el("summary", "", turn.question));
      earlier.ontoggle = () => {
        if (earlier.open && !earlier.querySelector("article")) earlier.append(message(turn, t => selectTurn(t, true)));
      };
      list.append(earlier);
    }
  }
  const progress = $("waiting");
  progress.hidden = !waiting;
  if (waiting) {
    progress.replaceChildren(el("p", "verbatim", pending.question),
      el("div", "row muted", el("span", "loader"), "Запрос выполняется…"));
  }
  draft.value = waiting ? "" : current.draft;
  inputs();
  selectTurn(current.selected);
  const target = waiting ? progress : list.lastElementChild;
  $("timeline").scrollTop = target ? target.offsetTop : 0;
}

function switchView(name) {
  if (mobileMenu.open) mobileMenu.close();
  view = name;
  for (const key of Object.keys(titles)) $(key).hidden = view !== key;
  for (const nav of document.querySelectorAll("nav [data-view]")) {
    if (nav.dataset.view === name) nav.setAttribute("aria-current", "page");
    else nav.removeAttribute("aria-current");
  }
  $("pageTitle").textContent = titles[name];
  history();
  layout();
  inputs();
  if (view === "chat") renderChat();
  if (view === "knowledge") openLibrary(status?.manage_knowledge === true);
  if (view === "models") {
    renderModels();
    check();
  }
  $("pageTitle").focus({preventScroll:true});
}

function renderModels() {
  showControl(status, check, ai => {
    healthTicket++;
    status = {...status, ai};
    header();
    check();
  }, latest(), Boolean(pending));
}

function examples() {
  const grid = $("examples");
  const glyphs = ["sales", "orders", "stock", "compare", "docs", "customers"];
  grid.replaceChildren();
  status?.examples.forEach((text, i) => {
    const item = button(null, glyphs[i] || "chat", () => {
      current.draft = text;
      current.error = "";
      draft.value = text;
      inputs();
      draft.focus();
    }, "example");
    item.append(el("span", "", text), icon("open"));
    grid.append(item);
  });
}

function header() {
  const connection = $("connection");
  const issues = [];
  if (status) {
    if (!status.database) issues.push("Нет связи с " + sourceName(status.source) + ".");
    if (!status.knowledge) issues.push("База знаний недоступна.");
    if (status.ai.state === "offline") issues.push("Модель недоступна. Пояснения отключены.");
    connection.replaceChildren(el("span", status.database ? "dot" : "dot down"), sourceName(status.source), el("span", "demo", "Демо"));
    $("profile").textContent = modes[status.profile];
  } else {
    connection.replaceChildren(el("span", "dot down"), "Нет связи");
    issues.push("Сервер не отвечает. Проверьте запуск приложения.");
  }
  $("modelLabel").textContent = modelLabel(status?.ai);
  $("noticeText").textContent = issues.join(" ");
  $("notice").hidden = !issues.length;
  examples();
  inputs();
  if (view === "models") renderModels();
  clearTimeout(healthPoll);
  if (["loading","busy"].includes(status?.ai.state)) healthPoll = setTimeout(check, 2200);
}

async function check() {
  const ticket = ++healthTicket;
  try {
    const result = await api("status", {timeout: 12000});
    if (ticket !== healthTicket) return;
    status = result;
  } catch {
    if (ticket !== healthTicket) return;
    status = null;
  }
  header();
}

async function ask(question) {
  if (pending) { tell("Сначала завершите текущий запрос."); return; }
  if (!status || !question || resetting) return;
  if (!current.id && current.turns.length) {
    current = makeChat();
    dialogs.unshift(current);
    tell("Контекст истёк. Вопрос отправлен в новом диалоге.");
  }
  const chat = current;
  $("toast").hidden = true;
  const submittedDraft = chat.draft.trim() === question;
  const job = {id: crypto.randomUUID(), controller: new AbortController(), question, chat};
  pending = job;
  history();
  chat.error = "";
  $("stop").disabled = false;
  renderChat();
  try {
    const data = await api("chat", {method:"POST", data:{
      message: question, session_id: chat.id, request_id: job.id,
    }, signal: job.controller.signal, timeout:90000});
    const turn = {question, data};
    chat.id = data.session_id;
    chat.turns.push(turn);
    chat.selected = turn;
    if (submittedDraft) chat.draft = "";
    $("live").textContent = data.response;
  } catch (error) {
    chat.error = error.message;
    if (!chat.draft) chat.draft = question;
    if (error.status === 404) chat.id = null;
  } finally {
    pending = null;
    if (view === "chat") {
      renderChat();
      if (current === chat && !compact.matches && !document.querySelector("dialog[open]")) draft.focus({preventScroll:true});
    }
    history();
    check();
  }
}

async function stop() {
  const job = pending;
  if (!job) return;
  $("stop").disabled = true;
  $("waiting").lastChild.textContent = "Отменяю запрос…";
  try {
    await api("cancel", {method:"POST", data:{request_id:job.id}, timeout:5000});
    // Normally the original request resolves as HTTP 409. An exhausted
    // provider must not leave the UI waiting indefinitely after cancellation.
    setTimeout(() => { if (pending === job) job.controller.abort(); }, 1800);
  } catch {
    if (pending === job) {
      job.controller.abort();
      tell("Сервер не подтвердил отмену. Дождитесь завершения перед повтором.");
    }
  }
}

function clearChat() {
  const {dialog,body,close} = modal("Очистить диалог?");
  const chat = current;
  const warning = el("p", "warning");
  warning.hidden = true;
  warning.setAttribute("role","alert");
  const cancel = button("Отмена", null, () => dialog.close());
  const remove = button("Очистить", "trash", async () => {
    resetting = close.disabled = remove.disabled = cancel.disabled = true;
    try {
      if (chat.id) await api("chat", {method:"DELETE", data:{session_id:chat.id}});
      dialogs.splice(dialogs.indexOf(chat),1);
      current = makeChat();
      dialogs.unshift(current);
      dialog.close();
      $("live").textContent = "Диалог очищен";
      $("toast").hidden = true;
    } catch (error) {
      warning.textContent = error.message;
      warning.hidden = false;
    } finally {
      resetting = close.disabled = remove.disabled = cancel.disabled = false;
      if (!dialog.open) switchView("chat");
    }
  }, "danger");
  dialog.oncancel = e => { if (resetting) e.preventDefault(); };
  body.append(el("p", "", "Сообщения, отчёты и черновик этого диалога будут удалены без возможности восстановления."),
    warning, el("div", "row", cancel, remove));
  cancel.focus();
}

$("chatForm").onsubmit = e => { e.preventDefault(); ask(draft.value.trim()); };
draft.oninput = () => {
  current.draft = draft.value;
  current.error = "";
  inputs();
};
draft.onkeydown = e => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("chatForm").requestSubmit();
  }
};
$("navBtn").onclick = () => {
  if (compact.matches) mobileMenu.showModal();
  else hiddenRail = !hiddenRail;
  layout();
};
$("hideNav").onclick = () => mobileMenu.close();
mobileMenu.onclose = mobileProof.onclose = layout;
$("sourceBtn").onclick = () => {
  if (wide.matches && !hiddenProof) hideProof();
  else selectTurn(latest(), true);
};
$("closeSources").onclick = hideProof;
$("newChatBtn").onclick = () => {
  if (current.turns.length || current.draft || pending?.chat === current) {
    current = makeChat();
    dialogs.unshift(current);
  }
  switchView("chat");
  if (!compact.matches) draft.focus();
};
$("stop").onclick = stop;
$("clearChatBtn").onclick = clearChat;
$("theme").onclick = () => theme(document.documentElement.dataset.theme !== "dark");
$("provider").onclick = $("connection").onclick = () => switchView("models");
$("retry").onclick = check;
for (const tab of document.querySelectorAll("nav [data-view]")) {
  tab.onclick = () => switchView(tab.dataset.view);
}
compact.addEventListener("change", layout);
wide.addEventListener("change", layout);
theme(matchMedia("(prefers-color-scheme: dark)").matches);
switchView("chat");
check();
