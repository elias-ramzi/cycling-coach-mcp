"""Cuisine, the web UI: its routes, its guard, and the plate preview it is built on.

Offline and hermetic like the rest of the suite: Starlette's TestClient on a
scratch database, and a stub in place of the Agent SDK.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("starlette")
pytest.importorskip("httpx")

from starlette.testclient import TestClient

from cycling_mcp import coach, nutrition, server, store
from cycling_mcp.web import auth
from cycling_mcp.web.app import CSP, OPERATIONS, Settings, create_app
from cycling_mcp.web.chat import (
    ALLOWED_TOOLS,
    GARMIN_READ_TOOLS,
    GARMIN_SYNC_TOOLS,
    WRITE_TOOLS,
    allowed_tools,
    build_options,
    system_prompt,
    tool_result_event,
)

DAY = "2026-08-24"
HEADERS = {"x-cuisine": "1"}
SKYR = {
    "name": "skyr",
    "kcal_100g": 63,
    "protein_100g": 11,
    "fiber_100g": 0,
    "default_portion_g": 150,
}
RICE = {"name": "riz cuit", "kcal_100g": 130, "protein_100g": 2.7, "fiber_100g": 0.4}


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    return tmp_path / "coach.db"


@pytest.fixture
def athlete():
    coach.update_profile(height_cm=178, birth_year=1995, gender="male")
    coach.log_weight(value_kg=72.0, effective_date="2026-08-01")
    nutrition.add_ingredients([SKYR, RICE])


@pytest.fixture
def client():
    return TestClient(create_app(), base_url="http://127.0.0.1")


def op(client, operation, /, **body):
    response = client.post(f"/api/{operation}", json=body, headers=HEADERS)
    return response.status_code, response.json()


# ---- estimate_items -------------------------------------------------------


def test_estimate_items_previews_without_writing(athlete):
    preview = nutrition.estimate_items(
        [{"ingredient": "skyr", "portions": 1}, {"ingredient": "riz cuit", "grams": 200}]
    )
    assert preview["stored"] is False
    assert [item["grams"] for item in preview["items"]] == [150.0, 200.0]
    assert preview["totals"]["kcal"] == round(63 * 1.5 + 130 * 2, 1)
    assert nutrition.day_summary(DAY)["entry_count"] == 0


def test_estimate_items_agrees_with_what_log_food_stores(athlete):
    entries = [{"ingredient": "riz cuit", "grams": 175}, {"label": "tarte", "kcal": 320}]
    preview = nutrition.estimate_items(entries, date_str=DAY)
    logged = nutrition.log_food(entries, log_date=DAY, slot="dinner")
    assert preview["totals"]["kcal"] == logged["day"]["totals"]["kcal"]
    assert [i["kcal"] for i in preview["items"]] == [e["kcal"] for e in logged["entries"]]


def test_estimate_items_reports_a_refused_item_and_totals_the_rest(athlete):
    preview = nutrition.estimate_items(
        [{"ingredient": "riz cuit", "grams": 100}, {"ingredient": "pâtes", "grams": 100}]
    )
    assert [item["index"] for item in preview["items"]] == [0]
    assert preview["unresolved"][0]["index"] == 1
    assert "pâtes" in preview["unresolved"][0]["error"]
    assert preview["totals"]["kcal"] == 130.0


def test_estimate_items_gives_the_subtraction_when_targets_exist(athlete):
    nutrition.confirm_targets(date_str=DAY, kcal=2400, protein_g=150, fiber_g=30)
    nutrition.log_food([{"ingredient": "skyr", "grams": 300}], log_date=DAY, slot="breakfast")
    preview = nutrition.estimate_items([{"ingredient": "riz cuit", "grams": 200}], date_str=DAY)
    before, after = preview["remaining_before"], preview["remaining_after"]
    assert before["kcal"] == (2400 - 189)
    assert after["kcal"] == round(before["kcal"] - 260, 1)
    assert after["protein_g"] == round(before["protein_g"] - 5.4, 1)


def test_estimate_items_without_targets_says_so_rather_than_inventing_a_remainder(athlete):
    preview = nutrition.estimate_items([{"ingredient": "riz cuit", "grams": 200}], date_str=DAY)
    assert preview["remaining_before"] is None
    assert preview["remaining_after"] is None


def test_estimate_items_refuses_a_non_list():
    with pytest.raises(nutrition.NutritionError):
        nutrition.estimate_items({"ingredient": "riz cuit"})


def test_the_estimate_meal_tool_wraps_estimate_items(athlete):
    out = json.loads(server.estimate_meal(items=[{"ingredient": "riz cuit", "grams": 100}]))
    assert out["ok"] is True and out["totals"]["kcal"] == 130.0


# ---- routes ---------------------------------------------------------------


def test_every_operation_reaches_its_function(client, athlete):
    status, day = op(client, "day_summary", date_str=DAY)
    assert status == 200 and day["ok"] and day["date"] == DAY
    status, logged = op(
        client, "log_food", entries=[{"ingredient": "skyr", "portions": 2}], log_date=DAY
    )
    assert logged["ok"] and logged["logged"] == 1
    _, edited = op(client, "edit_log_entry", entry_id=logged["entries"][0]["id"], grams=100)
    assert edited["ok"]
    _, found = op(client, "search_ingredients", query="sky")
    assert found["matches"][0]["name"] == "skyr"
    _, weight = op(client, "log_weight", value_kg=71.5, effective_date=DAY)
    assert weight["ok"] and weight["stored"]["value_kg"] == 71.5


def test_a_refusal_comes_back_in_the_mcp_shape(client, athlete):
    _, result = op(client, "edit_log_entry", entry_id=999_999, grams=10)
    assert result["ok"] is False and result["error"]


def test_the_page_cannot_choose_the_athlete(client, athlete):
    status, result = op(client, "day_summary", athlete_id=2)
    assert status == 400 and "athlete_id" in result["error"]


def test_an_unknown_argument_is_refused_by_name_not_a_crash(client):
    status, result = op(client, "day_summary", dat="2026-08-24")
    assert status == 400 and "dat" in result["error"]


def test_update_ingredient_keeps_its_open_keyword_set(client, athlete):
    _, result = op(client, "update_ingredient", name="skyr", fiber_100g=0.5)
    assert result["ok"], result


def test_an_unknown_operation_is_404(client):
    status, _ = op(client, "export_data")
    assert status == 404


def test_no_operation_restores_or_exports_the_database():
    assert not {"import_data", "export_data"} & set(OPERATIONS)


def test_a_write_without_the_custom_header_is_refused(client):
    # A cross-site form or text/plain fetch cannot set it without a preflight.
    response = client.post("/api/day_summary", content="{}")
    assert response.status_code == 403


def test_a_foreign_host_header_is_refused_on_localhost(client):
    response = client.get("/", headers={"host": "attacker.example"})
    assert response.status_code == 400


def test_security_headers_are_on_every_response(client):
    response = client.get("/")
    assert response.headers["content-security-policy"] == CSP
    assert "'unsafe-inline'" not in CSP
    assert response.headers["x-content-type-options"] == "nosniff"


def test_assets_are_revalidated_so_an_update_reaches_the_browser(client):
    # Without a Cache-Control, a browser guesses a freshness lifetime from
    # Last-Modified and keeps running yesterday's JS after an update.
    for path in ("/js/ui.js", "/app.css", "/sw.js"):
        assert client.get(path).headers["cache-control"] == "no-cache", path
    # A response that sets its own policy keeps it, not a second header beside it.
    assert client.get("/").headers.get_list("cache-control") == ["no-cache"]


def test_the_page_and_its_assets_are_served(client):
    assert "Cuisine" in client.get("/").text
    assert client.get("/js/main.js").status_code == 200
    assert client.get("/app.css").status_code == 200


# ---- LAN token ------------------------------------------------------------


@pytest.fixture
def lan_client():
    return TestClient(
        create_app(Settings(token="s3cret", allowed_hosts=("*",))),
        base_url="http://192.168.1.20",
        follow_redirects=False,
    )


def test_on_the_lan_nothing_is_served_without_the_token(lan_client):
    assert lan_client.get("/").status_code == 401
    assert lan_client.get("/js/main.js").status_code == 401
    assert lan_client.post("/api/day_summary", json={}, headers=HEADERS).status_code == 401


def test_a_wrong_token_is_refused(lan_client):
    assert lan_client.get("/?t=nope").status_code == 401


def test_the_token_is_traded_for_a_cookie_and_dropped_from_the_url(lan_client):
    response = lan_client.get("/?t=s3cret")
    assert response.status_code == 303
    assert "t=" not in response.headers["location"]
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert "s3cret" not in cookie
    lan_client.cookies.set(auth.COOKIE, auth.session_value("s3cret"))
    assert lan_client.get("/").status_code == 200
    assert lan_client.post("/api/day_summary", json={}, headers=HEADERS).status_code == 200


def test_the_token_file_is_owner_only_and_stable(tmp_path):
    path = tmp_path / "web-token"
    first = auth.load_or_create_token(path)
    assert auth.load_or_create_token(path) == first
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


# ---- chat -----------------------------------------------------------------


class StubChat:
    def __init__(self, events):
        self.events = events
        self.calls = []

    async def stream(self, message, session_id, today):
        self.calls.append((message, session_id, today))
        for event in self.events:
            yield event


def sse_events(response):
    return [
        json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
    ]


def test_the_chat_streams_the_backend_events_as_sse():
    stub = StubChat([{"type": "text", "text": "Il reste "}, {"type": "done", "session_id": "abc"}])
    client = TestClient(create_app(Settings(chat=stub)), base_url="http://127.0.0.1")
    response = client.post(
        "/chat", json={"message": "Et ce soir ?", "today": DAY, "session_id": "s1"}, headers=HEADERS
    )
    assert response.headers["content-type"].startswith("text/event-stream")
    assert sse_events(response) == stub.events
    assert stub.calls == [("Et ce soir ?", "s1", DAY)]


def test_a_failing_chat_backend_becomes_an_error_event():
    class Broken:
        async def stream(self, message, session_id, today):
            raise RuntimeError("Failed to authenticate: run claude auth login")
            yield  # pragma: no cover

    client = TestClient(create_app(Settings(chat=Broken())), base_url="http://127.0.0.1")
    events = sse_events(client.post("/chat", json={"message": "x", "today": DAY}, headers=HEADERS))
    assert events[0]["type"] == "error"
    assert "claude auth login" in events[0]["message"]


def test_the_chat_needs_a_message_and_the_athletes_date():
    client = TestClient(create_app(Settings(chat=StubChat([]))), base_url="http://127.0.0.1")
    assert client.post("/chat", json={"message": "x"}, headers=HEADERS).status_code == 400


def test_the_chat_may_only_use_this_servers_own_tools():
    """One server, named tools only — and the deliberate absences pinned:
    restoring or exporting the database, deleting an ingredient or a meal,
    and recording a race result are acts for the UI or a full session."""
    assert all(tool.startswith("mcp__cycling__") for tool in ALLOWED_TOOLS)
    names = {tool.removeprefix("mcp__cycling__") for tool in ALLOWED_TOOLS}
    assert not names & {
        "import_data",
        "export_data",
        "delete_ingredient",
        "delete_meal",
        "record_race_result",
    }
    # The unified surface: nutrition and coaching reads and writes both present.
    assert names >= {
        "day_summary",
        "log_food",
        "get_profile",
        "get_zones",
        "get_running_zones",
        "get_form",
        "compute_load",
        "list_events",
        "get_week",
        "log_ftp",
        "log_hr",
        "log_running_threshold",
        "annotate_activity",
        "add_event",
        "save_planned_workouts",
        "update_planned_workout",
    }
    registered = getattr(server.app, "_tool_manager", None)
    if registered is not None:
        assert names <= {tool.name for tool in registered.list_tools()}


def test_the_garmin_connection_is_read_only_and_deliberate():
    # The whole Garmin surface, pinned: adding a tool here — above all a write
    # to Garmin — is a deliberate act, not a drift.
    assert GARMIN_READ_TOOLS == (
        "get_activities",
        "get_activities_by_date",
        "get_activities_fordate",
        "get_activity",
    )
    assert GARMIN_SYNC_TOOLS == ("import_activities", "list_activities")
    surface = allowed_tools(with_garmin=True)
    garmin = {t.removeprefix("mcp__garmin__") for t in surface if t.startswith("mcp__garmin__")}
    assert garmin == set(GARMIN_READ_TOOLS)
    cycling = {t.removeprefix("mcp__cycling__") for t in surface if t.startswith("mcp__cycling__")}
    assert cycling >= set(GARMIN_SYNC_TOOLS)
    registered = getattr(server.app, "_tool_manager", None)
    if registered is not None:
        assert set(GARMIN_SYNC_TOOLS) <= {tool.name for tool in registered.list_tools()}
    assert allowed_tools(with_garmin=False) == list(ALLOWED_TOOLS)


def test_the_chat_connects_the_garmin_mcp_when_it_is_installed(monkeypatch):
    pytest.importorskip("claude_agent_sdk")
    monkeypatch.setenv("CYCLING_COACH_GARMIN_MCP", "/opt/garmin-mcp")
    options = build_options(None, DAY)
    assert options.mcp_servers["garmin"] == {"type": "stdio", "command": "/opt/garmin-mcp"}
    assert "mcp__garmin__get_activities" in options.allowed_tools
    assert "mcp__cycling__import_activities" in options.allowed_tools
    assert "LECTURE SEULE" in options.system_prompt


def test_the_chat_without_the_garmin_mcp_keeps_todays_surface(monkeypatch):
    pytest.importorskip("claude_agent_sdk")
    monkeypatch.delenv("CYCLING_COACH_GARMIN_MCP", raising=False)
    monkeypatch.setattr("cycling_mcp.web.chat.GARMIN_MCP_DEFAULT", Path("/nonexistent/garmin-mcp"))
    options = build_options(None, DAY)
    assert "garmin" not in options.mcp_servers
    assert list(options.allowed_tools) == list(ALLOWED_TOOLS)
    assert "LECTURE SEULE" not in options.system_prompt


def test_the_chat_runs_this_copy_of_the_package(tmp_path, monkeypatch):
    # The page and the coach must agree, so the coach's server cannot be whichever
    # cycling_mcp happens to be installed. Asked from another directory, with the
    # relative PYTHONPATH a checkout is run with.
    pytest.importorskip("claude_agent_sdk")
    monkeypatch.setenv("PYTHONPATH", "src")
    spec = build_options(None, "2026-08-24").mcp_servers["cycling"]
    found = subprocess.run(
        [spec["command"], "-c", "import cycling_mcp; print(cycling_mcp.__file__)"],
        env={**os.environ, **spec["env"]},
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    # Both sides resolved: build_options already resolves the package root, and a
    # checkout reached through a symlink must still count as this copy — the two
    # path strings name the same file.
    assert (
        Path(found.stdout.strip()).resolve()
        == Path(server.__file__).with_name("__init__.py").resolve()
    )


def test_the_shell_the_service_worker_caches_is_the_shell_there_is():
    # A listed file that is gone makes the install fail, silently; one missing
    # from the list makes the app open offline without it.
    static = Path(server.__file__).parent / "web" / "static"
    listed = set(re.findall(r'"(js/[^"]+\.(?:js|css))"', (static / "sw.js").read_text()))
    expected = {
        str(path.relative_to(static))
        for pattern in ("js/**/*.js", "js/**/*.css")
        for path in static.glob(pattern)
    }
    assert listed == expected


def test_the_chat_prompt_is_both_skills_plus_the_date():
    """The chat carries the nutrition skill AND the coaching skill: one file,
    two conversations, and a model that sees only half of it plans half a week."""
    prompt = system_prompt(DAY)
    assert "Can I eat X?" in prompt or "can I eat" in prompt.lower()  # nutrition
    assert "get_profile" in prompt  # coaching
    assert DAY in prompt and "français" in prompt


def test_a_sport_write_asks_the_page_to_refresh():
    """Writing the training file refreshes the Sport tab like a food write
    refreshes the day: the page re-reads rather than the chat reciting."""
    for tool in (
        "log_running_threshold",
        "log_ftp",
        "annotate_activity",
        "save_planned_workouts",
        "add_event",
    ):
        assert tool_result_event(tool, '{"ok": true}', False)["refresh"] is True, tool
    assert "refresh" not in tool_result_event("get_form", '{"ok": true}', False)
    assert "refresh" not in tool_result_event("get_running_zones", '{"ok": true}', False)


def test_a_successful_write_asks_the_page_to_refresh():
    assert tool_result_event("log_food", '{"ok": true}', False)["refresh"] is True
    assert tool_result_event("import_activities", '{"ok": true}', False)["refresh"] is True
    assert "refresh" not in tool_result_event("day_summary", '{"ok": true}', False)
    refused = tool_result_event("log_food", '{"ok": false, "error": "no"}', False)
    assert refused["ok"] is False and "refresh" not in refused
    assert set(WRITE_TOOLS) >= {"log_food", "log_meal", "delete_log_entry"}


def test_a_garmin_tool_result_reads_the_transport_flag():
    """The Garmin MCP has no `{"ok": ...}` envelope: a call that transported
    fine must not show up as a red failure chip in the UI."""
    event = tool_result_event("mcp__garmin__get_activities", '[{"id": 1}]', False)
    assert event == {"type": "tool_result", "name": "get_activities", "ok": True}
    assert tool_result_event("mcp__garmin__get_activities", "boom", True)["ok"] is False
    # A short name keeps the cycling server's envelope reading.
    assert tool_result_event("get_activities", '[{"id": 1}]', False)["ok"] is False


def test_a_tool_result_wrapped_as_structured_output_is_read_through():
    """What the CLI actually delivers: the tool's JSON string inside `{"result": ...}`,
    escaped, so a substring search for `"ok": true` never matched and every tool
    call was shown as failed."""
    inner = json.dumps({"ok": True, "logged": 1}, indent=2)
    wrapped = json.dumps({"result": inner})
    assert tool_result_event("log_food", wrapped, False) == {
        "type": "tool_result",
        "name": "log_food",
        "ok": True,
        "refresh": True,
    }
    refused = json.dumps({"result": json.dumps({"ok": False, "error": "no"})})
    assert tool_result_event("log_food", refused, False)["ok"] is False
    as_blocks = [{"type": "text", "text": wrapped}]
    assert tool_result_event("day_summary", as_blocks, False)["ok"] is True
    assert tool_result_event("day_summary", "not json", False)["ok"] is False


# ---- sport operations -----------------------------------------------------

RUN = {
    "activityId": 9001,
    "activityName": "Morning 10k",
    "activityType": {"typeKey": "road_running"},
    "startTimeLocal": "2026-08-20 07:00:00",
    "startTimeGMT": "2026-08-20 05:00:00",
    "duration": 3000.0,
    "distance": 10000.0,
    "averageHR": 155,
}


def test_sport_operations_read_the_coach_layer(client, athlete):
    """The Sport tab's calls answer over the same RPC route as nutrition,
    each in the `{ok: ...}` shape the page's api() helper reads."""
    coach.log_running_threshold(threshold_pace_s_per_km=300.0, effective_date="2026-01-01")
    coach.import_activities([RUN])
    coach.add_event(name="Trail 100km", event_date="2027-09-15", distance_km=100.0, priority="A")

    status, activities = op(client, "list_activities", start="2026-08-01", end="2026-08-31")
    assert status == 200 and activities["ok"] and activities["count"] == 1
    assert activities["activities"][0]["sport"] == "running"

    status, stats = op(client, "sport_stats", start="2026-08-01", end="2026-08-31")
    assert status == 200 and stats["ok"] and stats["count"] == 1
    assert stats["by_sport"]["running"]["distance_m"] == 10000.0
    assert stats["daily"] and stats["daily"][0]["date"] == "2026-08-20"

    status, form = op(client, "get_form", start="2026-08-01", end="2026-08-31")
    assert status == 200 and form["ok"] and form["methods"] == {"pace": 1}

    status, load = op(client, "compute_load", start="2026-08-01", end="2026-08-31")
    assert status == 200 and load["ok"] and load["count"] == 1

    status, events = op(client, "list_events", when="upcoming", today=DAY)
    assert status == 200 and events["ok"] and events["next_a_event"]["name"] == "Trail 100km"

    status, zones = op(client, "get_running_zones")
    assert status == 200 and zones["ok"] and zones["pace_zones"]

    status, week = op(client, "get_week", start="2026-08-17", end="2026-08-23", today=DAY)
    assert status == 200 and week["ok"]


