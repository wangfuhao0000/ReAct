from tools.registry import tool


@tool(
    name="get_weather",
    description="Get current weather for a city using wttr.in (no API key required). Returns temperature, conditions, humidity, and wind.",
)
def get_weather(city: str) -> str:
    """city: city name, e.g. 'Beijing', 'London', 'New York'"""
    import urllib.request
    import urllib.parse

    try:
        encoded = urllib.parse.quote(city)
        url = f"https://wttr.in/{encoded}?format=j1"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "ReAct-Agent/1.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            import json

            data = json.loads(resp.read().decode("utf-8"))

        current = data.get("current_condition", [{}])[0]
        weather = current.get("weatherDesc", [{}])[0].get("value", "N/A")
        temp_c = current.get("temp_C", "N/A")
        humidity = current.get("humidity", "N/A")
        wind_speed = current.get("windspeedKmph", "N/A")
        wind_dir = current.get("winddir16Point", "N/A")
        feels_like = current.get("FeelsLikeC", "N/A")

        location = data.get("nearest_area", [{}])[0]
        area = location.get("areaName", [{}])[0].get("value", city)
        country = location.get("country", [{}])[0].get("value", "")

        forecast_lines = []
        for day in data.get("weather", [])[:3]:
            date = day.get("date", "")
            max_t = day.get("maxtempC", "N/A")
            min_t = day.get("mintempC", "N/A")
            desc = day.get("hourly", [{}])[4].get("weatherDesc", [{}])[0].get("value", "N/A")
            forecast_lines.append(f"  {date}: {desc}, {min_t}°C ~ {max_t}°C")

        return (
            f"Weather for {area}, {country}:\n"
            f"  Conditions: {weather}\n"
            f"  Temperature: {temp_c}°C (feels like {feels_like}°C)\n"
            f"  Humidity: {humidity}%\n"
            f"  Wind: {wind_speed} km/h {wind_dir}\n\n"
            f"Forecast:\n" + "\n".join(forecast_lines)
        )

    except Exception as e:
        return f"Error: {e}"
