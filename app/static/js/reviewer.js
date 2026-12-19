"use strict";

import { api } from "./api.js";
import { renderApplicationTable, renderPagination } from "./applications.js";
import { getCurrentUser } from "./auth.js";
import { metricCard, node, section } from "./dom.js";

export async function loadReviewerDashboard(root) {
  const user = getCurrentUser();
  let analytics = null;
  try {
    analytics = await api("/reviewer/analytics/overview");
  } catch (_error) {
    analytics = null;
  }
  const list = node("div");
  const pagination = node("div");
  let dashboardResult = null;
  let pendingMetric = null;
  let underReviewMetric = null;
  const loadPage = async (page) => {
    const result = await api(`/reviewer/applications?page=${page}&page_size=100`);
    dashboardResult = result;
    const pending = result.items.filter((item) => item.status === "submitted").length;
    const underReview = result.items.filter((item) => item.status === "under_review").length;
    if (pendingMetric) {
      pendingMetric.querySelector(".stat-value").textContent = String(pending);
    }
    if (underReviewMetric) {
      underReviewMetric.querySelector(".stat-value").textContent = String(underReview);
    }
    renderApplicationTable(list, result.items, "No applications are waiting in your department.");
    renderPagination(pagination, result, loadPage);
  };
  await loadPage(1);
  const heading = document.getElementById("welcome-text");
  if (heading) {
    heading.textContent = `Review queue · ${user.department?.name || "Assigned department"}`;
  }
  root.replaceChildren();
  const metrics = node("div", undefined, "row g-3 mb-4");
  const metricDefinitions = [
    ["Department queue", dashboardResult.total, "All applications in your department"],
    ["Pending on this page", dashboardResult.items.filter((item) => item.status === "submitted").length, "Current page only"],
    ["Under review on this page", dashboardResult.items.filter((item) => item.status === "under_review").length, "Current page only"],
  ];
  metricDefinitions.forEach(([title, value, meta], index) => {
    const { column, card } = metricCard(title, value, meta);
    metrics.append(column);
    if (index === 1) pendingMetric = card;
    if (index === 2) underReviewMetric = card;
  });
  root.append(section("Department overview", metrics));

  if (analytics) {
    const analyticsCards = node("div", undefined, "row g-3 mb-4");
    [
      ["Department pending", analytics.pending_applications, "Current status workload"],
      ["Awaiting student information", analytics.backlog.awaiting_student_information, "Information-requested applications"],
      ["Median elapsed hours", analytics.processing_time.median_hours ?? "Not available", "Submission-to-final-decision only"],
    ].forEach(([title, value, meta]) => {
      const { column } = metricCard(title, value, meta);
      analyticsCards.append(column);
    });
    const analyticsSection = section("Department analytics", analyticsCards);
    analyticsSection.id = "department-analytics";
    root.append(analyticsSection);
  }

  try {
    const forecast = await api("/reviewer/forecast/application-workload?horizon_days=7&lookback_days=28");
    const forecastContent = node("div");
    if (forecast.estimate_available) {
      const days = forecast.forecasts.map((item) => `${item.date}: ${item.estimated_application_count}`).join(" · ");
      forecastContent.append(
        node("p", "Explainable baseline forecast", "section-title mb-1"),
        node("p", days, "section-copy mb-2"),
        node("p", `Method: ${forecast.method}. Data source: ${forecast.data_source}.`, "small text-secondary mb-0")
      );
    } else {
      forecastContent.append(
        node("p", forecast.reason, "section-title mb-1"),
        node("p", "No estimate was produced from insufficient database observations.", "section-copy mb-0")
      );
    }
    root.append(section("7-day application workload estimate", forecastContent));
  } catch (_error) {
    root.append(section("7-day application workload estimate", node("p", "The forecast is unavailable.", "section-copy mb-0")));
  }

  const exportLink = node("a", "Export department application CSV", "btn btn-outline-secondary mb-4");
  exportLink.href = "/api/v1/reviewer/reports/applications.csv";
  exportLink.setAttribute("download", "");
  root.append(section("Department reports", exportLink));

  const department = node("div");
  department.append(
    node("p", user.department?.name || "Assigned department", "section-title mb-1"),
    node("p", "You can review only applications assigned to this department.", "section-copy mb-0")
  );
  const departmentCard = section("Assigned department", department);
  departmentCard.className = "campus-card department-strip";
  root.append(departmentCard);

  const panelContent = node("div");
  panelContent.append(list, pagination);
  root.append(section("Recent department applications", panelContent));
}
