"use strict";

import { api } from "./api.js";
import { getCurrentUser } from "./auth.js";
import { label, node, section, showMessage, statusBadge, withBusyButton } from "./dom.js";

function resourceData(resource) {
  return [
    ["Code", resource.code],
    ["Type", label(resource.resource_type)],
    ["Location", [resource.building, resource.room_number].filter(Boolean).join(" · ") || "—"],
    ["Capacity", resource.capacity],
    ["Facilities", (resource.facilities || []).join(", ") || "—"],
    ["Description", resource.description],
  ];
}

export async function loadResourcesPage(root) {
  const user = getCurrentUser();
  const list = node("div");
  const filters = node("form", undefined, "row g-2 align-items-end mb-3");
  const search = node("input", undefined, "form-control");
  search.placeholder = "Search name, code, or building";
  const type = node("select", undefined, "form-select");
  type.append(new Option("All types", ""));
  ["classroom", "computer_lab", "science_lab", "seminar_hall", "meeting_room", "other"].forEach((value) =>
    type.append(new Option(label(value), value))
  );
  const searchCol = node("div", undefined, "col-md-5");
  searchCol.append(node("label", "Search", "form-label"), search);
  const typeCol = node("div", undefined, "col-md-4");
  typeCol.append(node("label", "Resource type", "form-label"), type);
  const buttonCol = node("div", undefined, "col-md-3 d-grid");
  const button = node("button", "Apply", "btn btn-campus");
  button.type = "submit";
  buttonCol.append(button);
  filters.append(searchCol, typeCol, buttonCol);
  const load = async () => {
    const params = new URLSearchParams();
    if (search.value.trim()) params.set("query", search.value.trim());
    if (type.value) params.set("resource_type", type.value);
    params.set("page_size", "100");
    const result = await api(`/resources?${params}`);
    list.replaceChildren();
    if (!result.items.length) {
      const filtersActive = Boolean(search.value.trim() || type.value);
      list.append(
        node(
          "div",
          filtersActive
            ? "No resources match these filters."
            : "No resources have been added yet.",
          "empty-state"
        )
      );
      return;
    }
    const table = node("div", undefined, "table-responsive");
    const grid = node("table", undefined, "table align-middle");
    const head = node("thead");
    const header = node("tr");
    ["Resource", "Type", "Location", "Capacity", "Status", "Action"].forEach((text) =>
      header.append(node("th", text))
    );
    head.append(header);
    const body = node("tbody");
    result.items.forEach((resource) => {
      const row = node("tr");
      row.append(
        node("td", resource.name),
        node("td", label(resource.resource_type)),
        node("td", [resource.building, resource.room_number].filter(Boolean).join(" · ") || "—"),
        node("td", String(resource.capacity)),
      );
      const statusCell = node("td");
      const status = resource.is_maintenance
        ? "maintenance"
        : resource.is_active
          ? "active"
          : "inactive";
      statusCell.append(statusBadge(status));
      row.append(statusCell);
      const actionCell = node("td");
      const action = node("a", "View", "btn btn-sm btn-outline-secondary");
      action.href = `/resources/${resource.id}`;
      actionCell.append(action);
      row.append(actionCell);
      body.append(row);
    });
    grid.append(head, body);
    table.append(grid);
    list.append(table);
  };
  filters.addEventListener("submit", async (event) => {
    event.preventDefault();
    await withBusyButton(filters, load);
  });
  const content = node("div");
  content.append(filters, list);
  if (user.role === "administrator") {
    const departments = await api("/departments?active_only=false");
    const adminForm = node("form", undefined, "row g-2 mb-4");
    const code = node("input", undefined, "form-control");
    code.placeholder = "Resource code";
    code.required = true;
    const name = node("input", undefined, "form-control");
    name.placeholder = "Resource name";
    name.required = true;
    const department = node("select", undefined, "form-select");
    department.append(new Option("Choose department", ""));
    departments.items.forEach((item) => department.append(new Option(item.name, item.id)));
    const resourceType = node("select", undefined, "form-select");
    ["classroom", "computer_lab", "science_lab", "seminar_hall", "meeting_room", "other"].forEach((value) =>
      resourceType.append(new Option(label(value), value))
    );
    const capacity = node("input", undefined, "form-control");
    capacity.type = "number";
    capacity.min = "1";
    capacity.value = "1";
    const create = node("button", "Create resource", "btn btn-campus");
    create.type = "submit";
    [code, name, department, resourceType, capacity, create].forEach((control) => {
      const column = node("div", undefined, "col-md-2");
      column.append(control);
      adminForm.append(column);
    });
    adminForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!department.value) {
        showMessage("Choose a department.", "warning");
        return;
      }
      await withBusyButton(adminForm, async () => {
        try {
          await api("/resources", {
            method: "POST",
            body: {
              code: code.value,
              name: name.value,
              resource_type: resourceType.value,
              department_id: Number(department.value),
              capacity: Number(capacity.value),
            },
          });
          showMessage("Resource created.", "success");
          window.location.reload();
        } catch (error) {
          showMessage(error.message, "danger");
        }
      });
    });
    content.prepend(section("Resource administration", adminForm));

    const maintenanceForm = node("form", undefined, "row g-2 mb-4");
    const maintenanceResource = node("select", undefined, "form-select");
    maintenanceResource.append(new Option("Choose resource", ""));
    const currentResources = await api("/resources?page_size=100");
    currentResources.items.forEach((item) =>
      maintenanceResource.append(new Option(item.name, item.id))
    );
    const startAt = node("input", undefined, "form-control");
    startAt.type = "datetime-local";
    const endAt = node("input", undefined, "form-control");
    endAt.type = "datetime-local";
    const reason = node("input", undefined, "form-control");
    reason.placeholder = "Maintenance reason";
    const maintenanceButton = node("button", "Create maintenance", "btn btn-outline-secondary");
    maintenanceButton.type = "submit";
    [maintenanceResource, startAt, endAt, reason, maintenanceButton].forEach((control) => {
      const column = node("div", undefined, "col-md-2");
      column.append(control);
      maintenanceForm.append(column);
    });
    maintenanceForm.addEventListener("submit", async (event) => {
      event.preventEvent?.();
      event.preventDefault();
      if (!maintenanceResource.value) {
        showMessage("Choose a resource.", "warning");
        return;
      }
      await withBusyButton(maintenanceForm, async () => {
        try {
          const result = await api("/resources/maintenance", {
            method: "POST",
            body: {
              resource_id: Number(maintenanceResource.value),
              start_at: startAt.value,
              end_at: endAt.value,
              reason: reason.value,
            },
          });
          showMessage(
            `Maintenance created. ${result.affected_confirmed_bookings} confirmed bookings are affected.`,
            "success"
          );
          window.location.reload();
        } catch (error) {
          showMessage(error.message, "danger");
        }
      });
    });
    content.prepend(section("Maintenance management", maintenanceForm));

    const maintenanceHistory = await api("/resources/maintenance?page_size=100");
    const historyPanel = node("div");
    if (!maintenanceHistory.items.length) {
      historyPanel.append(node("div", "No maintenance periods.", "empty-state"));
    } else {
      const table = node("div", undefined, "table-responsive");
      const grid = node("table", undefined, "table align-middle");
      const head = node("thead");
      const header = node("tr");
      ["Resource", "Start", "End", "Affected", "Reason"].forEach((text) =>
        header.append(node("th", text))
      );
      head.append(header);
      const body = node("tbody");
      maintenanceHistory.items.forEach((period) => {
        const row = node("tr");
        row.append(
          node("td", String(period.resource_id)),
          node("td", new Date(period.start_at).toLocaleString()),
          node("td", new Date(period.end_at).toLocaleString()),
          node("td", String(period.affected_confirmed_bookings)),
          node("td", period.reason),
        );
        body.append(row);
      });
      grid.append(head, body);
      table.append(grid);
      historyPanel.append(table);
    }
    content.append(section("Maintenance history", historyPanel));
  }
  if (user.role === "student") {
    const history = await api("/resources/bookings/me");
    const historySection = node("div");
    if (!history.items.length) {
      historySection.append(node("div", "No booking history.", "empty-state"));
    } else {
      const table = node("div", undefined, "table-responsive");
      const grid = node("table", undefined, "table align-middle");
      const head = node("thead");
      const header = node("tr");
      ["Start", "End", "Status", "Action"].forEach((text) => header.append(node("th", text)));
      head.append(header);
      const body = node("tbody");
      history.items.forEach((booking) => {
        const row = node("tr");
        row.append(
          node("td", new Date(booking.start_at).toLocaleString()),
          node("td", new Date(booking.end_at).toLocaleString()),
        );
        const statusCell = node("td");
        statusCell.append(statusBadge(booking.status));
        row.append(statusCell);
        const actionCell = node("td");
        if (!["cancelled", "rejected"].includes(booking.status)) {
          const cancel = node("button", "Cancel", "btn btn-sm btn-outline-secondary");
          cancel.type = "button";
          cancel.addEventListener("click", async () => {
            if (!window.confirm("Cancel this booking?")) return;
            try {
              await api(`/resources/bookings/${booking.public_id}/cancel`, { method: "POST" });
              showMessage("Booking cancelled.", "success");
              window.location.reload();
            } catch (error) {
              showMessage(error.message, "danger");
            }
          });
          actionCell.append(cancel);
        }
        row.append(actionCell);
        body.append(row);
      });
      grid.append(head, body);
      table.append(grid);
      historySection.append(table);
    }
    content.append(section("My booking history", historySection));
  }
  root.replaceChildren(section("Discover resources", content));
  await load();
}

