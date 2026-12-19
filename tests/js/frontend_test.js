"use strict";

const fs = require("fs");
const path = require("path");
const assert = require("assert");

const targetPath = process.argv[2];
const jsDir = fs.statSync(targetPath).isDirectory()
  ? targetPath
  : path.dirname(targetPath);

const moduleFiles = fs
  .readdirSync(jsDir)
  .filter((name) => name.endsWith(".js"))
  .sort();

assert(moduleFiles.length > 0, "No JavaScript module files found");

const sourcesByFile = Object.fromEntries(
  moduleFiles.map((name) => [
    name,
    fs.readFileSync(path.join(jsDir, name), "utf8"),
  ])
);
const combinedSource = Object.values(sourcesByFile).join("\n");

function getExports(code) {
  const exported = new Set();
  const declRegex = /export\s+(?:async\s+)?(?:function|const|let|var|class)\s+([A-Za-z_$][\w$]*)/g;
  let match;
  while ((match = declRegex.exec(code)) !== null) {
    exported.add(match[1]);
  }
  return exported;
}

function getImports(code) {
  const imports = [];
  const importRegex = /import\s*\{([^}]+)\}\s*from\s*["'](\.[^"']+)["']\s*;/g;
  let match;
  while ((match = importRegex.exec(code)) !== null) {
    const names = match[1]
      .split(",")
      .map((part) => part.trim().split(/\s+as\s+/)[0].trim())
      .filter(Boolean);
    imports.push({ spec: match[2], names });
  }
  return imports;
}

// Verify module dependency graph: valid relative targets, valid exported symbols, and zero cycles.
const exportsByFile = Object.fromEntries(
  moduleFiles.map((name) => [name, getExports(sourcesByFile[name])])
);
const adjacency = {};
for (const file of moduleFiles) {
  const deps = [];
  for (const imp of getImports(sourcesByFile[file])) {
    assert(imp.spec.startsWith("./"), `Expected relative ES import in ${file}: ${imp.spec}`);
    const targetFile = imp.spec.slice(2);
    assert(
      Object.prototype.hasOwnProperty.call(sourcesByFile, targetFile),
      `Missing module ${targetFile} imported by ${file}`
    );
    deps.push(targetFile);
    for (const sym of imp.names) {
      assert(
        exportsByFile[targetFile].has(sym),
        `Missing export '${sym}' in ${targetFile} imported by ${file}`
      );
    }
  }
  adjacency[file] = deps;
}

const visiting = new Set();
const visited = new Set();
function detectCycle(file) {
  if (visiting.has(file)) {
    throw new Error(`Circular module import detected involving ${file}`);
  }
  if (visited.has(file)) return;
  visiting.add(file);
  for (const dep of adjacency[file]) {
    detectCycle(dep);
  }
  visiting.delete(file);
  visited.add(file);
}
moduleFiles.forEach(detectCycle);

function extractFunction(name) {
  const marker = `function ${name}(`;
  for (const file of moduleFiles) {
    const source = sourcesByFile[file];
    let start = source.indexOf(marker);
    if (start === -1) continue;
    const asyncStart = source.lastIndexOf("async ", start);
    if (asyncStart >= 0 && source.slice(asyncStart, start) === "async ") {
      start = asyncStart;
    }
    const brace = source.indexOf("{", start);
    let depth = 0;
    for (let index = brace; index < source.length; index += 1) {
      if (source[index] === "{") depth += 1;
      if (source[index] === "}") {
        depth -= 1;
        if (depth === 0) return source.slice(start, index + 1);
      }
    }
    throw new Error(`Unclosed function ${name} in ${file}`);
  }
  throw new Error(`Missing function ${name}`);
}

function compileFunction(name, globals) {
  const names = Object.keys(globals);
  const values = Object.values(globals);
  const body = `${extractFunction(name)}; return ${name};`;
  return new Function(...names, body)(...values);
}

