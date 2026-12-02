# Underpin Call Companion

A visible Windows desktop companion for technical practice and consented AI-assisted calls.
Local speech transcription, streamed answer suggestions, and an always-on-top interface.

**Experimental:** this is a working prototype, not an instant-answer or interview-readiness
guarantee. Natural pauses, overlapping speech and transcription mistakes remain challenging.

## Features

- Capture a selected speaker/headset output through WASAPI loopback, or a microphone.
- Transcribe locally with faster-whisper (`base.en`, CPU int8).
- Filter common small talk and detect technical questions using local rules.
- Prepare clearly labelled provisional answers while a question is still being spoken.
- Stream concise, first-person answers through the signed-in Codex CLI app-server.
- Compact window, editable question, model selector, copy, opacity and text-size controls.
- Cancel outdated answers and retain explicit question qualifiers across short pauses.

## Setup (Windows)

Install Python 3.12+ and the Codex CLI. Ensure `codex` is on PATH and sign in through
its normal login flow. Model access and usage limits depend on your account. The UI
currently offers `gpt-6.2-sol` and `gpt-6.2-astra`; unavailable models return an error.
The app-server integration may require updates when the CLI protocol changes.

From PowerShell in this repository:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe prepare_model.py
Copy-Item context.example.txt context.txt
.\.venv\Scripts\python.exe app.py
```

The model preparation step downloads speech-model weights and requires internet access.
Edit `context.txt` with your own verified background and meeting context. If missing,
the application loads the generic example. No personal CV or job documents are included.
After setup, double-click **Start Companion.cmd** to launch without a console window.

## Using it

1. Select the **call output** device used by your meeting app. This selects capture;
   it does not change Windows playback or your meeting's speaker selection.
2. Press **Listen**. Capture starts paused on launch. Device switching restarts active capture;
   Refresh pauses capture while rediscovering devices.
3. Questions trigger automatically. You can edit the question and press **Answer**.
4. Early answers are provisional and can change as the final words arrive.
5. **Collapse** hides the answer panel while capture continues. **Pause** stops audio and
   cancels in-flight work. **Clear** also removes the in-memory session.

Settings contains model choice, automatic/provisional answering, always-on-top,
appearance, timing and local context. `Ctrl+Enter` answers; `Ctrl+Space` toggles listening
while the companion has focus. These are not global shortcuts.

## Privacy

Use with participants' permission and where AI assistance is permitted. Loopback captures
other sounds on that output too, including notifications and videos. The app does not
identify speakers or hide itself from screen sharing.

Raw audio is processed locally and the application does not save live audio or transcripts.
Questions, recent answers and the loaded context are sent through Codex to the model provider.
Ephemeral threads are not a guarantee about provider retention or diagnostic records.
No tokens or API keys are copied into this repository. `context.txt`, local models,
recordings and generated test results are ignored by Git. Review files before publishing
your own changes, particularly if you add diagnostic logging.

## Tests and limitations

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

Tests cover intent filtering, speech segmentation, provisional/final replacement,
cancellation, recovery and UI controls. They do not call a model or capture audio.

Earlier local synthetic headset trials verified automatic answers across a 900ms pause.
One trial produced early text before speech ended, but corrected answer text arrived
3.55 seconds after speech ended and completion took 4.89 seconds. Other trials were
slower. These are individual observations, not a benchmark or a guarantee.

Known limitations:
- Partial transcripts can hallucinate words, producing an incorrect provisional answer.
- First transcription and model response can take seconds; this is not real-time speech-to-speech.
- The rule-based filter misses some wording and can misclassify conversation.
- Qualifier joining is limited to explicit fragments within six seconds.
- Long turns are segmented, and overlapping speakers are not separated.
- English-only transcription is configured. Windows audio devices can change during calls.
- Answers may be wrong. Verify technical statements and never treat generated text as evidence of experience.

## Code map

`app.py` coordinates the Qt UI and workers; `companion_ui.py` builds the interface;
`audio_worker.py` captures/transcribes audio; `core.py` contains gating, intent and prompts;
`astra_stream.py` handles the local Codex stdio protocol. `create_icon.py` regenerates
the included vector-drawn microphone icon.
