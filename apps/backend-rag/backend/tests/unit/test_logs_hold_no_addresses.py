"""Keep direct personal identifiers out of application log arguments.

Whole rows/dicts and identifiers assigned to neutral variable names are outside this guard.
"""

import ast
from collections import Counter, defaultdict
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


# Log lines that still name a colleague: what each file prints and how often. Only ever fewer.
STILL_NAME_STAFF = {
    "app/deps/gate.py": {"email": 2},
    "app/modules/notifications/admin_router.py": {"current_user.get('email')": 2},
    "app/modules/notifications/router.py": {"current_user.get('email')": 1},
    "app/routers/compliance_obligations.py": {"reviewer_email": 2},
    "app/routers/crm_clients_documents.py": {"user_email": 1},
    "app/routers/experience.py": {"current_user.get('email', '?')": 3},
    "app/routers/intake_gate.py": {"user_email": 1},
    "app/routers/intake_review.py": {"user_email": 5},
    "app/routers/intel.py": {"user.get('email')": 1},
    "app/routers/knowledge_activity.py": {"user_email": 1},
    "app/routers/lkpm.py": {"current_user.get('email')": 1},
    "app/routers/skill.py": {"current_user.get('email', '?')": 3},
    "app/routers/team_activity.py": {"own_email, requested_email": 1},
    "services/analytics/attendance_monitor.py": {"email": 6, "inc['email']": 4},
    "services/communication/thread_manager.py": {"email": 1},
    "services/compliance/lkpm_deadline_notifier.py": {"assignee_email": 1},
    "services/compliance/visa_expiry_team_notifier.py": {"team_email": 2},
    "services/crm/assignment.py": {"lead['email']": 2},
    "services/crm/notifiers.py": {"email": 1, "leader_email": 3},
    "services/crm/stale_practice_notifier.py": {
        "settings.admin_notification_email": 1,
        "email": 1,
        "leader_email": 1,
    },
    "services/crm/waiting_documents_service.py": {"team_leader_email": 1},
    "services/intake/gate_evaluator.py": {"email": 3},
    "services/integrations/drive/drive_auth.py": {"user_email": 1},
    "services/mail_loop/cli.py": {"args.email": 1},
    "services/monitoring/activity_logger.py": {"user_email, user_email": 2, "user_email": 2},
    "services/notifications/email_branding.py": {"email": 1},
    "services/oracle/oracle_database.py": {"user_email": 5},
    "services/portal/_mixins/documents.py": {"lead_email": 2},
    "services/rag/agentic/tools.py": {"email": 1},
}


def _sensitive(name: str) -> bool:
    if name in {"from_email", "sender_email"}:  # Our own sender address, from the settings.
        return False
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
        'logger.info("Sent from %s", settings.from_email)',
        "send_email(email)",
    ],
)
def test_accepts_safe_arguments(source):
    assert _find_logs(source) == []


def _new(found: dict[str, Counter], known: dict[str, dict[str, int]]) -> list[str]:
    return [
        f"{name}: {what}"
        for name, lines in found.items()
        for what in (lines - Counter(known.get(name, {})))
    ]


def test_a_known_line_does_not_cover_another():
    known = {"a.py": {"user_email": 1}}
    assert _new({"a.py": Counter(["user_email"])}, known) == []
    assert _new({"a.py": Counter(["client_email"])}, known) == ["a.py: client_email"]
    assert _new({"b.py": Counter(["user_email"])}, known) == ["b.py: user_email"]


def test_application_logs_hold_no_addresses():
    found = defaultdict(Counter)
    for folder in ("app", "core", "services"):
        for path in sorted((BACKEND / folder).rglob("*.py")):
            name = path.relative_to(BACKEND).as_posix()
            if "/tests/" in name:
                continue
            for _, values in _find_logs(path.read_text(encoding="utf-8")):
                found[name][", ".join(map(ast.unparse, values))] += 1
    new = _new(found, STILL_NAME_STAFF)
    assert not new, "Use the row id or redact_identifier_for_log in:\n" + "\n".join(new)
