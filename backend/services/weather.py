from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional, Any, Dict, List
import time

import httpx

WMO_WEATHER_MAP = {
    0: ("晴朗明媚", "☀️"),
    1: ("大部晴朗", "🌤️"),
    2: ("多云微风", "⛅"),
    3: ("阴天柔和", "☁️"),
    45: ("薄雾朦胧", "🌫️"),
    48: ("雾凇微寒", "🌫️"),
    51: ("零星细雨", "🌦️"),
    53: ("绵绵细雨", "🌧️"),
    55: ("较密细雨", "🌧️"),
    61: ("小雨微凉", "🌧️"),
    63: ("中雨出行", "🌧️"),
    65: ("大雨滂沱", "⛈️"),
    71: ("小雪纷飞", "🌨️"),
    73: ("中雪天气", "❄️"),
    75: ("大雪寒潮", "❄️"),
    80: ("阵雨天气", "🌦️"),
    95: ("雷阵雨", "⛈️"),
}

PRESET_CITIES = [
    {"name": "Shanghai", "display": "上海", "lat": 31.2304, "lon": 121.4737},
    {"name": "Beijing", "display": "北京", "lat": 39.9042, "lon": 116.4074},
    {"name": "Hangzhou", "display": "杭州", "lat": 30.2741, "lon": 120.1551},
    {"name": "Shenzhen", "display": "深圳", "lat": 22.5431, "lon": 114.0579},
    {"name": "Guangzhou", "display": "广州", "lat": 23.1291, "lon": 113.2644},
    {"name": "Chengdu", "display": "成都", "lat": 30.5728, "lon": 104.0668},
    {"name": "Nanjing", "display": "南京", "lat": 32.0603, "lon": 118.7969},
    {"name": "Wuhan", "display": "武汉", "lat": 30.5928, "lon": 114.3055},
    {"name": "Suzhou", "display": "苏州", "lat": 31.2989, "lon": 120.5853},
    {"name": "Chongqing", "display": "重庆", "lat": 29.5630, "lon": 106.5516},
]


def _compute_layering_advice(temp_min: int, temp_max: int, rain_prob: int) -> str:
    diff = temp_max - temp_min
    avg = (temp_max + temp_min) / 2
    tips = []
    if avg < 10:
        tips.append("气温偏低，宜选用羊毛呢大衣或保暖羽绒搭配高领打底")
    elif avg < 18:
        tips.append("体感微凉舒适，非常适合风衣、西装外套与针织衫的层次叠穿")
    elif avg < 25:
        tips.append("气候温和宜人，单穿质感衬衫、薄针织或轻薄开衫即可")
    else:
        tips.append("气温偏暖，建议选择透气纯棉、亚麻或真丝材质的清爽单品")

    if diff >= 8:
        tips.append(f"早晚温差达 {diff}°C，强烈建议采用「外松内紧」可穿脱叠穿方案")
    if rain_prob >= 40:
        tips.append("明日有降水可能，建议避开浅色麂皮鞋与拖地长裤")
    return "；".join(tips) + "。"


def wind_chill_delta(temp_c: float, wind_kmh: Optional[float]) -> float:
    """
    How many degrees colder the wind makes `temp_c` feel (<= 0).

    Below 10°C this is the JAG/TI wind-chill index (the one weather services
    use). It is only defined for the cold, but a stiff breeze still takes the
    edge off a 15°C morning, so the effect fades out linearly to zero at 20°C.
    `wind_kmh` is the forecast's daily *max* 10 m wind, which overstates what
    you feel most of the day, so it is damped a little first.
    """
    v = 0.8 * float(wind_kmh or 0)
    if v < 5:
        return 0.0
    t = min(float(temp_c), 10.0)
    wc = 13.12 + 0.6215 * t - 11.37 * v ** 0.16 + 0.3965 * t * v ** 0.16
    delta = min(0.0, wc - t)
    if temp_c > 10:
        delta *= max(0.0, (20.0 - temp_c) / 10.0)
    return max(-8.0, delta)


def feels_like(temp_c: float, wind_kmh: Optional[float] = 0, bias: Optional[float] = 0) -> float:
    """Temperature as this user experiences it: wind chill + personal bias
    (negative = runs cold / 怕冷, positive = runs hot / 怕热)."""
    return float(temp_c) + wind_chill_delta(temp_c, wind_kmh) + float(bias or 0)


def add_feels_like(weather: Dict[str, Any], bias: Optional[float] = 0) -> Dict[str, Any]:
    """Annotate a forecast with the user's feels-like range (for display)."""
    wind = weather.get("wind_kmh") or 0
    weather["feels_min"] = round(feels_like(weather.get("temp_min", 13), wind, bias))
    weather["feels_max"] = round(feels_like(weather.get("temp_max", 21), wind, bias))
    return weather


