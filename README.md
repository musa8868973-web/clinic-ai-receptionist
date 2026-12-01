# Clinic AI Receptionist

A conversational AI receptionist for a family clinic — warm, multilingual, and human-like. Answers FAQ questions and books appointments through Google Calendar (or a local demo mode). Built with Python, FastAPI, and any OpenAI-compatible LLM provider.

---

## Features

- **Human-like personality** — Shifa, a warm, empathetic, and professional receptionist who never sounds robotic.
- **Multilingual** — English, Roman Urdu, and natural mixed English + Roman Urdu. Understands common Pakistani informal spellings and greetings (Assalam o Alaikum, AOA, mujhe, kal, etc.).
- **FAQ answering** — reads `data/clinic_info.md` and answers questions about hours, location, fees, doctors, etc.
- **Appointment booking** — checks real availability and books appointments via Google Calendar or demo mode.
- **Multi-provider LLM** — works with OpenAI, Groq, LM Studio, Ollama, or any OpenAI-compatible API.
- **Two interfaces** — a browser chat UI (`server.py`) and a terminal chat (`main.py`).
- **Demo mode** — `MOCK_CALENDAR=true` lets you test the full booking flow without any Google setup.

---

## Conversational Experience

The bot behaves like a kind, experienced human receptionist — not an automated script.

### Personality
- **Name:** Shifa
- **Tone:** Warm, polite, calm, and reassuring
- **Style:** Concise (1–4 sentences), never repetitive, never robotic

### Language Support

| Patient writes | Bot responds in |
|---|---|
| English | Natural English |
| Roman Urdu (`mujhe appointment chahiye`) | Natural Roman Urdu |
| Mixed (`I need appointment kal ke liye`) | Natural mixed reply |

**Supported greetings:**
- `Assalam o Alaikum` → `Wa Alaikum Assalam! ...`
- `AOA` / `AoA` / `Salam` → warm Roman Urdu reply
- Informal spellings: `mujhy`, `kerna`, `chahiye`, `hy`, `ap`, `kal`, `parson`, etc.

**No Urdu script** — always Roman Urdu when the patient uses it.

### Conversation Flow
- Asks only **one** missing piece of information at a time
- **Remembers** name, date, time, and doctor within the session — never asks twice
- Acknowledges what the patient says before asking the next question
- Waits for explicit confirmation (`yes` / `haan` / `theek hai`) before booking
- Politely redirects off-topic questions without being rude

### Example Conversations

**English:**
> Patient: Hi  
> Shifa: Hello! Welcome to Green Valley Family Clinic. 😊 How can I assist you today?

**Roman Urdu:**
> Patient: Assalam o Alaikum  
> Shifa: Wa Alaikum Assalam! Khush aamdeed. Main aapki kia madad kar sakti hoon?

**Mixed:**
> Patient: mujhe kal appointment chahiye  
> Shifa: Bilkul! Kal ke liye available slots check karta/karti hoon — ek second please. 😊

---

## Project Structure

```
clinic_receptionist_bot/
│
├── app/                        # FastAPI application package
│   ├── api/
│   │   ├── routes.py           # Route handlers (thin — delegates to services)
│   │   └── schemas.py          # Pydantic request/response models
│   ├── core/
│   │   ├── config.py           # Centralized settings (reads from .env)
│   │   └── middleware.py       # CORS, rate-limiting, security headers
│   └── services/
│       └── chat_service.py     # Session management (LRU + TTL)
│
├── src/                        # Core bot logic
│   ├── bot_engine.py           # LLM client, tool calling, conversation loop
│   ├── calendar_agent.py       # Google Calendar + demo booking backend
│   └── faq_handler.py          # Markdown FAQ loader and context retriever
│
├── data/
│   └── clinic_info.md          # ← Edit this to customise your clinic's info
│
├── frontend/
│   ├── index.html
│   ├── style.css
│   └── app.js
│
├── tests/
│   └── test_server.py          # Integration tests (run with: python tests/test_server.py)
│
├── main.py                     # Terminal chatbot entry point
├── server.py                   # Web server entry point
├── requirements.txt
├── .env.example                # Template — copy to .env and fill in
└── .gitignore
```

---

## Quick Start

### 1. Clone and install dependencies

```bash
git clone <your-repo-url>
cd clinic_receptionist_bot
pip install -r requirements.txt
```

### 2. Configure your environment

```bash
cp .env.example .env
```

Open `.env` and set your API key. The minimum required setting is `OPENAI_API_KEY`.

