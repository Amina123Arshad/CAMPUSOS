from __future__ import annotations

import subprocess
from pathlib import Path
from sqlalchemy import URL, select

from app.config import Settings
from app.database import initialize_database, make_engine, make_session_factory
from app.models import Department


def test_frontend_corrections():
    project_root = Path(__file__).resolve().parents[1]
    js_dir = project_root / "app" / "static" / "js"
    js_files = sorted(js_dir.glob("*.js"))
    assert js_files, "Expected frontend JS modules"
    for js_file in js_files:
        syntax = subprocess.run(
            ["node", "--check", str(js_file)],
            cwd=project_root,
            capture_output=True,
            text=True,
            check=False,
        )
        assert syntax.returncode == 0, f"{js_file.name}: {syntax.stdout}{syntax.stderr}"

    result = subprocess.run(
        [
            "node",
            str(project_root / "tests" / "js" / "frontend_test.js"),
            str(js_dir / "app.js"),
        ],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_phase_one_shell_and_design_tokens():
    project_root = Path(__file__).resolve().parents[1]
    base = (project_root / "app" / "templates" / "base.html").read_text(
        encoding="utf-8"
    )
    css = (project_root / "app" / "static" / "css" / "app.css").read_text(
        encoding="utf-8"
    )
    js_dir = project_root / "app" / "static" / "js"
    entrypoint = (js_dir / "app.js").read_text(encoding="utf-8")
    all_js = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(js_dir.glob("*.js"))
    )

    assert 'src="/static/js/app.js' in base
    assert 'id="application-sidebar"' in base
    assert 'data-sidebar-toggle' in base
    assert 'data-profile-menu' in base
    assert 'data-student-link' in base
    assert 'data-admin-link' in base
    assert 'data-notification-menu' in base
    assert 'data-notification-badge' in base
    assert "--campus-navy-950" in css
    assert "--campus-teal-600" in css
    assert "@media (max-width: 991.98px)" in css
    assert "@media (max-width: 575.98px)" in css
    assert 'document.body.classList.toggle("sidebar-open")' in entrypoint
    assert 'data-profile-menu' in all_js


def test_phase_three_professional_shell_and_local_login_copy():
    project_root = Path(__file__).resolve().parents[1]
    base = (project_root / "app" / "templates" / "base.html").read_text(
        encoding="utf-8"
    )
    login = (project_root / "app" / "templates" / "login.html").read_text(
        encoding="utf-8"
    )
    register = (project_root / "app" / "templates" / "register.html").read_text(
        encoding="utf-8"
    )
    css = (project_root / "app" / "static" / "css" / "app.css").read_text(
        encoding="utf-8"
    )

    assert "bootstrap@5.3.3" not in base
    assert 'data-password-toggle="login-password"' in login
    assert "fictional demonstration account" not in login.lower()
    assert "fictional demonstration" not in register.lower()
    assert "--campus-navy-950" in css
    assert ".form-section" in css
    assert "@media (max-width: 575.98px)" in css
    assert ".workspace-grid" in css


def test_ai_ui_discloses_local_deterministic_summaries():
    project_root = Path(__file__).resolve().parents[1]
    ai_module = (
        project_root / "app" / "static" / "js" / "ai.js"
    ).read_text(encoding="utf-8")

    assert (
        "Application summaries and reviewer assistance are deterministic and "
        "processed locally."
    ) in ai_module
    assert (
        "submitted application form details and reviewer remarks may be sent"
        not in ai_module
    )
    assert (
        "your question and relevant demonstration policy excerpts may be sent"
        in ai_module
    )


def test_phase5_keyboard_sidebar_and_reduced_motion():
    project_root = Path(__file__).resolve().parents[1]
    app_js = (
        project_root / "app" / "static" / "js" / "app.js"
    ).read_text(encoding="utf-8")
    css = (
        project_root / "app" / "static" / "css" / "app.css"
    ).read_text(encoding="utf-8")
    base = (
        project_root / "app" / "templates" / "base.html"
    ).read_text(encoding="utf-8")

    assert 'event.key === "Escape"' in app_js
    assert "sidebarToggle?.focus()" in app_js
    assert "firstLink?.focus()" in app_js
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert 'aria-controls="application-sidebar"' in base
    assert 'aria-label="Open navigation"' in base


