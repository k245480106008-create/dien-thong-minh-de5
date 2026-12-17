from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from typing import Any

PRESET_CITIES: list[dict[str, Any]] = [
    {"id": "hanoi", "name": "Hà Nội", "lat": 21.0285, "lon": 105.8542},
    {"id": "hcm", "name": "TP. Hồ Chí Minh", "lat": 10.8231, "lon": 106.6297},
    {"id": "danang", "name": "Đà Nẵng", "lat": 16.0544, "lon": 108.2022},
    {"id": "haiphong", "name": "Hải Phòng", "lat": 20.8449, "lon": 106.6881},
    {"id": "cantho", "name": "Cần Thơ", "lat": 10.0452, "lon": 105.7469},
    {"id": "thainguyen", "name": "Thái Nguyên", "lat": 21.5942, "lon": 105.8482},
    {"id": "bacninh", "name": "Bắc Ninh", "lat": 21.1861, "lon": 106.0763},
    {"id": "halong", "name": "Hạ Long", "lat": 20.9599, "lon": 107.0425},
    {"id": "thanhhoa", "name": "Thanh Hóa", "lat": 19.8067, "lon": 105.7852},
    {"id": "vinh", "name": "Vinh (Nghệ An)", "lat": 18.6796, "lon": 105.6813},
    {"id": "hue", "name": "Huế", "lat": 16.4637, "lon": 107.5909},
    {"id": "nhatrang", "name": "Nha Trang", "lat": 12.2388, "lon": 109.1967},
    {"id": "dalat", "name": "Đà Lạt", "lat": 11.9404, "lon": 108.4583},
    {"id": "quynhon", "name": "Quy Nhơn", "lat": 13.7830, "lon": 109.2197},
]

_WEATHER_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
CACHE_TTL_SEC = 600  # 10 minutes
USER_AGENT = "SmartHomeIoT-De5/2.0 (https://dien-thong-minh-de5.onrender.com)"


def decode_wmo(code: int, is_day: int = 1) -> tuple[str, str]:
    if code == 0:
        return ("Trời quang đãng", "sun" if is_day else "moon")
    if code in (1, 2):
        return ("Ít mây", "partly" if is_day else "moon")
    if code == 3:
        return ("Nhiều mây", "cloud")
    if code in (45, 48):
        return ("Có sương mù", "fog")
    if code in (51, 53, 55, 56, 57):
        return ("Mưa phùn nhẹ", "rain")
    if code in (61, 63, 65, 66, 67, 80, 81, 82):
        return ("Có mưa rào", "rain")
    if code in (95, 96, 99):
        return ("Mưa giông", "storm")
    return ("Có mây", "cloud")


def decode_metno_symbol(symbol: str) -> tuple[str, str]:
    s = (symbol or "").lower()
    is_night = "night" in s
    if "thunder" in s:
        return ("Mưa giông", "storm")
    if "rain" in s or "sleet" in s:
        return ("Có mưa", "rain")
    if "fog" in s:
        return ("Có sương mù", "fog")
    if "clearsky" in s:
        return ("Trời quang đãng", "moon" if is_night else "sun")
    if "fair" in s or "partlycloudy" in s:
        return ("Ít mây", "moon" if is_night else "partly")
    return ("Nhiều mây", "cloud")