def test_sport_operations_refuse_the_athlete_id(client, athlete):
    """The same rule as every other operation: the page never chooses whose
    file it reads — the app serves one athlete."""
    for operation, body in (
        ("list_activities", {}),
        ("sport_stats", {"start": "2026-08-01", "end": "2026-08-31"}),
        ("get_form", {"start": "2026-08-01", "end": "2026-08-31"}),
        ("compute_load", {}),
        ("list_events", {}),
        ("get_running_zones", {}),
        ("get_week", {"start": "2026-08-17", "end": "2026-08-23"}),
        ("get_zones", {}),
    ):
        status, result = op(client, operation, athlete_id=2, **body)
        assert status == 400 and "athlete_id" in result["error"], operation


def test_sport_operations_refuse_unknown_arguments_by_name(client, athlete):
    status, result = op(client, "get_form", start="2026-08-01", end="2026-08-31", span="6w")
    assert status == 400 and "span" in result["error"]


def test_sport_operations_are_not_writes():
    """The tab reads the log; writing the plan stays with the coach chat. If a
    write tool is ever added here it must be a deliberate decision, not an
    accident of mapping a coach function."""
    assert not {
        "save_planned_workouts",
        "update_planned_workout",
        "import_activities",
        "annotate_activity",
        "add_event",
        "update_event",
        "log_running_threshold",
        "log_ftp",
        "log_hr",
    } & set(OPERATIONS)


