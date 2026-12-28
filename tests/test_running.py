"""Running thresholds, pace zones and rTSS: the multi-sport extension.

The cases here are the ones that would be wrong in a way nobody would notice —
a run scored against the cycling FTP, a VMA-based rTSS compared against a
pace-based one as if they shared a scale, a backdated threshold that silently
rewrites March's runs, a restore that drops the running table.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from cycling_mcp import coach, store, training
from cycling_mcp.coach import CoachError

FUTURE = (date.today() + timedelta(days=30)).isoformat()

# A flat 10 km road run in 50 minutes: 5:00/km, 12 km/h.
RUN_10K = {
    "activityId": 9001,
    "activityName": "Morning 10k",
    "activityType": {"typeKey": "road_running"},
    "startTimeLocal": "2026-07-05 07:00:00",
    "startTimeGMT": "2026-07-05 05:00:00",
    "duration": 3000.0,
    "distance": 10000.0,
    "averageHR": 155,
    "maxHR": 175,
}

# A trail run with serious climbing: same distance, much slower, higher HR.
TRAIL_RUN = {
    "activityId": 9002,
    "activityName": "Trail avec D+",
    "activityType": {"typeKey": "trail_running"},
    "startTimeLocal": "2026-07-06 08:00:00",
    "startTimeGMT": "2026-07-06 06:00:00",
    "duration": 5400.0,
    "distance": 12000.0,
    "elevationGain": 800.0,
    "averageHR": 162,
    "maxHR": 181,
}


def _import(conn, *activities):
    return coach.import_activities(list(activities))


# --------------------------------------------------------------------------
# pace zones (pure functions)
# --------------------------------------------------------------------------


def test_pace_zones_run_slow_to_fast():
    """z1 is the SLOWEST band on the pace axis — the fractions are inverted
    relative to power, and reading them the power way round puts the recovery
    zone at sprint pace. On the pace axis a zone's `fast_pace` is its quickest
    boundary and `slow_pace` its slowest; z1 has no slow bound (it extends to
    zero speed) and z5c no fast one."""
    zones = training.pace_zones(300.0)  # 5:00/km threshold
    by_key = {z["zone"]: z for z in zones}
    # z1 recovery: everything slower than 6:00/km (1.20 x 5:00)
    assert by_key["z1"]["fast_pace"] == "6:00/km"
    assert "slow_pace" not in by_key["z1"]
    # z4 threshold straddles 5:00/km
    assert by_key["z4"]["fast_pace"] == "4:54/km"
    assert by_key["z4"]["slow_pace"] == "5:09/km"
    # z5c anaerobic: everything faster than 4:24/km (0.88 x 5:00)
    assert by_key["z5c"]["slow_pace"] == "4:24/km"
    assert "fast_pace" not in by_key["z5c"]


def test_vma_pace_zones_run_slow_to_fast():
    """VMA fractions are of SPEED, so they run the same direction as the power
    zones: z1 slowest. 16 km/h VMA -> z2 aerobic is 10.4-12 km/h, i.e.
    5:00-5:46/km."""
    zones = training.vma_pace_zones(16.0)
    by_key = {z["zone"]: z for z in zones}
    assert by_key["z2"]["fast_pace"] == "5:00/km"  # 12.0 km/h
    assert by_key["z2"]["slow_pace"] == "5:46/km"  # 10.4 km/h = 346 s/km
    # z5b VO2max straddles VMA itself: 15.2-16.0 km/h
    assert by_key["z5b"]["fast_pace"] == "3:45/km"
    assert by_key["z5b"]["slow_pace"] == "3:57/km"


def test_pace_str_rounds_seconds_carry():
    """59.6 s rounds to 60 and must carry into the minute, not print 4:60/km."""
    assert training._pace_str(299.6) == "5:00/km"
    assert training._pace_str(300.0) == "5:00/km"
    assert training._pace_str(125.0) == "2:05/km"


# --------------------------------------------------------------------------
# rTSS (pure functions)
# --------------------------------------------------------------------------


def test_pace_tss_one_hour_at_threshold_scores_100():
    """The same construction as cycling TSS: one hour at threshold = 100."""
    # 10 km in 3000 s at a 300 s/km threshold: avg pace = 300 s/km -> IF = 1.0
    tss = training.pace_tss(3000.0, 10000.0, 300.0)
    expected = (3000.0 / 3600.0) * 1.0**2 * 100.0
    assert tss == pytest.approx(expected)
    # One full hour at threshold pace over 12 km (12 km/h = 300 s/km).
    assert training.pace_tss(3600.0, 12000.0, 300.0) == pytest.approx(100.0)


def test_pace_tss_faster_run_scores_higher():
    """IF = threshold_pace / avg_pace: a faster run has a smaller avg pace,
    so a LARGER IF. Inverting the ratio would make speeding up score less."""
    # 10 km in 1 h = 6:00/km against a 5:00/km threshold: IF = 300/360.
    slower = training.pace_tss(3600.0, 10000.0, 300.0)
    # 15 km in 1 h = 4:00/km: IF = 300/240 = 1.25.
    faster = training.pace_tss(3600.0, 15000.0, 300.0)
    assert faster > slower
    assert slower == pytest.approx((300.0 / 360.0) ** 2 * 100.0)
    assert faster == pytest.approx(156.25)


def test_vma_tss_scale_runs_lower_than_pace_scale():
    """Threshold pace sits at ~85-92% of VMA, so an hour at threshold pace
    scores 72-85 on the VMA scale, not 100. The two must never be summed
    without saying so — this pins the direction of the gap."""
    # VMA 16 km/h, threshold pace 300 s/km = 12 km/h = 75% of VMA.
    at_threshold = training.vma_tss(3600.0, 12000.0, 16.0)
    assert at_threshold == pytest.approx(56.25)  # 0.75^2 x 100
    assert at_threshold < 100.0


def test_rss_handles_zero_distance_without_raising():
    """A payload with no distance folds to a null load upstream; the pure
    functions must not divide by zero if called directly."""
    assert training.pace_tss(3000.0, 0.0, 300.0) == 0.0
    assert training.vma_tss(3000.0, 0.0, 16.0) == 0.0


# --------------------------------------------------------------------------
# compute_running_load: method preference and honest nulls
# --------------------------------------------------------------------------


def test_running_load_prefers_pace_over_hr():
    run = {"duration_s": 3000.0, "distance_m": 10000.0, "avg_hr": 155}
    load = training.compute_running_load(run, 300.0, 16.0, 170)
    assert load.method == "pace"
    assert load.threshold_pace_used_s_per_km == 300.0


def test_running_load_falls_back_to_vma_when_no_threshold_pace():
    run = {"duration_s": 3000.0, "distance_m": 10000.0, "avg_hr": 155}
    load = training.compute_running_load(run, None, 16.0, 170)
    assert load.method == "vma"
    assert load.vma_used_kmh == 16.0
    assert "vma_based" in load.flags
    assert load.reason  # says the scale differs from pace-based rTSS


def test_running_load_falls_back_to_hr_when_no_distance():
    run = {"duration_s": 3000.0, "distance_m": None, "avg_hr": 155}
    load = training.compute_running_load(run, 300.0, 16.0, 170)
    assert load.method == "hr"
    assert "hr_based" in load.flags


def test_running_load_null_with_reason_when_nothing_to_score_against():
    """A null is not a zero: a run with distance but no threshold on file must
    say why, not score 0 and read as a rest day."""
    run = {"duration_s": 3000.0, "distance_m": 10000.0, "avg_hr": None}
    load = training.compute_running_load(run, None, None, None)
    assert load.tss is None
    assert load.method == "none"
    assert "log_running_threshold" in load.reason


def test_running_load_no_duration_is_null_not_zero():
    load = training.compute_running_load(
        {"duration_s": None, "distance_m": 10000.0}, 300.0, 16.0, 170
    )
    assert load.tss is None
    assert load.method == "none"


# --------------------------------------------------------------------------
# log_running_threshold / get_running_zones (database)
# --------------------------------------------------------------------------


def test_log_running_threshold_stores_and_returns_zones(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    result = coach.log_running_threshold(
        vma_kmh=16.0,
        threshold_pace_min_per_km="5:00",
        threshold_hr=170,
        max_hr=190,
        effective_date="2026-01-01",
        method="field_test",
    )
    assert result["stored"]["vma_kmh"] == 16.0
    assert result["stored"]["threshold_pace_s_per_km"] == 300.0
    assert result["is_current"] is True
    assert result["pace_zones"]
    assert result["vma_pace_zones"]
    assert result["hr_zones"]


def test_log_running_threshold_requires_at_least_one_field(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    with pytest.raises(CoachError, match="at least one"):
        coach.log_running_threshold()


def test_log_running_threshold_rejects_both_pace_forms(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    with pytest.raises(CoachError, match="not both"):
        coach.log_running_threshold(threshold_pace_s_per_km=300.0, threshold_pace_min_per_km="5:00")


def test_log_running_threshold_rejects_bad_pace_string(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    with pytest.raises(CoachError, match="M:SS"):
        coach.log_running_threshold(threshold_pace_min_per_km="500")
    with pytest.raises(CoachError, match="00-59"):
        coach.log_running_threshold(threshold_pace_min_per_km="5:75")


def test_log_running_threshold_rejects_out_of_range(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    with pytest.raises(CoachError):
        coach.log_running_threshold(vma_kmh=40.0)  # above VMA_LIMITS_KMH
    with pytest.raises(CoachError):
        coach.log_running_threshold(vo2max_ml_kg_min=5.0)
    with pytest.raises(CoachError, match="above max HR"):
        coach.log_running_threshold(threshold_hr=190, max_hr=180)


def test_running_thresholds_resolve_per_field(tmp_path, monkeypatch):
    """Logging a VO2max on its own must not shadow a VMA recorded earlier —
    the same per-field rule as hr_history, or every pace zone would vanish
    the day the athlete mentions a watch VO2max estimate."""
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    coach.log_running_threshold(vma_kmh=16.0, effective_date="2026-01-01")
    coach.log_running_threshold(vo2max_ml_kg_min=52.0, effective_date="2026-06-01")
    zones = coach.get_running_zones(as_of="2026-07-01")
    assert zones["running"]["vma_kmh"] == 16.0
    assert zones["running"]["vo2max_ml_kg_min"] == 52.0
    assert zones["vma_pace_zones"]  # VMA survived the later VO2max-only entry


def test_running_threshold_hr_estimated_from_max(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    coach.log_running_threshold(max_hr=190, effective_date="2026-01-01")
    zones = coach.get_running_zones()
    assert zones["running"]["threshold_hr"] == round(190 * 0.92)
    assert zones["running"]["threshold_hr_estimated"] is True
    assert "hr_zones_note" in zones


def test_get_running_zones_without_thresholds_reports_problem(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    result = coach.get_running_zones()
    assert result["running"] is None
    assert "log_running_threshold" in result["problem"]


def test_backdated_running_threshold_does_not_rewrite_today(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    coach.log_running_threshold(vma_kmh=16.0, effective_date="2026-06-01")
    result = coach.log_running_threshold(vma_kmh=14.0, effective_date="2026-01-01")
    assert result["is_current"] is False
    assert "backdated" in result["note"]
    # Today's VMA is still the June one.
    assert coach.get_running_zones()["running"]["vma_kmh"] == 16.0


# --------------------------------------------------------------------------
# compute_load dispatches running activities to the running thresholds
# --------------------------------------------------------------------------


def test_compute_load_scores_run_against_running_thresholds(tmp_path, monkeypatch):
    """A run must never be scored against the cycling FTP — with both on file
    the dispatch on sport family is the only thing standing between a trail
    run and a nonsense power TSS."""
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    coach.log_ftp(value_watts=250, effective_date="2026-01-01")
    coach.log_running_threshold(threshold_pace_s_per_km=300.0, effective_date="2026-01-01")
    _import(None, RUN_10K)
    result = coach.compute_load(start="2026-07-01", end="2026-07-31", sport="running")
    assert result["count"] == 1
    row = result["activities"][0]
    assert row["method"] == "pace"
    # 10 km in 50 min at a 5:00/km threshold: IF = 1.0
    assert row["intensity_factor"] == pytest.approx(1.0)
    # as_dict rounds TSS to one decimal.
    assert row["tss"] == pytest.approx(83.3)


def test_compute_load_run_without_running_threshold_is_unscored_not_zero(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    coach.log_ftp(value_watts=250, effective_date="2026-01-01")
    _import(None, RUN_10K)
    result = coach.compute_load(start="2026-07-01", end="2026-07-31")
    row = result["activities"][0]
    assert row["tss"] is None
    assert row["method"] == "none"
    assert result["unscored"] == 1


def test_compute_load_cycling_ride_still_uses_ftp(tmp_path, monkeypatch):
    """The dispatch must not leak: a ride with power still scores on the
    cycling path even when running thresholds exist."""
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    coach.log_ftp(value_watts=250, effective_date="2026-01-01")
    coach.log_running_threshold(vma_kmh=16.0, effective_date="2026-01-01")
    ride = {
        "activityId": 5001,
        "activityType": {"typeKey": "road_biking"},
        "startTimeLocal": "2026-07-05 07:00:00",
        "duration": 3600.0,
        "distance": 40000.0,
        "avgPower": 200.0,
        "normPower": 200.0,
    }
    _import(None, ride)
    result = coach.compute_load(start="2026-07-01", end="2026-07-31")
    row = result["activities"][0]
    assert row["method"] == "power"
    assert row["tss"] == pytest.approx((200.0 / 250.0) ** 2 * 100.0)


def test_trail_run_scored_on_pace_alone_understates_climbing(tmp_path, monkeypatch):
    """Documents the known blind spot: pace-based rTSS cannot see elevation.
    The trail run scores on its (slow) average pace; the D+ is invisible to
    the number. The skill must say so rather than read the score as the cost."""
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    coach.log_running_threshold(threshold_pace_s_per_km=300.0, effective_date="2026-01-01")
    _import(None, TRAIL_RUN)
    result = coach.compute_load(start="2026-07-01", end="2026-07-31")
    row = result["activities"][0]
    # 12 km in 90 min = 7:30/km against a 5:00/km threshold: IF = 0.667
    assert row["method"] == "pace"
    # as_dict rounds IF to three decimals.
    assert row["intensity_factor"] == pytest.approx(0.667)


# --------------------------------------------------------------------------
# get_profile surfaces running figures and running-specific gaps
# --------------------------------------------------------------------------


def test_profile_includes_running_and_running_gaps_only_when_athlete_runs(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    # No runs yet: no running gaps, even with no running thresholds on file.
    profile = coach.get_profile()
    gap_fields = {g["field"] for g in profile["gaps"]}
    assert "running_vma" not in gap_fields
    assert profile["running"] is None

    _import(None, RUN_10K)
    profile = coach.get_profile()
    gap_fields = {g["field"] for g in profile["gaps"]}
    assert "running_vma" in gap_fields
    assert "running_threshold_pace" in gap_fields
    assert profile["running_activities"] == 1

    coach.log_running_threshold(
        vma_kmh=16.0,
        threshold_pace_s_per_km=300.0,
        threshold_hr=170,
        effective_date="2026-01-01",
    )
    profile = coach.get_profile()
    gap_fields = {g["field"] for g in profile["gaps"]}
    assert "running_vma" not in gap_fields
    assert "running_threshold_pace" not in gap_fields
    assert "running_threshold_hr" not in gap_fields
    assert profile["running"]["vma_kmh"] == 16.0


# --------------------------------------------------------------------------
# export / import round-trip carries the running table
# --------------------------------------------------------------------------


def test_export_import_round_trip_includes_running_thresholds(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    coach.log_running_threshold(
        vma_kmh=16.5,
        vo2max_ml_kg_min=54.0,
        threshold_pace_s_per_km=285.0,
        threshold_hr=172,
        effective_date="2026-03-01",
        method="field_test",
        note="half marathon test",
    )
    exported = coach.export_data()
    assert exported["data"]["tables"]["running_threshold_history"]

    # Restore into a fresh database.
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "restored.db"))
    coach.import_data(exported["data"], expected_digest=exported["digest"])
    zones = coach.get_running_zones(as_of="2026-07-01")
    assert zones["running"]["vma_kmh"] == 16.5
    assert zones["running"]["vo2max_ml_kg_min"] == 54.0
    assert zones["running"]["threshold_pace_s_per_km"] == 285.0
    assert zones["running"]["threshold_hr"] == 172


# --------------------------------------------------------------------------
# get_form: CTL/ATL/TSB include runs through the same _activity_load dispatch
# --------------------------------------------------------------------------


def test_get_form_includes_runs_in_ctl(tmp_path, monkeypatch):
    """CTL/ATL/TSB walk every stored activity through `_activity_load`, which
    dispatches running to the running thresholds — so a run week must move the
    CTL, and a run with no threshold on file must count as unscored rather
    than silently scoring zero."""
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    coach.log_running_threshold(threshold_pace_s_per_km=300.0, effective_date="2026-01-01")
    _import(None, RUN_10K)
    form = coach.get_form("2026-07-01", "2026-07-31")
    assert form["methods"] == {"pace": 1}
    # The run landed on 2026-07-05 with ~83 TSS; the CTL on the last day must
    # reflect it (nonzero, and the series covers the whole window).
    assert form["latest"]["ctl"] > 0
    assert len(form["series"]) == 31


def test_get_form_marks_mixed_power_and_pace_methods(tmp_path, monkeypatch):
    """A week mixing a ride and a run scores by two methods; the form says so
    rather than presenting one clean CTL."""
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    coach.log_ftp(value_watts=250, effective_date="2026-01-01")
    coach.log_running_threshold(threshold_pace_s_per_km=300.0, effective_date="2026-01-01")
    ride = {
        "activityId": 5001,
        "activityType": {"typeKey": "road_biking"},
        "startTimeLocal": "2026-07-04 07:00:00",
        "duration": 3600.0,
        "distance": 40000.0,
        "avgPower": 200.0,
        "normPower": 200.0,
    }
    _import(None, ride, RUN_10K)
    form = coach.get_form("2026-07-01", "2026-07-31")
    assert form["methods"] == {"power": 1, "pace": 1}
    assert "different quantities" in form["mixed_methods_warning"]


# --------------------------------------------------------------------------
# migration 10
# --------------------------------------------------------------------------


def test_migration_10_creates_running_threshold_history(tmp_path, monkeypatch):
    monkeypatch.setenv(store.ENV_DB_PATH, str(tmp_path / "coach.db"))
    with store.open_db() as conn:
        assert store.schema_version(conn) == 10
        columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(running_threshold_history)")
        }
    assert {
        "vma_kmh",
        "vo2max_ml_kg_min",
        "threshold_pace_s_per_km",
        "threshold_hr",
        "max_hr",
        "effective_date",
        "method",
        "note",
    } <= columns
