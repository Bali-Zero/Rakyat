"""Keep direct personal identifiers out of application log arguments.

Whole rows/dicts and identifiers assigned to neutral variable names are outside this guard.
"""

import ast
from collections import defaultdict
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
LEVELS = {"debug", "info", "warning", "error", "critical", "exception"}
SAFE_CALLS = {
    "redact_identifier_for_log",
    "redact_pii",
    "hash",
    "sha256",
    "sha512",
    "md5",
    "bool",
    "len",
    "type",
    "isinstance",
} | {
    "hash_subject",  # Returns a SHA-256 digest in services/pii/violation_store.py.
    "_pseudonymize_for_log",  # Returns a SHA-256 prefix in services/security/brute_force.py.
    "_actor_ref",  # Returns a SHA-256 prefix in services/crm/company_link_access.py.
}


# Log lines that still name a colleague, per file. A number may only go down.
STILL_NAME_STAFF = {
    "app/deps/gate.py": 2,
    "app/modules/notifications/admin_router.py": 2,
    "app/modules/notifications/router.py": 1,
    "app/routers/compliance_obligations.py": 2,
    "app/routers/crm_clients_documents.py": 1,
    "app/routers/experience.py": 3,
    "app/routers/intake_gate.py": 1,
    "app/routers/intake_review.py": 5,
    "app/routers/intel.py": 1,
    "app/routers/knowledge_activity.py": 1,
    "app/routers/lkpm.py": 1,
    "app/routers/skill.py": 3,
    "app/routers/team_activity.py": 1,
    "services/analytics/attendance_monitor.py": 10,
    "services/communication/thread_manager.py": 1,
    "services/compliance/lkpm_deadline_notifier.py": 1,
    "services/compliance/visa_expiry_team_notifier.py": 2,
    "services/crm/assignment.py": 2,
    "services/crm/notifiers.py": 4,
    "services/crm/stale_practice_notifier.py": 3,
    "services/crm/waiting_documents_service.py": 1,
    "services/intake/gate_evaluator.py": 3,
    "services/integrations/drive/drive_auth.py": 1,
    "services/mail_loop/cli.py": 1,
    "services/monitoring/activity_logger.py": 4,
    "services/notifications/email_branding.py": 1,
    "services/oracle/oracle_database.py": 5,
    "services/portal/_mixins/documents.py": 2,
    "services/rag/agentic/tools.py": 1,
}
# The sender's own address, from the settings.
ALLOWED = {"services/notifications/resend_http.py": 1}


def _sensitive(name: str) -> bool:
    return (
        name in {"email", "phone", "phone_number", "whatsapp", "wa_id", "full_name", "client_name"}
        or name.endswith(("_email", "_phone"))
        or name.startswith("passport")
    )


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _raw_values(node: ast.AST) -> list[ast.AST]:
    if isinstance(node, ast.Call) and _call_name(node.func) in SAFE_CALLS:
        return []
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return []
    if isinstance(node, ast.Compare):
        return []
    if isinstance(node, ast.IfExp):
        return _raw_values(node.body) + _raw_values(node.orelse)
    if isinstance(node, ast.Name) and _sensitive(node.id):
        return [node]
    if isinstance(node, ast.Attribute) and _sensitive(node.attr):
        return [node]
    if isinstance(node, ast.Subscript):
        if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
            if _sensitive(node.slice.value):
                return [node]
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
        and _sensitive(node.args[0].value)
    ):
        return [node]
    if isinstance(node, ast.Call):
        children = [*node.args, *(kw.value for kw in node.keywords)]
        if isinstance(node.func, ast.Attribute):
            children.append(node.func.value)
        return [value for child in children for value in _raw_values(child)]
    return [value for child in ast.iter_child_nodes(node) for value in _raw_values(child)]


def _find_logs(source: str) -> list[tuple[ast.Call, list[ast.AST]]]:
    findings = []
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in LEVELS
            and (
                _call_name(node.func.value).lower().endswith("logger")
                or _call_name(node.func.value).lower() in {"log", "logging"}
                or (
                    isinstance(node.func.value, ast.Call)
                    and isinstance(node.func.value.func, ast.Attribute)
                    and isinstance(node.func.value.func.value, ast.Name)
                    and node.func.value.func.value.id == "logging"
                    and node.func.value.func.attr == "getLogger"
                )
            )
        ):
            values = [
                value
                for arg in [*node.args, *(kw.value for kw in node.keywords)]
                for value in _raw_values(arg)
            ]
            if values:
                findings.append((node, values))
    return findings


@pytest.mark.parametrize("level", sorted(LEVELS))
@pytest.mark.parametrize(
    "receiver",
    [
        "logger",
        "log",
        "logging",
        "self.logger",
        "_logger",
        "std_logger",
        "_DROPPED_FIELDS_LOGGER",
        "self.AuditLogger",
        "mixedLoGgEr",
        "logging.getLogger(__name__)",
    ],
)
@pytest.mark.parametrize(
    "argument",
    [
        'f"Contact {email}"',
        '"Contact %s", user_email',
        '"Contact", extra={"contact": request.phone}',
        "f\"Contact {row['full_name']}\"",
        '"Contact %s", row.get("client_name")',
        '"Contact %s", payload.get("passport_number")',
        '"Contact %s", phone_number',
        '"Contact %s", whatsapp',
        '"Contact %s", wa_id',
        '"Contact %s", contact_phone',
        '"Contact %s", _normalize_phone(phone)[-4:]',
        '"Contact %s", str(email).lower()',
        '"Contact %s", email or "missing"',
        '"Contact %s", email if enabled else None',
        '"Contact %s", "%s" % email',
        '"Contact {}".format(email)',
    ],
)
def test_finds_raw_identifiers(level, receiver, argument):
    assert len(_find_logs(f"{receiver}.{level}(\n{argument}\n)")) == 1


@pytest.mark.parametrize(
    "source",
    [
        'logger.info("email")',
        'logger.info("Client %s", client_id)',
        'logger.info("Contact %s", redact_identifier_for_log(row.get("email")))',
        'logger.info("Contact %s", hashlib.sha256(email.encode()).hexdigest())',
        'logger.info("Contact %s", hash_subject(email))',
        'logger.info("Contact %s", _pseudonymize_for_log(email))',
        'logger.info("Contact %s", _actor_ref(email))',
        'logger.info("Contact", extra={"email": bool(email)})',
        'logger.info("Contact %s", len(request.phone))',
        'logger.info("Contact %s", type(full_name).__name__)',
        'logger.info("Contact %s", isinstance(phone, str))',
        'logger.info("Contact %s", email is not None)',
        'logger.info("Contact %s", not email)',
        'logger.info("Contact %s", "present" if email else "missing")',
        'other.info("Contact %s", email)',
        "send_email(email)",
    ],
)
def test_accepts_safe_arguments(source):
    assert _find_logs(source) == []


def test_application_logs_hold_no_addresses():
    findings = defaultdict(list)
    for folder in ("app", "core", "services"):
        for path in sorted((BACKEND / folder).rglob("*.py")):
            name = path.relative_to(BACKEND).as_posix()
            if "/tests/" in name:
                continue
            for call, values in _find_logs(path.read_text(encoding="utf-8")):
                findings[name].append(
                    f"{name}:{call.lineno}: {', '.join(map(ast.unparse, values))}"
                )
    known = STILL_NAME_STAFF | ALLOWED
    new = [
        line
        for name, lines in findings.items()
        if len(lines) > known.get(name, 0)
        for line in lines
    ]
    assert not new, "Use the row id or redact_identifier_for_log in:\n" + "\n".join(new)
