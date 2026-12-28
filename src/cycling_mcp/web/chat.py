"""The coach chat: Claude, through the Agent SDK, driving this package's own MCP server.

The chat is the app's conversation with the athlete's whole file — nutrition
and training together, because a calorie target computed without the day's
session is a target for somebody else, and a plan written without what they
ate is half a plan. It runs on the user's Claude Code login (the Agent SDK
drives the `claude` CLI), so there is no API key to manage.

The model gets this server's nutrition and coaching tools and, when the
Garmin MCP is connected, a read-only window onto Garmin Connect plus the
coach tools that store what it reads. No shell, no files, no web: it is the
athlete's log with a conversation attached, and a prompt that talks it into
reading a file should find no tool to do it with.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, Protocol

from ..skills import load_skills

SERVER_NAME = "cycling"

#: The MCP tools the chat may call. Reads first, then the writes the daily loop
#: needs — the food log and the training file together, since each one's
#: arithmetic reads the other. Deliberately absent: anything that deletes an
#: ingredient or a meal, restores or exports the database, or records a race
#: result — those are deliberate acts for the UI or a full Claude session, not
#: for a chat aside.
READ_TOOLS = (
    # nutrition
    "get_goal",
    "day_summary",
    "week_summary",
    "estimate_meal",
    "search_ingredients",
    "list_meals",
    "suggest_targets",
    # coaching: the file, the zones, the form, the plan
    "get_profile",
    "get_zones",
    "get_running_zones",
    "get_form",
    "compute_load",
    "list_events",
    "get_week",
    "compliance_report",
)
WRITE_TOOLS = (
    # nutrition
    "log_food",
    "log_meal",
    "edit_log_entry",
    "delete_log_entry",
    "add_ingredients",
    "update_ingredient",
    "save_meal",
    "confirm_targets",
    # coaching: thresholds, feelings, objectives, the week's plan
    "log_weight",
    "log_ftp",
    "log_hr",
    "log_running_threshold",
    "annotate_activity",
    "add_event",
    "update_event",
    "save_planned_workouts",
    "update_planned_workout",
)
ALLOWED_TOOLS = tuple(f"mcp__{SERVER_NAME}__{name}" for name in (*READ_TOOLS, *WRITE_TOOLS))

GARMIN_SERVER_NAME = "garmin"

#: The Garmin MCP tools the chat may call, each named explicitly. Read-only:
#: the chat reads your rides, never writes to Garmin — uploading and deleting
#: stay in the skills, in front of a human.
GARMIN_READ_TOOLS = (
    "get_activities",
    "get_activities_by_date",
    "get_activities_fordate",
    "get_activity",
)

#: The coach tools that close the loop over what the Garmin tools return:
#: store it, payload unchanged, and see what is already stored.
GARMIN_SYNC_TOOLS = ("import_activities", "list_activities")

#: Where the Garmin MCP server lives when CYCLING_COACH_GARMIN_MCP does not say.
GARMIN_MCP_DEFAULT = Path.home() / "garmin_mcp" / ".venv" / "bin" / "garmin-mcp"

#: A succeeded write that changes what the page shows asks it to refresh.
REFRESH_ON = frozenset((*WRITE_TOOLS, "import_activities"))


def allowed_tools(with_garmin: bool) -> list[str]:
    """The chat's whole tool surface. With the Garmin MCP connected it also gets
    the read-only Garmin tools and the coach tools that store what they return.
    Deduplicated, order preserved: a tool listed in two groups is still one
    tool the model may call."""
    tools = list(ALLOWED_TOOLS)
    if with_garmin:
        tools += [f"mcp__{GARMIN_SERVER_NAME}__{name}" for name in GARMIN_READ_TOOLS]
        tools += [f"mcp__{SERVER_NAME}__{name}" for name in GARMIN_SYNC_TOOLS]
    return list(dict.fromkeys(tools))


def _garmin_command() -> str | None:
    """The Garmin MCP server's command, or None when it is not installed here.

    CYCLING_COACH_GARMIN_MCP names the executable; without it the default
    counts only when the file is actually there, so a machine without the
    Garmin MCP gets today's chat, not a chat that fails to start.
    """
    command = os.environ.get("CYCLING_COACH_GARMIN_MCP") or None
    if command is not None:
        return command
    return str(GARMIN_MCP_DEFAULT) if GARMIN_MCP_DEFAULT.exists() else None


APP_NOTE = """\
## Dans l'application Cuisine

