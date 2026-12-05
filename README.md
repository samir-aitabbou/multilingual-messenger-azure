# Multilingual Messenger on Azure

<p align="left">
  <img alt="Azure Translator" src="https://img.shields.io/badge/Azure-Translator-0078D4?style=for-the-badge&logo=microsoftazure&logoColor=white">
  <img alt="Azure Speech" src="https://img.shields.io/badge/Azure%20Speech-Translation%20%2B%20TTS-0078D4?style=for-the-badge&logo=microsoftazure&logoColor=white">
  <img alt="Microsoft Entra ID" src="https://img.shields.io/badge/Auth-Microsoft%20Entra%20ID-00A4EF?style=for-the-badge&logo=microsoft&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-WebSocket-009688?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="Tests" src="https://img.shields.io/badge/tests-14%20passing-2EA043?style=for-the-badge">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge">
</p>

A chat where everyone writes or speaks in their own language and **reads or hears every message in theirs**. A Spanish speaker types, a Japanese speaker records a voice note, a French speaker listens to both in French. Text goes through **Azure Translator**, voice messages through **Azure Speech translation**, and translations are read aloud by **Azure neural voices**. Everything runs against a single Microsoft Foundry resource with keyless Entra ID authentication.

![Live demo: Spanish and French speakers chatting by text and voice](docs/media/messenger-demo.gif)

Full demo (50 s, recorded live against Azure): [docs/media/messenger-demo.mp4](docs/media/messenger-demo.mp4). Ana writes in Spanish and Samir reads it in French. Samir records a voice message in French, which is transcribed, translated and readable or audible in Spanish on Ana's side.

![Conversation in French between Spanish, French and Japanese speakers](docs/images/chat.jpg)

---

## Contents

- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Azure services](#azure-services)
- [How a message is translated](#how-a-message-is-translated)
- [Authentication and security](#authentication-and-security)
- [Project structure](#project-structure)
- [Getting started](#getting-started)
- [Running on a remote VM](#running-on-a-remote-vm)
- [Testing](#testing)
- [Design decisions](#design-decisions)
- [Roadmap](#roadmap)

---

## What it does

| Capability | Details |
|---|---|
| **Text messages** | Typed in any language. The source language is **detected automatically** and the message is translated into every language present in the room |
| **Voice messages** | Recorded in the browser, transcribed and translated in **one speech-translation session**, including messages longer than one sentence |
| **Read aloud** | Every message can be heard in the reader's language with a native neural voice. In **Text + voice** mode, incoming messages play automatically, in order |
| **Original always available** | "Show original" reveals the source text, and the original recording of a voice message stays playable |
| **Late joiners** | Joining a room, or switching language, translates the existing history into the new language in one batched request |
| **12 languages** | English, French, Spanish, German, Italian, Portuguese, Dutch, Arabic, Turkish, Hindi, Chinese, Japanese (easy to extend) |
| **Rooms** | Shareable link, live participant list with each person's language and reception mode |
| **Offline demo mode** | `make demo` runs the full UI without any Azure call, for UI work and quick evaluations |

<p align="center"><img src="docs/images/join.jpg" alt="Join screen" width="560"></p>

## Architecture

```mermaid
flowchart LR
    subgraph Browser["Browser (web app)"]
        UI["Chat UI<br/>rooms, bubbles, settings"]
        REC["AudioWorklet recorder<br/>PCM16 mono 16 kHz → WAV"]
        PLAY["Player + autoplay queue"]
    end

    subgraph Server["Backend (FastAPI)"]
        WS["WebSocket /ws<br/>join, text, settings"]
        VOICE["POST /voice<br/>WAV upload"]
        SPEAK["GET /speech<br/>MP3 on demand"]
        HUB["Hub<br/>rooms, fan-out per language,<br/>history backfill, TTS cache"]
    end

    subgraph Azure["Microsoft Foundry resource"]
        TR["Azure Translator<br/>text translation"]
        ST["Azure Speech<br/>speech translation"]
        TTS["Azure Speech<br/>neural text-to-speech"]
        ENTRA["Microsoft Entra ID"]
    end

    UI -->|text| WS --> HUB
    REC -->|voice note| VOICE --> HUB
    PLAY -->|listen| SPEAK --> HUB
    HUB -->|1 request, N languages| TR
    HUB -->|1 session, N languages| ST
    HUB -->|only when someone listens| TTS
    HUB -.->|token| ENTRA
    HUB -->|translated message per member| WS
```

## Azure services

| Service | Used for | API |
|---|---|---|
| **Azure Translator** | Text messages: language detection plus translation into all room languages in one call; history backfill in batches | `azure-ai-translation-text` (async `TextTranslationClient`) |
| **Azure Speech: speech translation** | Voice messages: continuous recognition in the sender's locale, translated into every room language in the same session | `SpeechTranslationConfig`, `TranslationRecognizer`, `PushAudioInputStream` |
| **Azure Speech: neural text-to-speech** | Reading any message aloud with the voice of the reader's language (`fr-FR-DeniseNeural`, `ja-JP-NanamiNeural`...) | `SpeechSynthesizer` (MP3 in memory) |
| **Microsoft Foundry resource** | One `*.cognitiveservices.azure.com` endpoint for Translator and Speech | |
| **Microsoft Entra ID** | Keyless authentication with the **Cognitive Services User** role | `azure-identity` |

## How a message is translated

**Text** — Ana (Spanish) writes in a room where French and Japanese are also spoken:

```mermaid
sequenceDiagram
    participant A as Ana (es)
    participant H as Hub
    participant T as Azure Translator
    participant S as Samir (fr, text + voice)
    participant K as Kenji (ja)
    A->>H: "Hola equipo..."
    H->>T: translate(to=[es, fr, ja]) — one request
    T-->>H: detected es + fr + ja
    H-->>A: original
    H-->>S: French version (autoplay)
    H-->>K: Japanese version
    S->>H: GET /speech?lang=fr
    H->>H: TTS cache miss → Azure Speech, then cached
```

**Voice** — the browser records PCM16 mono at 16 kHz and uploads a WAV file. The server pushes the audio into a `TranslationRecognizer` with continuous recognition: each recognized sentence brings its transcript and its translations. A 40-second message is processed in one session, whatever the number of sentences.

**Cost control** — translation runs **once per distinct language**, not once per participant. Speech synthesis happens **only when someone listens**, and its result is cached and shared by every listener.

## Authentication and security

| | Entra ID (default) | API key |
|---|---|---|
| Setting | `AUTH_MODE=entra` | `AUTH_MODE=key` + `AZURE_FOUNDRY_KEY` |
| How | `DefaultAzureCredential` (your `az login` locally) | Key sent by the server only |
| Rights | **Cognitive Services User** on the Foundry resource | Anyone holding the key |

- **No credential ever reaches the browser.** The web app only talks to this backend.
- **Member ids authorise access.** Each participant gets a random id at join; audio endpoints refuse anyone who is not in the room.
- **Same-origin WebSocket check**, which blocks cross-site pages.
- **Upload limits**: voice size is capped by `MAX_VOICE_SECONDS`, and the audio format is validated (PCM16 mono 16 kHz).
- **Bound to `127.0.0.1`** by default. Reach a remote server through an SSH tunnel.
- `.env` is git-ignored; `.env.example` documents every setting.

## Project structure

```
multilingual-messenger-azure/
├── src/messenger/
│   ├── config.py        settings, validation, secret-free public view
│   ├── languages.py     language catalogue: Translator code, Speech locale, neural voice
│   ├── auth.py          Entra ID / key credentials for Translator and Speech
│   ├── translation.py   Azure Translator client (+ offline fake)
│   ├── speech.py        speech translation (continuous) and TTS (+ offline fake)
│   ├── rooms.py         rooms, members, per-language fan-out, history backfill, TTS cache
│   ├── server.py        FastAPI: web app, WebSocket, voice upload, speech endpoints
│   └── __main__.py      python -m messenger
├── web/
│   ├── index.html, app.css    join screen and chat UI (responsive, light / dark)
│   ├── app.js                 WebSocket client, rendering, recorder, playback queue
│   └── recorder-worklet.js    microphone → PCM16 mono 16 kHz
├── scripts/check_setup.py     pre-flight: config, token, one translation, one TTS call
├── tests/                     14 tests, no Azure access needed
├── docs/images/, docs/media/   screenshots, demo video and GIF
├── .env.example · Makefile · requirements*.txt · LICENSE
```

## Getting started

**Prerequisites**
- A Microsoft Foundry resource in a region that offers Translator and Speech translation.
- The **Cognitive Services User** role for your account on that resource.
- Python 3.11 to 3.13 and the Azure CLI.

```bash
git clone https://github.com/<you>/multilingual-messenger-azure.git
cd multilingual-messenger-azure
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env                                   # set AZURE_FOUNDRY_ENDPOINT
az login
make check                                             # token + one translation + one TTS call
make run                                               # http://localhost:8000
```

Open the app in two browser windows, for example one in French and one in Spanish. Join the same room and talk.

**No Azure subscription at hand?** `make demo` starts the same UI with an offline backend.

## Running on a remote VM

Browsers only allow the microphone on `https://` or `localhost`. Keep the server and its credentials on the VM, and tunnel the port:

```bash
make run                                   # on the VM (127.0.0.1:8000)
ssh -L 8000:localhost:8000 user@my-vm      # on your laptop, then open http://localhost:8000
```

## Testing

```bash
pip install -r requirements-dev.txt
make test        # 14 tests
make lint
```

The tests cover:
- one translation request per distinct language;
- every member receiving their own version;
- autoplay only in voice mode, never for your own message;
- history translated for late joiners and on language switch;
- voice messages and cached speech;
- validation of rooms, names, languages and audio formats;
- the HTTP and WebSocket flows, including authorisation and cross-site rejection.

## Design decisions

- **Messages, not live calls (v1).** Recorded voice notes give complete sentences, so translation and transcription quality are better and the latency is easy to reason about. The architecture keeps the audio source pluggable for a live mode.
- **Speech translation instead of STT then Translator.** One Speech session returns the transcript *and* all the translations, which means fewer hops and lower latency.
- **Translate per language, synthesize per listen.** Costs scale with the number of languages and with actual listening, not with the number of people in the room.
- **Server-side relay.** It keeps Entra ID tokens off the client and makes it easy to add rate limiting, logging and moderation.
- **In-memory rooms.** This is enough for a single-instance demo. For several instances, the `Hub` state is the place to plug Redis or Cosmos DB.

## Roadmap

- **Live mode**: continuous speech translation while the person talks, building on Azure Speech streaming or Voice Live.
- **Meeting integrations**: Zoom Realtime Media Streams as an additional audio source.
- **Custom Translator** models for domain vocabulary, and a glossary per room.
- Persistent rooms (Cosmos DB), deployment to Azure Container Apps with a managed identity.

## License

[MIT](LICENSE)