_WEATHER_CACHE: Dict[str, Any] = {}
_CACHE_SECONDS = 30 * 60


async def get_tomorrow_weather(lat: float, lon: float, city_display: str = "上海") -> Dict[str, Any]:
    return await get_weather_for_date(lat, lon, city_display, None)


async def get_weather_for_date(
    lat: float, lon: float, city_display: str = "上海", target_date: Optional[str] = None
) -> Dict[str, Any]:
    """
    Daily forecast for `target_date` (YYYY-MM-DD, up to 7 days ahead). Without
    a date it returns *tomorrow in the city's own timezone* — the forecast's
    day list starts at the city's local today, which can differ from this
    machine's date (e.g. a Shanghai profile on a computer set to US time).
    Results are cached for 30 minutes.
    """
    key = f"{lat:.3f},{lon:.3f},{target_date or 'city-tomorrow'}"
    hit = _WEATHER_CACHE.get(key)
    if hit and time.time() - hit[0] < _CACHE_SECONDS:
        return dict(hit[1], city=city_display)
    data = await _fetch_weather(lat, lon, city_display, target_date)
    if data.get("source") == "live":
        now = time.time()
        for k in [k for k, (t, _) in _WEATHER_CACHE.items() if now - t >= _CACHE_SECONDS]:
            del _WEATHER_CACHE[k]  # expired entries are never read again; don't keep them forever
        _WEATHER_CACHE[key] = (now, data)
    return dict(data)  # callers edit their copy (custom temps, feels-like); keep the cache clean


async def _fetch_weather(
    lat: float, lon: float, city_display: str, target_date: Optional[str]
) -> Dict[str, Any]:
    # only used by the offline fallback below
    tomorrow_date = target_date or (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={lat}&longitude={lon}"
        f"&daily=weathercode,temperature_2m_max,temperature_2m_min,precipitation_probability_max,windspeed_10m_max"
        f"&timezone=auto&forecast_days=8"
    )
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
            daily = data.get("daily", {})
            times = daily.get("time", [])
            if target_date and target_date in times:
                idx = times.index(target_date)
            else:
                idx = 1 if len(times) > 1 else 0  # times[0] is the city's local today
            t_max = round(daily["temperature_2m_max"][idx])
            t_min = round(daily["temperature_2m_min"][idx])
            w_code = int(daily["weathercode"][idx])
            rain_prob = int(daily.get("precipitation_probability_max", [0, 15])[idx] or 0)
            wind = round(daily.get("windspeed_10m_max", [10, 12])[idx] or 10)
            desc, icon = WMO_WEATHER_MAP.get(w_code, ("多云微风", "⛅"))
            return {
                "city": city_display,
                "date": daily["time"][idx],
                "temp_min": t_min,
                "temp_max": t_max,
                "weather_code": w_code,
                "weather_desc": desc,
                "weather_icon": icon,
                "rain_prob": rain_prob,
                "wind_kmh": wind,
                "advice": _compute_layering_advice(t_min, t_max, rain_prob),
                "source": "live",
            }
    except Exception:
        # Graceful seasonal fallback when offline
        month = datetime.now().month
        if month in (11, 12, 1, 2):
            t_min, t_max, desc, icon = 11, 19, "秋高气爽 · 微风晴朗", "🌤️"
        elif month in (3, 4, 5):
            t_min, t_max, desc, icon = 14, 22, "春日暖阳 · 轻风多云", "⛅"
        elif month in (6, 7, 8):
            t_min, t_max, desc, icon = 24, 31, "夏日晴朗 · 微风", "☀️"
        else:
            t_min, t_max, desc, icon = 16, 24, "清朗多云 · 宜人微风", "🌤️"

        return {
            "city": city_display,
            "date": tomorrow_date,
            "temp_min": t_min,
            "temp_max": t_max,
            "weather_code": 1,
            "weather_desc": desc,
            "weather_icon": icon,
            "rain_prob": 10,
            "wind_kmh": 12,
            "advice": _compute_layering_advice(t_min, t_max, 10),
            "source": "seasonal_estimate",
        }


async def search_city_coordinates(query: str) -> List[Dict[str, Any]]:
    # Check preset first
    q = query.strip().lower()
    matches = [
        c for c in PRESET_CITIES if q in c["name"].lower() or q in c["display"].lower()
    ]
    if matches:
        return matches

    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": query, "count": 5, "language": "zh"},
            )
            data = resp.json()
            results = []
            for item in data.get("results", []):
                results.append(
                    {
                        "name": item.get("name", query),
                        "display": f"{item.get('name')} ({item.get('admin1', '')})",
                        "lat": item.get("latitude", 31.2304),
                        "lon": item.get("longitude", 121.4737),
                    }
                )
            return results or PRESET_CITIES[:4]
    except Exception:
        return PRESET_CITIES[:5]
