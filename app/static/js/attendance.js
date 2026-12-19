"use strict";

import { api } from "./api.js";
import { node, section, showMessage, statusBadge, withBusyButton } from "./dom.js";

function table(headers, rows) {
  const wrap = node("div", undefined, "table-responsive");
  const grid = node("table", undefined, "table align-middle");
  const head = node("thead");
  const header = node("tr");
  headers.forEach((text) => header.append(node("th", text)));
  head.append(header);
  const body = node("tbody");
  rows.forEach((cells) => {
    const row = node("tr");
    cells.forEach((cell) => {
      const td = node("td");
      if (cell && typeof cell === "object" && cell.tagName) td.append(cell);
      else td.append(node("span", cell));
      row.append(td);
    });
    body.append(row);
  });
  grid.append(head, body);
  wrap.append(grid);
  return wrap;
}

async function renderStudent(root) {
  const result = await api("/attendance/my");
  const summary = node("div", undefined, "row g-3 mb-4");
  [
    ["Attendance percentage", result.attendance_percentage === null ? "Not available" : `${result.attendance_percentage}%`, "Based on saved records"],
    ["Recorded sessions", result.total, "Across enrolled fictional groups"],
  ].forEach(([title, value, meta]) => {
    const column = node("div", undefined, "col-md-6");
    const card = node("div", undefined, "stat-card");
    card.append(node("div", value, "stat-value"), node("div", title, "stat-label"), node("div", meta, "metric-meta"));
    column.append(card);
    summary.append(column);
  });
  root.append(section("My attendance overview", summary));
  const rows = result.items.map((item) => [
    item.group_title,
    item.title,
    new Date(item.session_date).toLocaleDateString(),
    statusBadge(item.status),
  ]);
  const content = rows.length
    ? table(["Group", "Session", "Date", "Status"], rows)
    : node("div", "No attendance records are available for your account yet. Attendance will appear after your group completes an attendance session.", "empty-state");
  root.append(section("Attendance history", content));
}

