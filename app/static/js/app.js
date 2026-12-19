"use strict";

import { loadAdminDashboard } from "./admin.js";
import { initNewApplication, loadApplicationDetail } from "./applications.js";
import { loadAuditPage } from "./audit.js";
import {
  initLogin,
  initRegistration,
  loadSession,
  logoutUser,
} from "./auth.js";
import { api } from "./api.js";
import { label, node, section, showMessage, statusBadge } from "./dom.js";
import { initNotifications } from "./notifications.js";
import { loadReviewerDashboard } from "./reviewer.js";
import { loadStudentDashboard } from "./student.js";
import { loadProfilePage } from "./student.js";
import { initVerify } from "./verify.js";
import { loadAttendancePage } from "./attendance.js";
import {
  loadResourceDetail,
  loadResourcesPage,
  loadReviewerBookingQueue,
  loadBookingDetail,
} from "./resources.js";

const BREADCRUMB_LABELS = {
  dashboard: "Dashboard",
  "new-application": "New request",
  "application-detail": "Application details",
  audit: "Audit history",
  "department-detail": "Department details",
  "staff-directory": "Faculty & staff",
  resources: "Resources",
  "resource-detail": "Resource details",
  "reviewer-bookings": "Booking queue",
  "booking-detail": "Booking details",
  verify: "Certificate verification",
  attendance: "Attendance",
  login: "Sign in",
  register: "Student registration",
  profile: "Student profile",
};

function setupShellChrome(page) {
  const themeToggle = document.querySelector("[data-theme-toggle]");
  const themeLabel = document.querySelector("[data-theme-toggle-label]");
  const applyTheme = (theme, persist = false) => {
    const normalized = theme === "dark" ? "dark" : "light";
    document.documentElement.dataset.theme = normalized;
    document.documentElement.style.colorScheme = normalized;
    const dark = normalized === "dark";
    if (themeToggle) {
      themeToggle.setAttribute("aria-pressed", String(dark));
      themeToggle.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
      themeToggle.title = dark ? "Switch to light mode" : "Switch to dark mode";
    }
    if (themeLabel) themeLabel.textContent = dark ? "Light" : "Dark";
    if (persist) {
      try {
        window.localStorage.setItem("campusos-theme", normalized);
      } catch (_error) {}
    }
  };
  applyTheme(document.documentElement.dataset.theme || "light");
  themeToggle?.addEventListener("click", () => {
    applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark", true);
  });

  const sidebarToggle = document.querySelector("[data-sidebar-toggle]");
  const sidebarOverlay = document.querySelector("[data-sidebar-overlay]");
  const closeSidebar = () => {
    document.body.classList.remove("sidebar-open");
    if (sidebarToggle) sidebarToggle.setAttribute("aria-expanded", "false");
  };
  if (sidebarToggle) {
    sidebarToggle.addEventListener("click", () => {
      const open = document.body.classList.toggle("sidebar-open");
      sidebarToggle.setAttribute("aria-expanded", String(open));
      if (open) {
        const firstLink = document.querySelector("#application-sidebar a:not([hidden])");
        firstLink?.focus();
      }
    });
  }

  if (sidebarOverlay) sidebarOverlay.addEventListener("click", closeSidebar);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.body.classList.contains("sidebar-open")) {
      closeSidebar();
      sidebarToggle?.focus();
    }
  });
  document.querySelectorAll(".sidebar-link").forEach((link) =>
    link.addEventListener("click", closeSidebar)
  );
  document.querySelectorAll("[data-password-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.passwordToggle);
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      button.textContent = show ? "Hide" : "Show";
      button.setAttribute("aria-label", show ? "Hide password" : "Show password");
      button.setAttribute("aria-pressed", String(show));
    });
  });

  const breadcrumb = document.querySelector("[data-breadcrumb]");
  if (breadcrumb) {
    breadcrumb.textContent = BREADCRUMB_LABELS[page] || "Workspace";
  }

  document.querySelector("[data-logout]")?.addEventListener("click", logoutUser);
}

