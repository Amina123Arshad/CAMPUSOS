"use strict";

import { renderAssistantPanel } from "./ai.js";
import { api } from "./api.js";
import { renderApplicationTable, renderPagination } from "./applications.js";
import { getCurrentUser, setNavigation } from "./auth.js";
import {
  linkButton,
  label,
  metricCard,
  node,
  quickAction,
  section,
  showMessage,
  statusBadge,
  withBusyButton,
} from "./dom.js";

export function renderProfilePanel() {
  const user = getCurrentUser();
  const readOnly = node("dl", undefined, "row mb-4");
  const profileDetails = {
    "Student number": user.student_number,
    "Department": user.department?.name,
    "Degree or program": user.degree_program,
    "Admission year": user.admission_year,
    "Current semester": user.current_semester,
    "Enrollment status": user.enrollment_status,
    "Account status": user.is_active ? "Active" : "Inactive",
    "Account created": user.created_at ? new Date(user.created_at).toLocaleDateString() : "—",
  };
  Object.entries(profileDetails).forEach(([key, value]) => {
    readOnly.append(
      node("dt", key, "col-sm-5 text-secondary"),
      node("dd", value === null || value === undefined || value === "" ? "—" : value, "col-sm-7 detail-value")
    );
  });
  const form = node("form");
  form.id = "profile-form";
  const nameField = node("div", undefined, "mb-3");
  const labelNode = node("label", "Full name", "form-label");
  labelNode.htmlFor = "profile-name";
  const input = node("input", undefined, "form-control");
  input.id = "profile-name";
  input.name = "full_name";
  input.maxLength = 160;
  input.required = true;
  input.value = user.full_name;
  nameField.append(labelNode, input);
  const contactField = node("div", undefined, "mb-3");
  const contactLabel = node("label", "Contact number", "form-label");
  contactLabel.htmlFor = "profile-contact";
  const contact = node("input", undefined, "form-control");
  contact.id = "profile-contact";
  contact.name = "contact_number";
  contact.type = "tel";
  contact.maxLength = 40;
  contact.value = user.contact_number || "";
  contactField.append(contactLabel, contact);
  const button = node("button", "Save profile", "btn btn-outline-secondary btn-sm");
  button.type = "submit";
  form.append(nameField, contactField, button);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    withBusyButton(form, async () => {
      try {
        const result = await api("/users/me", {
          method: "PATCH",
          body: { full_name: input.value, contact_number: contact.value },
        });
        setNavigation(result.user);
        showMessage("Profile updated.", "success");
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  const correction = node("form", undefined, "mt-4");
  correction.id = "profile-correction-form";
  correction.append(node("h3", "Request an official profile correction", "h6"));
  correction.append(node("p", "Official academic and identity changes require administrator approval.", "section-copy"));
  const fieldLabel = node("label", "Field", "form-label");
  fieldLabel.htmlFor = "correction-field";
  const fieldSelect = node("select", undefined, "form-select mb-3");
  fieldSelect.id = "correction-field";
  fieldSelect.append(new Option("Select a field", ""));
  [
    ["Full name", "full_name"],
    ["Student number", "student_number"],
    ["Degree or program", "degree_program"],
    ["Admission year", "admission_year"],
    ["Current semester", "current_semester"],
    ["Enrollment status", "enrollment_status"],
  ].forEach(([label, value]) => fieldSelect.append(new Option(label, value)));
  const proposedLabel = node("label", "Proposed value", "form-label");
  proposedLabel.htmlFor = "correction-proposed";
  const proposed = node("input", undefined, "form-control mb-3");
  proposed.id = "correction-proposed";
  proposed.maxLength = 2000;
  proposed.required = true;
  const reasonLabel = node("label", "Reason", "form-label");
  reasonLabel.htmlFor = "correction-reason";
  const reason = node("textarea", undefined, "form-control mb-3");
  reason.id = "correction-reason";
  reason.rows = 3;
  reason.maxLength = 2000;
  reason.required = true;
  const correctionButton = node("button", "Submit correction request", "btn btn-outline-secondary");
  correctionButton.type = "submit";
  correction.append(fieldLabel, fieldSelect, proposedLabel, proposed, reasonLabel, reason, correctionButton);
  correction.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!fieldSelect.value) {
      showMessage("Select a profile field.", "warning");
      return;
    }
    if (!window.confirm("Submit this profile correction for review?")) return;
    withBusyButton(correction, async () => {
      try {
        await api("/applications", {
          method: "POST",
          body: {
            application_type: "profile_correction",
            form_data: {
              field_name: fieldSelect.value,
              proposed_value: proposed.value,
              reason: reason.value,
            },
          },
        });
        showMessage("Profile correction submitted.", "success");
        window.location.reload();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  const hero = node("div", undefined, "profile-hero");
  const avatar = node(
    "div",
    initials(user.full_name),
    "profile-hero-avatar"
  );
  avatar.setAttribute("aria-hidden", "true");
  const identity = node("div", undefined, "profile-hero-copy");
  identity.append(
    node("h2", user.full_name, "profile-hero-name"),
    node(
      "p",
      `${user.student_number || "No student number"} · ${user.department?.name || "Department not assigned"}`,
      "profile-hero-meta"
    )
  );
  const badges = node("div", undefined, "profile-hero-badges");
  badges.append(statusBadge(user.is_active ? "active" : "inactive"), statusBadge(label(user.role)));
  const actions = node("div", undefined, "profile-hero-actions");
  const viewProfile = node("a", "Open full profile", "btn btn-outline-secondary");
  viewProfile.href = "/profile";
  actions.append(viewProfile);
  hero.append(avatar, identity, badges, actions);

  const grid = node("div", undefined, "profile-overview-grid");
  const personal = section(
    "Personal information",
    profileValueList([
      ["Full name", user.full_name],
      ["Email", user.email],
      ["Contact number", user.contact_number],
    ])
  );
  personal.classList.add("profile-overview-card");
  const academic = section(
    "Academic information",
    profileValueList([
      ["Student number", user.student_number],
      ["Department", user.department?.name],
      ["Degree or program", user.degree_program],
      ["Current semester", user.current_semester],
    ])
  );
  academic.classList.add("profile-overview-card");
  const account = section(
    "Account information",
    profileValueList([
      ["Role", label(user.role)],
      ["Account status", user.is_active ? "Active" : "Inactive"],
      ["Account created", user.created_at ? new Date(user.created_at).toLocaleDateString() : "—"],
    ])
  );
  account.classList.add("profile-overview-card");
  grid.append(personal, academic, account);

  const editPanel = node("div", undefined, "profile-edit-panel");
  const editGrid = node("div", undefined, "profile-form-grid");
  editGrid.append(nameField, contactField);
  form.replaceChildren(editGrid, button);
  const actionsRow = node("div", undefined, "profile-form-actions");
  const cancel = node("button", "Cancel", "btn btn-outline-secondary");
  cancel.type = "button";
  cancel.addEventListener("click", () => {
    input.value = user.full_name;
    contact.value = user.contact_number || "";
  });
  actionsRow.append(button, cancel);
  form.replaceChildren(editGrid, actionsRow);
  editPanel.append(node("h3", "Edit permitted profile fields", "h5 mb-3"), form);
  editPanel.append(correction);

  const content = node("div", undefined, "profile-page");
  content.append(hero, grid, editPanel);
  return section("Profile", content);
}

function initials(name) {
  return String(name || "")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase() || "ST";
}

function profileValueList(values) {
  const list = node("dl", undefined, "profile-values");
  values.forEach(([labelText, value]) => {
    list.append(
      node("dt", labelText, "profile-value-label"),
      node(
        "dd",
        value === null || value === undefined || value === "" ? "—" : value,
        "profile-value"
      )
    );
  });
  return list;
}

function createProfileEditForm(user, onSaved) {
  const form = node("form", undefined, "profile-edit-form");
  form.id = "profile-form";
  form.hidden = true;
  const heading = node("h2", "Edit permitted profile fields", "h5 mb-1");
  const copy = node(
    "p",
    "Full name and contact number can be updated here. Official academic and identity fields remain read-only.",
    "section-copy mb-4"
  );
  const nameLabel = node("label", "Full name", "form-label");
  nameLabel.htmlFor = "profile-edit-name";
  const name = node("input", undefined, "form-control");
  name.id = "profile-edit-name";
  name.name = "full_name";
  name.maxLength = 160;
  name.required = true;
  name.value = user.full_name;
  const contactLabel = node("label", "Contact number", "form-label");
  contactLabel.htmlFor = "profile-edit-contact";
  const contact = node("input", undefined, "form-control");
  contact.id = "profile-edit-contact";
  contact.name = "contact_number";
  contact.type = "tel";
  contact.maxLength = 40;
  contact.value = user.contact_number || "";
  const actions = node("div", undefined, "profile-form-actions");
  const save = node("button", "Save changes", "btn btn-campus");
  save.type = "submit";
  const cancel = node("button", "Cancel", "btn btn-outline-secondary");
  cancel.type = "button";
  cancel.addEventListener("click", () => {
    name.value = user.full_name;
    contact.value = user.contact_number || "";
    form.hidden = true;
  });
  actions.append(save, cancel);
  form.append(
    heading,
    copy,
    node("div", undefined, "profile-form-grid"),
  );
  const grid = form.querySelector(".profile-form-grid");
  const nameWrapper = node("div");
  nameWrapper.append(nameLabel, name);
  const contactWrapper = node("div");
  contactWrapper.append(contactLabel, contact);
  grid.append(nameWrapper, contactWrapper);
  form.append(actions);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    withBusyButton(form, async () => {
      try {
        const result = await api("/users/me", {
          method: "PATCH",
          body: { full_name: name.value, contact_number: contact.value },
        });
        setNavigation(result.user);
        showMessage("Profile updated.", "success");
        onSaved();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  return form;
}

function createProfileCorrectionForm() {
  const form = node("form", undefined, "profile-correction-form");
  form.id = "profile-correction-form";
  form.hidden = true;
  form.append(
    node("h2", "Request an official profile correction", "h5 mb-1"),
    node(
      "p",
      "Official academic and identity changes require administrator review. This request does not change your profile immediately.",
      "section-copy mb-4"
    )
  );
  const fieldLabel = node("label", "Field requiring correction", "form-label");
  fieldLabel.htmlFor = "profile-correction-field";
  const field = node("select", undefined, "form-select");
  field.id = "profile-correction-field";
  field.required = true;
  field.append(new Option("Select a field", ""));
  [
    ["Full name", "full_name"],
    ["Student number", "student_number"],
    ["Degree or program", "degree_program"],
    ["Admission year", "admission_year"],
    ["Current semester", "current_semester"],
    ["Enrollment status", "enrollment_status"],
  ].forEach(([labelText, value]) => field.append(new Option(labelText, value)));
  const proposedLabel = node("label", "Proposed value", "form-label");
  proposedLabel.htmlFor = "profile-correction-proposed";
  const proposed = node("input", undefined, "form-control");
  proposed.id = "profile-correction-proposed";
  proposed.maxLength = 2000;
  proposed.required = true;
  const reasonLabel = node("label", "Reason", "form-label");
  reasonLabel.htmlFor = "profile-correction-reason";
  const reason = node("textarea", undefined, "form-control");
  reason.id = "profile-correction-reason";
  reason.rows = 3;
  reason.maxLength = 2000;
  reason.required = true;
  const fieldWrapper = node("div");
  fieldWrapper.append(fieldLabel, field);
  const proposedWrapper = node("div");
  proposedWrapper.append(proposedLabel, proposed);
  const reasonWrapper = node("div");
  reasonWrapper.append(reasonLabel, reason);
  form.append(
    node("div", undefined, "profile-form-grid"),
  );
  const grid = form.querySelector(".profile-form-grid");
  grid.append(fieldWrapper, proposedWrapper, reasonWrapper);
  const actions = node("div", undefined, "profile-form-actions");
  const submit = node("button", "Submit correction request", "btn btn-campus");
  submit.type = "submit";
  const cancel = node("button", "Cancel", "btn btn-outline-secondary");
  cancel.type = "button";
  cancel.addEventListener("click", () => {
    form.reset();
    form.hidden = true;
  });
  actions.append(submit, cancel);
  form.append(actions);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    if (!window.confirm("Submit this official profile correction for review?")) return;
    withBusyButton(form, async () => {
      try {
        await api("/applications", {
          method: "POST",
          body: {
            application_type: "profile_correction",
            form_data: {
              field_name: field.value,
              proposed_value: proposed.value,
              reason: reason.value,
            },
          },
        });
        showMessage("Profile correction submitted.", "success");
        window.location.reload();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  return form;
}

function profileHeader(user, editForm, correctionForm) {
  const header = node("section", undefined, "profile-hero");
  const avatar = node("div", initials(user.full_name), "profile-hero-avatar");
  avatar.setAttribute("aria-hidden", "true");
  const identity = node("div", undefined, "profile-hero-copy");
  identity.append(
    node("p", "Student profile", "eyebrow mb-1"),
    node("h1", user.full_name, "profile-hero-name"),
    node(
      "p",
      `${user.student_number || "Student number unavailable"} · ${user.department?.name || "Department unavailable"}`,
      "profile-hero-meta"
    )
  );
  const badges = node("div", undefined, "profile-hero-badges");
  badges.append(
    statusBadge(user.role),
    statusBadge(user.is_active ? "active" : "inactive")
  );
  const actions = node("div", undefined, "profile-hero-actions");
  const edit = node("button", "Edit profile", "btn btn-campus");
  edit.type = "button";
  edit.addEventListener("click", () => {
    editForm.hidden = false;
    correctionForm.hidden = true;
    editForm.querySelector("input")?.focus();
  });
  const correction = node("button", "Request official correction", "btn btn-outline-secondary");
  correction.type = "button";
  correction.addEventListener("click", () => {
    correctionForm.hidden = false;
    editForm.hidden = true;
    correctionForm.querySelector("select")?.focus();
  });
  actions.append(edit, correction);
  header.append(avatar, identity, badges, actions);
  return header;
}

function profileOverview(user) {
  const grid = node("div", undefined, "profile-overview-grid");
  const personal = section(
    "Personal information",
    profileValueList([
      ["Full name", user.full_name],
      ["Email", user.email],
      ["Contact number", user.contact_number],
    ])
  );
  const academic = section(
    "Academic information",
    profileValueList([
      ["Student number", user.student_number],
      ["Department", user.department?.name],
      ["Degree or program", user.degree_program],
      ["Admission year", user.admission_year],
      ["Current semester", user.current_semester],
      ["Enrollment status", user.enrollment_status],
    ])
  );
  const account = section(
    "Account information",
    profileValueList([
      ["Role", label(user.role)],
      ["Account status", user.is_active ? "Active" : "Inactive"],
      ["Created", user.created_at ? new Date(user.created_at).toLocaleDateString() : "—"],
    ])
  );
  personal.classList.add("profile-overview-card");
  academic.classList.add("profile-overview-card");
  account.classList.add("profile-overview-card");
  grid.append(personal, academic, account);
  return grid;
}

function profileCompletion(user) {
  const coreFields = [user.full_name, user.email, user.student_number, user.department?.name];
  const completed = coreFields.filter(Boolean).length;
  const optionalFields = [
    user.contact_number,
    user.degree_program,
    user.admission_year,
    user.current_semester,
    user.enrollment_status,
  ];
  const optionalCompleted = optionalFields.filter(Boolean).length;
  const panel = node("section", undefined, "profile-completion-card");
  panel.append(
    node("p", "Profile completeness", "eyebrow mb-1"),
    node("div", `${completed} of ${coreFields.length} core fields available`, "profile-completion-value"),
    node(
      "p",
      `${optionalCompleted} of ${optionalFields.length} optional fields provided. Optional fields are not required for account access.`,
      "section-copy mb-0"
    )
  );
  return panel;
}

function correctionStatusPanel(history) {
  const panel = node("section", undefined, "profile-correction-status");
  panel.append(node("p", "Official correction workflow", "eyebrow mb-1"));
  if (!history || !history.items?.length) {
    panel.append(
      node("h2", "No correction request yet", "h5 mb-1"),
      node("p", "Use the action above when official academic or identity information needs review.", "section-copy mb-0")
    );
    return panel;
  }
  const latest = history.items[0];
  panel.append(
    node("h2", "Latest correction request", "h5 mb-1"),
    node("p", `Reference: ${latest.public_id}`, "small text-secondary mb-1"),
    statusBadge(latest.status)
  );
  return panel;
}

async function renderProfilePage(root, user, correctionHistory) {
  root.replaceChildren();
  const editForm = createProfileEditForm(user, () => loadProfilePage(root));
  const correctionForm = createProfileCorrectionForm();
  const page = node("div", undefined, "profile-page");
  page.append(
    profileHeader(user, editForm, correctionForm),
    profileCompletion(user),
    profileOverview(user),
    correctionStatusPanel(correctionHistory)
  );
  const editPanel = node("section", undefined, "profile-edit-panel");
  editPanel.append(editForm, correctionForm);
  page.append(editPanel);
  root.append(page);
}

export async function loadProfilePage(root) {
  if (!root) return;
  root.replaceChildren(node("div", "Loading profile…", "loading-panel"));
  try {
    const result = await api("/users/me");
    setNavigation(result.user);
    let correctionHistory = null;
    try {
      correctionHistory = await api(
        "/applications?application_type=profile_correction&page=1&page_size=100"
      );
    } catch (error) {
      showMessage(
        `Correction history is unavailable: ${error.message}`,
        "warning"
      );
    }
    await renderProfilePage(root, result.user, correctionHistory);
  } catch (error) {
    root.replaceChildren();
    showMessage(error.message, "danger", root);
  }
}

export async function loadStudentDashboard(root) {
  const user = getCurrentUser();
  const list = node("div");
  const pagination = node("div");
  let awaitingMetric = null;
  let completedMetric = null;
  const loadPage = async (page) => {
    const result = await api(`/applications?page=${page}&page_size=100`);
    const awaiting = result.items.filter((item) =>
      ["submitted", "under_review"].includes(item.status)
    ).length;
    const completed = result.items.filter((item) =>
      ["approved", "rejected"].includes(item.status)
    ).length;
    if (awaitingMetric) {
      awaitingMetric.querySelector(".stat-value").textContent = String(awaiting);
    }
    if (completedMetric) {
      completedMetric.querySelector(".stat-value").textContent = String(completed);
    }
    renderApplicationTable(list, result.items, "You have not submitted any requests yet.");
    renderPagination(pagination, result, loadPage);
    return result;
  };
  const result = await loadPage(1);
  const heading = document.getElementById("welcome-text");
  if (heading) heading.textContent = `Welcome, ${user.full_name}. Track requests and submit new ones here.`;
  root.replaceChildren();
  const metrics = node("div", undefined, "row g-3 mb-4");
  const metricDefinitions = [
    ["Your requests", result.total, "Across all application pages"],
    ["Awaiting on this page", result.items.filter((item) => ["submitted", "under_review"].includes(item.status)).length, "Current page only"],
    ["Completed on this page", result.items.filter((item) => ["approved", "rejected"].includes(item.status)).length, "Current page only"],
  ];
  metricDefinitions.forEach(([title, value, meta], index) => {
    const { column, card } = metricCard(title, value, meta);
    metrics.append(column);
    if (index === 1) awaitingMetric = card;
    if (index === 2) completedMetric = card;
  });
  const overview = node("div", undefined, "workspace-grid");
  overview.append(section("Application overview", metrics));

  const profileFields = [
    user.full_name,
    user.email,
    user.student_number,
    user.department?.name,
    user.contact_number,
    user.degree_program,
    user.admission_year,
    user.current_semester,
    user.enrollment_status,
  ];
  const completedFields = profileFields.filter(Boolean).length;
  const completion = Math.round((completedFields / profileFields.length) * 100);
  const profileCompletion = node("div");
  profileCompletion.append(
    node("div", `${completion}% complete`, "fw-semibold mb-2"),
    node("p", "Completion uses the profile fields stored in your account.", "section-copy")
  );
  const progress = node("div", undefined, "progress-track");
  progress.setAttribute("role", "progressbar");
  progress.setAttribute("aria-valuemin", "0");
  progress.setAttribute("aria-valuemax", "100");
  progress.setAttribute("aria-valuenow", String(completion));
  const fill = node("div", undefined, "progress-fill");
  fill.style.width = `${completion}%`;
  progress.append(fill);
  profileCompletion.append(progress);
  profileCompletion.className = "mb-0";
  const profileCard = section("Profile completion", profileCompletion);

  const quickActions = node("div", undefined, "d-grid gap-2");
  quickActions.append(
    quickAction("Submit a request", "Start a character certificate, leave, or document request", "/applications/new"),
    quickAction("View application history", "Jump to your current application list", "#application-history"),
    quickAction("Ask the campus assistant", "Use fictional policy documents for grounded answers", "#campus-assistant")
  );
  const quickCard = section("Quick actions", quickActions);
  const split = node("div", undefined, "workspace-grid");
  profileCard.className = "campus-card mb-0";
  quickCard.className = "campus-card mb-0";
  profileCard.classList.add("overview-secondary");
  quickCard.classList.add("overview-primary");
  split.append(profileCard, quickCard);
  root.append(overview, split);

  const applicationPanel = node("div");
  applicationPanel.append(list, pagination);
  root.append(renderProfilePanel());
  const historySection = section("Application history", applicationPanel, linkButton("New request", "/applications/new"));
  historySection.id = "application-history";
  root.append(historySection);
  const assistantSection = renderAssistantPanel();
  assistantSection.id = "campus-assistant";
  root.append(assistantSection);
}