**Using Groq (free tier):**
```
OPENAI_API_KEY=your-groq-api-key
OPENAI_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=llama-3.3-70b-versatile
```

**Using OpenAI:**
```
OPENAI_API_KEY=sk-your-openai-key
LLM_MODEL=gpt-4o-mini
```

### 3. Run the web interface

```bash
python server.py
```

Then open **http://localhost:8000** in your browser.

### 4. Run the terminal chatbot

```bash
python main.py
```

Type `/reset` to start a new conversation, `/quit` to exit.

---

## Customising the Clinic

Edit `data/clinic_info.md` to update your clinic's name, hours, doctors, fees, and policies. The bot reads this file on every request — no restart required.

Edit `.env` to change the schedule, timezone, slot duration, and calendar settings.

---

## Calendar Setup

### Demo mode (default — no Google setup needed)

```
MOCK_CALENDAR=true
```

Bookings are saved to `data/mock_bookings.json`. Useful for testing the full flow.

### Real Google Calendar

1. Go to [Google Cloud Console](https://console.cloud.google.com/).
2. Create a project, enable the **Google Calendar API**.
3. Create **OAuth 2.0 credentials** (Desktop application) and download `credentials.json`.
4. Place `credentials.json` in the project root.
5. Set in `.env`:
   ```
   MOCK_CALENDAR=false
   GOOGLE_CALENDAR_ID=primary
   GOOGLE_CREDENTIALS_FILE=credentials.json
   GOOGLE_TOKEN_FILE=token.json
   ```
6. Run `python server.py` or `python main.py` once — a browser window will open for the one-time Google sign-in. The token is saved to `token.json` and reused automatically.

> **Security:** Never commit `credentials.json` or `token.json`. They are git-ignored by default.

---

## Switching LLM Providers

| Provider | `OPENAI_BASE_URL` | Example model |
|---|---|---|
| OpenAI | *(leave blank)* | `gpt-4o-mini` |
| Groq | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` |
| LM Studio | `http://localhost:1234/v1` | *(your loaded model)* |
| Ollama | `http://localhost:11434/v1` | `llama3` |

---

## UI Design

The frontend follows a premium healthcare SaaS aesthetic:

Color palette:
- Burnt Peach — #FE8254
- Deep Steel Blue — #3F5A62
- Warm Cream — background

**Typography:** [Manrope](https://fonts.google.com/specimen/Manrope) — weights 400/500/600/700/800.

**Responsive breakpoints:** 900 px (tablet) · 720 px (mobile) · 420 px (small mobile).

On mobile the sidebar collapses to a slim branded top bar; the chat fills the remaining screen height.

---

## Running the Tests

```bash
# Security, schema, session, config, and routing tests (34 tests)
python tests/test_server.py

# Personality, language, conversation flow, and prompt tests (51 tests)
python tests/test_personality.py

# Frontend DOM IDs, CSS classes, palette, responsiveness, and accessibility (68 tests)
python tests/test_frontend.py
```

All three suites run without a live API key and complete in under 15 seconds total.

---

## API Reference

| Method | Endpoint | Body | Response |
|---|---|---|---|
| `GET` | `/api/health` | — | `{status, calendar_mode, model}` |
| `POST` | `/api/chat` | `{session_id, message}` | `{reply}` |
| `POST` | `/api/reset` | `{session_id}` | `{ok}` |

- `session_id`: 8–64 alphanumeric characters (generated automatically by the browser).
- `message`: 1–1000 characters of plain text.

---

## Security

- **Secrets** — All API keys and credentials are loaded from `.env`. They are never hardcoded and never served to the browser.
- **Input validation** — All API inputs are validated by Pydantic before reaching business logic.
- **Tool-argument validation** — LLM tool-call arguments are validated against an allowlist of expected keys and format patterns before execution (defence against prompt injection).
- **Rate limiting** — 30 requests per minute per IP address.
- **CORS** — Configured for same-origin only.
- **Security headers** — `X-Frame-Options`, `X-Content-Type-Options`, `Content-Security-Policy`, `Referrer-Policy` on every response.
- **Request size limit** — 4 KB maximum request body.
- **No PII in logs** — Tool call arguments (which contain patient names) are never logged.

---

## Important: API Key Security

> **⚠️ Warning:** If you accidentally commit a real API key to Git, invalidate it immediately in your provider's dashboard and generate a new one.

The `.env` file is listed in `.gitignore` and will never be tracked by Git — but only if you have not already staged it. Run `git status` to verify.
