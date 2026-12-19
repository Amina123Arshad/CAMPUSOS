"use strict";

import { api } from "./api.js";
import { node } from "./dom.js";

let initialized = false;
let currentUnreadOnly = false;
let currentPage = 1;

export function safeInternalLink(link) {
  if (typeof link !== "string") return null;
  const trimmed = link.trim();
  if (!trimmed || trimmed.startsWith("//") || !/^\/[a-zA-Z0-9/_-]*$/.test(trimmed)) {
    return null;
  }
  return trimmed;
}

export function formatNotificationTime(isoString) {
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return "—";
  const diffSeconds = Math.floor((Date.now() - date.getTime()) / 1000);
  if (diffSeconds < 60) return "Just now";
  if (diffSeconds < 3600) return `${Math.floor(diffSeconds / 60)}m ago`;
  if (diffSeconds < 86400) return `${Math.floor(diffSeconds / 3600)}h ago`;
  if (diffSeconds < 604800) return `${Math.floor(diffSeconds / 86400)}d ago`;
  return date.toLocaleDateString();
}

function getElements() {
  return {
    menu: document.querySelector("[data-notification-menu]"),
    toggle: document.querySelector("[data-notification-toggle]"),
    badge: document.querySelector("[data-notification-badge]"),
    panel: document.querySelector("[data-notification-panel]"),
  };
}

export function updateUnreadBadge(count) {
  const { badge, toggle } = getElements();
  const safeCount = Math.max(0, Number(count) || 0);
  if (badge) {
    badge.hidden = safeCount === 0;
    badge.textContent = safeCount > 99 ? "99+" : String(safeCount);
  }
  if (toggle) {
    toggle.setAttribute(
      "aria-label",
      safeCount > 0 ? `Notifications (${safeCount} unread)` : "Notifications"
    );
  }
}

export async function refreshUnreadCount() {
  const { menu } = getElements();
  if (!menu || menu.hidden) return 0;
  try {
    const result = await api("/notifications/unread-count");
    updateUnreadBadge(result.unread_count);
    return result.unread_count;
  } catch (_error) {
    return 0;
  }
}

function renderPanelShell(panel, bodyContent, unreadCount) {
  panel.replaceChildren();
  const header = node("div", undefined, "notification-panel-header");
  const titleGroup = node("div", undefined, "d-flex align-items-center gap-2");
  titleGroup.append(node("h2", "Notifications", "h6 mb-0"));
  if (unreadCount > 0) {
    titleGroup.append(
      node("span", `${unreadCount} unread`, "badge rounded-pill text-bg-light border")
    );
  }

  const controls = node("div", undefined, "notification-panel-controls");
  const allBtn = node(
    "button",
    "All",
    `btn btn-sm ${currentUnreadOnly ? "btn-outline-secondary" : "btn-campus"}`
  );
  allBtn.type = "button";
  allBtn.addEventListener("click", () => {
    currentUnreadOnly = false;
    currentPage = 1;
    loadNotificationPanel();
  });

  const unreadBtn = node(
    "button",
    "Unread",
    `btn btn-sm ${currentUnreadOnly ? "btn-campus" : "btn-outline-secondary"}`
  );
  unreadBtn.type = "button";
  unreadBtn.addEventListener("click", () => {
    currentUnreadOnly = true;
    currentPage = 1;
    loadNotificationPanel();
  });

  const markAllBtn = node("button", "Mark all read", "btn btn-sm btn-outline-secondary");
  markAllBtn.type = "button";
  markAllBtn.disabled = unreadCount <= 0;
  markAllBtn.addEventListener("click", async () => {
    markAllBtn.disabled = true;
    try {
      await api("/notifications/read-all", { method: "POST" });
      updateUnreadBadge(0);
      await loadNotificationPanel();
    } catch (_error) {
      markAllBtn.disabled = false;
    }
  });

  controls.append(allBtn, unreadBtn, markAllBtn);
  header.append(titleGroup, controls);
  panel.append(header, bodyContent);
}

