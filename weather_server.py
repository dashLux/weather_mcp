import os
import requests
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()

OPENWEATHERMAP_API_KEY = os.environ.get("OPENWEATHERMAP_API_KEY")

#Initialize the fast mcp server
mcp = FastMCP("Weather Assistant")

@mcp.tool()
def get_weather(location: str) -> dict:
    """
    Fetches the current weather for a specified location using the OpenWeatherMap API

    Args:
        location: The city name and optional country code (e.g. London, uk)

    Returns:
        A dictionary containing weather information or an error message
    """

    if not OPENWEATHERMAP_API_KEY:
        return {"error": "OpenWeatherMap API key is not configured on this server"}
    

    base_url = "http://api.openweathermap.org/data/2.5/weather"
    params = {
        "q": location,
        "appid": OPENWEATHERMAP_API_KEY,
        "units": "metric"
    }

    try:
        response = requests.get(base_url, params = params)
        response.raise_for_status() #Raise an HTTP error for bad response (4xx, 5xx)

        data = response.json()

        #Extract relevant weather informatioin
        weather_description = data["weather"][0]["description"]
        temperature = data["main"]["temp"]
        feels_like = data["main"]["feels_like"]
        humidity = data["main"]["humidity"]
        wind_speed = data["wind"]["speed"]

        return {
            "location": data["name"],
            "weather": weather_description,
            "temperature_celsius": f"{temperature}C",
            "feel_like_celsius": f"{feels_like}C",
            "humidity": f"{humidity}%",
            "windspeed": f"{wind_speed} m/s"
        }
    
    except requests.exceptions.HTTPError as http_err:
        if http_err.response.status_code == 404:
            return {"error": f"Could not find weather datga for '{location}'. Please check the location name"}
        elif http_err.response.status_code == 401:
            return {"error": "Authentication failed"}
        else:
            return {"error": f"An http error occured. error: {http_err}"}
    except requests.exceptions.RequestException as req_err:
        return {"error": f"A network error occurred: {req_err}"}
    except KeyError:
        return {"error": "Received unexpected data format from the weather API."}
    except Exception as e:
        return {"error": f"An unexpected error occurred: {e}"}
    

if __name__ == "__main__":
    # The server will run and listen for requests from the client over stdio
    mcp.run(transport="stdio")


