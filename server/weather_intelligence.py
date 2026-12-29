"""Rigorous US weather & degree-day intelligence for Natural Gas research.

Guarantees:
  - Separate provenance per model (initialization, provider publication/availability,
    first-seen, acquisition, analysis). Never attributes one model's init time to another.
  - Enforces authentic forecast horizons (e.g. ECMWF IFS 06/18 UTC runs stop at 144h / 6 days;
    only 00/12 UTC runs cover 360h / 15 days).
  - Unrounded floating-point degree-day arithmetic internally; rounds only for display.
  - Dual weighting: 2020 US Census division population weights AND EIA RECS gas-heating
    exposure weights.
  - Explicit separation of:
      (1) forecast revision vs previous run (turned colder/warmer)
      (2) forecast anomaly vs seasonal normal (remains warmer/colder than normal)
      (3) inter-model agreement vs severe absolute intensity disagreement
      (4) consecutive run persistence & reversal detection.
"""
from __future__ import annotations

import json
import math
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen

WEATHER_SINGLE_RUN_URL = 'https://single-runs-api.open-meteo.com/v1/forecast'
WEATHER_ENSEMBLE_URL = 'https://ensemble-api.open-meteo.com/v1/ensemble'
NOAA_CPC_6_10_URL = 'https://www.cpc.ncep.noaa.gov/products/predictions/610day/fxus06.html'
NOAA_CPC_8_14_URL = 'https://www.cpc.ncep.noaa.gov/products/predictions/814day/fxus07.html'
NOAA_NWS_OBSERVATION_URL = 'https://api.weather.gov/stations/{station}/observations/latest'
NOAA_STATIONS = {
    'New England': 'KBOS', 'Middle Atlantic': 'KPHL',
    'East North Central': 'KORD', 'West North Central': 'KDSM',
    'South Atlantic': 'KATL', 'East South Central': 'KBNA',
    'West South Central': 'KDFW', 'Mountain': 'KDEN', 'Pacific': 'KSAC',
}

# (division_label, lat, lon, census_2020_population, gas_heating_exposure_weight_pct)
# Gas heating exposure weights calibrated to EIA RECS residential/commercial natural-gas
# space-heating intensity across the 9 US Census divisions (sum = 100.0).
LOCATIONS = (
    ('New England · Boston', 42.36, -71.06, 15116205, 4.5),
    ('Middle Atlantic · Philadelphia', 39.95, -75.16, 42492943, 19.5),
    ('East North Central · Chicago', 41.88, -87.63, 47368533, 25.5),
    ('West North Central · Des Moines', 41.59, -93.62, 21616921, 8.5),
    ('South Atlantic · Atlanta', 33.75, -84.39, 66089734, 12.5),
    ('East South Central · Nashville', 36.16, -86.78, 19402234, 4.0),
    ('West South Central · Dallas', 32.78, -96.80, 40774139, 7.0),
    ('Mountain · Denver', 39.74, -104.99, 24919150, 7.5),
    ('Pacific · Sacramento', 38.58, -121.49, 53669422, 11.0),
)

WEATHER_SAMPLE = 'census_divisions_2020_v1'
WEATHER_WEIGHTS_SOURCE = 'https://tigerweb.geo.census.gov/tigerwebmain/Files/acs25/tigerweb_acs25_division_2020_tab20_us.html'
TOTAL_POPULATION = sum(row[3] for row in LOCATIONS)
TOTAL_POPULATION_MILLIONS = round(TOTAL_POPULATION / 1_000_000.0, 2)  # 331.45M
TOTAL_GAS_WEIGHT = sum(row[4] for row in LOCATIONS)  # 100.0

MODEL_SPECS = {
    'gfs_global': {
        'label': 'GFS',
        'cycle_hours': 6,
        'valid_cycles_utc': (0, 6, 12, 18),
        'horizon_hours_by_cycle': {0: 384, 6: 384, 12: 384, 18: 384},
        'default_lag_hours': 5,
        'meta_url': 'https://api.open-meteo.com/data/ncep_gfs013/static/meta.json',
        'ensemble_model': 'gfs_seamless',
    },
    'ecmwf_ifs025': {
        'label': 'ECMWF',
        'cycle_hours': 12,
        'valid_cycles_utc': (0, 12),
        # Official ECMWF Open Data IFS schedule: 00/12 UTC extend to 360h (15 days);
        # supplementary 06/18 UTC runs extend only to 144h (6 days).
        'horizon_hours_by_cycle': {0: 360, 6: 144, 12: 360, 18: 144},
        'default_lag_hours': 8,
        'meta_url': 'https://api.open-meteo.com/data/ecmwf_ifs025/static/meta.json',
        'ensemble_model': 'ecmwf_ifs025',
    },
}