function buildNotificationItem(item) {
  const row = node(
    "article",
    undefined,
    `notification-item ${item.is_read ? "is-read" : "is-unread"}`
  );
  const top = node("div", undefined, "notification-item-top");
  const titleWrap = node("div", undefined, "notification-item-title-wrap");
  if (!item.is_read) {
    const dot = node("span", undefined, "notification-dot");
    dot.setAttribute("aria-hidden", "true");
    titleWrap.append(dot);
  }
  titleWrap.append(node("span", item.title, "notification-item-title"));

  const timeNode = node(
    "time",
    formatNotificationTime(item.created_at),
    "notification-item-time"
  );
  timeNode.dateTime = item.created_at;
  timeNode.title = new Date(item.created_at).toLocaleString();
  top.append(titleWrap, timeNode);

  const message = node("p", item.message, "notification-item-message");
  const actions = node("div", undefined, "notification-item-actions");

  const safeLink = safeInternalLink(item.internal_link);
  if (safeLink) {
    const openLink = node("a", "Open", "notification-action-link");
    openLink.href = safeLink;
    openLink.addEventListener("click", async (event) => {
      if (!item.is_read) {
        event.preventDefault();
        try {
          const result = await api(`/notifications/${item.id}/read`, { method: "POST" });
          updateUnreadBadge(result.unread_count);
        } catch (_error) {
          // Proceed with navigation even if read state update encounters a transient error.
        }
        window.location.assign(safeLink);
      }
    });
    actions.append(openLink);
  }

  if (!item.is_read) {
    const readButton = node("button", "Mark as read", "notification-action-btn");
    readButton.type = "button";
    readButton.addEventListener("click", async () => {
      readButton.disabled = true;
      try {
        const result = await api(`/notifications/${item.id}/read`, { method: "POST" });
        updateUnreadBadge(result.unread_count);
        await loadNotificationPanel();
      } catch (_error) {
        readButton.disabled = false;
      }
    });
    actions.append(readButton);
  }

  row.append(top, message);
  if (actions.children.length > 0) row.append(actions);
  return row;
}

export async function loadNotificationPanel() {
  const { panel } = getElements();
  if (!panel) return;

  const loading = node("div", "Loading notifications…", "notification-state");
  renderPanelShell(panel, loading, 0);

  try {
    const params = new URLSearchParams({
      page: String(currentPage),
      page_size: "15",
      unread_only: String(currentUnreadOnly),
    });
    const result = await api(`/notifications?${params}`);
    updateUnreadBadge(result.unread_count);

    if (!result.items.length) {
      const empty = node(
        "div",
        currentUnreadOnly ? "No unread notifications." : "You have no notifications yet.",
        "notification-state"
      );
      renderPanelShell(panel, empty, result.unread_count);
      return;
    }

    const list = node("div", undefined, "notification-list");
    result.items.forEach((item) => list.append(buildNotificationItem(item)));

    const totalPages = Math.max(1, Math.ceil(result.total / result.page_size));
    if (totalPages > 1) {
      const pager = node("div", undefined, "notification-pager");
      const prev = node("button", "Previous", "btn btn-sm btn-outline-secondary");
      prev.type = "button";
      prev.disabled = result.page <= 1;
      prev.addEventListener("click", () => {
        currentPage -= 1;
        loadNotificationPanel();
      });
      const next = node("button", "Next", "btn btn-sm btn-outline-secondary");
      next.type = "button";
      next.disabled = result.page >= totalPages;
      next.addEventListener("click", () => {
        currentPage += 1;
        loadNotificationPanel();
      });
      pager.append(prev, node("span", `${result.page} / ${totalPages}`, "small text-secondary"), next);
      list.append(pager);
    }

    renderPanelShell(panel, list, result.unread_count);
  } catch (error) {
    const errorBox = node("div", undefined, "notification-state");
    errorBox.append(node("p", error.message || "Unable to load notifications.", "text-danger mb-2"));
    const retry = node("button", "Retry", "btn btn-sm btn-outline-secondary");
    retry.type = "button";
    retry.addEventListener("click", () => loadNotificationPanel());
    errorBox.append(retry);
    renderPanelShell(panel, errorBox, 0);
  }
}

function closeNotificationPanel() {
  const { toggle, panel } = getElements();
  if (panel) panel.hidden = true;
  if (toggle) toggle.setAttribute("aria-expanded", "false");
}

export function initNotifications() {
  const { menu, toggle, panel } = getElements();
  if (!menu || !toggle || !panel) return;
  menu.hidden = false;

  if (!initialized) {
    initialized = true;
    toggle.addEventListener("click", (event) => {
      event.stopPropagation();
      const willOpen = panel.hidden;
      panel.hidden = !willOpen;
      toggle.setAttribute("aria-expanded", String(willOpen));
      if (willOpen) {
        currentPage = 1;
        loadNotificationPanel();
      }
    });

    panel.addEventListener("click", (event) => {
      event.stopPropagation();
    });

    document.addEventListener("click", (event) => {
      if (!menu.contains(event.target)) closeNotificationPanel();
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !panel.hidden) {
        closeNotificationPanel();
        toggle.focus();
      }
    });
  }

  refreshUnreadCount();
}