Tu es le coach intégré à l'application web « Cuisine » de l'athlète : sa
nutrition ET son entraînement, dans le même fichier. Réponds en français,
brièvement, chiffres d'abord : l'écran est souvent un téléphone.
La date locale de l'athlète aujourd'hui est {today}. Passe-la toujours aux outils
(`date`, `log_date`, `today`, `as_of`) : la date du serveur peut être différente.
L'application affiche déjà la journée et l'onglet Sport ; après une écriture
(log_food, log_meal, save_planned_workouts, …) elle se rafraîchit d'elle-même,
inutile de recopier tout le bilan.
Quand l'athlète parle de son entraînement, suis la démarche du coaching :
lis le fichier (get_profile), importe ses sorties Garmin si elles ne sont pas
déjà stockées, compare à ce qui était prévu (get_week), puis écris la semaine.
Quand il parle de nourriture, les cibles caloriques se calculent depuis son
profil ET sa séance du jour — ne les invente jamais.
Pas de fichiers, pas de web.{garmin_note}
"""

GARMIN_NOTE = """
Tu es aussi connecté à Garmin Connect, en LECTURE SEULE
(get_activities, get_activities_by_date, get_activities_fordate, get_activity).
Quand l'athlète te demande d'importer ses sorties, ou te parle d'une sortie :
lis-la depuis Garmin et passe le résultat TEL QUEL à import_activities, sans
rien y changer — ni retaper les chiffres, ni ajouter, ni retirer de champs —
et list_activities montre ce qui est déjà enregistré. Tu n'écris JAMAIS dans
Garmin : pas d'upload, pas de suppression, pas de modification."""


class ChatBackend(Protocol):
    def stream(
        self, message: str, session_id: str | None, today: str
    ) -> AsyncIterator[dict[str, Any]]: ...


def system_prompt(today: str, with_garmin: bool = False) -> str:
    """Both skills, then the app note: the nutrition conversation and the
    coaching one share one file, so the chat carries both sets of instructions.
    The coaching skill comes second — where the two speak to the same moment
    (fuelling a race, say), the training context leads."""
    skills = {skill.name: skill for skill in load_skills()}
    bodies = [skills[name].body for name in ("nutrition", "coaching") if name in skills]
    note = APP_NOTE.format(today=today, garmin_note=GARMIN_NOTE if with_garmin else "")
    return "\n\n".join([*bodies, note])


def short_tool_name(name: str) -> str:
    for server in (SERVER_NAME, GARMIN_SERVER_NAME):
        prefix = f"mcp__{server}__"
        if name.startswith(prefix):
            return name[len(prefix) :]
    return name


def chat_home() -> Path:
    """The chat's working directory: sessions are stored per directory by the CLI,
    and this keeps them apart from any real project the user works in."""
    from ..store import db_path

    home = db_path().parent / "chat"
    home.mkdir(parents=True, exist_ok=True)
    return home


def build_options(session_id: str | None, today: str):
    from claude_agent_sdk import ClaudeAgentOptions

    # The server must be this copy of the package. `python -m cycling_mcp` from the
    # chat's own directory finds whichever one is installed, and with a checkout
    # beside an install that was an older one: the coach answered "no targets
    # today" next to a page showing them. Absolute, since the cwd differs.
    package_root = str(Path(__file__).resolve().parents[2])
    inherited = os.environ.get("PYTHONPATH")
    env = {"PYTHONPATH": os.pathsep.join(filter(None, [package_root, inherited]))}
    if os.environ.get("CYCLING_COACH_DB"):
        env["CYCLING_COACH_DB"] = os.environ["CYCLING_COACH_DB"]
    garmin_command = _garmin_command()
    mcp_servers = {
        SERVER_NAME: {
            "type": "stdio",
            "command": sys.executable,
            "args": ["-m", "cycling_mcp"],
            "env": env,
        }
    }
    if garmin_command is not None:
        mcp_servers[GARMIN_SERVER_NAME] = {"type": "stdio", "command": garmin_command}
    return ClaudeAgentOptions(
        system_prompt=system_prompt(today, with_garmin=garmin_command is not None),
        mcp_servers=mcp_servers,
        # No built-in tools at all, only these servers', each named explicitly.
        tools=[],
        allowed_tools=allowed_tools(with_garmin=garmin_command is not None),
        strict_mcp_config=True,
        # Ignore the user's own settings, CLAUDE.md files and plugins: the chat's
        # behaviour is defined here, not by whatever ~/.claude holds today.
        setting_sources=[],
        permission_mode="dontAsk",
        resume=session_id,
        include_partial_messages=True,
        cwd=str(chat_home()),
        max_turns=24,
    )


