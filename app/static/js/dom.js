"use strict";

export const AI_GENERATED_DISCLOSURE =
  "AI-generated content — verify against the original records or demonstration policy documents.";

export function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined && text !== null) element.textContent = String(text);
  if (className) element.className = className;
  return element;
}

export function showMessage(message, type = "info", target = document.getElementById("flash")) {
  if (!target) return;
  target.replaceChildren();
  const alert = node("div", message, `alert alert-${type}`);
  alert.setAttribute("role", type === "danger" ? "alert" : "status");
  target.append(alert);
}

export function label(value) {
  return String(value || "")
    .replaceAll("_", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export function statusBadge(status) {
  return node("span", label(status), `status-badge status-${status}`);
}

export function formValues(form) {
  return Object.fromEntries(new FormData(form).entries());
}

export async function withBusyButton(form, callback) {
  const button = form.querySelector('button[type="submit"]');
  const original = button ? button.textContent : "";
  if (button) {
    button.disabled = true;
    button.textContent = "Please wait…";
  }
  try {
    await callback();
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = original;
    }
  }
}

export function section(title, content, action) {
  const panel = node("section", undefined, "card campus-card mb-4");
  const body = node("div", undefined, "card-body p-3 p-md-4");
  const header = node("div", undefined, "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-3");
  header.append(node("h2", title, "h5 mb-0"));
  if (action) header.append(action);
  body.append(header, content);
  panel.append(body);
  return panel;
}

export function linkButton(text, href, className = "btn btn-campus btn-sm") {
  const link = node("a", text, className);
  link.href = href;
  return link;
}

export function statCard(title, value) {
  const card = node("div", undefined, "stat-card");
  card.append(node("div", value, "stat-value"), node("div", title, "stat-label"));
  return card;
}

export function metricCard(title, value, meta) {
  const column = node("div", undefined, "col-sm-6 col-lg-4");
  const card = statCard(title, value);
  card.append(node("div", meta, "metric-meta"));
  column.append(card);
  return { column, card };
}

export function quickAction(title, meta, href) {
  const link = node("a", undefined, "quick-action");
  link.href = href;
  const copy = node("div", undefined, "quick-action-copy");
  copy.append(node("span", title, "quick-action-title"), node("span", meta, "quick-action-meta"));
  link.append(copy, node("span", "→", "fw-bold"));
  return link;
}

export function renderKeyValueList(data) {
  const list = node("dl", undefined, "row");
  Object.entries(data).forEach(([key, value]) => {
    list.append(node("dt", label(key), "col-sm-4 text-secondary"));
    list.append(
      node("dd", value === null || value === undefined || value === "" ? "—" : value, "col-sm-8 detail-value")
    );
  });
  return list;
}
