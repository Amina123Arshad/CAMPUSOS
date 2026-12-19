"use strict";

import { API_BASE, api } from "./api.js";
import { renderApplicationSummary } from "./ai.js";
import { getCurrentUser } from "./auth.js";
import {
  label,
  linkButton,
  node,
  renderKeyValueList,
  section,
  showMessage,
  statusBadge,
  withBusyButton,
} from "./dom.js";

export function createApplicationLink(application) {
  const link = node("a", application.public_id, "font-monospace");
  link.href = `/applications/${encodeURIComponent(application.public_id)}`;
  return link;
}

export function renderApplicationTable(container, items, emptyText) {
  container.replaceChildren();
  if (!items.length) {
    container.append(node("div", emptyText, "empty-state"));
    return;
  }
  const wrapper = node("div", undefined, "table-responsive");
  const table = node("table", undefined, "table align-middle");
  const head = node("thead");
  const header = node("tr");
  ["Reference", "Request type", "Department", "Submitted", "Status"].forEach((text) =>
    header.append(node("th", text, "small text-secondary"))
  );
  head.append(header);
  const body = node("tbody");
  items.forEach((application) => {
    const row = node("tr");
    const reference = node("td");
    reference.append(createApplicationLink(application));
    row.append(reference);
    row.append(node("td", label(application.application_type)));
    row.append(node("td", application.department?.name || "—"));
    row.append(node("td", new Date(application.created_at).toLocaleDateString()));
    const state = node("td");
    state.append(statusBadge(application.status));
    row.append(state);
    body.append(row);
  });
  table.append(head, body);
  wrapper.append(table);
  container.append(wrapper);
}

export function renderPagination(container, result, loadPage) {
  container.replaceChildren();
  const totalPages = Math.max(1, Math.ceil(result.total / result.page_size));
  const controls = node("div", undefined, "d-flex justify-content-between align-items-center gap-2 mt-3");
  const previous = node("button", "Previous", "btn btn-outline-secondary btn-sm");
  previous.type = "button";
  previous.disabled = result.page <= 1;
  previous.addEventListener("click", () => loadPage(result.page - 1));
  const next = node("button", "Next", "btn btn-outline-secondary btn-sm");
  next.type = "button";
  next.disabled = result.page >= totalPages;
  next.addEventListener("click", () => loadPage(result.page + 1));
  controls.append(
    previous,
    node("span", `Page ${result.page} of ${totalPages} · ${result.total} records`, "small text-secondary"),
    next
  );
  container.append(controls);
}

export function renderHistory(history) {
  const list = node("div", undefined, "history-list");
  if (!history.length) {
    list.append(node("p", "No history is available.", "text-secondary"));
    return list;
  }

  history.forEach((entry) => {
    const item = node("div", undefined, "history-item");
    item.append(
      node("div", label(entry.event_type), "fw-semibold"),
      node(
        "div",
        `${entry.actor_name} · ${label(entry.actor_role)} · ${new Date(entry.created_at).toLocaleString()}`,
        "small text-secondary"
      )
    );
    if (entry.remarks) item.append(node("p", entry.remarks, "mt-2 mb-0"));
    list.append(item);
  });
  return list;
}