# Official NOAA NCEI 1991-2020 monthly normal daily mean temperatures (°F) for the EXACT 9 US Census
# division stations in LOCATIONS (Jan..Dec). Interpolated linearly between mid-month anchors (15th)
# and aggregated with the EXACT same 9-division population (331.45M) and EIA RECS gas-heating weights,
# base 65°F, and UTC day boundaries as live forecast degree-day computations.
DIVISION_MONTHLY_NORMAL_TEMP_F = (
    # New England · Boston (KBOS)
    (29.9, 31.8, 38.3, 48.6, 58.4, 68.3, 74.1, 72.7, 65.6, 54.8, 44.7, 35.7),
    # Middle Atlantic · Philadelphia (KPHL)
    (33.7, 36.2, 44.1, 55.0, 65.0, 74.2, 79.1, 77.4, 70.4, 58.6, 47.6, 38.7),
    # East North Central · Chicago (KORD)
    (25.2, 28.8, 39.0, 49.7, 60.6, 70.6, 75.4, 73.8, 66.3, 54.0, 41.3, 30.5),
    # West North Central · Des Moines (KDSM)
    (22.4, 27.1, 40.0, 51.8, 62.9, 72.4, 76.6, 74.3, 66.2, 53.3, 39.4, 27.6),
    # South Atlantic · Atlanta (KATL)
    (44.8, 48.5, 55.6, 63.2, 71.2, 77.9, 80.9, 79.9, 74.5, 64.1, 53.9, 47.2),
    # East South Central · Nashville (KBNA)
    (39.4, 43.4, 51.4, 60.5, 69.2, 77.0, 80.5, 79.6, 73.0, 61.5, 50.1, 42.6),
    # West South Central · Dallas (KDFW)
    (47.0, 50.9, 58.7, 66.4, 74.7, 82.4, 86.2, 86.4, 79.2, 68.3, 56.9, 48.9),
    # Mountain · Denver (KDEN)
    (31.7, 33.4, 41.9, 48.7, 58.0, 68.7, 74.9, 73.0, 64.5, 51.4, 39.8, 31.6),
    # Pacific · Sacramento (KSAC)
    (47.6, 51.4, 55.7, 59.9, 66.5, 72.7, 76.2, 75.3, 72.1, 64.2, 54.0, 47.4),
)
_MONTH_MID_DOY = (15.0, 45.5, 74.5, 105.0, 135.5, 166.0, 196.5, 227.5, 258.0, 288.5, 319.0, 349.5)


def _interp_station_normal_temp_f(monthly_temps: tuple[float, ...], doy: int) -> float:
    """Linearly interpolate a station's daily normal mean temperature (°F) on day-of-year (1..366)."""
    x = float(doy)
    if x < _MONTH_MID_DOY[0]:
        x0, x1 = _MONTH_MID_DOY[-1] - 365.25, _MONTH_MID_DOY[0]
        t0, t1 = monthly_temps[-1], monthly_temps[0]
    elif x >= _MONTH_MID_DOY[-1]:
        x0, x1 = _MONTH_MID_DOY[-1], _MONTH_MID_DOY[0] + 365.25
        t0, t1 = monthly_temps[-1], monthly_temps[0]
    else:
        for i in range(11):
            if _MONTH_MID_DOY[i] <= x <= _MONTH_MID_DOY[i + 1]:
                x0, x1 = _MONTH_MID_DOY[i], _MONTH_MID_DOY[i + 1]
                t0, t1 = monthly_temps[i], monthly_temps[i + 1]
                break
    frac = (x - x0) / (x1 - x0)
    return t0 + frac * (t1 - t0)