function stubNode(tag, text, className) {
  return {
    tag,
    text,
    className,
    children: [],
    setAttribute(name, value) {
      this[name] = value;
    },
    append(...items) {
      this.children.push(...items);
    },
    replaceChildren(...items) {
      this.children = [...items];
    },
    addEventListener() {},
  };
}

function resourceNode(tag, text, className, nodes) {
  const element = stubNode(tag, text, className);
  if (tag === "input" || tag === "select") element.value = "";
  element.listeners = {};
  element.addEventListener = (name, callback) => {
    element.listeners[name] = callback;
  };
  nodes.push(element);
  return element;
}

function fakeElement(tag) {
  return {
    tag,
    textContent: "",
    className: "",
    children: [],
    append(...items) {
      this.children.push(...items);
    },
    replaceChildren(...items) {
      this.children = [...items];
    },
    setAttribute() {},
  };
}

function stubRoot() {
  return {
    children: [],
    append(...items) {
      this.children.push(...items);
    },
    replaceChildren(...items) {
      this.children = [...items];
    },
  };
}

assert(!extractFunction("renderHistory").includes("function renderApplicationSummary"));
assert(extractFunction("loadApplicationDetail").includes("renderApplicationSummary(publicId)"));

const application = {
  public_id: "demo-reference",
  application_type: "character_certificate",
  status: "approved",
  department: { name: "Demo Department" },
  student: { full_name: "Fictional Student", student_number: "S-DEMO" },
  created_at: "2026-12-17T00:00:00Z",
  form_data: { purpose: "Fictional purpose" },
  history: [],
};

async function runSummaryRoleTest(role) {
  let summaryCalls = 0;
  const root = stubRoot();
  const currentUser = { role };
  const loadApplicationDetail = compileFunction("loadApplicationDetail", {
    API_BASE: "/api/v1",
    api: async () => application,
    node: stubNode,
    section: (title, content) => ({ title, content }),
    statusBadge: () => ({ kind: "badge" }),
    label: (value) => value,
    renderKeyValueList: () => ({ kind: "list" }),
    renderHistory: () => ({ kind: "history" }),
    renderApplicationSummary: () => {
      summaryCalls += 1;
      return { kind: "summary" };
    },
    renderReviewerStartForm: () => ({ kind: "start" }),
    renderReviewerNoteForm: () => ({ kind: "note" }),
    renderDecisionForm: () => ({ kind: "decision" }),
    getCurrentUser: () => currentUser,
    document: {
      body: { dataset: { publicId: "demo-reference" } },
      getElementById: () => root,
    },
    window: { location: { reload() {} } },
    withBusyButton: async () => {},
    showMessage: () => {},
    linkButton: () => ({ kind: "link" }),
  });
  await loadApplicationDetail();
  return summaryCalls;
}

