// Browser primitives shared by the workspace, reader and report viewer.
export const $ = (id) => document.getElementById(id);
export function el(tag, className = "", ...parts) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  for (const part of parts) {
    if (part != null) node.append(part);
  }
  return node;
}

export function svg(tag, attrs, value) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (value != null) node.textContent = value;
  return node;
}

export function icon(name) {
  const node = svg("svg", {"aria-hidden": "true", focusable: "false"});
  node.append(svg("use", {href: "#i-" + name}));
  return node;
}

export function button(text, glyph, action, className = "subtle") {
  const node = el("button", className, glyph && icon(glyph), text);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

export function tool(text, glyph, action) {
  const node = button(null, glyph, action, "icon");
  node.title = text;
  node.setAttribute("aria-label", text);
  return node;
}

export function select(label, options, onChange) {
  const node = el("select");
  node.setAttribute("aria-label", label);
  for (const [value, name] of options) node.add(new Option(name, value));
  if (onChange) node.onchange = () => onChange(node.value, node);
  return node;
}

export function search(placeholder, onInput) {
  const node = el("input");
  node.type = "search";
  node.setAttribute("aria-label", placeholder);
  node.placeholder = placeholder;
  node.autocomplete = "off";
  node.oninput = () => onInput(node.value.trim().toLocaleLowerCase("ru"));
  return el("div", "search", icon("search"), node);
}

export const eyebrow = (label) => el("h3", "eyebrow", label);
export const fact = (name, value) => el("div", "", el("dt", "", name), el("dd", "", value ?? "Нет данных"));
export const money = (value) => Number.isFinite(value)
  ? value.toLocaleString("ru-RU", {maximumFractionDigits: 8}) : "—";

export function timestamp(iso) {
  const date = new Date(iso);
  return iso && !isNaN(date) ? date.toLocaleString("ru", {
    dateStyle: "short", timeStyle: "medium",
  }) : "Время неизвестно";
}

export const sourceName = (kind) => ({odoo: "Odoo 19", postgres: "PostgreSQL"})[kind] || "ERP";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

// Only this boundary communicates with the service. In particular no document,
// message, record name or model output is ever treated as a URL or HTML.
export async function api(endpoint, {method = "GET", data, owner, signal, timeout = 20000} = {}) {
  const headers = {Accept: "application/json"};
  if (data) headers["Content-Type"] = "application/json";
  if (owner) headers["X-ERP-Owner"] = owner;
  const controller = new AbortController();
  const cancel = () => controller.abort();
  const clock = setTimeout(cancel, timeout);
  signal?.addEventListener("abort", cancel, {once: true});
  try {
    const response = await fetch("/api/v3/" + endpoint, {
      method, headers, body: data ? JSON.stringify(data) : undefined, signal: controller.signal,
      mode: "same-origin", referrerPolicy: "same-origin", referrer: location.origin + "/",
      redirect: "error", cache: "no-store", credentials: "same-origin",
    });
    if (response.status === 204) return null;
    const body = await response.json().catch(() => null);
    if (!response.ok || body == null) {
      const detail = typeof body?.detail === "string" ? body.detail : "Нет ответа от сервиса. Проверьте подключение.";
      throw new ApiError(detail, response.status);
    }
    return body;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (signal?.aborted) throw new ApiError("Запрос остановлен.");
    if (controller.signal.aborted) throw new ApiError("Превышено время ожидания. Проверьте состояние сервисов.");
    throw new ApiError("Нет связи с приложением. Убедитесь, что локальный сервер запущен.");
  } finally {
    clearTimeout(clock);
    signal?.removeEventListener("abort", cancel);
  }
}

export function modal(title, size = "") {
  const dialog = el("dialog", "sheet " + size);
  const close = tool("Закрыть", "close", () => dialog.close());
  const body = el("div", "sheet-body");
  const heading = el("h2", "", title);
  dialog.setAttribute("aria-label", title);
  dialog.append(el("header", "topbar", heading, close), body);
  document.body.append(dialog);
  dialog.addEventListener("close", () => dialog.remove(), {once: true});
  dialog.showModal();
  return {dialog, body, close, heading};
}

let toastTimer;
export function tell(message) {
  const box = $("toast");
  clearTimeout(toastTimer);
  box.hidden = false;
  box.textContent = message;
  toastTimer = setTimeout(() => { box.hidden = true; }, 3300);
}

export async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
    tell("Ответ скопирован");
  } catch {
    const area = el("textarea");
    area.value = text;
    area.readOnly = true;
    area.rows = 8;
    area.setAttribute("aria-label", "Ответ для копирования");
    modal("Выделенный текст можно скопировать вручную").body.append(area);
    area.select();
  }
}