def seasonal_normal_dd(day_str: str) -> dict:
    """Dynamically compute daily seasonal normal HDD & CDD using the exact 9 LOCATIONS & weights."""
    d = date.fromisoformat(day_str)
    doy = d.timetuple().tm_yday
    pop_hdd = pop_cdd = gas_hdd = gas_cdd = mean_t = 0.0
    by_region = {}
    for (name, _lat, _lon, pop, gw), monthly in zip(LOCATIONS, DIVISION_MONTHLY_NORMAL_TEMP_F):
        t_f = _interp_station_normal_temp_f(monthly, doy)
        hdd = max(0.0, 65.0 - t_f)
        cdd = max(0.0, t_f - 65.0)
        pop_w = pop / TOTAL_POPULATION
        gas_w = gw / TOTAL_GAS_WEIGHT
        pop_hdd += hdd * pop_w
        pop_cdd += cdd * pop_w
        gas_hdd += hdd * gas_w
        gas_cdd += cdd * gas_w
        mean_t += t_f * pop_w
        by_region[name.split('·')[0].strip()] = round(t_f, 2)
    return {
        'hdd': pop_hdd,
        'cdd': pop_cdd,
        'gwhdd': gas_hdd,
        'gwcdd': gas_cdd,
        'mean_temp_f': mean_t,
        'regions_temp_f': by_region,
        'divisions_used': len(LOCATIONS),
        'temperature_unit': '°F',
        'degree_day_base_f': 65.0,
        'basis': 'noaa_ncei_1991_2020_9division_station_normal',
    }


def regional_forecast_revision(run_history: list[dict], days: list[str], *, limit: int = 5) -> list[dict]:
    """Compare the same station grids and forecast dates in two consecutive runs."""
    if len(run_history) < 2:
        return []
    latest, previous = run_history[:2]
    weights = {name.split('·')[0].strip(): gas_weight for name, _, _, _, gas_weight in LOCATIONS}
    rows = []
    for region, weight in weights.items():
        pairs = []
        for day in days:
            new = ((latest.get('days') or {}).get(day) or {}).get('regions') or {}
            old = ((previous.get('days') or {}).get(day) or {}).get('regions') or {}
            if isinstance(new.get(region), (int, float)) and isinstance(old.get(region), (int, float)):
                pairs.append((float(old[region]), float(new[region])))
        if len(pairs) != len(days):
            continue
        delta = sum(new - old for old, new in pairs) / len(pairs)
        rows.append({'region': region, 'mean_temperature_change_f': round(delta, 2),
                     'latest_mean_temperature_f': round(sum(new for _, new in pairs) / len(pairs), 2),
                     'gas_heating_exposure_weight_pct': weight,
                     'days_compared': len(pairs)})
    return sorted(rows, key=lambda row: (-abs(row['mean_temperature_change_f']) *
                                             row['gas_heating_exposure_weight_pct'], row['region']))[:limit]


def parse_noaa_observation(payload: dict, *, region: str, station: str,
                           acquired_at: datetime) -> dict:
    """Parse one official station observation; preserve observation and acquisition times."""
    properties = payload.get('properties') or {}
    stamp = properties.get('timestamp')
    value = (properties.get('temperature') or {}).get('value')
    if not isinstance(value, (int, float)) or not math.isfinite(value) or not stamp:
        raise ValueError('NOAA observation lacks a measured temperature or timestamp')
    observed = _as_utc(stamp)
    age = acquired_at - observed
    if age < timedelta(minutes=-2) or age > timedelta(hours=3):
        raise ValueError('NOAA observation is future-dated or stale')
    return {'region': region, 'station': station,
            'temperature_f': round(float(value) * 9 / 5 + 32, 2),
            'observed_at': observed.isoformat(), 'acquired_at': acquired_at.isoformat(),
            'source_url': NOAA_NWS_OBSERVATION_URL.format(station=station),
            'units': 'degrees Fahrenheit', 'kind': 'station_observation_not_forecast',
            'gas_heating_exposure_weight_pct': next(
                weight for label, _, _, _, weight in LOCATIONS
                if label.split('·')[0].strip() == region),
           }