(async () => {
  assert.strictEqual(await runSummaryRoleTest("student"), 0);
  assert.strictEqual(await runSummaryRoleTest("reviewer"), 1);
  assert.strictEqual(await runSummaryRoleTest("administrator"), 1);

  const malicious = '<img src=x onerror="alert(1)"> <script>alert(2)</script>';
  const node = compileFunction("node", {
    document: {
      createElement: (tag) => fakeElement(tag),
    },
  });
  const maliciousNode = node("div", malicious);
  assert.strictEqual(maliciousNode.textContent, malicious);
  assert.strictEqual(maliciousNode.innerHTML, undefined);

  const renderKeyValueList = compileFunction("renderKeyValueList", {
    node: stubNode,
    label: (value) => value,
  });
  const list = renderKeyValueList({ purpose: malicious });
  assert.strictEqual(list.children[1].text, malicious);

  const renderHistory = compileFunction("renderHistory", {
    node: stubNode,
    label: (value) => value,
  });
  const history = renderHistory([
    {
      event_type: "review_note",
      actor_name: malicious,
      actor_role: "reviewer",
      created_at: "2026-12-17T00:00:00Z",
      remarks: malicious,
    },
  ]);
  assert(history.children.some((item) => item.children.some(
    (child) => child.text === malicious
  )));

  for (const [file, content] of Object.entries(sourcesByFile)) {
    assert(!content.includes("innerHTML"), `Forbidden innerHTML in ${file}`);
    assert(!content.includes("insertAdjacentHTML"), `Forbidden insertAdjacentHTML in ${file}`);
  }

  const renderApplicationSummary = compileFunction("renderApplicationSummary", {
    node: stubNode,
    section: (title, content) => ({ title, content }),
    withBusyButton: async () => {},
    api: async () => ({ summary: "Demo", provider: "local" }),
    label: (value) => value,
    showMessage: () => {},
  });
  assert.strictEqual(renderApplicationSummary("demo-reference").title, "AI application summary");

  const apiCalls = [];
  let unavailableCalls = 0;
  const dashboardRoot = stubRoot();
  const loadAdminDashboard = compileFunction("loadAdminDashboard", {
    api: async (path) => {
      apiCalls.push(path);
      if (path === "/ai/management-insights") {
        throw new Error("AI unavailable");
      }
      if (path === "/admin/dashboard/stats") {
        return {
          total_applications: 0,
          pending_applications: 0,
          by_status: { submitted: 0, under_review: 0, approved: 0, rejected: 0 },
          by_type: { character_certificate: 0, leave: 0, document_request: 0 },
          pending_age_buckets: { under_3_days: 0, "3_to_7_days": 0, "8_days_or_more": 0 },
        };
      }
      if (path === "/admin/analytics/overview") {
        return {
          total_applications: 0,
          processing_time: { count: 0, average_hours: null, median_hours: null },
          departments: [],
        };
      }
      if (path === "/admin/analytics/resources") {
        return {
          active_resources: 0,
          approved_booked_hours: 0,
          available_operating_hours_excluding_maintenance: 0,
          utilization_percent: null,
        };
      }
      if (path.startsWith("/admin/applications")) {
        return { items: [], total: 0, page: 1, page_size: 100 };
      }
      if (path === "/departments?active_only=false") {
        return { items: [] };
      }
      if (path === "/admin/request-types") {
        return { items: [] };
      }
      if (path.startsWith("/staff-directory")) {
        return { items: [], total: 0, page: 1, page_size: 100 };
      }
      throw new Error(`Unexpected path ${path}`);
    },
    node: stubNode,
    section: (title, content) => ({ title, content }),
    statCard: () => ({ kind: "stat" }),
    renderApplicationTable: () => {},
    renderPagination: () => {},
    renderAdminFilters: () => ({ kind: "filters" }),
    renderDepartmentPanel: () => ({ kind: "departments" }),
    renderRequestTypePanel: () => ({ kind: "request-types" }),
    renderStaffDirectoryPanel: () => ({ kind: "staff-directory" }),
    statusBadge: () => ({ kind: "status" }),
    renderManagementInsights: () => ({ kind: "insights" }),
    renderManagementInsightsUnavailable: () => {
      unavailableCalls += 1;
      return { kind: "unavailable" };
    },
    label: (value) => value,
    document: { getElementById: () => ({ textContent: "" }) },
  });
  await loadAdminDashboard(dashboardRoot);
  await Promise.resolve();
  assert(apiCalls.includes("/admin/dashboard/stats"));
  assert(apiCalls.includes("/admin/applications?page=1&page_size=100"));
  assert(apiCalls.includes("/departments?active_only=false"));
  assert(apiCalls.includes("/ai/management-insights"));
  assert.strictEqual(unavailableCalls, 1);
  assert(dashboardRoot.children.length >= 7);

  const resourceStatuses = [];
  const renderedNodes = [];
  const resourceRoot = stubRoot();
  const resources = [
    {
      id: 1,
      name: "Active room",
      code: "ACTIVE",
      resource_type: "meeting_room",
      capacity: 10,
      facilities: [],
      is_active: true,
      is_maintenance: false,
    },
    {
      id: 2,
      name: "Inactive room",
      code: "INACTIVE",
      resource_type: "meeting_room",
      capacity: 10,
      facilities: [],
      is_active: false,
      is_maintenance: false,
    },
    {
      id: 3,
      name: "Maintenance room",
      code: "MAINTENANCE",
      resource_type: "meeting_room",
      capacity: 10,
      facilities: [],
      is_active: false,
      is_maintenance: true,
    },
  ];
  const loadResourcesPage = compileFunction("loadResourcesPage", {
    api: async (requestPath) => {
      if (requestPath.startsWith("/resources?")) {
        return {
          items: /[?&](query|resource_type)=/.test(requestPath) ? [] : resources,
          total: resources.length,
        };
      }
      if (requestPath === "/resources/bookings/me") return { items: [] };
      throw new Error(`Unexpected resource path ${requestPath}`);
    },
    getCurrentUser: () => ({ role: "student" }),
    label: (value) => value,
    node: (tag, text, className) =>
      resourceNode(tag, text, className, renderedNodes),
    section: (title, content) => ({ title, content }),
    showMessage: () => {},
    statusBadge: (status) => {
      resourceStatuses.push(status);
      return { status };
    },
    withBusyButton: async (_form, callback) => callback(),
    Option: function Option(text, value) {
      return { text, value };
    },
  });
  await loadResourcesPage(resourceRoot);
  assert.deepStrictEqual(resourceStatuses, ["active", "inactive", "maintenance"]);

  const filters = renderedNodes.find(
    (item) => item.tag === "form" && item.listeners.submit
  );
  const searchInput = renderedNodes.find((item) => item.tag === "input");
  searchInput.value = "missing room";
  await filters.listeners.submit({ preventDefault() {} });
  assert(
    renderedNodes.some((item) => item.text === "No resources match these filters.")
  );

  const emptyResourceNodes = [];
  const emptyResourceRoot = stubRoot();
  const loadEmptyResourcesPage = compileFunction("loadResourcesPage", {
    api: async (requestPath) => {
      if (requestPath.startsWith("/resources?")) return { items: [], total: 0 };
      if (requestPath === "/resources/bookings/me") return { items: [] };
      throw new Error(`Unexpected empty-resource path ${requestPath}`);
    },
    getCurrentUser: () => ({ role: "student" }),
    label: (value) => value,
    node: (tag, text, className) =>
      resourceNode(tag, text, className, emptyResourceNodes),
    section: (title, content) => ({ title, content }),
    showMessage: () => {},
    statusBadge: (status) => ({ status }),
    withBusyButton: async (_form, callback) => callback(),
    Option: function Option(text, value) {
      return { text, value };
    },
  });
  await loadEmptyResourcesPage(emptyResourceRoot);
  assert(
    emptyResourceNodes.some(
      (item) => item.text === "No resources have been added yet."
    )
  );

  assert(combinedSource.includes(
    "AI-generated content — verify against the original records or demonstration policy documents."
  ));

  const safeInternalLink = compileFunction("safeInternalLink", {});
  assert.strictEqual(safeInternalLink("/applications/abc123"), "/applications/abc123");
  assert.strictEqual(safeInternalLink("javascript:alert(1)"), null);
  assert.strictEqual(safeInternalLink("https://evil.example"), null);
  assert.strictEqual(safeInternalLink("//evil.example/path"), null);
  assert.strictEqual(safeInternalLink("/applications/bad?x=1"), null);

  const renderAuditTable = compileFunction("renderAuditTable", {
    node: stubNode,
    label: (value) => value,
    outcomeBadge: (value) => ({ kind: "outcome", value }),
    formatAuditDetails: () => "demo",
  });
  const auditContainer = stubRoot();
  renderAuditTable(auditContainer, [
    {
      id: 1,
      created_at: "2026-12-18T00:00:00Z",
      actor: { id: 1, full_name: malicious, role: "administrator" },
      event_type: "department_created",
      entity_type: "department",
      entity_id: "1",
      outcome: "success",
      details: { department_code: "DEMO" },
    },
  ]);
  const auditTableText = JSON.stringify(auditContainer);
  assert(auditTableText.includes("department_created"));
  assert(auditTableText.includes("alert(2)"));

  console.log(`Frontend modular checks passed across ${moduleFiles.length} modules.`);
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