async function loadDepartmentDetail() {
  const root = document.getElementById("department-detail");
  if (!root) return;
  const departmentId = document.body.dataset.departmentId;
  try {
    const result = await api(`/departments/${encodeURIComponent(departmentId)}`);
    root.replaceChildren();
    const department = result.department;
    const context = document.getElementById("department-detail-context");
    if (context) context.textContent = `${department.name} · ${department.code}`;
    const details = node("dl", undefined, "row");
    [
      ["Department", department.name],
      ["Code", department.code],
      ["Status", department.is_active ? "Active" : "Inactive"],
      ["Description", department.description],
      ["Office location", department.office_location],
      ["Contact email", department.contact_email],
      ["Contact number", department.contact_number],
      ["Students", result.student_count],
      ["Reviewers", result.reviewer_count],
      ["Pending applications", result.pending_count],
      ["Active directory entries", result.active_directory_count],
    ].forEach(([key, value]) => {
      details.append(
        node("dt", key, "col-sm-4 text-secondary"),
        node("dd", value === null || value === undefined || value === "" ? "—" : value, "col-sm-8 detail-value")
      );
    });
    root.append(section("Department information", details));
  } catch (error) {
    root.replaceChildren();
    showMessage(error.message, "danger", root);
  }
}

async function loadStaffDirectory() {
  const root = document.getElementById("staff-directory-content");
  if (!root) return;
  try {
    const [result, departments] = await Promise.all([
      api("/staff-directory?page=1&page_size=100"),
      api("/departments"),
    ]);
    const departmentNames = new Map(
      departments.items.map((department) => [department.id, department.name])
    );
    root.replaceChildren();
    root.append(node(
      "div",
      "SYNTHETIC DEMONSTRATION DATA — NOT OFFICIAL COMSATS UNIVERSITY RECORDS.",
      "demo-notice mb-3"
    ));
    const toolbar = node("div", undefined, "data-toolbar mb-3");
    const searchWrap = node("div");
    const searchLabel = node("label", "Search directory", "form-label");
    searchLabel.htmlFor = "staff-directory-search";
    const search = node("input", undefined, "form-control");
    search.id = "staff-directory-search";
    search.type = "search";
    search.placeholder = "Name or designation";
    searchWrap.append(searchLabel, search);
    const categoryWrap = node("div");
    const categoryLabel = node("label", "Category", "form-label");
    categoryLabel.htmlFor = "staff-directory-category";
    const category = node("select", undefined, "form-select");
    category.id = "staff-directory-category";
    category.append(
      new Option("All categories", ""),
      new Option("Faculty", "faculty"),
      new Option("Staff", "staff"),
      new Option("Administration", "administration")
    );
    categoryWrap.append(categoryLabel, category);
    toolbar.append(searchWrap, categoryWrap);
    root.append(toolbar);
    if (!result.items.length) {
      root.append(node(
        "div",
        "Directory records have not been added yet. Administrators can add authorised directory entries or load synthetic demonstration records.",
        "empty-state"
      ));
      return;
    }
    const table = node("div", undefined, "table-responsive");
    const grid = node("table", undefined, "table align-middle");
    const head = node("thead");
    const header = node("tr");
    ["Name", "Designation", "Department", "Category", "Contact", "Status"].forEach((text) =>
      header.append(node("th", text))
    );
    head.append(header);
    const body = node("tbody");
    const renderRows = () => {
      body.replaceChildren();
      const query = search.value.trim().toLowerCase();
      const categoryValue = category.value;
      const visible = result.items.filter((entry) => {
        const matchesQuery = `${entry.display_name} ${entry.designation || ""}`.toLowerCase().includes(query);
        const matchesCategory = !categoryValue || entry.category === categoryValue;
        return matchesQuery && matchesCategory;
      });
      if (!visible.length) {
        body.append();
        table.replaceChildren(node("div", "No directory entries match these filters.", "empty-state"));
        return;
      }
      table.replaceChildren(grid);
      visible.forEach((entry) => {
      const row = node("tr");
      row.append(
        node("td", entry.display_name),
        node("td", entry.designation || "—"),
        node("td", departmentNames.get(entry.department_id) || "—"),
        node("td", label(entry.category)),
        node("td", entry.public_email || entry.public_phone || "—"),
      );
      const statusCell = node("td");
      statusCell.append(statusBadge(entry.is_active ? "active" : "inactive"));
      if (
        String(entry.public_email || "").endsWith(".invalid")
        || String(entry.designation || "").toLowerCase().includes("synthetic")
      ) {
        const provenance = node("span", " · Synthetic", "small text-secondary");
        statusCell.append(provenance);
      }
      row.append(statusCell);
      body.append(row);
      });
    };
    search.addEventListener("input", renderRows);
    category.addEventListener("change", renderRows);
    renderRows();
    grid.append(head, body);
    table.append(grid);
    root.append(section("Verified directory", table));
  } catch (error) {
    root.replaceChildren();
    showMessage(error.message, "danger", root);
  }
}