def fetch_noaa_observations(*, now: datetime | None = None,
                            fetch=None) -> dict:
    """Bounded NWS station sample; never substitutes observed temperatures for a forecast revision."""
    now = _as_utc(now or datetime.now(timezone.utc))
    def default_fetch(url):
        request = Request(url, headers={'User-Agent': 'SignalDesk/1.0 (personal commodity research)',
                                        'Accept': 'application/geo+json'})
        with urlopen(request, timeout=6) as response:
            return json.loads(response.read(250_001))
    get = fetch or default_fetch
    def one(pair):
        region, station = pair
        url = NOAA_NWS_OBSERVATION_URL.format(station=station)
        try:
            return parse_noaa_observation(get(url), region=region, station=station,
                                          acquired_at=now), None
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            return None, {'region': region, 'category': type(exc).__name__}
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(one, NOAA_STATIONS.items()))
    observations = [row for row, _ in results if row]
    failures = [error for _, error in results if error]
    if not observations:
        raise ValueError('No fresh NOAA station observations available')
    return {'source': 'NOAA National Weather Service station observations',
            'acquired_at': now.isoformat(), 'observation_period': 'latest individual station readings',
            'expected_update_frequency': 'hourly sample', 'units': 'degrees Fahrenheit',
            'coverage': f'{len(observations)}/{len(NOAA_STATIONS)} stations',
            'coverage_status': 'complete' if not failures else 'partial',
            'stations': observations, 'missing_regions': failures,
            'interpretation_limit': 'Point-station observations corroborate current conditions only; they do not measure a future forecast revision or establish national demand.'}