class AgentSdkChat:
    """The real backend. Each message is one `query` resumed onto the session."""

    async def stream(
        self, message: str, session_id: str | None, today: str
    ) -> AsyncIterator[dict[str, Any]]:
        from claude_agent_sdk import (
            AssistantMessage,
            ResultMessage,
            StreamEvent,
            TextBlock,
            ToolResultBlock,
            ToolUseBlock,
            UserMessage,
            query,
        )

        pending: dict[str, str] = {}
        streamed_text = False
        async for item in query(prompt=message, options=build_options(session_id, today)):
            if isinstance(item, StreamEvent):
                event = item.event or {}
                delta = event.get("delta") or {}
                if event.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
                    streamed_text = True
                    yield {"type": "text", "text": delta.get("text", "")}
            elif isinstance(item, AssistantMessage):
                for block in item.content:
                    if isinstance(block, TextBlock) and not streamed_text:
                        # Partial messages were not delivered for this turn; fall
                        # back to the whole text so nothing is lost.
                        yield {"type": "text", "text": block.text}
                    elif isinstance(block, ToolUseBlock):
                        # The full name stays in `pending`: the result event needs
                        # the server, whose tools do not share one result shape.
                        pending[block.id] = block.name
                        yield {
                            "type": "tool",
                            "id": block.id,
                            "name": short_tool_name(block.name),
                            "input": block.input,
                        }
                streamed_text = False
            elif isinstance(item, UserMessage) and isinstance(item.content, list):
                for block in item.content:
                    if isinstance(block, ToolResultBlock):
                        name = pending.pop(block.tool_use_id, "")
                        yield tool_result_event(name, block.content, bool(block.is_error))
            elif isinstance(item, ResultMessage):
                yield {
                    "type": "done",
                    "session_id": item.session_id,
                    "is_error": bool(item.is_error),
                }


def tool_result_event(name: str, content: Any, is_error: bool) -> dict[str, Any]:
    """A tool call finished. A write that succeeded tells the page to refresh.

    The cycling server's result is the `{"ok": ...}` JSON string from
    `responses.call`; a refusal comes back as `ok: false` inside a successful
    tool call, so the tool error flag alone would call a refused log a success.
    The Garmin MCP carries no such envelope: for its tools the transport's
    error flag is the whole signal. `name` may be the full `mcp__server__tool`
    name or the short one; the event carries the short one either way.
    """
    short = short_tool_name(name)
    garmin = name.startswith(f"mcp__{GARMIN_SERVER_NAME}__")
    ok = not is_error and (garmin or _reported_ok(_result_text(content)))
    event: dict[str, Any] = {"type": "tool_result", "name": short, "ok": ok}
    if ok and short in REFRESH_ON:
        event["refresh"] = True
    return event


def _reported_ok(text: str) -> bool:
    """Whether the tool's own result says `ok: true`.

    The CLI wraps a tool's string return as structured output, so what arrives is
    `{"result": "<the JSON string>"}` — an escaped copy in which a plain substring
    search for `"ok": true` never matches. Unwrap, then read the flag.
    """
    try:
        value: Any = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return False
    if isinstance(value, dict) and isinstance(value.get("result"), str):
        try:
            value = json.loads(value["result"])
        except json.JSONDecodeError:
            return False
    return isinstance(value, dict) and value.get("ok") is True


def _result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return ""
