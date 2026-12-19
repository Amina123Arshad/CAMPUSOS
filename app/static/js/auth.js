"use strict";

import { api, clearCsrfToken, setCsrfToken } from "./api.js";
import { formValues, label, showMessage, withBusyButton } from "./dom.js";

let currentUser = null;

export function getCurrentUser() {
  return currentUser;
}

export function setCurrentUser(user) {
  currentUser = user;
}

export function setNavigation(user) {
  currentUser = user;
  const page = document.body?.dataset?.page || "";
  const name = document.getElementById("nav-user");
  const logout = document.querySelector("[data-logout]");
  const topbarUser = document.querySelector("[data-topbar-user]");
  const profileMenu = document.querySelector("[data-profile-menu]");
  const profileName = document.querySelector("[data-profile-name]");
  const profileRole = document.querySelector("[data-profile-role]");
  const profileAvatar = document.querySelector("[data-profile-avatar]");

  document.querySelectorAll("[data-auth-link]").forEach((item) => {
    item.hidden = !user;
  });
  document.querySelectorAll("[data-public-link]").forEach((item) => {
    item.hidden = Boolean(user);
  });
  document.querySelectorAll("[data-student-link]").forEach((item) => {
    item.hidden = !user || user.role !== "student";
  });
  document.querySelectorAll("[data-admin-link]").forEach((item) => {
    item.hidden = !user || user.role !== "administrator";
  });
  document.querySelectorAll("[data-reviewer-link]").forEach((item) => {
    item.hidden = !user || user.role !== "reviewer";
  });
  document.querySelectorAll("[data-nav-dashboard]").forEach((item) => {
    item.classList.toggle("active", page === "dashboard");
  });
  document.querySelectorAll("[data-nav-new-request]").forEach((item) => {
    item.classList.toggle("active", page === "new-application");
  });
  document.querySelectorAll("[data-nav-profile]").forEach((item) => {
    item.classList.toggle("active", page === "profile");
  });
  document.querySelectorAll("[data-nav-audit]").forEach((item) => {
    item.classList.toggle("active", page === "audit");
  });
  const notificationMenu = document.querySelector("[data-notification-menu]");
  if (notificationMenu) notificationMenu.hidden = !user;
  if (name) {
    name.hidden = !user;
    name.textContent = user ? `${user.full_name} · ${label(user.role)}` : "";
  }
  if (topbarUser) {
    topbarUser.hidden = !user;
    topbarUser.textContent = user ? `${user.full_name} · ${label(user.role)}` : "";
  }
  if (profileMenu) profileMenu.hidden = !user;
  if (profileName) profileName.textContent = user ? user.full_name : "";
  if (profileRole) profileRole.textContent = user ? label(user.role) : "";
  if (profileAvatar) {
    profileAvatar.textContent = user
      ? user.full_name
          .split(/\s+/)
          .filter(Boolean)
          .slice(0, 2)
          .map((part) => part[0])
          .join("")
          .toUpperCase()
      : "C";
  }
  if (logout) logout.hidden = !user;
}

export async function loadSession() {
  const session = await api("/auth/session");
  setCsrfToken(session.csrf_token);
  setNavigation(session.user);
  return session;
}

export async function logoutUser() {
  try {
    await api("/auth/logout", { method: "POST" });
  } finally {
    clearCsrfToken();
    currentUser = null;
    window.location.assign("/login");
  }
}

export function initLogin() {
  const form = document.getElementById("login-form");
  const roleHeading = document.getElementById("login-role-heading");
  const submitButton = form.querySelector('button[type="submit"]');
  const registrationLink = document.getElementById("student-registration-link");
  const privilegedGuidance = document.getElementById("privileged-account-guidance");
  const roleNames = {
    student: "Student",
    reviewer: "Reviewer",
    administrator: "Administrator",
  };
  const updateRolePresentation = () => {
    const selectedRole = form.querySelector('input[name="expected_role"]:checked')?.value;
    const roleName = roleNames[selectedRole];
    if (!roleName) return;
    roleHeading.textContent = `${roleName} Portal sign in`;
    submitButton.textContent = `Sign in as ${roleName}`;
    registrationLink.hidden = selectedRole !== "student";
    privilegedGuidance.hidden = selectedRole === "student";
  };

  form.querySelectorAll('input[name="expected_role"]').forEach((input) => {
    input.addEventListener("change", updateRolePresentation);
  });
  updateRolePresentation();

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    withBusyButton(form, async () => {
      try {
        const result = await api("/auth/login", {
          method: "POST",
          body: formValues(form),
        });
        setCsrfToken(result.csrf_token);
        window.location.assign("/");
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
}

export async function initRegistration() {
  const form = document.getElementById("register-form");
  const departmentSelect = document.getElementById("register-department");
  try {
    const result = await api("/departments");
    departmentSelect.replaceChildren(new Option("Choose a department", ""));
    result.items.forEach((item) => {
      departmentSelect.append(new Option(item.name, item.id));
    });
    if (!result.items.length) {
      departmentSelect.replaceChildren(new Option("No active departments", ""));
      showMessage("Registration is temporarily unavailable because no departments are active.", "warning");
    }
  } catch (error) {
    departmentSelect.replaceChildren(new Option("Unable to load departments", ""));
    showMessage(error.message, "danger");
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    withBusyButton(form, async () => {
      try {
        const values = formValues(form);
        values.department_id = Number(values.department_id);
        await api("/auth/register", { method: "POST", body: values });
        showMessage("Account created. You can now sign in.", "success");
        window.setTimeout(() => window.location.assign("/login"), 900);
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
  });
}
