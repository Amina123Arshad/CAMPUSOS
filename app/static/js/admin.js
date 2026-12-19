"use strict";

import {
  renderManagementInsights,
  renderManagementInsightsUnavailable,
} from "./ai.js";
import { api } from "./api.js";
import { renderApplicationTable, renderPagination } from "./applications.js";
import { label, node, section, showMessage, statCard, statusBadge, withBusyButton } from "./dom.js";

export function renderAdminFilters(departments) {
  const form = node("form", undefined, "row g-2 align-items-end mb-3");
  const startColumn = node("div", undefined, "col-md-2");
  const startLabel = node("label", "Start date", "form-label");
  const start = node("input", undefined, "form-control");
  start.type = "date";
  startColumn.append(startLabel, start);
  const endColumn = node("div", undefined, "col-md-2");
  const endLabel = node("label", "End date", "form-label");
  const end = node("input", undefined, "form-control");
  end.type = "date";
  endColumn.append(endLabel, end);
  const statusColumn = node("div", undefined, "col-md-2");
  const statusLabel = node("label", "Status", "form-label");
  const status = node("select", undefined, "form-select");
  status.append(new Option("All statuses", ""));
  ["submitted", "under_review", "approved", "rejected"].forEach((value) =>
    status.append(new Option(label(value), value))
  );
  statusColumn.append(statusLabel, status);
  const typeColumn = node("div", undefined, "col-md-2");
  const typeLabel = node("label", "Request type", "form-label");
  const type = node("select", undefined, "form-select");
  type.append(new Option("All types", ""));
  ["character_certificate", "leave", "document_request", "profile_correction"].forEach((value) =>
    type.append(new Option(label(value), value))
  );
  typeColumn.append(typeLabel, type);
  const departmentColumn = node("div", undefined, "col-md-2");
  const departmentLabel = node("label", "Department", "form-label");
  const department = node("select", undefined, "form-select");
  department.append(new Option("All departments", ""));
  departments.forEach((item) => department.append(new Option(item.name, item.id)));
  departmentColumn.append(departmentLabel, department);
  const buttonColumn = node("div", undefined, "col-md-2");
  const button = node("button", "Apply filters", "btn btn-outline-secondary w-100");
  button.type = "submit";
  buttonColumn.append(button);
  form.append(startColumn, endColumn, statusColumn, typeColumn, departmentColumn, buttonColumn);
  const panelContent = node("div");
  const list = node("div");
  const pagination = node("div");
  let filters = new URLSearchParams();
  const loadPage = async (page) => {
    const params = new URLSearchParams(filters);
    params.set("page", String(page));
    params.set("page_size", "100");
    const result = await api(`/admin/applications?${params}`);
    renderApplicationTable(list, result.items, "No applications match these filters.");
    renderPagination(pagination, result, loadPage);
  };
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    await withBusyButton(form, async () => {
      try {
        filters = new URLSearchParams();
        if (start.value) filters.set("start", start.value);
        if (end.value) filters.set("end", end.value);
        if (status.value) filters.set("status", status.value);
        if (type.value) filters.set("application_type", type.value);
        if (department.value) filters.set("department_id", department.value);
        await loadPage(1);
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  panelContent.append(form, list, pagination);
  return section("Filter application queue", panelContent);
}

export function renderDepartmentPanel(departments) {
  const wrapper = node("div");
  const form = node("form", undefined, "row g-2 mb-3");
  const codeLabel = node("label", "Department code", "form-label");
  codeLabel.htmlFor = "department-code";
  const code = node("input", undefined, "form-control");
  code.id = "department-code";
  code.placeholder = "Department code";
  code.maxLength = 32;
  code.required = true;
  const nameLabel = node("label", "Department name", "form-label");
  nameLabel.htmlFor = "department-name";
  const name = node("input", undefined, "form-control");
  name.id = "department-name";
  name.placeholder = "Department name";
  name.maxLength = 120;
  name.required = true;
  const codeColumn = node("div", undefined, "col-md-4");
  codeColumn.append(codeLabel, code);
  const nameColumn = node("div", undefined, "col-md-5");
  nameColumn.append(nameLabel, name);
  const buttonColumn = node("div", undefined, "col-md-3");
  buttonColumn.className = "col-md-3 d-grid";
  const button = node("button", "Add department", "btn btn-outline-secondary w-100");
  button.type = "submit";
  buttonColumn.append(button);
  form.append(codeColumn, nameColumn, buttonColumn);

  const tools = node("div", undefined, "data-toolbar");
  const searchWrap = node("div");
  const searchLabel = node("label", "Search departments", "form-label");
  searchLabel.htmlFor = "department-search";
  const search = node("input", undefined, "form-control");
  search.id = "department-search";
  search.type = "search";
  search.placeholder = "Name or code";
  searchWrap.append(searchLabel, search);
  const statusWrap = node("div");
  const statusLabel = node("label", "Status", "form-label");
  statusLabel.htmlFor = "department-status-filter";
  const statusFilter = node("select", undefined, "form-select");
  statusFilter.id = "department-status-filter";
  statusFilter.append(new Option("All departments", "all"), new Option("Active", "active"), new Option("Inactive", "inactive"));
  statusWrap.append(statusLabel, statusFilter);
  tools.append(searchWrap, statusWrap);

  const table = node("div", undefined, "table-responsive");
  const refresh = (items) => {
    table.replaceChildren();
    const query = search.value.trim().toLowerCase();
    const status = statusFilter.value;
    const visible = items.filter((item) => {
      const matchesQuery = `${item.name} ${item.code}`.toLowerCase().includes(query);
      const matchesStatus = status === "all" || (status === "active" ? item.is_active : !item.is_active);
      return matchesQuery && matchesStatus;
    });
    if (!visible.length) {
      table.append(node("div", "No departments match these filters.", "empty-state"));
      return;
    }
    const grid = node("table", undefined, "table align-middle");
    const head = node("thead");
    const header = node("tr");
    ["Department", "Code", "Status", "Actions"].forEach((text) => header.append(node("th", text)));
    head.append(header);
    const body = node("tbody");
    visible.forEach((item) => {
      const row = node("tr");
      const nameCell = node("td");
      const detailLink = node("a", item.name, "fw-semibold");
      detailLink.href = `/departments/${item.id}`;
      const nameInput = node("input", undefined, "form-control mt-2");
      nameInput.value = item.name;
      nameInput.maxLength = 120;
      nameInput.setAttribute("aria-label", `Name for ${item.name}`);
      nameCell.append(detailLink, nameInput);
      row.append(nameCell);
      row.append(node("td", item.code, "font-monospace"));
      const statusCell = node("td");
      statusCell.append(statusBadge(item.is_active ? "active" : "inactive"));
      if (
        item.is_synthetic
        || String(item.public_email || "").endsWith(".invalid")
        || String(item.designation || "").toLowerCase().includes("synthetic")
      ) {
        statusCell.append(node("span", " · Synthetic", "small text-secondary"));
      }
      row.append(statusCell);
      const actions = node("td");
      actions.className = "d-flex flex-wrap gap-2";
      const save = node("button", "Save", "btn btn-sm btn-outline-secondary");
      save.classList.add("admin-save-button");
      save.type = "button";
      save.addEventListener("click", async () => {
        if (!nameInput.value.trim()) {
          showMessage("Department name is required.", "warning");
          return;
        }
        try {
          const result = await api(`/departments/${item.id}`, {
            method: "PATCH",
            body: { name: nameInput.value.trim() },
          });
          item.name = result.name;
          showMessage("Department updated.", "success");
          refresh(items);
        } catch (error) {
          showMessage(error.message, "danger");
        }
      });
      const toggle = node("button", item.is_active ? "Deactivate" : "Activate", "btn btn-sm btn-outline-secondary");
      toggle.classList.add(item.is_active ? "admin-deactivate-button" : "admin-activate-button");
      toggle.type = "button";
      toggle.addEventListener("click", async () => {
        try {
          const result = await api(`/departments/${item.id}`, {
            method: "PATCH",
            body: { is_active: !item.is_active },
          });
          item.is_active = result.is_active;
          showMessage(result.is_active ? "Department activated." : "Department deactivated.", "success");
          refresh(items);
        } catch (error) {
          showMessage(error.message, "danger");
        }
      });
      actions.append(save, toggle);
      row.append(actions);
      body.append(row);
    });
    grid.append(head, body);
    table.append(grid);
  };
  refresh(departments);
  search.addEventListener("input", () => refresh(departments));
  statusFilter.addEventListener("change", () => refresh(departments));
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    await withBusyButton(form, async () => {
      try {
        const item = await api("/departments", {
          method: "POST",
          body: { code: code.value, name: name.value },
        });
        departments.push(item);
        refresh(departments);
        form.reset();
        showMessage("Department created.", "success");
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  wrapper.append(form, tools, table);
  return section("Department management", wrapper);
}

export function renderRequestTypePanel(items, departments) {
  const wrapper = node("div");
  const table = node("div", undefined, "table-responsive");
  const grid = node("table", undefined, "table align-middle");
  const head = node("thead");
  const header = node("tr");
  ["Code", "Name", "Category", "Status", "Routing", "Fields", "Actions"].forEach((text) => header.append(node("th", text)));
  head.append(header);
  const body = node("tbody");
  items.forEach((item) => {
    const row = node("tr");
    row.append(
      node("td", item.code, "font-monospace"),
      node("td", item.name),
      node("td", label(item.category)),
    );
    const statusCell = node("td");
    statusCell.append(statusBadge(item.is_active ? "active" : "inactive"));
    row.append(statusCell);
    const route = departments.find((department) => department.id === item.routing_department_id);
    row.append(
      node("td", route?.name || "Student department"),
      node("td", String((item.form_fields || []).length)),
    );
    const toggle = node("button", item.is_active ? "Deactivate" : "Activate", "btn btn-sm btn-outline-secondary");
    toggle.classList.add(item.is_active ? "admin-deactivate-button" : "admin-activate-button");
    toggle.type = "button";
    toggle.addEventListener("click", async () => {
      try {
        await api(`/admin/request-types/${encodeURIComponent(item.code)}`, {
          method: "PATCH",
          body: { is_active: !item.is_active },
        });
        showMessage("Request type updated.", "success");
        window.location.reload();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
    const action = node("td");
    action.append(toggle);
    row.append(action);
    body.append(row);
  });
  grid.append(head, body);
  table.append(grid);
  wrapper.append(table);
  return section("Request type catalogue", wrapper);
}

export function renderStaffDirectoryPanel(entries, departments) {
  const wrapper = node("div");
  const form = node("form", undefined, "row g-2 mb-3");
  const name = node("input", undefined, "form-control");
  name.placeholder = "Display name";
  name.required = true;
  const designation = node("input", undefined, "form-control");
  designation.placeholder = "Designation";
  const department = node("select", undefined, "form-select");
  department.append(new Option("Choose department", ""));
  departments.forEach((item) => department.append(new Option(item.name, item.id)));
  const category = node("select", undefined, "form-select");
  category.append(new Option("Faculty", "faculty"), new Option("Staff", "staff"), new Option("Administration", "administration"));
  const nameCol = node("div", undefined, "col-md-3");
  nameCol.append(name);
  const designationCol = node("div", undefined, "col-md-3");
  designationCol.append(designation);
  const departmentCol = node("div", undefined, "col-md-3");
  departmentCol.append(department);
  const categoryCol = node("div", undefined, "col-md-2");
  categoryCol.append(category);
  const buttonCol = node("div", undefined, "col-md-1 d-grid");
  const button = node("button", "Add", "btn btn-outline-secondary");
  button.type = "submit";
  buttonCol.append(button);
  form.append(nameCol, designationCol, departmentCol, categoryCol, buttonCol);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!department.value) {
      showMessage("Choose a department.", "warning");
      return;
    }
    await withBusyButton(form, async () => {
      try {
        await api("/staff-directory", {
          method: "POST",
          body: {
            display_name: name.value,
            designation: designation.value || null,
            department_id: Number(department.value),
            category: category.value,
          },
        });
        showMessage("Directory entry created.", "success");
        window.location.reload();
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
  const table = node("div", undefined, "table-responsive");
  if (!entries.length) {
    table.append(node("div", "No verified directory entries have been created.", "empty-state"));
  } else {
    const grid = node("table", undefined, "table align-middle");
    const head = node("thead");
    const header = node("tr");
    ["Name", "Designation", "Department", "Category", "Status", "Actions"].forEach((text) => header.append(node("th", text)));
    head.append(header);
    const body = node("tbody");
    entries.forEach((item) => {
      const row = node("tr");
      row.append(
        node("td", item.display_name),
        node("td", item.designation || "—"),
        node("td", departments.find((d) => d.id === item.department_id)?.name || "—"),
        node("td", label(item.category)),
      );
      const statusCell = node("td");
      statusCell.append(statusBadge(item.is_active ? "active" : "inactive"));
      row.append(statusCell);
      const actions = node("td");
      const toggle = node("button", item.is_active ? "Deactivate" : "Activate", "btn btn-sm btn-outline-secondary");
      toggle.classList.add(item.is_active ? "admin-deactivate-button" : "admin-activate-button");
      toggle.type = "button";
      toggle.addEventListener("click", async () => {
        try {
          await api(`/staff-directory/${item.id}`, {
            method: "PATCH",
            body: { is_active: !item.is_active },
          });
          showMessage("Directory entry updated.", "success");
          window.location.reload();
        } catch (error) {
          showMessage(error.message, "danger");
        }
      });
      actions.append(toggle);
      row.append(actions);
      body.append(row);
    });
    grid.append(head, body);
    table.append(grid);
  }
  wrapper.append(form, table);
  return section("Faculty and staff directory", wrapper);
}

export async function loadAdminDashboard(root) {
  const [stats, applicationAnalytics, resourceAnalytics, applications, departments, requestTypes, staff, forecast] = await Promise.all([
    api("/admin/dashboard/stats"),
    api("/admin/analytics/overview"),
    api("/admin/analytics/resources"),
    api("/admin/applications?page=1&page_size=100"),
    api("/departments?active_only=false"),
    api("/admin/request-types"),
    api("/staff-directory?active_only=false&page=1&page_size=100"),
    api("/admin/forecast/application-workload?horizon_days=7&lookback_days=28").catch(() => null),
  ]);
  const heading = document.getElementById("welcome-text");
  if (heading) heading.textContent = "Operational workload calculated from CAMPUSOS records.";
  const cards = node("div", undefined, "row g-3 mb-4");
  [
    ["Total applications", stats.total_applications],
    ["Pending", stats.pending_applications],
    ["Under review", stats.by_status.under_review],
    ["Approved", stats.by_status.approved],
    ["Rejected", stats.by_status.rejected],
    ["Active departments", departments.items.filter((item) => item.is_active).length],
  ].forEach(([title, value]) => {
    const column = node("div", undefined, "col-6 col-lg");
    column.append(statCard(title, value));
    cards.append(column);
  });
  root.replaceChildren(section("Operational overview", cards));

  const byType = node("div", undefined, "d-flex flex-wrap gap-3");
  Object.entries(stats.by_type).forEach(([type, count]) => {
    byType.append(statCard(label(type), count));
  });
  root.append(section("Applications by request type", byType));
  const age = node("div", undefined, "d-flex flex-wrap gap-3");
  Object.entries(stats.pending_age_buckets).forEach(([bucket, count]) => {
    age.append(statCard(label(bucket), count));
  });
  root.append(section("Pending request age", age));
  const processingCards = node("div", undefined, "row g-3");
  [
    ["Completed applications", applicationAnalytics.processing_time.count],
    ["Average elapsed hours", applicationAnalytics.processing_time.average_hours ?? "Not available"],
    ["Median elapsed hours", applicationAnalytics.processing_time.median_hours ?? "Not available"],
  ].forEach(([title, value]) => {
    const column = node("div", undefined, "col-12 col-md-4");
    column.append(statCard(title, value));
    processingCards.append(column);
  });
  root.append(section("Submission-to-decision elapsed time", processingCards));
  if (forecast) {
    const forecastContent = node("div");
    if (forecast.estimate_available) {
      forecastContent.append(
        node("p", "Explainable baseline forecast", "section-title mb-1"),
        node("p", forecast.forecasts.map((item) => `${item.date}: ${item.estimated_application_count}`).join(" · "), "section-copy mb-2"),
        node("p", `Method: ${forecast.method}. Data source: ${forecast.data_source}.`, "small text-secondary mb-0")
      );
    } else {
      forecastContent.append(
        node("p", forecast.reason, "section-title mb-1"),
        node("p", "No estimate was produced from insufficient database observations.", "section-copy mb-0")
      );
    }
    root.append(section("7-day application workload estimate", forecastContent));
  }

  const departmentTable = node("div", undefined, "table-responsive");
  if (!applicationAnalytics.departments.length) {
    departmentTable.append(node("div", "No department data is available.", "empty-state"));
  } else {
    const table = node("table", undefined, "table align-middle");
    const head = node("thead");
    const header = node("tr");
    ["Department", "Total", "Pending", "Approved", "Rejected", "Median hours"].forEach((text) =>
      header.append(node("th", text))
    );
    head.append(header);
    const body = node("tbody");
    applicationAnalytics.departments.forEach((item) => {
      const row = node("tr");
      [
        item.department.name,
        item.total_applications,
        item.pending_applications,
        item.approved,
        item.rejected,
        item.processing_time.median_hours ?? "—",
      ].forEach((value) => row.append(node("td", String(value))));
      body.append(row);
    });
    table.append(head, body);
    departmentTable.append(table);
  }
  const departmentWorkloadSection = section("Department workload", departmentTable);
  departmentWorkloadSection.id = "department-workload";
  root.append(departmentWorkloadSection);

  const resourceCards = node("div", undefined, "row g-3");
  [
    ["Active resources", resourceAnalytics.active_resources],
    ["Approved booked hours", resourceAnalytics.approved_booked_hours],
    ["Available hours excluding maintenance", resourceAnalytics.available_operating_hours_excluding_maintenance],
    ["Utilization", resourceAnalytics.utilization_percent === null ? "Not available" : `${resourceAnalytics.utilization_percent}%`],
  ].forEach(([title, value]) => {
    const column = node("div", undefined, "col-6 col-lg");
    column.append(statCard(title, value));
    resourceCards.append(column);
  });
  root.append(section("Campus resource utilization", resourceCards));

  const exportRow = node("div", undefined, "d-flex flex-wrap gap-2 mb-4");
  const exportApplications = node("a", "Export filtered applications CSV", "btn btn-outline-secondary");
  exportApplications.href = "/api/v1/admin/reports/applications.csv";
  exportApplications.setAttribute("download", "");
  const exportResources = node("a", "Open resource report API", "btn btn-outline-secondary");
  exportResources.href = "/api/v1/admin/analytics/resources";
  exportRow.append(exportApplications, exportResources);
  root.append(section("Reports", exportRow));

  const insightsSlot = node("div");
  insightsSlot.append(section("Management insights", node("p", "Loading management insights…", "text-secondary")));
  root.append(insightsSlot);
  api("/ai/management-insights")
    .then((insights) => insightsSlot.replaceChildren(renderManagementInsights(insights)))
    .catch(() => insightsSlot.replaceChildren(renderManagementInsightsUnavailable()));
  root.append(renderAdminFilters(departments.items));
  const list = node("div");
  const pagination = node("div");
  const loadPage = async (page) => {
    const result = await api(`/admin/applications?page=${page}&page_size=100`);
    renderApplicationTable(list, result.items, "There are no applications yet.");
    renderPagination(pagination, result, loadPage);
  };
  renderApplicationTable(list, applications.items, "There are no applications yet.");
  renderPagination(pagination, applications, loadPage);
  const panelContent = node("div");
  panelContent.append(list, pagination);
  const recentSection = section("Recent application activity", panelContent);
  recentSection.id = "application-overview";
  root.append(recentSection);
  const departmentSection = renderDepartmentPanel(departments.items);
  departmentSection.id = "department-management";
  root.append(
    renderRequestTypePanel(requestTypes.items, departments.items),
    renderStaffDirectoryPanel(staff.items, departments.items),
    departmentSection,
  );
}