async function renderReviewer(root) {
  const [groupsResult, sessionsResult] = await Promise.all([
    api("/attendance/groups"),
    api("/attendance/sessions?page=1&page_size=100"),
  ]);
  const groupForm = node("form", undefined, "row g-2 align-items-end mb-3");
  const codeWrap = node("div", undefined, "col-md-3");
  const codeLabel = node("label", "Group code", "form-label");
  const code = node("input", undefined, "form-control");
  code.required = true;
  code.maxLength = 32;
  code.placeholder = "DEMO-A";
  codeWrap.append(codeLabel, code);
  const titleWrap = node("div", undefined, "col-md-4");
  const titleLabel = node("label", "Group title", "form-label");
  const title = node("input", undefined, "form-control");
  title.required = true;
  title.maxLength = 160;
  title.placeholder = "Fictional class group";
  titleWrap.append(titleLabel, title);
  const studentsWrap = node("div", undefined, "col-md-3");
  const studentsLabel = node("label", "Student ids", "form-label");
  const studentIds = node("input", undefined, "form-control");
  studentIds.placeholder = "Comma-separated";
  studentsWrap.append(studentsLabel, studentIds);
  const buttonWrap = node("div", undefined, "col-md-2 d-grid");
  const button = node("button", "Create group", "btn btn-campus");
  button.type = "submit";
  buttonWrap.append(button);
  groupForm.append(codeWrap, titleWrap, studentsWrap, buttonWrap);
  groupForm.onsubmit = async (event) => {
    event.preventDefault();
    await withBusyButton(groupForm, async () => {
      try {
        const ids = studentIds.value.split(",").map((value) => Number(value.trim())).filter(Number.isInteger);
        await api("/attendance/groups", {
          method: "POST",
          body: { code: code.value, title: title.value, student_ids: ids },
        });
        showMessage("Attendance group created.", "success");
        window.location.reload();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  };
  const groupRows = groupsResult.items.map((item) => [
    item.code,
    item.title,
    String(item.member_count),
  ]);
  const groupContent = node("div");
  groupContent.append(
    groupForm,
    groupRows.length ? table(["Code", "Title", "Members"], groupRows) : node("div", "No attendance groups or sessions are available. Create a department group, add eligible students, and schedule an attendance session.", "empty-state")
  );
  root.append(section("Authorized attendance groups", groupContent));

  const sessionForm = node("form", undefined, "row g-2 align-items-end mb-3");
  const groupSelectWrap = node("div", undefined, "col-md-4");
  const groupSelectLabel = node("label", "Group", "form-label");
  const groupSelect = node("select", undefined, "form-select");
  groupSelect.append(new Option("Choose group", ""));
  groupsResult.items.forEach((item) => groupSelect.append(new Option(`${item.code} · ${item.title}`, item.id)));
  groupSelectWrap.append(groupSelectLabel, groupSelect);
  const sessionTitleWrap = node("div", undefined, "col-md-4");
  const sessionTitleLabel = node("label", "Session title", "form-label");
  const sessionTitle = node("input", undefined, "form-control");
  sessionTitle.required = true;
  sessionTitle.placeholder = "Fictional session";
  sessionTitleWrap.append(sessionTitleLabel, sessionTitle);
  const dateWrap = node("div", undefined, "col-md-2");
  const dateLabel = node("label", "Session date", "form-label");
  const date = node("input", undefined, "form-control");
  date.type = "datetime-local";
  date.required = true;
  dateWrap.append(dateLabel, date);
  const createWrap = node("div", undefined, "col-md-2 d-grid");
  const create = node("button", "Create session", "btn btn-outline-secondary");
  create.type = "submit";
  createWrap.append(create);
  sessionForm.append(groupSelectWrap, sessionTitleWrap, dateWrap, createWrap);
  sessionForm.onsubmit = async (event) => {
    event.preventDefault();
    if (!groupSelect.value) {
      showMessage("Choose an attendance group.", "warning");
      return;
    }
    await withBusyButton(sessionForm, async () => {
      try {
        await api(`/attendance/groups/${encodeURIComponent(groupSelect.value)}/sessions`, {
          method: "POST",
          body: { title: sessionTitle.value, session_date: new Date(date.value).toISOString() },
        });
        showMessage("Attendance session created.", "success");
        window.location.reload();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  };
  root.append(section("Create attendance session", sessionForm));

  const sessionRows = sessionsResult.items.map((item) => [
    item.title,
    item.group.code,
    new Date(item.session_date).toLocaleString(),
    statusBadge(item.status),
  ]);
  root.append(
    section(
      "Attendance history",
      sessionRows.length
        ? table(["Session", "Group", "Date", "Status"], sessionRows)
        : node("div", "No attendance groups or sessions are available. Create a department group, add eligible students, and schedule an attendance session.", "empty-state")
    )
  );
  if (sessionsResult.items.length) {
    const sessionList = node("div", undefined, "row g-3");
    sessionsResult.items.forEach((item) => {
      const column = node("div", undefined, "col-md-6");
      const card = node("div", undefined, "stat-card");
      const isOpen = item.status === "open";
      card.append(
        node("div", item.title, "section-title"),
        node("div", `${item.group.code} · ${new Date(item.session_date).toLocaleString()}`, "section-copy"),
        node("div", item.status, "status-badge mt-3")
      );
      const open = node(
        "button",
        isOpen ? "Take/edit attendance" : "View attendance",
        "btn btn-outline-secondary btn-sm mt-3"
      );
      open.type = "button";
      open.addEventListener("click", () => openSessionEditor(item.id));
      card.append(open);
      column.append(card);
      sessionList.append(column);
    });
    root.append(section("Open attendance-taking interface", sessionList));
  }
}

async function openSessionEditor(sessionId) {
  try {
    const detail = await api(`/attendance/sessions/${sessionId}`);
    const isOpen = detail.session.status === "open";
    const existing = document.getElementById("attendance-session-editor");
    if (existing) existing.remove();
    const panel = node("section", undefined, "campus-card mb-4");
    panel.id = "attendance-session-editor";
    const body = node("div", undefined, "card-body p-3 p-md-4");
    body.append(
      node("h2", detail.session.title, "h5"),
      node("p", `${detail.session.group.title} · ${new Date(detail.session.session_date).toLocaleString()}`, "section-copy")
    );
    if (!isOpen) {
      body.append(
        node(
          "div",
          "This attendance session is closed. Attendance records are read-only.",
          "alert alert-info"
        )
      );
    }
    const form = node("form");
    const rows = detail.items.map((item) => {
      const wrap = node("div", undefined, "row align-items-center mb-2");
      const name = node("div", `${item.student_name} · ${item.student_number}`, "col-md-6 fw-semibold");
      const field = node("select", undefined, "form-select col-md-6");
      field.name = `student-${item.student_id}`;
      ["present", "absent", "late"].forEach((status) => field.append(new Option(status[0].toUpperCase() + status.slice(1), status)));
      field.value = item.status;
      field.disabled = !isOpen;
      const fieldColumn = node("div", undefined, "col-md-6");
      fieldColumn.append(field);
      wrap.append(name, fieldColumn);
      wrap.dataset.studentId = String(item.student_id);
      form.append(wrap);
      return { studentId: item.student_id, field };
    });
    const reason = node("textarea", undefined, "form-control mb-3");
    reason.maxLength = 500;
    reason.placeholder = "Reason for corrections (optional)";
    reason.disabled = !isOpen;
    const save = node("button", "Save attendance", "btn btn-campus");
    save.type = "submit";
    save.disabled = !isOpen;
    form.append(node("label", "Correction reason", "form-label mt-3"), reason, save);
    form.onsubmit = async (event) => {
      event.preventDefault();
      if (!isOpen) return;
      await withBusyButton(form, async () => {
        try {
          await api(`/attendance/sessions/${sessionId}/records`, {
            method: "PUT",
            body: {
              records: rows.map((row) => ({ student_id: row.studentId, status: row.field.value })),
              reason: reason.value,
            },
          });
          showMessage("Attendance saved.", "success");
        } catch (error) {
          showMessage(error.message, "danger");
        }
      });
    };
    body.append(form);
    if (isOpen) {
      const close = node("button", "Close attendance session", "btn btn-outline-secondary mt-3");
      close.type = "button";
      close.addEventListener("click", async () => {
        try {
          await api(`/attendance/sessions/${sessionId}/close`, { method: "POST", body: {} });
          showMessage("Attendance session closed.", "success");
          window.location.reload();
        } catch (error) {
          showMessage(error.message, "danger");
        }
      });
      body.append(close);
    }
    panel.append(body);
    document.getElementById("attendance-content").append(panel);
    panel.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    showMessage(error.message, "danger");
  }
}

async function renderAdministrator(root) {
  const result = await api("/attendance/admin/overview");
  const rows = result.items.map((item) => [
    item.code,
    item.title,
    String(item.session_count),
    String(item.record_count),
    item.attendance_percentage === null ? "Not available" : `${item.attendance_percentage}%`,
  ]);
  root.append(
    section(
      "Department attendance overview",
      rows.length
        ? table(["Code", "Group", "Sessions", "Records", "Present/Late"], rows)
        : node("div", "No attendance sessions or group summaries exist yet. Review department attendance after reviewers create and complete attendance sessions.", "empty-state")
    )
  );
}

export async function loadAttendancePage(root, role) {
  root.replaceChildren();
  try {
    if (role === "student") await renderStudent(root);
    else if (role === "reviewer") await renderReviewer(root);
    else if (role === "administrator") await renderAdministrator(root);
    else showMessage("Attendance is not available for this account.", "danger", root);
  } catch (error) {
    if (
      error?.status === 503
      && error?.data?.error?.code === "attendance_migration_pending"
    ) {
      root.append(node(
        "div",
        "Attendance Management is not yet enabled for this database. The required database migration is pending. An administrator must complete the approved database upgrade before attendance functionality becomes available.",
        "alert alert-warning"
      ));
      return;
    }
    showMessage(error.message, "danger", root);
  }
}
