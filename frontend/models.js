import {$, api, button, el, eyebrow, fact, money, select, sourceName, tell} from "./shared.js";

const profiles = {auto: "Автоматический выбор", light: "Облегчённый", manual: "Выбор вручную", off: "Без модели"};
const states = {off: "Выключена", offline: "Нет связи", loading: "Загрузка", ready: "Готова", busy: "Занята"};
export const modes = {quick: "Быстрое демо", full: "Полный режим", portable: "Переносной режим"};
export const modelLabel = ai => {
  if (!ai) return "Статус неизвестен";
  if (ai.state === "ready") return ai.active || "Локальная модель";
  if (ai.state === "offline") return "Нет связи · без модели";
  if (ai.state === "off") return "Без модели";
  return "Модель · " + states[ai.state];
};

export function showControl(status, refresh, committed, latest, busy) {
  const page = el("div", "page");
  $("models").replaceChildren(page);
  const check = button("Проверить связь", "refresh", async () => {
    check.disabled = true;
    check.textContent = "Проверка…";
    await refresh();
  });
  page.append(el("div", "row wrap split", el("h2", "", "Локальная модель"), check));
  if (!status) {
    page.append(el("p", "muted", "Нет актуальных сведений. Проверьте подключение к серверу."));
    return;
  }
  const ai = status.ai;
  const stateTag = (ok, label) => el("span", ok ? "positive" : "caution", label || (ok ? "Доступно" : "Нет связи"));
  const latency = ms => Number.isFinite(ms) ? money(ms) + " мс" : "Нет замера";
  const services = el("dl", "facts",
    fact("Профиль запуска", modes[status.profile]),
    fact(sourceName(status.source), stateTag(status.database)),
    fact("База знаний", stateTag(status.knowledge)),
    fact("Модель", stateTag(ai.state === "ready", states[ai.state])),
    fact("Активная модель", ai.active || "Не указана"),
    fact("Задержка провайдера", latency(ai.latency_ms)));
  const panel = el("section", "panel", eyebrow("Состояние сервисов"), services);
  if (ai.state === "offline") {
    const advice = new Map([
      ["memory", "Мало свободной памяти. Закройте ресурсоёмкие приложения и нажмите «Применить» ещё раз."],
      ["idle", "Модель выгружена из-за простоя. В автоматическом режиме она запустится при следующем аналитическом запросе."],
      ["startup", "Не удалось запустить модель. Проверьте версию провайдера и доступность настроенного порта."],
      ["health", "Модель не прошла проверку доступности. Повторите проверку связи."],
      ["config", "Проверьте реестр локальных моделей и наличие их файлов."],
      ["stopped", "Процесс модели остановлен."],
    ]);
    const hint = advice.get(ai.reason);
    if (hint) panel.append(el("p", "warning", hint));
  }
  const tools = el("section", "panel", eyebrow("Режим обработки"));
  page.append(el("div", "pair", panel, tools));
  const models = Array.from(new Set(ai.models));
  const list = el("ul", "model-list");
  for (const model of models) {
    const row = el("li", "", model);
    if (model === ai.active) row.append(el("span", "positive", "Активная"));
    list.append(row);
  }
  if (models.length || ai.profile !== "off") {
    const manual = select("Модель", models.map(model => [model, model]));
    if (models.includes(ai.active)) manual.value = ai.active;
    const profile = select("Профиль модели", Object.entries(profiles), update);
    profile.value = ai.profile;
    const manualField = el("label", "field", "Модель", manual);
    const error = el("p", "warning");
    error.setAttribute("role", "alert");
    error.hidden = true;
    const submit = button("Применить", null, apply, "primary");
    manual.onchange = update;
    function update() {
      manualField.hidden = profile.value !== "manual";
      submit.disabled = busy || ai.state === "busy" || (profile.value === "manual" && !manual.value) ||
        (ai.state !== "offline" && profile.value === ai.profile && (profile.value !== "manual" || manual.value === ai.active));
    }
    async function apply() {
      profile.disabled = manual.disabled = submit.disabled = check.disabled = true;
      error.hidden = true;
      submit.textContent = "Применяю…";
      try {
        const selected = await api("model", {method: "POST", data: {
          profile: profile.value, model: profile.value === "manual" ? manual.value : null,
        }});
        committed(selected);
        tell("Профиль: " + profiles[selected.profile] + ". Модель: " + states[selected.state].toLowerCase() + ".");
      } catch (e) {
        error.textContent = e.message;
        error.hidden = false;
      } finally {
        profile.disabled = manual.disabled = check.disabled = false;
        submit.textContent = "Применить";
        update();
      }
    }
    tools.append(el("label", "field", "Профиль модели", profile), manualField, error, submit);
    if (busy) tools.append(el("p", "muted", "Дождитесь завершения запроса."));
    update();
  } else {
    tools.append(el("h3", "", "Без модели"),
      el("p", "", "Сервер не предложил модели для выбора. Отчёты и поиск по документам не требуют генерации."));
  }
  tools.append(el("p", "muted", "Расчёт выполняется по правилам ERP. Локальная модель подбирает пояснение из проверенных фактов. Профиль действует для всего сервера."));
  page.append(el("section", "panel", eyebrow("Модели сервера"), models.length ? list :
    el("p", "muted", "Доступных моделей нет.")));
  const map = el("a", "map-link", "Как устроен ответ →");
  map.href = "/static/architecture.html";
  map.target = "_blank";
  map.rel = "noopener noreferrer";
  page.append(map);
  if (latest) {
    const result = latest.data;
    page.append(el("section", "panel", eyebrow("Последний ответ в этом диалоге"),
      el("h3", "", latest.question), el("dl", "facts",
        fact("Обработка", result.generated ? "С пояснением модели" : "Без генерации"),
        fact("Модель", result.model || "Не указана"), fact("Ответ сервера", latency(result.latency_ms)))));
  }
}
