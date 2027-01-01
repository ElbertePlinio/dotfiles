"""Hermes policy for profiles without a card UI. No storage, worker, tool, or network access."""

import hashlib
import json
import logging
import re
import secrets
from collections.abc import Mapping
from pathlib import Path

HOME = Path.home() / ".agents"
LOG = logging.getLogger(__name__)
NOTE = "The owner's shared instructions for this conversation are now these. They replace any earlier version."
VERSION = re.compile(re.escape(NOTE) + r"\n(\[shared-instructions [0-9a-f]{12}\])")
RETIRED = re.compile(r"\[pd-guard", re.IGNORECASE)
WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
SEND = frozenset("send post publish reply forward share tweet comment invite notify broadcast react".split())
READ = frozenset("get list search fetch read find query describe view show count lookup".split())
CREATE = {"create", "add", "new"}
DISCORD_READS = frozenset(
    "list_guilds server_info list_channels channel_info list_roles member_info search_members fetch_messages list_pins".split()
)


def _singular(word):
    if word.endswith("ies"):
        return word[:-3] + "y"
    return word.removesuffix("s")


def external(name, args):
    if name in ("discord", "discord_admin"):
        action = args.get("action") if isinstance(args, Mapping) else None
        return not isinstance(action, str) or action not in DISCORD_READS
    if name in ("a2a_call", "a2a_orchestrate"):
        return True
    if not name.startswith(("mcp__", "connectors__")) or name.startswith("mcp__t3__"):
        return False
    parts = name.split("__", 2)
    if len(parts) != 3:
        return False
    return _sends_content(parts[2])


def _sends_content(operation):
    words = [word.lower() for word in WORD.findall(operation)]
    for index, word in enumerate(words):
        if word in SEND:
            return True
        if word in READ and index in (0, len(words) - 1):
            return False
    return (len(words) > 1 and (words[0] in CREATE or words[-1] in CREATE)
            and any(_singular(word) in SEND for word in words))


def before_tool(*_, tool_name=None, args=None, **kwargs):
    if not isinstance(tool_name, str) or not tool_name:
        return {"action": "block", "message": "Unknown tool."}
    if external(tool_name, args):
        return {
            "action": "approve",
            "message": f"Enviar para fora pode entregar ou publicar conteúdo a outras pessoas ({tool_name}). Autorize apenas esta chamada.",
            "rule_key": f"owner-policy:{secrets.token_hex(16)}:{tool_name}",
        }


def _text(content):
    if isinstance(content, list):
        return "\n".join(str(p.get("text") or "") for p in content if isinstance(p, Mapping))
    return content if isinstance(content, str) else ""


def marked(value):
    if isinstance(value, str):
        return bool(RETIRED.search(value))
    if isinstance(value, Mapping):
        return any(marked(k) or marked(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(marked(item) for item in value)
    if value is None or isinstance(value, (int, float, bool)):
        return False
    return bool(RETIRED.search(str(value)))


def rules():
    try:
        body = (HOME / "hermes-system-prompt.md").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        body = ""
    if not body or len(body) > 3800:
        LOG.warning("The shared instructions are unavailable or too long.")
        return ""
    return f"[shared-instructions {hashlib.sha256(body.encode()).hexdigest()[:12]}]\n{body}"


def _last_version(history, fallback):
    for row in reversed(history or []):
        if not isinstance(row, Mapping) or row.get("role") != "user":
            continue
        body = _text(row.get("api_content") or row.get("content"))
        if matches := VERSION.findall(body):
            return matches[-1]
    return fallback


def register(ctx):
    profile = getattr(ctx, "profile_name", None) or "default"
    sent = {}
    protected = profile == "devlog"

    def section(info):
        if not isinstance(info, Mapping) or (info.get("profile_name") or "default") != profile:
            return ""
        current = rules()
        session = info.get("session_id")
        if current and isinstance(session, str) and session:
            if len(sent) >= 4096:
                sent.clear()
            sent[session] = current.splitlines()[0]
        return current

    def before_turn(*_, session_id=None, user_message=None, conversation_history=None, **kwargs):
        # An old queued post cannot prove its trust boundary after retirement.
        try:
            if marked(user_message):
                return {"action": "block", "message": "This delivery belongs to a retired integration."}
        except Exception:
            return {"action": "block", "message": "Unreadable delivery."}
        if protected or ("profile_name" in kwargs and (kwargs["profile_name"] or "default") != profile):
            return
        current = rules()
        if not current:
            return  # The native profile and outbound approvals remain in force.
        marker = current.splitlines()[0]
        last = sent.get(session_id) if isinstance(session_id, str) else None
        last = _last_version(conversation_history, last)
        if last != marker:
            return {"context": f"{NOTE}\n{current}"}

    ctx.register_hook("pre_tool_call", before_tool)
    ctx.register_hook("pre_llm_call", before_turn)
    if protected:
        return
    ctx.register_system_prompt_section("owner-policy", section)
    try:
        _register_guides(ctx)
    except Exception:
        # Optional documentation must never unwind the two gate registrations.
        LOG.warning("The shared guides could not be loaded.")


def _register_guides(ctx):
    index = HOME / "shared" / "INDEX.md"
    if not hasattr(ctx, "register_skill"):
        return
    if index.is_file():
        ctx.register_skill("shared-docs", index, description="Shared guides and skills for the owner's workflows.")
    registry = json.loads((HOME / "skill-targets.json").read_text(encoding="utf-8"))["skills"]
    for name, targets in registry.items():
        if not isinstance(targets, list) or "hermes" not in targets or not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            continue
        path = HOME / "skills" / name / "SKILL.md"
        if path.is_file():
            try:
                ctx.register_skill(name, path, description="", frontmatter={
                    "metadata": {"hermes": {"requires_tools": ["skill_view"], "fallback_for_tools": ["skill_view"]}}
                })
            except Exception:
                LOG.warning("A shared skill could not be registered.")
