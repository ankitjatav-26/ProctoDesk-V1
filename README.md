# ProctoDesk V1 — Transcript QC

A local-first Windows-friendly prototype for interview QC. It runs on localhost; it is not a public site and does not use a paid LLM. The QC engine is a conservative, explainable bilingual rule matcher, not a general-purpose reasoning model.

## Quick start (no extra Python packages)

1. Install Python 3.10–3.12 if needed (during installation select "Add Python to PATH").
2. Extract the ZIP to a new folder.
3. Double-click **start.bat**. It opens http://127.0.0.1:8765 in your browser. Alternatively open a terminal in this folder and run `python app.py`.
4. Click **Try sample interview**. This is synthetic data, not a real candidate.
5. Select Speaker B in **Confirm interviewer speaker**. The checklist updates with timestamped requests.
6. Import a real AssemblyAI sentences.json or full timestamped word/utterance JSON.
7. Verify the evidence, enter reviewer corrections, and export Excel CSV or JSON.

Stop the application with Ctrl+C in its terminal. Transcript/report data is in memory for the current session, not a permanent database. Export before closing. Review and export any real candidate data only within approved company systems.

## Transcribe recordings from the same dashboard

### Option A — Local Whisper (no per-minute service fees)
Run **setup_local.bat** once, or `python -m pip install -r requirements-local.txt`. Select Local Whisper, choose a model, upload an authorized media file and start. The model downloads weights on first use; after caching, transcription runs on the device. Small is an initial CPU compromise; base is faster but may be less accurate. This mode uses multilingual decoding, original-language transcription, VAD and word timestamps. It does not label speakers in V1, so possible request matches are Pending until you confirm them in the reviewer column. No claim of perfect Hindi-English code switching or real-time performance is made.

### Option B — AssemblyAI (recommended first test for mixed Hindi-English with speaker labels)
Choose AssemblyAI, enter your own API key (or set ASSEMBLYAI_API_KEY in your terminal before launching), choose a local recording or a direct HTTPS media link, confirm company approval and run. A direct media link avoids manually downloading the video. A player-page URL is not a direct media link; private links may require authorized access or may be inaccessible to the provider. Usage charges, provider retention and applicable consent rules apply. The API key is not written to disk or retained in the browser form after submission. The cloud provider receives the recording/link. Check company policy and provider controls before use. The local app does not delete the provider's copy automatically.

Cloud integration uses AssemblyAI-STT-3.7, Hindi + English language codes, and speaker labels. Official reference: https://www.assemblyai.com/docs/pre-recorded-audio/code-switching and https://www.assemblyai.com/docs/coding-agent-prompts
Local engine reference: https://github.com/SYSTRAN/faster-whisper

## QC behaviour
- Explicit spoken requests: introduction, another device, camera ON, 360/whole room, entire screen, gadgets, JEE scorecard/percentile, maths calculation paper, solution cross-questioning.
- Word-level timestamps when a matching word exists, otherwise segment-level timestamps. The original transcript sentence is included. ASR timings may be estimated by the transcription engine.
- Speaker labels are not identities. Confirm the suggested interviewer using an introduction before trusting any result. Unlabelled or mixed-speaker segments remain review leads.
- Yes = explicit recognized request from confirmed interviewer. Pending = no reliable matching evidence or speaker unknown. No is a reviewer decision (except recording duration where the media duration is available).
- Score fields only extract narrow, explicitly labelled values. Missing, conflicting, unclear or unsupported scores are blank. Raw marks and percentiles are not interchangeable. Document authenticity, QR verification and visual compliance remain manual.
- Academic question transitions are leads; the exact question count and official order require review. Communication language leads are displayed, but a reviewer decides the 0–3 rating.
- The interviewer QC spreadsheet order is preserved for the main checkpoints, except composite verbal/visual checks are split to avoid assumptions. The report can be opened in Excel as UTF-8 CSV; it is not an automatic write to the existing spreadsheet.
- The QC report JSON contains reviewer overrides; the raw transcript JSON can be re-imported. No permanent storage or automatic re-import of overrides in V1.

## Validation
Run `python -m unittest discover -s tests -v`.
The synthetic sample has known explicit requests. The matcher was also exercised against an earlier imported timestamped transcript; no candidate transcript is included in this package. Automated tests verify bilingual requests, word timestamps, speaker confirmation, negative commands, visual exclusions, numeric score parsing, and malformed timestamps. The local web server endpoints were smoke-tested.
Live transcription accuracy, processing time and browser rendering must be verified on the target laptop. No model weights or paid API credentials are included. Use a short approved sample first, then compare against manually labelled Hindi-English interview audio. Measure request precision/recall, word timestamp alignment and time to complete the entire workflow.

## Known limitations
Keyword patterns do not cover every paraphrase, accent, spelling or ASR error. A detected phrase can still be mistaken; inspect the evidence. Cloud speaker diarization can mislabel speakers. The free local engine may be slow on an i3/8GB laptop. Do not use any output as the sole basis for admissions decisions, misconduct conclusions or disciplinary action. Visual detection, automatic cheating determinations and team deployment are deliberately out of V1.