export async function loadResourceDetail(root) {
  const user = getCurrentUser();
  const resourceId = document.body.dataset.resourceId;
  try {
    const [resources, schedule] = await Promise.all([
      api("/resources?page_size=100"),
      api(`/resources/schedule?resource_id=${encodeURIComponent(resourceId)}`),
    ]);
    const resource = resources.items.find((item) => item.id === Number(resourceId));
    root.replaceChildren();
    if (!resource) {
      root.append(node("div", "Resource not found.", "empty-state"));
      return;
    }

    const details = node("dl", undefined, "row");
    resourceData(resource).forEach(([key, value]) => {
      details.append(
        node("dt", key, "col-sm-4 text-secondary"),
        node("dd", value === null || value === undefined ? "—" : value, "col-sm-8")
      );
    });
    details.append(
      node("dt", "Operating hours", "col-sm-4 text-secondary"),
      node("dd", `${resource.opening_time}–${resource.closing_time}`, "col-sm-8")
    );
    details.append(
      node("dt", "Timezone", "col-sm-4 text-secondary"),
      node("dd", "Asia/Karachi", "col-sm-8")
    );
    root.append(section("Resource information", details));

    const bookingForm = node("form");
    const date = node("input", undefined, "form-control mb-3");
    date.type = "date";
    date.required = true;
    const start = node("input", undefined, "form-control mb-3");
    start.type = "time";
    start.required = true;
    const end = node("input", undefined, "form-control mb-3");
    end.type = "time";
    end.required = true;
    const purpose = node("textarea", undefined, "form-control mb-3");
    purpose.rows = 3;
    purpose.required = true;
    purpose.maxLength = 2000;
    const attendees = node("input", undefined, "form-control mb-3");
    attendees.type = "number";
    attendees.min = "1";
    attendees.max = String(resource.capacity);
    attendees.required = true;
    [
      [node("label", "Booking date", "form-label"), date],
      [node("label", "Start time", "form-label"), start],
      [node("label", "End time", "form-label"), end],
      [node("label", "Purpose", "form-label"), purpose],
      [node("label", "Expected attendees", "form-label"), attendees],
    ].forEach(([labelNode, input]) => {
      const wrapper = node("div");
      labelNode.htmlFor = input === date ? "booking-date" : input === start ? "booking-start" : input === end ? "booking-end" : input === purpose ? "booking-purpose" : "booking-attendees";
      input.id = labelNode.htmlFor;
      wrapper.append(labelNode, input);
      bookingForm.append(wrapper);
    });
    const submit = node("button", "Submit booking request", "btn btn-campus");
    submit.type = "submit";
    bookingForm.append(submit);
    const availability = node("button", "Check availability", "btn btn-outline-secondary mb-3");
    availability.type = "button";
    availability.addEventListener("click", async () => {
      if (!date.value || !start.value || !end.value) {
        showMessage("Choose date, start, and end time.", "warning");
        return;
      }
      try {
        const result = await api(
          `/resources/${resource.id}/availability?booking_date=${encodeURIComponent(date.value)}&start_time=${encodeURIComponent(start.value)}&end_time=${encodeURIComponent(end.value)}`
        );
        showMessage(
          result.available
            ? "The selected interval is available."
            : "The selected interval is unavailable.",
          result.available ? "success" : "warning"
        );
      } catch (error) {
        showMessage(error.message, "danger");
      }
    });
    bookingForm.insertBefore(availability, submit);
    bookingForm.addEventListener("submit", async (event) => {
      event.preventEvent?.();
      event.preventDefault();
      if (!window.confirm("Submit this resource booking request?")) return;
      await withBusyButton(bookingForm, async () => {
        try {
          await api("/resources/bookings", {
            method: "POST",
            body: {
              resource_id: resource.id,
              booking_date: date.value,
              start_time: start.value,
              end_time: end.value,
              purpose: purpose.value,
              attendee_count: Number(attendees.value),
            },
          });
          showMessage("Booking request submitted.", "success");
          window.location.reload();
        } catch (error) {
          showMessage(error.message, "danger");
        }
      });
    });
    root.append(section("Request booking", bookingForm));

    if (user.role === "administrator") {
      const editForm = node("form");
      const name = node("input", undefined, "form-control mb-3");
      name.value = resource.name;
      const building = node("input", undefined, "form-control mb-3");
      building.value = resource.building || "";
      const capacity = node("input", undefined, "form-control mb-3");
      capacity.type = "number";
      capacity.min = "1";
      capacity.value = String(resource.capacity);
      const active = node("select", undefined, "form-select mb-3");
      active.append(new Option("Active", "true"), new Option("Inactive", "false"));
      active.value = resource.is_active ? "true" : "false";
      const maintenance = node("select", undefined, "form-select mb-3");
      maintenance.append(new Option("Available", "false"), new Option("Maintenance", "true"));
      maintenance.value = resource.is_maintenance ? "true" : "false";
      [
        [node("label", "Resource name", "form-label"), name],
        [node("label", "Building", "form-label"), building],
        [node("label", "Capacity", "form-label"), capacity],
        [node("label", "Active state", "form-label"), active],
        [node("label", "Maintenance state", "form-label"), maintenance],
      ].forEach(([labelNode, input]) => {
        const wrapper = node("div");
        labelNode.htmlFor = `resource-edit-${input === name ? "name" : input === building ? "building" : input === capacity ? "capacity" : input === active ? "active" : "maintenance"}`;
        input.id = labelNode.htmlFor;
        wrapper.append(labelNode, input);
        editForm.append(wrapper);
      });
      const save = node("button", "Save resource", "btn btn-campus");
      save.type = "submit";
      editForm.append(save);
      editForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        await withBusyButton(editForm, async () => {
          try {
            await api(`/resources/${resource.id}`, {
              method: "PATCH",
              body: {
                name: name.value,
                building: building.value || null,
                capacity: Number(capacity.value),
                is_active: active.value === "true",
                is_maintenance: maintenance.value === "true",
              },
            });
            showMessage("Resource updated.", "success");
            window.location.reload();
          } catch (error) {
            showMessage(error.message, "danger");
          }
        });
      });
      root.append(section("Resource administration", editForm));
    }

    const schedulePanel = node("div");
    if (!schedule.items.length) {
      schedulePanel.append(node("div", "No bookings are visible.", "empty-state"));
    } else {
      const table = node("div", undefined, "table-responsive");
      const grid = node("table", undefined, "table align-middle");
      const head = node("thead");
      const header = node("tr");
      ["Start", "End", "Status"].forEach((text) => header.append(node("th", text)));
      head.append(header);
      const body = node("tbody");
      schedule.items.forEach((item) => {
        const row = node("tr");
        row.append(
          node("td", new Date(item.start_at).toLocaleString()),
          node("td", new Date(item.end_at).toLocaleString()),
        );
        const statusCell = node("td");
        statusCell.append(statusBadge(item.status));
        row.append(statusCell);
        body.append(row);
      });
      grid.append(head, body);
      table.append(grid);
      schedulePanel.append(table);
    }
    root.append(section("Resource schedule", schedulePanel));
  } catch (error) {
    root.replaceChildren();
    showMessage(error.message, "danger", root);
  }
}

