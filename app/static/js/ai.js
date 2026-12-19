"use strict";

import { api } from "./api.js";
import {
  AI_GENERATED_DISCLOSURE,
  label,
  node,
  renderKeyValueList,
  section,
  showMessage,
  withBusyButton,
} from "./dom.js";

export function renderManagementInsights(insights) {
  const content = node("div");
  content.append(
    node("p", "Deterministic local explanation", "fw-semibold mb-1"),
    node("p", insights.explanation, "mb-3"),
    node("p", "Calculated metrics", "fw-semibold mb-2"),
    renderKeyValueList({
      total_applications: insights.metrics.total_applications,
      pending_applications: insights.metrics.pending_applications,
    }),
    node("p", "Applications by type", "fw-semibold mb-2"),
    renderKeyValueList(insights.metrics.by_type),
    node("p", "Applications by status", "fw-semibold mb-2"),
    renderKeyValueList(insights.metrics.by_status),
    node(
      "p",
      "Management explanations use these database-calculated metrics locally.",
      "small text-secondary mb-0"
    )
  );
  return section("Management insights", content);
}

export function renderManagementInsightsUnavailable() {
  const content = node("div");
  content.append(
    node("p", "Management insights are currently unavailable.", "mb-1"),
    node("p", "The dashboard statistics and application management tools remain available.", "small text-secondary mb-0")
  );
  return section("Management insights", content);
}

export function renderAssistantPanel() {
  const form = node("form");
  const labelNode = node("label", "Ask about fictional campus procedures", "form-label");
  const input = node("textarea", undefined, "form-control mb-3");
  input.rows = 3;
  input.maxLength = 1000;
  input.required = true;
  const disclosure = node(
    "p",
    "Local retrieval is used by default. If Gemini is enabled, your question and relevant demonstration policy excerpts may be sent to the external provider. Do not submit personal data.",
    "small text-secondary"
  );
  const button = node("button", "Ask campus assistant", "btn btn-campus");
  button.type = "submit";
  const responsePanel = node("div", undefined, "mt-3");
  form.append(labelNode, input, disclosure, button, responsePanel);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    await withBusyButton(form, async () => {
      try {
        responsePanel.replaceChildren(node("p", "Retrieving demonstration policy evidence…", "text-secondary"));
        const result = await api("/ai/assistant", {
          method: "POST",
          body: { question: input.value },
        });
        responsePanel.replaceChildren();
        responsePanel.append(node("p", result.answer, "mb-2"));
        if (result.evidence_strength) {
          responsePanel.append(
            node(
              "p",
              `Evidence strength: ${label(result.evidence_strength)}`,
              "small text-secondary mb-1"
            )
          );
        }
        if (result.abstained) {
          responsePanel.append(
            node(
              "p",
              "The assistant abstained because the available evidence was insufficient.",
              "small text-secondary mb-1"
            )
          );
        }
        if (result.provider === "gemini") {
          responsePanel.append(node("p", AI_GENERATED_DISCLOSURE, "small text-secondary"));
        }
        const sourceList = node("ul", undefined, "small text-secondary");
        result.sources.forEach((source) =>
          sourceList.append(
            node(
              "li",
              `${source.title}${source.category ? ` · ${label(source.category)}` : ""}${source.chunk_index !== undefined ? ` · chunk ${Number(source.chunk_index) + 1}` : ""}`
            )
          )
        );
        if (result.sources.length) {
          responsePanel.append(node("p", "Sources", "fw-semibold mb-1"), sourceList);
        }
        responsePanel.append(
          node("p", `Answer mode: ${label(result.provider)}`, "small text-secondary mb-0")
        );
      } catch (error) {
        responsePanel.replaceChildren();
        showMessage(error.message, "danger", responsePanel);
      }
    });
  });
  return section("Campus AI Assistant", form);
}

export function renderApplicationSummary(publicId) {
  const form = node("form");
  const notice = node(
    "p",
    "Application summaries and reviewer assistance are deterministic and processed locally. Verify summaries against the original records.",
    "small text-secondary"
  );
  const button = node("button", "Generate application summary", "btn btn-outline-secondary");
  button.type = "submit";
  const resultPanel = node("div", undefined, "mt-3");
  form.append(notice, button, resultPanel);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    await withBusyButton(form, async () => {
      try {
        resultPanel.replaceChildren(node("p", "Generating summary…", "text-secondary"));
        const result = await api(
          `/ai/applications/${encodeURIComponent(publicId)}/summary`,
          { method: "POST" }
        );
        resultPanel.replaceChildren(
          node("p", result.summary),
          node("p", result.disclosure, "small text-secondary mb-0")
        );
      } catch (error) {
        resultPanel.replaceChildren();
        showMessage(error.message, "danger", resultPanel);
      }
    });
  });
  return section("AI application summary", form);
}