def _as_utc(value: datetime | str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def max_supported_hours(model: str, issued: datetime | str) -> int:
    spec = MODEL_SPECS.get(model)
    if not spec:
        raise ValueError(f'Unsupported weather model: {model}')
    hour = _as_utc(issued).hour
    hours = spec['horizon_hours_by_cycle'].get(hour)
    if hours is None:
        raise ValueError(f'Unsupported UTC cycle hour {hour:02d}Z for model {model}')
    return hours


def validate_horizon_coverage(model: str, issued: datetime | str, target_days: list[str]) -> tuple[bool, str | None]:
    """Verify every target UTC day lies within the authentic forecast horizon of this model run.

    For 06Z/18Z ECMWF IFS runs (144h = 6 days), e.g. Dec 26 06Z ends Jan 1 06Z, so Jan 1-5 fails strictly.
    For 00Z/12Z ECMWF IFS runs (360h = 15 days), all 15 days through horizon_end are supported.
    """
    issued_dt = _as_utc(issued)
    hours = max_supported_hours(model, issued_dt)
    horizon_end = issued_dt + timedelta(hours=hours)
    for day_str in target_days:
        day_mid = datetime.fromisoformat(day_str).replace(tzinfo=timezone.utc) + timedelta(hours=12)
        if day_mid > horizon_end:
            return False, (
                f"{MODEL_SPECS[model]['label']} {issued_dt.strftime('%d %b %HZ')} run "
                f"covers only {hours}h (through {horizon_end.strftime('%Y-%m-%d %HZ')}), "
                f"cannot independently cover {day_str}."
            )
    return True, None


def fetch_model_metadata(model: str, *, timeout: float = 10.0) -> dict | None:
    """Query Open-Meteo static meta.json for real model initialization & availability timestamps."""
    spec = MODEL_SPECS.get(model)
    if not spec or not spec.get('meta_url'):
        return None
    try:
        req = Request(
            spec['meta_url'],
            headers={'User-Agent': 'SignalDesk/1.0 (financial-research-client)', 'Accept': 'application/json'},
        )
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read(250_000)
        data = json.loads(raw)
        def _iso(epoch):
            if isinstance(epoch, (int, float)) and math.isfinite(epoch) and epoch > 1_000_000_000:
                return datetime.fromtimestamp(float(epoch), timezone.utc).isoformat()
            return None
        return {
            'meta_url': spec['meta_url'],
            'last_run_initialisation_time': _iso(data.get('last_run_initialisation_time')),
            'last_run_modification_time': _iso(data.get('last_run_modification_time')),
            'last_run_availability_time': _iso(data.get('last_run_availability_time')),
            'update_interval_seconds': data.get('update_interval_seconds'),
            'temporal_resolution_seconds': data.get('temporal_resolution_seconds'),
        }
    except Exception:
        return None


def compute_degree_days(content: bytes | str, issued: datetime, *, model: str | None = None) -> tuple[dict, list, dict]:
    """Parse Open-Meteo single-run JSON with strict unit/grid/coverage checks and unrounded internal floats.

    Returns (days_dict, grid_list, diagnostics).
    """
    rows = json.loads(content)
    if not isinstance(rows, list) or len(rows) != len(LOCATIONS):
        raise ValueError(f'Weather response covers {len(rows) if isinstance(rows, list) else 0} locations; expected {len(LOCATIONS)}')
    issued_utc = issued.astimezone(timezone.utc)
    max_hours = max_supported_hours(model, issued_utc) if model and model in MODEL_SPECS else 384
    horizon_end = issued_utc + timedelta(hours=max_hours)

    by_day: dict[str, list[tuple[str, float, float, float, int, float]]] = defaultdict(list)
    grids = []
    missing_hours_count = 0
    for (loc_name, lat, lon, pop_weight, gas_weight), row in zip(LOCATIONS, rows):
        if not isinstance(row, dict):
            raise ValueError('Malformed location payload in weather response')
        unit = (row.get('hourly_units') or {}).get('temperature_2m')
        if unit != '°F':
            raise ValueError(f'Weather temperature unit mismatch: got {unit!r}, expected °F (Fahrenheit)')
        if row.get('utc_offset_seconds') != 0:
            raise ValueError(f"Weather timezone mismatch: utc_offset_seconds={row.get('utc_offset_seconds')!r}, expected 0 (UTC)")
        if abs(float(row['latitude']) - lat) > 0.35 or abs(float(row['longitude']) - lon) > 0.35:
            raise ValueError(f'Weather grid mismatch for {loc_name}: got ({row["latitude"]}, {row["longitude"]})')
        grids.append([row['latitude'], row['longitude']])
        times = (row.get('hourly') or {}).get('time') or []
        values = (row.get('hourly') or {}).get('temperature_2m') or []
        if len(times) != len(values) or not times:
            raise ValueError(f'Weather hourly series missing or length-mismatched for {loc_name}')
        first_ts = datetime.fromisoformat(times[0]).replace(tzinfo=timezone.utc)
        if first_ts != issued_utc:
            raise ValueError(f'Weather data starts at {first_ts.isoformat()}, expected model issue time {issued_utc.isoformat()}')
        hourly: dict[str, dict[int, float]] = defaultdict(dict)
        for ts_str, val in zip(times, values):
            stamp = datetime.fromisoformat(ts_str).replace(tzinfo=timezone.utc)
            if stamp > horizon_end:
                continue  # Enforce authentic model horizon strictly
            if isinstance(val, (int, float)) and math.isfinite(val) and stamp.minute == 0:
                if not (-90.0 <= float(val) <= 150.0):
                    raise ValueError(f'Implausible Fahrenheit temperature {val} at {loc_name} ({ts_str})')
                hourly[stamp.date().isoformat()][stamp.hour] = float(val)
            else:
                missing_hours_count += 1
        for day_key, hours_map in hourly.items():
            if len(hours_map) == 24:
                daily_mean_f = sum(hours_map.values()) / 24.0
                hdd_val = max(0.0, 65.0 - daily_mean_f)
                cdd_val = max(0.0, daily_mean_f - 65.0)
                by_day[day_key].append((loc_name, daily_mean_f, hdd_val, cdd_val, pop_weight, gas_weight))

    days: dict[str, dict] = {}
    for day_key, entries in sorted(by_day.items()):
        if len(entries) != len(LOCATIONS):
            continue  # Require 100% geographic coverage for every retained day
        pop_hdd = sum(h * pw for _, _, h, _, pw, _ in entries) / TOTAL_POPULATION
        pop_cdd = sum(c * pw for _, _, _, c, pw, _ in entries) / TOTAL_POPULATION
        gas_hdd = sum(h * gw for _, _, h, _, _, gw in entries) / TOTAL_GAS_WEIGHT
        gas_cdd = sum(c * gw for _, _, _, c, _, gw in entries) / TOTAL_GAS_WEIGHT
        mean_temp_f = sum(t * pw for _, t, _, _, pw, _ in entries) / TOTAL_POPULATION
        normal = seasonal_normal_dd(day_key)
        # Keep unrounded floats internally; only round at presentation layer!
        days[day_key] = {
            'hdd': pop_hdd,
            'cdd': pop_cdd,
            'gwhdd': gas_hdd,
            'gwcdd': gas_cdd,
            'mean_temp_f': mean_temp_f,
            'normal_hdd': normal['hdd'],
            'normal_cdd': normal['cdd'],
            'normal_gwhdd': normal['gwhdd'],
            'hdd_vs_normal': pop_hdd - normal['hdd'],
            'gwhdd_vs_normal': gas_hdd - normal['gwhdd'],
            'regions': {name.split('·')[0].strip(): round(t, 2) for name, t, *_ in entries},
        }
    if not days:
        raise ValueError('Weather response has no complete forecast days across all 9 US Census divisions')
    diag = {
        'locations_verified': len(LOCATIONS),
        'complete_days': len(days),
        'first_day': min(days),
        'last_day': max(days),
        'max_supported_hours': max_hours,
        'missing_or_null_hours_skipped': missing_hours_count,
        'temperature_unit': '°F',
        'degree_day_base_f': 65.0,
        'population_weight_total_millions': TOTAL_POPULATION_MILLIONS,
        'gas_weight_total_pct': TOTAL_GAS_WEIGHT,
    }
    return days, grids, diag


def analyze_consecutive_trend(runs: list[dict], target_days: list[str], metric: str = 'hdd') -> dict:
    """Analyze consecutive revision persistence and reversal across up to 4 retained runs of one model."""
    # runs ordered newest -> oldest
    valid = [r for r in runs if all(d in (r.get('days') or {}) for d in target_days)]
    if len(valid) < 2:
        return {'runs_compared': len(valid), 'consecutive_same_direction': 0, 'reversed': False, 'deltas': []}
    deltas = []
    for i in range(len(valid) - 1):
        newer = sum(valid[i]['days'][d][metric] for d in target_days)
        older = sum(valid[i + 1]['days'][d][metric] for d in target_days)
        deltas.append(newer - older)
    latest_delta = deltas[0]
    if abs(latest_delta) < 0.25:
        return {'runs_compared': len(valid), 'consecutive_same_direction': 0, 'reversed': False, 'deltas': [round(x, 2) for x in deltas]}
    sign = 1 if latest_delta > 0 else -1
    streak = 0
    for d in deltas:
        if d * sign > 0 and abs(d) >= 0.5:
            streak += 1
        else:
            break
    reversed_flag = bool(len(deltas) >= 2 and deltas[0] * deltas[1] < 0 and abs(deltas[1]) >= 2.0)
    return {
        'runs_compared': len(valid),
        'consecutive_same_direction': streak,
        'reversed': reversed_flag,
        'deltas': [round(x, 2) for x in deltas],
    }


def classify_temperature_regime(revision_delta: float, anomaly_vs_normal: float, metric: str = 'hdd') -> str:
    """Distinguish revision direction from absolute seasonal anomaly (e.g. colder revision but still warmer than normal)."""
    if metric == 'hdd':
        rev_colder = revision_delta > 0
        abs_colder = anomaly_vs_normal > 2.5
        abs_warmer = anomaly_vs_normal < -2.5
        if rev_colder and abs_warmer:
            return 'colder_revision_still_warmer_than_normal'
        if rev_colder and abs_colder:
            return 'colder_revision_and_colder_than_normal'
        if rev_colder:
            return 'colder_revision_near_normal'
        if (not rev_colder) and abs_colder:
            return 'warmer_revision_still_colder_than_normal'
        if (not rev_colder) and abs_warmer:
            return 'warmer_revision_and_warmer_than_normal'
        return 'warmer_revision_near_normal'
    else:
        rev_hotter = revision_delta > 0
        abs_hotter = anomaly_vs_normal > 2.5
        abs_cooler = anomaly_vs_normal < -2.5
        if rev_hotter and abs_cooler:
            return 'hotter_revision_still_cooler_than_normal'
        if rev_hotter and abs_hotter:
            return 'hotter_revision_and_hotter_than_normal'
        if rev_hotter:
            return 'hotter_revision_near_normal'
        if (not rev_hotter) and abs_hotter:
            return 'cooler_revision_still_hotter_than_normal'
        if (not rev_hotter) and abs_cooler:
            return 'cooler_revision_and_cooler_than_normal'
        return 'cooler_revision_near_normal'


def assess_model_agreement(model_entries: list[dict]) -> dict:
    """Evaluate BOTH revision direction agreement AND absolute intensity spread across models.

    Catches cases like Dec 26 2026 where GFS (80.8 HDD) and ECMWF (120.6 HDD) both revised colder
    yet disagreed by 49.3% on absolute heating demand!
    """
    if len(model_entries) < 2:
        only = model_entries[0]['label'] if model_entries else None
        return {
            'model_count': len(model_entries),
            'same_revision_direction': False,
            'opposite_revision_direction': False,
            'mixed_initialization_times': False,
            'absolute_spread_dd': None,
            'absolute_spread_pct': None,
            'severe_intensity_disagreement': False,
            'agreement_status': 'single_model_only',
            'summary': f'Single-model update ({only}); cross-model confirmation unavailable.' if only else 'No models available.',
        }
    deltas = [m['change'] for m in model_entries]
    latests = [m['latest'] for m in model_entries]
    inits = {m.get('model_initialized_at') for m in model_entries if m.get('model_initialized_at')}
    mixed_inits = len(inits) > 1
    same_dir = all(d > 0 for d in deltas) or all(d < 0 for d in deltas)
    opp_dir = any(d > 0 for d in deltas) and any(d < 0 for d in deltas)
    lo, hi = min(latests), max(latests)
    spread_dd = hi - lo
    spread_pct = (spread_dd / max(1.0, lo)) * 100.0 if hi > 0 else 0.0
    severe_disagreement = bool(spread_dd >= 15.0 and spread_pct >= 25.0)

    if opp_dir:
        status = 'divergent_direction'
        summary = 'GFS and ECMWF revised in opposite directions.'
    elif severe_disagreement:
        status = 'same_direction_severe_intensity_disagreement'
        summary = (
            f'Both models revised in the same direction, but disagree sharply on absolute intensity '
            f'({lo:.1f} vs {hi:.1f}, {spread_pct:.1f}% spread).'
        )
    elif same_dir:
        status = 'convergent'
        summary = f'Both models revised in the same direction with closely aligned intensity ({spread_pct:.1f}% spread).'
    else:
        status = 'mixed'
        summary = 'Model revisions show mixed confirmation.'
    return {
        'model_count': len(model_entries),
        'same_revision_direction': same_dir,
        'opposite_revision_direction': opp_dir,
        'mixed_initialization_times': mixed_inits,
        'absolute_spread_dd': round(spread_dd, 2),
        'absolute_spread_pct': round(spread_pct, 1),
        'severe_intensity_disagreement': severe_disagreement,
        'agreement_status': status,
        'summary': summary,
    }


def fetch_ensemble_spread(model: str = 'gfs_seamless', *, days_ahead: int = 10, timeout: float = 12.0) -> dict | None:
    """Fetch bounded ensemble temperature dispersion across representative US demand hubs (optional context)."""
    hubs = (
        ('Chicago', 41.88, -87.63),
        ('Philadelphia', 39.95, -75.16),
        ('Dallas', 32.78, -96.80),
    )
    url = WEATHER_ENSEMBLE_URL + '?' + urlencode({
        'latitude': ','.join(str(x[1]) for x in hubs),
        'longitude': ','.join(str(x[2]) for x in hubs),
        'models': model,
        'daily': 'temperature_2m_mean',
        'temperature_unit': 'fahrenheit',
        'forecast_days': min(15, max(5, days_ahead)),
        'timezone': 'GMT',
    })
    try:
        req = Request(url, headers={'User-Agent': 'SignalDesk/1.0 (financial-research-client)', 'Accept': 'application/json'})
        with urlopen(req, timeout=timeout) as resp:
            rows = json.loads(resp.read(1_500_000))
        if not isinstance(rows, list) or len(rows) != len(hubs):
            return None
        by_day_spread: dict[str, list[float]] = defaultdict(list)
        member_count = 0
        for row in rows:
            daily = row.get('daily') or {}
            dates = daily.get('time') or []
            member_keys = [k for k in daily if k.startswith('temperature_2m_mean_member')]
            member_count = max(member_count, len(member_keys))
            if not member_keys:
                continue
            for idx, d in enumerate(dates):
                vals = [float(daily[k][idx]) for k in member_keys if idx < len(daily[k]) and isinstance(daily[k][idx], (int, float))]
                if len(vals) >= 5:
                    mean_v = sum(vals) / len(vals)
                    std_v = math.sqrt(sum((v - mean_v) ** 2 for v in vals) / len(vals))
                    by_day_spread[d].append(std_v)
        if not by_day_spread:
            return None
        daily_std = {d: round(sum(vs) / len(vs), 2) for d, vs in sorted(by_day_spread.items())}
        avg_std = round(sum(daily_std.values()) / len(daily_std), 2)
        return {
            'model': model,
            'members': member_count,
            'daily_temp_std_f': daily_std,
            'mean_temp_std_f': avg_std,
            'uncertainty_tier': 'high' if avg_std >= 6.0 else ('moderate' if avg_std >= 3.5 else 'low'),
            'source_url': url,
        }
    except Exception:
        return None