def test_the_sport_tab_is_served(client):
    page = client.get("/").text
    assert 'data-route="sport"' in page
    assert 'data-view="sport"' in page
    assert "#i-sport" in page
    for asset in ("js/views/sport.js", "js/views/sport.css"):
        response = client.get(f"/{asset}")
        assert response.status_code == 200, asset
    shell = client.get("/sw.js").text
    assert "js/views/sport.js" in shell and "js/views/sport.css" in shell


def test_the_sport_view_uses_the_windowed_operations(client):
    """The view calls the windowed operations the app actually routes — a view
    calling an unrouted operation would fail silently in the browser."""
    view = client.get("/js/views/sport.js").text
    assert "sport_stats" in view
    assert "cuisine.sport.window" in view
    assert 'api("get_form"' in view and 'api("list_activities"' in view


def test_the_tab_bar_sport_first_and_journal_combines_day_and_week(client):
    """Sport leads the bar; Jour and Semaine share one Journal tab with a switch.

    Pins the two layout decisions so a later redesign cannot quietly undo them.
    """
    page = client.get("/").text
    nav = re.search(r'<nav class="nav".*?</nav>', page, re.S).group(0)
    assert re.findall(r'data-route="([^"]+)"', nav) == ["sport", "journal", "aliments"]
    assert 'data-route="semaine"' not in nav
    switch = re.search(r'<nav class="segmented".*?</nav>', page, re.S).group(0)
    assert re.findall(r'data-side="([^"]+)"', switch) == ["aujourdhui", "semaine"]
    # Both sides keep their own section and renderer.
    assert 'data-view="aujourdhui"' in page and 'data-view="semaine"' in page