export function renderDecisionForm(publicId) {
  const form = node("form");
  const notice = node(
    "div",
    "Final decisions cannot be changed. Rejection requires a reason.",
    "alert alert-warning"
  );
  const remarksLabel = node("label", "Administrative remarks", "form-label");
  const remarks = node("textarea", undefined, "form-control mb-3");
  remarks.maxLength = 2000;
  const decisionLabel = node("label", "Decision", "form-label");
  const decision = node("select", undefined, "form-select mb-3");
  decision.append(new Option("Choose a decision", ""));
  decision.append(new Option("Approve", "approve"));
  decision.append(new Option("Reject", "reject"));
  const button = node("button", "Record final decision", "btn btn-campus");
  button.type = "submit";
  form.append(notice, decisionLabel, decision, remarksLabel, remarks, button);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!decision.value) {
      showMessage("Choose approve or reject.", "warning");
      return;
    }
    if (decision.value === "reject" && !remarks.value.trim()) {
      showMessage("A reason is required to reject an application.", "warning");
      return;
    }
    if (!window.confirm(`Confirm ${decision.value} for this application?`)) return;
    await withBusyButton(form, async () => {
      try {
        const result = await api(
          `/admin/applications/${encodeURIComponent(publicId)}/decision`,
          {
            method: "POST",
            body: {
              decision: decision.value,
              remarks: remarks.value || null,
            },
          }
        );
        if (result.certificate?.verification_code) {
          showMessage(
            `Decision recorded. Certificate ${result.certificate.certificate_number} was generated.`,
            "success"
          );
        }
        window.location.reload();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  return section("Administrator decision", form);
}

function renderReviewerStartForm(publicId) {
  const form = node("form");
  const labelNode = node("label", "Optional starting remark", "form-label");
  const input = node("textarea", undefined, "form-control mb-3");
  input.rows = 2;
  input.maxLength = 2000;
  const button = node("button", "Start review", "btn btn-campus");
  button.type = "submit";
  form.append(labelNode, input, button);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    await withBusyButton(form, async () => {
      try {
        await api(`/reviewer/applications/${encodeURIComponent(publicId)}/start`, {
          method: "POST",
          body: { remarks: input.value || null },
        });
        window.location.reload();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  return section("Department review", form);
}

function renderReviewerNoteForm(publicId) {
  const form = node("form");
  const remarksLabel = node("label", "Review remarks", "form-label");
  const remarks = node("textarea", undefined, "form-control mb-3");
  remarks.maxLength = 2000;
  remarks.required = true;
  const recommendationLabel = node("label", "Recommendation", "form-label");
  const recommendation = node("select", undefined, "form-select mb-3");
  recommendation.append(new Option("No recommendation", ""));
  recommendation.append(new Option("Recommend approval", "recommend_approval"));
  recommendation.append(new Option("Recommend rejection", "recommend_rejection"));
  const button = node("button", "Add review note", "btn btn-campus");
  button.type = "submit";
  form.append(remarksLabel, remarks, recommendationLabel, recommendation, button);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    await withBusyButton(form, async () => {
      try {
        await api(`/reviewer/applications/${encodeURIComponent(publicId)}/review`, {
          method: "POST",
          body: {
            remarks: remarks.value,
            recommendation: recommendation.value || null,
          },
        });
        window.location.reload();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  return section("Reviewer remarks and recommendation", form);
}

function renderReviewerAssistance(publicId) {
  const form = node("form");
  const notice = node(
    "p",
    "Advisory only. Verify suggestions against the original application and department policy.",
    "small text-secondary"
  );
  const button = node("button", "Generate reviewer assistance", "btn btn-outline-secondary");
  button.type = "submit";
  const resultPanel = node("div", undefined, "mt-3");
  form.append(notice, button, resultPanel);
  form.addEventListener("submit", async (event) => {
    event.preventEvent?.();
    event.preventDefault();
    await withBusyButton(form, async () => {
      try {
        resultPanel.replaceChildren(node("p", "Preparing advisory assistance…", "text-secondary"));
        const result = await api(
          `/ai/reviewer/applications/${encodeURIComponent(publicId)}/assistance`,
          { method: "POST" }
        );
        resultPanel.replaceChildren();
        resultPanel.append(
          node("p", result.summary, "mb-2"),
          node("p", "Potential missing information", "fw-semibold mb-1")
        );
        const list = node("ul", undefined, "small");
        result.missing_information.forEach((item) => list.append(node("li", item)));
        resultPanel.append(list);
        resultPanel.append(
          node("p", result.disclosure, "small text-secondary mb-0")
        );
      } catch (error) {
        resultPanel.replaceChildren();
        showMessage(error.message, "danger", resultPanel);
      }
    });
  });
  return section("AI reviewer assistance", form);
}

function renderInformationRequestForm(publicId) {
  const form = node("form");
  const labelNode = node("label", "Message to the student", "form-label");
  const message = node("textarea", undefined, "form-control mb-3");
  message.rows = 3;
  message.maxLength = 2000;
  message.required = true;
  const button = node("button", "Request information", "btn btn-campus");
  button.type = "submit";
  form.append(labelNode, message, button);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    await withBusyButton(form, async () => {
      try {
        await api(`/reviewer/applications/${encodeURIComponent(publicId)}/information-request`, {
          method: "POST",
          body: { message: message.value },
        });
        window.location.reload();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  return section("Request additional information", form);
}

function renderInformationResponseForm(publicId, application) {
  const form = node("form");
  form.append(node("p", application.information_request_message || "The reviewer requested additional information.", "alert alert-warning"));
  const fields = application.request_type?.form_fields || [];
  fields.forEach((field) => {
    const wrapper = node("div", undefined, "mb-3");
    const labelNode = node("label", field.label, "form-label");
    const input = node(field.type === "textarea" ? "textarea" : "input", undefined, "form-control");
    input.id = `response-${field.key}`;
    labelNode.htmlFor = input.id;
    input.required = Boolean(field.required);
    if (field.type === "textarea") input.rows = 3;
    wrapper.append(labelNode, input);
    form.append(wrapper);
  });
  const button = node("button", "Submit response", "btn btn-campus");
  button.type = "submit";
  form.append(button);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const responseData = {};
    fields.forEach((field) => {
      responseData[field.key] = document.getElementById(`response-${field.key}`)?.value || "";
    });
    await withBusyButton(form, async () => {
      try {
        await api(`/applications/${encodeURIComponent(publicId)}/information-response`, {
          method: "POST",
          body: { response_data: responseData },
        });
        window.location.reload();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  return section("Respond to reviewer", form);
}

export async function loadApplicationDetail() {
  const root = document.getElementById("application-detail");
  const publicId = document.body.dataset.publicId;
  const user = getCurrentUser();
  try {
    const application = await api(`/applications/${encodeURIComponent(publicId)}`);
    root.replaceChildren();
    const summary = node("div");
    const top = node("div", undefined, "d-flex flex-wrap align-items-center gap-3 mb-3");
    top.append(
      node("h2", label(application.application_type), "h4 mb-0"),
      statusBadge(application.status)
    );
    summary.append(top);
    const basic = {
      reference: application.public_id,
      department: application.department.name,
      applicant: application.student.full_name,
      student_number: application.student.student_number,
      submitted: new Date(application.created_at).toLocaleString(),
    };
    summary.append(renderKeyValueList(basic));
    summary.append(node("h3", "Request details", "h6 mt-3"));
    summary.append(renderKeyValueList(application.form_data));
    root.append(section("Application", summary));
    root.append(section("Status history", renderHistory(application.history)));

    if (["reviewer", "administrator"].includes(user.role)) {
      root.append(renderApplicationSummary(publicId));
    }
    if (user.role === "reviewer") {
      root.append(renderReviewerAssistance(publicId));
    }

    if (user.role === "reviewer" && application.status === "submitted") {
      root.append(renderReviewerStartForm(publicId));
    }

    if (user.role === "reviewer" && application.status === "under_review") {
      root.append(renderReviewerNoteForm(publicId));
    }
    if (
      user.role === "reviewer" &&
      ["submitted", "under_review"].includes(application.status)
    ) {
      root.append(renderInformationRequestForm(publicId));
    }

    if (
      user.role === "student" &&
      application.status === "information_requested"
    ) {
      root.append(renderInformationResponseForm(publicId, application));
    }

    if (
      user.role === "administrator" &&
      ["submitted", "under_review"].includes(application.status)
    ) {
      root.append(renderDecisionForm(publicId));
    }

    if (
      application.status === "approved" &&
      application.application_type === "character_certificate" &&
      (user.role === "administrator" ||
        (user.role === "student" &&
          application.student.student_number === user.student_number))
    ) {
      root.append(
        section(
          "Demonstration certificate",
          linkButton(
            "Download certificate",
            `${API_BASE}/certificates/${encodeURIComponent(publicId)}/download`,
            "btn btn-campus"
          )
        )
      );
    }
  } catch (error) {
    root.replaceChildren();
    showMessage(error.message, "danger", root);
  }
}

export function initNewApplication() {
  const form = document.getElementById("application-form");
  const type = document.getElementById("application-type");
  let dynamic = form.querySelector("[data-dynamic-fields]");
  if (!dynamic) {
    dynamic = node("div", undefined, "form-section");
    dynamic.dataset.dynamicFields = "true";
    form.querySelector("fieldset")?.after(dynamic);
  }
  let requestTypes = {};
  const renderFields = () => {
    dynamic.replaceChildren();
    const definition = requestTypes[type.value];
    if (!definition) {
      dynamic.append(node("p", "Choose an available request type.", "text-secondary"));
      return;
    }
    definition.form_fields.forEach((field) => {
      const wrapper = node("div", undefined, "mb-3");
      const labelNode = node("label", field.label, "form-label");
      const inputId = `dynamic-${field.key}`;
      labelNode.htmlFor = inputId;
      let input;
      if (field.type === "textarea") {
        input = node("textarea", undefined, "form-control");
        input.rows = 3;
      } else if (field.type === "select") {
        input = node("select", undefined, "form-select");
        input.append(new Option("Choose an option", ""));
        (field.allowed_values || []).forEach((value) => input.append(new Option(value, value)));
      } else if (field.type === "boolean") {
        input = node("select", undefined, "form-select");
        input.append(new Option("Choose an option", ""), new Option("Yes", "true"), new Option("No", "false"));
      } else {
        input = node("input", undefined, "form-control");
        input.type = field.type === "date" ? "date" : field.type === "number" ? "number" : "text";
      }
      input.id = inputId;
      input.required = Boolean(field.required);
      if (typeof field.max_length === "number") input.maxLength = field.max_length;
      if (field.min_value !== undefined) input.min = String(field.min_value);
      if (field.max_value !== undefined) input.max = String(field.max_value);
      wrapper.append(labelNode, input);
      dynamic.append(wrapper);
    });
  };
  api("/applications/request-types")
    .then((result) => {
      requestTypes = Object.fromEntries(result.items.map((item) => [item.code, item]));
      type.replaceChildren(new Option("Choose a request type", ""));
      result.items.forEach((item) => type.append(new Option(item.name, item.code)));
      renderFields();
    })
    .catch((error) => showMessage(error.message, "danger"));
  type.addEventListener("change", renderFields);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const formData = {};
    const definition = requestTypes[type.value];
    if (!definition) {
      showMessage("Choose an available request type.", "warning");
      return;
    }
    definition.form_fields.forEach((field) => {
      const input = document.getElementById(`dynamic-${field.key}`);
      if (!input) return;
      if (field.type === "boolean") formData[field.key] = input.value === "true";
      else if (field.type === "number") formData[field.key] = input.value === "" ? null : Number(input.value);
      else formData[field.key] = input.value;
    });
    withBusyButton(form, async () => {
      try {
        const result = await api("/applications", {
          method: "POST",
          body: { application_type: type.value, form_data: formData },
        });
        showMessage(`Request submitted. Reference: ${result.public_id}`, "success");
        window.setTimeout(
          () => window.location.assign(`/applications/${encodeURIComponent(result.public_id)}`),
          600
        );
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
}
