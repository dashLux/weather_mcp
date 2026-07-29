# MCP Weather Assistant

A weather chatbot built on the Model Context Protocol (MCP). A LangGraph agent (powered by Claude) connects to a local MCP server that exposes a `get_weather` tool backed by the OpenWeatherMap API.

## Architecture

- **`weather_server.py`** — MCP server (FastMCP) exposing a `get_weather(location)` tool that calls the OpenWeatherMap current-weather API.
- **`mcp_client.py`** — Launches the server as a subprocess over stdio, loads its tools into a LangGraph agent (`ChatAnthropic` as the LLM), and runs an interactive chat loop in the terminal.

## Prerequisites

- Python 3.13+
- An [Anthropic API key](https://console.anthropic.com/)
- An [OpenWeatherMap API key](https://openweathermap.org/api) (free tier works; note new keys can take up to a couple hours to activate)

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file in the project root:

```
ANTHROPIC_API_KEY=your-anthropic-key-here
OPENWEATHERMAP_API_KEY=your-openweathermap-key-here
```

## Usage

With the venv activated, run the client — it will automatically start `weather_server.py` as a subprocess:

```bash
python mcp_client.py
```

Then chat at the prompt, e.g.:

```
You: what's the weather like in Tokyo?
```

Type `exit`, `quit`, or `q` to end the session.