export async function loadReviewerBookingQueue(root) {
  const list = node("div");
  const filters = node("form", undefined, "row g-2 align-items-end mb-3");
  const resource = node("select", undefined, "form-select");
  resource.append(new Option("All resources", ""));
  const resources = await api("/resources?page_size=100");
  resources.items.forEach((item) => resource.append(new Option(item.name, item.id)));
  const status = node("select", undefined, "form-select");
  status.append(new Option("All statuses", ""));
  ["requested", "under_review", "information_requested", "approved", "rejected", "cancelled"].forEach((value) =>
    status.append(new Option(label(value), value))
  );
  const bookingDate = node("input", undefined, "form-control");
  bookingDate.type = "date";
  const resourceCol = node("div", undefined, "col-md-3");
  resourceCol.append(node("label", "Resource", "form-label"), resource);
  const statusCol = node("div", undefined, "col-md-3");
  statusCol.append(node("label", "Status", "form-label"), status);
  const dateCol = node("div", undefined, "col-md-3");
  dateCol.append(node("label", "Booking date", "form-label"), bookingDate);
  const buttonCol = node("div", undefined, "col-md-3 d-grid");
  const button = node("button", "Apply", "btn btn-campus");
  button.type = "submit";
  buttonCol.append(button);
  filters.append(resourceCol, statusCol, dateCol, buttonCol);
  const load = async () => {
    const params = new URLSearchParams();
    if (resource.value) params.set("resource_id", resource.value);
    if (status.value) params.set("status", status.value);
    if (bookingDate.value) params.set("booking_date", bookingDate.value);
    params.set("page_size", "100");
    const result = await api(`/resources/reviewer/bookings?${params}`);
    list.replaceChildren();
    if (!result.items.length) {
      list.append(node("div", "No booking requests match these filters.", "empty-state"));
      return;
    }
    const table = node("div", undefined, "table-responsive");
    const grid = node("table", undefined, "table align-middle");
    const head = node("thead");
    const header = node("tr");
    ["Reference", "Start", "End", "Attendees", "Status", "Action"].forEach((text) =>
      header.append(node("th", text))
    );
    head.append(header);
    const body = node("tbody");
    result.items.forEach((booking) => {
      const row = node("tr");
      row.append(
        node("td", booking.public_id, "font-monospace"),
        node("td", new Date(booking.start_at).toLocaleString()),
        node("td", new Date(booking.end_at).toLocaleString()),
        node("td", String(booking.attendee_count)),
      );
      const statusCell = node("td");
      statusCell.append(statusBadge(booking.status));
      row.append(statusCell);
      const actionCell = node("td");
      const action = node("a", "Open", "btn btn-sm btn-outline-secondary");
      action.href = `/resources/bookings/${encodeURIComponent(booking.public_id)}`;
      actionCell.append(action);
      row.append(actionCell);
      body.append(row);
    });
    grid.append(head, body);
    table.append(grid);
    list.append(table);
  };
  filters.addEventListener("submit", async (event) => {
    event.preventDefault();
    await withBusyButton(filters, load);
  });
  const content = node("div");
  content.append(filters, list);
  root.replaceChildren(section("Department booking queue", content));
  await load();
}

export async function loadBookingDetail(root) {
  const publicId = document.body.dataset.publicId;
  try {
    const booking = await api(`/resources/bookings/${encodeURIComponent(publicId)}`);
    root.replaceChildren();
    const details = node("dl", undefined, "row");
    [
      ["Reference", booking.public_id],
      ["Resource", booking.resource_id],
      ["Start", new Date(booking.start_at).toLocaleString()],
      ["End", new Date(booking.end_at).toLocaleString()],
      ["Purpose", booking.purpose],
      ["Attendees", booking.attendee_count],
      ["Status", label(booking.status)],
      ["Decision remarks", booking.decision_remarks],
    ].forEach(([key, value]) => {
      details.append(
        node("dt", key, "col-sm-4 text-secondary"),
        node("dd", value === null || value === undefined || value === "" ? "—" : value, "col-sm-8 detail-value")
      );
    });
    root.append(section("Booking details", details));
  } catch (error) {
    root.replaceChildren();
    showMessage(error.message, "danger", root);
  }
}