def test_professional_ui_theme_toggle_is_persistent_and_dark_mode_ready():
    project_root = Path(__file__).resolve().parents[1]
    base = (project_root / "app" / "templates" / "base.html").read_text(
        encoding="utf-8"
    )
    css = (project_root / "app" / "static" / "css" / "app.css").read_text(
        encoding="utf-8"
    )
    app_js = (project_root / "app" / "static" / "js" / "app.js").read_text(
        encoding="utf-8"
    )
    login = (project_root / "app" / "templates" / "login.html").read_text(
        encoding="utf-8"
    )
    register = (project_root / "app" / "templates" / "register.html").read_text(
        encoding="utf-8"
    )

    assert 'data-theme-toggle' in base
    assert 'src="/static/js/theme.js' in base
    assert 'campusos-theme' in app_js
    assert 'html[data-theme="dark"]' in css
    assert 'prefers-reduced-motion: reduce' in css
    assert 'auth-card-premium' in login
    assert 'auth-card-register' in register
    assert 'html[data-theme="dark"] .auth-card .brand-mark' in css
    assert 'html[data-theme="dark"] .btn-campus' in css
    assert 'html[data-theme="dark"] .notification-trigger' in css
    assert 'html[data-theme="dark"] .status-approved' in css
    assert 'src="/static/js/theme.js' in base
    assert '<script>' not in base


def test_login_discloses_secure_staff_provisioning():
    project_root = Path(__file__).resolve().parents[1]
    login_template = (
        project_root / "app" / "templates" / "login.html"
    ).read_text(encoding="utf-8")
    base_template = (
        project_root / "app" / "templates" / "base.html"
    ).read_text(encoding="utf-8")
    auth_js = (
        project_root / "app" / "static" / "js" / "auth.js"
    ).read_text(encoding="utf-8")
    css = (
        project_root / "app" / "static" / "css" / "app.css"
    ).read_text(encoding="utf-8")

    assert "public registration is not available for these roles" in login_template.lower()
    assert 'data-reviewer-link href="/"' in base_template
    assert 'data-reviewer-link href="/reviewer/resource-bookings"' in base_template
    assert 'data-admin-link href="/#department-workload"' in base_template
    assert 'name="expected_role" value="student" checked required' in login_template
    assert 'name="expected_role" value="reviewer" required' in login_template
    assert 'name="expected_role" value="administrator" required' in login_template
    assert "Student Portal" in login_template
    assert "Access academic and administrative student services." in login_template
    assert "Review applications, manage departmental queues" in login_template
    assert "Manage campus operations, applications, resources, users, and analytics." in login_template
    assert "Account issued by an authorized administrator" in login_template
    assert 'href="/register"' in login_template
    assert 'id="privileged-account-guidance" hidden' in login_template
    assert "Sign in as ${roleName}" in auth_js
    assert 'input[name="expected_role"]:checked' in auth_js
    assert ".role-choice-input:checked + .role-choice-card" in css
    assert ".role-choice-input:focus-visible + .role-choice-card" in css
    assert ".role-choice-grid { grid-template-columns: 1fr;" in css
    assert 'body[data-page="login"] .topbar-actions [data-public-link]' in css


def test_directory_and_attendance_empty_states_and_synthetic_disclosures():
    project_root = Path(__file__).resolve().parents[1]
    app_js = (project_root / "app" / "static" / "js" / "app.js").read_text(
        encoding="utf-8"
    )
    attendance_js = (
        project_root / "app" / "static" / "js" / "attendance.js"
    ).read_text(encoding="utf-8")
    staff_template = (
        project_root / "app" / "templates" / "staff_directory.html"
    ).read_text(encoding="utf-8")
    cli = (project_root / "app" / "cli.py").read_text(encoding="utf-8")
    css = (project_root / "app" / "static" / "css" / "app.css").read_text(
        encoding="utf-8"
    )
    admin_js = (
        project_root / "app" / "static" / "js" / "admin.js"
    ).read_text(encoding="utf-8")

    assert "Directory records have not been added yet." in app_js
    assert "SYNTHETIC DEMONSTRATION DATA — NOT OFFICIAL" in app_js
    assert "No attendance records are available for your account yet." in attendance_js
    assert "No attendance groups or sessions are available." in attendance_js
    assert "No attendance sessions or group summaries exist yet." in attendance_js
    assert "Faculty and staff directory" in staff_template
    assert "seed-demo-directory" in cli
    assert "seed-demo-attendance" in cli
    assert "Refusing to seed demonstration data into the live database." in cli
    assert "attendance_migration_pending" in attendance_js
    assert "required database migration is pending" in attendance_js
    assert "admin-save-button" in admin_js
    assert "admin-deactivate-button" in admin_js
    assert "admin-activate-button" in admin_js
    assert 'html[data-theme="dark"] .status-active' in css
    assert 'html[data-theme="dark"] .admin-save-button' in css
    assert 'html[data-theme="dark"] .admin-deactivate-button' in css
    assert 'html[data-theme="dark"] .admin-activate-button' in css
    api_js = (project_root / "app" / "static" / "js" / "api.js").read_text(
        encoding="utf-8"
    )
    assert "The server returned an unexpected response." in api_js


