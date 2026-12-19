"use strict";

import { api } from "./api.js";
import { label, node, showMessage, withBusyButton } from "./dom.js";

export function initVerify() {
  const form = document.getElementById("verify-form");
  const resultPanel = document.getElementById("verification-result");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    withBusyButton(form, async () => {
      try {
        const code = document.getElementById("verification-code").value.trim();
        const result = await api(
          `/public/certificates/verify/${encodeURIComponent(code)}`
        );
        resultPanel.replaceChildren();
        if (!result.valid) {
          resultPanel.append(node("div", "No matching demonstration certificate was found.", "alert alert-warning"));
          return;
        }
        const notice = node("div", "DEMONSTRATION ONLY — NOT AN OFFICIAL UNIVERSITY CERTIFICATE", "demo-notice mb-3");
        const details = node("div", undefined, "card campus-card");
        details.append(
          node("div", `Certificate ${result.certificate_number}`, "card-body fw-semibold"),
          node("div", `${label(result.certificate_type)} · Issued ${new Date(result.issued_at).toLocaleString()}`, "card-body pt-0")
        );
        resultPanel.append(notice, details);
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
}
