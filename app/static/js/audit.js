"use strict";

import { api } from "./api.js";
import { renderPagination } from "./applications.js";
import { label, node, section, showMessage, withBusyButton } from "./dom.js";

const DEFAULT_EVENT_TYPES = [
  "application_submitted",
  "application_review_started",
  "application_review_note",
  "application_recommendation_added",
  "application_approved",
  "application_rejected",
  "certificate_generated",
  "department_created",
  "department_updated",
  "user_profile_updated",
  "user_password_changed",
  "request_type_created",
  "request_type_updated",
  "application_information_requested",
  "application_information_response",
  "staff_directory_created",
  "staff_directory_updated",
];

const DEFAULT_ENTITY_TYPES = [
  "application",
  "certificate",
  "department",
  "user",
  "staff_directory",
  "request_type",
];

export function formatAuditDetails(details) {
  if (!details || typeof details !== "object") return "—";
  const parts = [];
  if (details.application_type) parts.push(label(details.application_type));
  if (details.department_code) parts.push(details.department_code);
  if (details.from_status && details.to_status) {
    parts.push(`${label(details.from_status)} -> ${label(details.to_status)}`);
  } else if (details.status) {
    parts.push(label(details.status));
  }
  if (details.recommendation) parts.push(label(details.recommendation));
  if (details.certificate_number) parts.push(details.certificate_number);
  if (Array.isArray(details.changed_fields) && details.changed_fields.length) {
    parts.push(`Changed: ${details.changed_fields.map(label).join(", ")}`);
  }
  if (typeof details.is_active === "boolean") {
    parts.push(details.is_active ? "Active" : "Inactive");
  }
  if (details.revoked_sessions) parts.push("Sessions revoked");
  return parts.length ? parts.join(" · ") : "—";
}

function outcomeBadge(outcome) {
  const variant =
    outcome === "success"
      ? "status-approved"
      : outcome === "denied" || outcome === "failure"
        ? "status-rejected"
        : "";
  return node("span", label(outcome), `status-badge ${variant}`.trim());
}

export function renderAuditTable(container, items) {
  container.replaceChildren();
  if (!items.length) {
    container.append(node("div", "No audit events match these filters.", "empty-state"));
    return;
  }

  const wrapper = node("div", undefined, "table-responsive");
  const table = node("table", undefined, "table align-middle");
  const head = node("thead");
  const header = node("tr");
  ["Timestamp", "Actor", "Event", "Affected entity", "Outcome", "Context"].forEach((text) =>
    header.append(node("th", text, "small text-secondary"))
  );
  head.append(header);

  const body = node("tbody");
  items.forEach((entry) => {
    const row = node("tr");
    row.append(node("td", new Date(entry.created_at).toLocaleString(), "text-nowrap"));
    const actorText = entry.actor
      ? `${entry.actor.full_name} (${label(entry.actor.role)}, #${entry.actor.id})`
      : "System";
    row.append(node("td", actorText));
    row.append(node("td", label(entry.event_type), "fw-semibold"));
    row.append(
      node(
        "td",
        `${label(entry.entity_type)} · ${entry.entity_id}`,
        "font-monospace small detail-value"
      )
    );
    const outcomeCell = node("td");
    outcomeCell.append(outcomeBadge(entry.outcome));
    row.append(outcomeCell);
    row.append(node("td", formatAuditDetails(entry.details), "small text-secondary"));
    body.append(row);
  });

  table.append(head, body);
  wrapper.append(table);
  container.append(wrapper);
}