def test_closed_attendance_editor_is_read_only_and_narrow_layout_is_compact():
    project_root = Path(__file__).resolve().parents[1]
    attendance_js = (
        project_root / "app" / "static" / "js" / "attendance.js"
    ).read_text(encoding="utf-8")
    css = (project_root / "app" / "static" / "css" / "app.css").read_text(
        encoding="utf-8"
    )

    assert "This attendance session is closed. Attendance records are read-only." in attendance_js
    assert "field.disabled = !isOpen" in attendance_js
    assert "save.disabled = !isOpen" in attendance_js
    assert "if (!isOpen) return" in attendance_js
    assert "@media (max-width: 380px)" in css
    assert "body[data-page=\"attendance\"] .topbar-actions" in css


def test_profile_dashboard_uses_professional_profile_layout():
    project_root = Path(__file__).resolve().parents[1]
    student_js = (
        project_root / "app" / "static" / "js" / "student.js"
    ).read_text(encoding="utf-8")
    css = (
        project_root / "app" / "static" / "css" / "app.css"
    ).read_text(encoding="utf-8")

    assert "profile-hero" in student_js
    assert "Personal information" in student_js
    assert "Academic information" in student_js
    assert "Account information" in student_js
    assert 'node("button", "Cancel"' in student_js
    assert "root.append(renderProfilePanel())" in student_js
    assert ".profile-overview-grid" in css
    assert ".profile-hero" in css


def test_profile_page_is_student_only_and_uses_real_profile_fields():
    project_root = Path(__file__).resolve().parents[1]
    profile_template = (
        project_root / "app" / "templates" / "profile.html"
    ).read_text(encoding="utf-8")
    page_routes = (
        project_root / "app" / "routes" / "page_routes.py"
    ).read_text(encoding="utf-8")
    student_js = (
        project_root / "app" / "static" / "js" / "student.js"
    ).read_text(encoding="utf-8")
    css = (project_root / "app" / "static" / "css" / "app.css").read_text(
        encoding="utf-8"
    )
    base = (project_root / "app" / "templates" / "base.html").read_text(
        encoding="utf-8"
    )

    assert 'id="profile-content"' in profile_template
    assert '@router.get("/profile")' in page_routes
    assert "loadProfilePage" in student_js
    assert 'api("/users/me")' in student_js
    assert 'application_type: "profile_correction"' in student_js
    assert 'contact_number' in student_js
    assert "profile-hero" in css
    assert ".profile-overview-grid" in css
    assert 'data-nav-profile' in base


def test_production_environment_requires_explicit_safe_settings(monkeypatch):
    monkeypatch.setenv("CAMPUSOS_ENVIRONMENT", "production")
    monkeypatch.delenv("CAMPUSOS_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("CAMPUSOS_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("CAMPUSOS_COOKIE_SECURE", raising=False)

    try:
        Settings.from_environment()
    except ValueError as exc:
        assert "CAMPUSOS_DATABASE_URL" in str(exc)
    else:
        raise AssertionError("Production settings must require an explicit database URL")


def test_demo_department_seeding_can_be_disabled(tmp_path):
    engine = make_engine(
        URL.create("sqlite", database=str(tmp_path / "production-like.sqlite"))
    )
    session_factory = make_session_factory(engine)
    try:
        initialize_database(
            engine,
            session_factory,
            environment="test",
            allow_demo_departments=False,
        )
        with session_factory() as db:
            assert db.scalar(select(Department.id).limit(1)) is None
    finally:
        engine.dispose()


def test_frontend_modules_load_via_http(client):
    project_root = Path(__file__).resolve().parents[1]
    js_files = sorted((project_root / "app" / "static" / "js").glob("*.js"))
    assert js_files
    for js_file in js_files:
        response = client.get(f"/static/js/{js_file.name}")
        assert response.status_code == 200, js_file.name
        assert "javascript" in response.headers.get("content-type", "").lower()

    audit_page = client.get("/audit")
    assert audit_page.status_code == 200
    assert "<!doctype html>" in audit_page.text.lower()