async function initDashboard() {
  const root = document.getElementById("dashboard-content");
  try {
    const session = await loadSession();
    initNotifications();
    if (session.user.role === "student") await loadStudentDashboard(root);
    else if (session.user.role === "reviewer") await loadReviewerDashboard(root);
    else if (session.user.role === "administrator") await loadAdminDashboard(root);
    else window.location.assign("/login");
  } catch (_error) {
    window.location.assign("/login");
  }
}

async function initialize() {
  const page = document.body.dataset.page;
  setupShellChrome(page);

  if (page === "login") initLogin();
  if (page === "register") await initRegistration();
  if (page === "verify") initVerify();
  if (page === "attendance") {
    try {
      const session = await loadSession();
      initNotifications();
      await loadAttendancePage(
        document.getElementById("attendance-content"),
        session.user.role
      );
    } catch (_error) {
      window.location.assign("/login");
    }
  }
  if (page === "dashboard") await initDashboard();
  if (page === "profile") {
    try {
      const session = await loadSession();
      initNotifications();
      if (session.user.role !== "student") {
        window.location.assign("/");
        return;
      }
      await loadProfilePage(document.getElementById("profile-content"));
    } catch (_error) {
      window.location.assign("/login");
    }
  }
  if (page === "department-detail") {
    loadSession().then(() => initNotifications()).catch(() => {});
    await loadDepartmentDetail();
  }
  if (page === "staff-directory") {
    loadSession().then(() => initNotifications()).catch(() => {});
    await loadStaffDirectory();
  }
  if (page === "resources") {
    try {
      await loadSession();
      initNotifications();
      await loadResourcesPage(document.getElementById("resources-content"));
    } catch (_error) {
      window.location.assign("/login");
    }
  }
  if (page === "resource-detail") {
    try {
      await loadSession();
      initNotifications();
      await loadResourceDetail(document.getElementById("resource-detail"));
    } catch (_error) {
      window.location.assign("/login");
    }
  }
  if (page === "reviewer-bookings") {
    try {
      const session = await loadSession();
      if (session.user.role !== "reviewer") {
        window.location.assign("/");
        return;
      }
      initNotifications();
      await loadReviewerBookingQueue(document.getElementById("reviewer-bookings"));
    } catch (_error) {
      window.location.assign("/login");
    }
  }
  if (page === "booking-detail") {
    try {
      await loadSession();
      initNotifications();
      await loadBookingDetail(document.getElementById("booking-detail"));
    } catch (_error) {
      window.location.assign("/login");
    }
  }

  if (page === "new-application" || page === "application-detail" || page === "audit") {
    try {
      const session = await loadSession();
      initNotifications();
      if (page === "new-application") {
        if (session.user.role !== "student") {
          window.location.assign("/");
          return;
        }
        initNewApplication();
      } else if (page === "audit") {
        if (session.user.role !== "administrator") {
          window.location.assign("/");
          return;
        }
        await loadAuditPage(document.getElementById("audit-content"));
      } else {
        await loadApplicationDetail();
      }
    } catch (_error) {
      window.location.assign("/login");
    }
  }
}

initialize().catch((error) => {
  console.error(error);
  showMessage(
    error?.message || (error ? String(error) : "The page could not be initialized. Refresh and try again."),
    "danger"
  );
});