export async function loadAuditPage(root) {
  if (!root) return;

  const form = node("form", undefined, "row g-2 align-items-end mb-3");

  const eventCol = node("div", undefined, "col-md-3");
  const eventLabel = node("label", "Event type", "form-label");
  eventLabel.htmlFor = "audit-event-filter";
  const eventSelect = node("select", undefined, "form-select");
  eventSelect.id = "audit-event-filter";
  eventSelect.append(new Option("All events", ""));
  DEFAULT_EVENT_TYPES.forEach((value) => eventSelect.append(new Option(label(value), value)));
  eventCol.append(eventLabel, eventSelect);

  const entityCol = node("div", undefined, "col-md-2");
  const entityLabel = node("label", "Entity", "form-label");
  entityLabel.htmlFor = "audit-entity-filter";
  const entitySelect = node("select", undefined, "form-select");
  entitySelect.id = "audit-entity-filter";
  entitySelect.append(new Option("All entities", ""));
  DEFAULT_ENTITY_TYPES.forEach((value) => entitySelect.append(new Option(label(value), value)));
  entityCol.append(entityLabel, entitySelect);

  const actorCol = node("div", undefined, "col-md-2");
  const actorLabel = node("label", "Actor ID", "form-label");
  actorLabel.htmlFor = "audit-actor-filter";
  const actorInput = node("input", undefined, "form-control");
  actorInput.id = "audit-actor-filter";
  actorInput.type = "number";
  actorInput.min = "1";
  actorInput.placeholder = "Any";
  actorCol.append(actorLabel, actorInput);

  const startCol = node("div", undefined, "col-md-2");
  const startLabel = node("label", "From date", "form-label");
  startLabel.htmlFor = "audit-start-filter";
  const startInput = node("input", undefined, "form-control");
  startInput.id = "audit-start-filter";
  startInput.type = "date";
  startCol.append(startLabel, startInput);

  const endCol = node("div", undefined, "col-md-2");
  const endLabel = node("label", "To date", "form-label");
  endLabel.htmlFor = "audit-end-filter";
  const endInput = node("input", undefined, "form-control");
  endInput.id = "audit-end-filter";
  endInput.type = "date";
  endCol.append(endLabel, endInput);

  const btnCol = node("div", undefined, "col-md-1 d-grid");
  const applyBtn = node("button", "Filter", "btn btn-campus");
  applyBtn.type = "submit";
  btnCol.append(applyBtn);

  form.append(eventCol, entityCol, actorCol, startCol, endCol, btnCol);

  const tableSlot = node("div");
  const paginationSlot = node("div");
  let activeFilters = new URLSearchParams();

  const loadPage = async (page) => {
    const params = new URLSearchParams(activeFilters);
    params.set("page", String(page));
    params.set("page_size", "20");
    tableSlot.replaceChildren(node("div", "Loading audit events…", "loading-panel"));
    const result = await api(`/admin/audit-events?${params}`);
    renderAuditTable(tableSlot, result.items);
    renderPagination(paginationSlot, result, loadPage);
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (startInput.value && endInput.value && startInput.value > endInput.value) {
      showMessage("Start date must be on or before end date.", "warning");
      return;
    }
    await withBusyButton(form, async () => {
      try {
        activeFilters = new URLSearchParams();
        if (eventSelect.value) activeFilters.set("event_type", eventSelect.value);
        if (entitySelect.value) activeFilters.set("entity_type", entitySelect.value);
        if (actorInput.value.trim()) activeFilters.set("actor_user_id", actorInput.value.trim());
        if (startInput.value) activeFilters.set("start", startInput.value);
        if (endInput.value) activeFilters.set("end", endInput.value);
        await loadPage(1);
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });

  const resetBtn = node("button", "Reset filters", "btn btn-sm btn-outline-secondary");
  resetBtn.type = "button";
  resetBtn.addEventListener("click", async () => {
    form.reset();
    activeFilters = new URLSearchParams();
    try {
      await loadPage(1);
    } catch (error) {
      showMessage(error.message, "danger");
    }
  });

  const wrapper = node("div");
  wrapper.append(form, tableSlot, paginationSlot);

  root.replaceChildren(section("Audit event log", wrapper, resetBtn));
  try {
    await loadPage(1);
  } catch (error) {
    tableSlot.replaceChildren();
    showMessage(error.message, "danger", tableSlot);
  }
}