def _http_get_json(url: str, timeout: float = 7.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _fetch_from_metno(lat: float, lon: float, city: str) -> dict[str, Any]:
    url = f"https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={lat:.4f}&lon={lon:.4f}"
    raw = _http_get_json(url)
    ts = raw["properties"]["timeseries"][0]
    details = ts["data"]["instant"]["details"]
    next1 = ts["data"].get("next_1_hours") or ts["data"].get("next_6_hours") or {}
    sym = next1.get("summary", {}).get("symbol_code", "cloudy")
    desc, icon = decode_metno_symbol(sym)
    temp = round(float(details.get("air_temperature", 25.0)), 1)
    hum = int(round(float(details.get("relative_humidity", 70))))
    wind_ms = float(details.get("wind_speed", 0.0))
    return {
        "city": city,
        "lat": round(lat, 4),
        "lon": round(lon, 4),
        "temp": temp,
        "feelsLike": temp,
        "humidity": hum,
        "windKmh": round(wind_ms * 3.6, 1),
        "condition": desc,
        "icon": icon,
        "isDay": "night" not in sym.lower(),
        "observedAt": ts.get("time", ""),
        "source": "MET Norway Live",
        "cached": False,
    }


def _fetch_from_open_meteo(lat: float, lon: float, city: str) -> dict[str, Any]:
    params = urllib.parse.urlencode(
        {
            "latitude": round(lat, 4),
            "longitude": round(lon, 4),
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,is_day",
            "timezone": "Asia/Bangkok",
        }
    )
    raw = _http_get_json(f"https://api.open-meteo.com/v1/forecast?{params}")
    cur = raw.get("current", {})
    code = int(cur.get("weather_code", 0))
    is_day = int(cur.get("is_day", 1))
    desc, icon = decode_wmo(code, is_day)
    return {
        "city": city,
        "lat": round(lat, 4),
        "lon": round(lon, 4),
        "temp": round(float(cur.get("temperature_2m", 25.0)), 1),
        "feelsLike": round(float(cur.get("apparent_temperature", cur.get("temperature_2m", 25.0))), 1),
        "humidity": int(round(float(cur.get("relative_humidity_2m", 70)))),
        "windKmh": round(float(cur.get("wind_speed_10m", 0.0)), 1),
        "condition": desc,
        "icon": icon,
        "isDay": bool(is_day),
        "observedAt": cur.get("time", ""),
        "source": "Open-Meteo Live",
        "cached": False,
    }


def fetch_outdoor_weather(lat: float, lon: float, city: str = "Hà Nội") -> dict[str, Any]:
    cache_key = f"{round(lat, 2)},{round(lon, 2)}"
    now = time.time()
    cached = _WEATHER_CACHE.get(cache_key)
    if cached and (now - cached[0]) < CACHE_TTL_SEC:
        return {**cached[1], "city": city, "cached": True}

    last_err: Exception | None = None
    for fetcher in (_fetch_from_metno, _fetch_from_open_meteo):
        try:
            result = fetcher(lat, lon, city)
            _WEATHER_CACHE[cache_key] = (now, result)
            return result
        except Exception as exc:
            last_err = exc

    raise RuntimeError(str(last_err or "Không kết nối được máy chủ thời tiết"))


def reverse_geocode_city(lat: float, lon: float) -> str:
    try:
        params = urllib.parse.urlencode(
            {"latitude": round(lat, 4), "longitude": round(lon, 4), "localityLanguage": "vi"}
        )
        raw = _http_get_json(f"https://api.bigdatacloud.net/data/reverse-geocode-client?{params}", timeout=5.0)
        city = raw.get("city") or raw.get("locality") or raw.get("principalSubdivision")
        if city:
            return str(city)
    except Exception:
        pass
    return "Vị trí của bạn"


def locate_by_ip(client_ip: str = "") -> dict[str, Any]:
    ip_part = f"/{urllib.parse.quote(client_ip)}" if client_ip and not client_ip.startswith(("127.", "10.", "192.168.")) else ""
    raw = _http_get_json(f"https://get.geojs.io/v1/ip/geo{ip_part}.json", timeout=5.0)
    lat = float(raw["latitude"])
    lon = float(raw["longitude"])
    raw_city = raw.get("city") or raw.get("region") or ""
    city = reverse_geocode_city(lat, lon) if not raw_city else str(raw_city)
    # Friendly Vietnamese names for common ASCII city strings
    vn_map = {
        "Hanoi": "Hà Nội",
        "Ho Chi Minh City": "TP. Hồ Chí Minh",
        "Da Nang": "Đà Nẵng",
        "Haiphong": "Hải Phòng",
        "Can Tho": "Cần Thơ",
        "Thai Nguyen": "Thái Nguyên",
        "Bac Ninh": "Bắc Ninh",
        "Da Lat": "Đà Lạt",
        "Hue": "Huế",
    }
    return {"name": vn_map.get(city, city), "lat": lat, "lon": lon}


def search_locations(query: str) -> list[dict[str, Any]]:
    q = query.strip()
    if not q:
        return PRESET_CITIES
    params = urllib.parse.urlencode({"name": q, "count": 8, "language": "vi", "format": "json"})
    raw = _http_get_json(f"https://geocoding-api.open-meteo.com/v1/search?{params}")
    results = []
    for item in raw.get("results", []):
        name = item.get("name", "")
        admin1 = item.get("admin1", "")
        country = item.get("country", "")
        label = name
        if admin1 and admin1.lower() != name.lower():
            label = f"{name}, {admin1}"
        elif country and country != "Việt Nam":
            label = f"{name} ({country})"
        results.append(
            {
                "name": label,
                "shortName": name,
                "countryCode": item.get("country_code", ""),
                "lat": item["latitude"],
                "lon": item["longitude"],
            }
        )
    results.sort(key=lambda x: (0 if x["countryCode"] == "VN" else 1))
    return results
