
"""ProctoDesk V1 - Local dashboard with performance diagnostics."""

import json
import os
import secrets
import sys
import tempfile
import threading
import time
import webbrowser

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote

from qc import normalize, analyse
from transcribe import local, cloud


# =========================================================
# CONFIGURATION
# =========================================================

ROOT = Path(__file__).resolve().parent

JOBS = {}

LOCK = threading.Lock()
RUN_LOCK = threading.Lock()

MAX_SIZE = 1024 * 1024 * 1024

MAX_JSON_SIZE = 25 * 1024 * 1024

MAX_JOBS = 20

SUPPORTED_EXTENSIONS = {
    ".mp3",
    ".wav",
    ".m4a",
    ".mp4",
    ".webm",
    ".ogg",
    ".flac",
    ".aac",
    ".mov",
    ".mkv"
}


# =========================================================
# JOB MANAGEMENT
# =========================================================

def make_job():

    with LOCK:

        if len(JOBS) >= MAX_JOBS:

            for k in list(JOBS):

                if JOBS[k]["status"] in ("done", "error"):
                    del JOBS[k]
                    break

            else:
                raise ValueError("Too many active jobs.")

        job_id = secrets.token_urlsafe(16)

        JOBS[job_id] = {
            "status": "queued",
            "message": "Waiting for transcription."
        }

        return job_id


# =========================================================
# TRANSCRIPTION AND QC PROCESSING
# =========================================================

def run_job(j, mode, source, is_url, opts):

    total_start = time.monotonic()

    queue_time = 0
    transcription_time = 0
    qc_time = 0

    upload_time = opts.get("local_upload_time", 0)

    def notify(msg):

        elapsed = time.monotonic() - total_start

        print(
            f"[{j[:8]} | {elapsed:.2f}s] {msg}",
            flush=True
        )

        with LOCK:

            JOBS[j].update(
                status="running",
                message=msg
            )

    try:

        print(
            "\n========== NEW TRANSCRIPTION JOB ==========",
            flush=True
        )

        print(f"Job ID       : {j}", flush=True)
        print(f"Engine       : {mode}", flush=True)
        print(
            f"Source       : {'Direct URL' if is_url else 'Local file'}",
            flush=True
        )

        if not is_url:

            file_size = Path(source).stat().st_size / 1_000_000

            print(
                f"File size    : {file_size:.2f} MB",
                flush=True
            )

        print(
            f"Local upload : {upload_time:.2f}s",
            flush=True
        )

        notify("Waiting for processing slot...")

        queue_start = time.monotonic()

        with RUN_LOCK:

            queue_time = time.monotonic() - queue_start

            notify(
                f"Processing started. "
                f"Queue wait: {queue_time:.2f}s"
            )

            # ---------------------------------------------
            # TRANSCRIPTION
            # ---------------------------------------------

            transcription_start = time.monotonic()

            if mode == "local":

                notify("Using local Whisper engine.")

                payload, duration = local(
                    source,
                    opts.get("model", "small"),
                    notify
                )

            else:

                notify("Using AssemblyAI cloud engine.")

                payload, duration = cloud(
                    source,
                    is_url,
                    opts.get("key") or
                    os.environ.get("ASSEMBLYAI_API_KEY"),
                    notify
                )

            transcription_time = (
                time.monotonic() - transcription_start
            )

            notify(
                f"Transcription backend completed in "
                f"{transcription_time:.2f}s."
            )

            # ---------------------------------------------
            # QC ANALYSIS
            # ---------------------------------------------

            notify("Normalizing transcript...")

            qc_start = time.monotonic()

            normalized = normalize(payload)

            notify("Analyzing QC compliance rules...")

            report = analyse(
                normalized,
                duration_ms=duration
            )

            qc_time = time.monotonic() - qc_start

            notify(
                f"QC analysis completed in {qc_time:.2f}s."
            )

        # -------------------------------------------------
        # PERFORMANCE RESULTS
        # -------------------------------------------------

        job_time = time.monotonic() - total_start

        measured_total = upload_time + job_time

        performance = {
            "local_upload_seconds": round(upload_time, 2),
            "queue_seconds": round(queue_time, 2),
            "transcription_seconds": round(
                transcription_time, 2
            ),
            "qc_seconds": round(qc_time, 2),
            "job_seconds": round(job_time, 2),
            "measured_total_seconds": round(
                measured_total, 2
            )
        }

        with LOCK:

            JOBS[j].update(
                status="done",
                message=(
                    f"Transcript and QC report ready. "
                    f"Measured time: {measured_total:.1f}s."
                ),
                report=report,
                performance=performance
            )

        print(
            "\n========== FINAL PERFORMANCE REPORT ==========",
            flush=True
        )

        print(
            f"Local file transfer : {upload_time:.2f}s",
            flush=True
        )

        print(
            f"Queue waiting       : {queue_time:.2f}s",
            flush=True
        )

        print(
            f"Transcription       : {transcription_time:.2f}s",
            flush=True
        )

        print(
            f"QC analysis         : {qc_time:.2f}s",
            flush=True
        )

        print(
            f"Total job time      : {job_time:.2f}s",
            flush=True
        )

        print(
            f"Measured total      : {measured_total:.2f}s",
            flush=True
        )

        if duration:

            duration_seconds = duration / 1000

            print(
                f"Recording duration  : "
                f"{duration_seconds / 60:.2f} minutes",
                flush=True
            )

            if measured_total > 0:

                speed = duration_seconds / measured_total

                print(
                    f"Processing speed    : {speed:.2f}x real-time",
                    flush=True
                )

        print(
            "==============================================",
            flush=True
        )

    except Exception as e:

        elapsed = time.monotonic() - total_start

        # Avoid printing potentially sensitive request details.
        error_message = str(e)[:400]

        api_key = (
            opts.get("key") or
            os.environ.get("ASSEMBLYAI_API_KEY") or ""
        )

        if api_key:
            error_message = error_message.replace(
                api_key, "[REDACTED]"
            )

        print(
            f"\nJOB FAILED after {elapsed:.2f}s "
            f"({type(e).__name__})",
            flush=True
        )

        with LOCK:

            JOBS[j].update(
                status="error",
                message=error_message
            )

    finally:

        if not is_url:

            try:
                Path(source).unlink(missing_ok=True)

            except OSError:
                pass


# =========================================================
# HTTP SERVER
# =========================================================

class Handler(BaseHTTPRequestHandler):

    def log_message(self, *a):
        pass

    # -----------------------------------------------------
    # RESPONSE HELPER
    # -----------------------------------------------------

    def reply(
        self,
        data,
        status=200,
        typ="application/json"
    ):

        if not isinstance(data, bytes):

            data = json.dumps(
                data,
                ensure_ascii=False
            ).encode("utf-8")

        content_type = typ

        if typ.startswith("text") or typ == "application/json":
            content_type += "; charset=utf-8"

        self.send_response(status)

        self.send_header(
            "Content-Type",
            content_type
        )

        self.send_header(
            "Content-Length",
            str(len(data))
        )

        self.send_header(
            "Cache-Control",
            "no-store"
        )

        self.send_header(
            "X-Content-Type-Options",
            "nosniff"
        )

        self.send_header(
            "Referrer-Policy",
            "no-referrer"
        )

        self.end_headers()

        self.wfile.write(data)

    # -----------------------------------------------------
    # LOCAL HOST VALIDATION
    # -----------------------------------------------------

    def valid_host(self):

        host = self.headers.get("Host", "")

        return host in {
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}"
        }

    # -----------------------------------------------------
    # GET REQUESTS
    # -----------------------------------------------------

    def do_GET(self):

        if not self.valid_host():

            self.reply(
                {"error": "Local host only."},
                403
            )

            return

        p = urlparse(self.path).path

        # Serve dashboard files

        if p in ("/", "/app.js", "/style.css"):

            filename = {
                "/": "index.html",
                "/app.js": "app.js",
                "/style.css": "style.css"
            }[p]

            content_type = {
                "index.html": "text/html",
                "app.js": "text/javascript",
                "style.css": "text/css"
            }[filename]

            self.reply(
                (ROOT / "static" / filename).read_bytes(),
                typ=content_type
            )

            return

        # Retrieve transcription job status

        if p.startswith("/api/jobs/"):

            j = p.split("/")[-1]

            with LOCK:

                data = JOBS.get(j)

                data = dict(data) if data else None

            self.reply(
                data or {"error": "Job not found."},
                200 if data else 404
            )

            return

        # Demo transcript

        if p == "/api/demo":

            demo = json.loads(
                (ROOT / "demo.json").read_text(
                    encoding="utf-8"
                )
            )

            self.reply(
                analyse(normalize(demo))
            )

            return

        self.reply(
            {"error": "Not found."},
            404
        )

    # -----------------------------------------------------
    # POST REQUESTS
    # -----------------------------------------------------

    def do_POST(self):

        request_start = time.monotonic()

        if (
            not self.valid_host()
            or self.headers.get("X-ProctoDesk") != "1"
        ):

            self.reply(
                {"error": "Local dashboard requests only."},
                403
            )

            return

        p = urlparse(self.path)

        q = parse_qs(p.query)

        try:

            size = int(
                self.headers.get("Content-Length", "0")
            )

            if size < 1 or size > MAX_SIZE:

                raise ValueError(
                    "Empty or oversized upload "
                    "(1 GB maximum)."
                )

            def read_json():

                if size > MAX_JSON_SIZE:

                    raise ValueError(
                        "Transcript JSON exceeds 25 MB."
                    )

                return json.loads(
                    self.rfile.read(size)
                )

            # ---------------------------------------------
            # ANALYZE EXISTING TRANSCRIPT
            # ---------------------------------------------

            if p.path == "/api/analyse":

                start = time.monotonic()

                data = read_json()

                duration = data.get("duration_ms")

                if duration is not None:

                    if (
                        not isinstance(duration, (int, float))
                        or duration <= 0
                    ):

                        raise ValueError(
                            "Invalid recording duration."
                        )

                report = analyse(
                    normalize(data["transcript"]),
                    data.get("interviewer"),
                    duration
                )

                print(
                    f"Imported transcript analyzed in "
                    f"{time.monotonic() - start:.2f}s",
                    flush=True
                )

                self.reply(report)

                return

            # ---------------------------------------------
            # TRANSCRIBE RECORDING
            # ---------------------------------------------

            if p.path == "/api/transcribe":

                mode = q.get("mode", ["local"])[0]

                is_url = (
                    q.get("source", ["file"])[0] == "url"
                )

                if (
                    mode not in ("local", "cloud")
                    or (is_url and mode != "cloud")
                ):

                    raise ValueError(
                        "Unsupported transcription mode."
                    )

                if (
                    mode == "cloud"
                    and self.headers.get("X-Cloud-Consent") != "yes"
                ):

                    raise ValueError(
                        "Company-approved cloud consent required."
                    )

                opts = {
                    "model": q.get("model", ["small"])[0],
                    "key": self.headers.get(
                        "X-AssemblyAI-Key", ""
                    ),
                    "local_upload_time": 0
                }

                # -----------------------------------------
                # DIRECT MEDIA URL
                # -----------------------------------------

                if is_url:

                    source = read_json()["url"].strip()

                    if len(source) > 4096:

                        raise ValueError("URL too long.")

                # -----------------------------------------
                # LOCAL FILE TRANSFER
                # -----------------------------------------

                else:

                    upload_start = time.monotonic()

                    filename = unquote(
                        self.headers.get(
                            "X-Filename", "audio"
                        )
                    )

                    suffix = Path(
                        filename.split("/")[-1]
                    ).suffix.lower()

                    if suffix not in SUPPORTED_EXTENSIONS:

                        raise ValueError(
                            "Unsupported audio or video "
                            "file extension."
                        )

                    print(
                        "\nReceiving local media: "
                        f"{size / 1_000_000:.2f} MB",
                        flush=True
                    )

                    fd, source = tempfile.mkstemp(
                        prefix="proctodesk-",
                        suffix=suffix
                    )

                    try:

                        with os.fdopen(fd, "wb") as f:

                            remaining = size

                            received = 0

                            last_progress = -1

                            while remaining:

                                chunk = self.rfile.read(
                                    min(
                                        remaining,
                                        1024 * 1024
                                    )
                                )

                                if not chunk:

                                    raise ValueError(
                                        "Upload interrupted."
                                    )

                                f.write(chunk)

                                remaining -= len(chunk)

                                received += len(chunk)

                                progress = int(
                                    received * 100 / size
                                )

                                progress_bucket = progress // 10

                                if progress_bucket > last_progress:

                                    last_progress = progress_bucket

                                    print(
                                        f"Local transfer: "
                                        f"{progress}% | "
                                        f"{time.monotonic() - upload_start:.2f}s",
                                        flush=True
                                    )

                    except Exception:

                        Path(source).unlink(
                            missing_ok=True
                        )

                        raise

                    opts["local_upload_time"] = (
                        time.monotonic() - upload_start
                    )

                    print(
                        f"Local transfer completed in "
                        f"{opts['local_upload_time']:.2f}s",
                        flush=True
                    )

                # -----------------------------------------
                # CREATE BACKGROUND JOB
                # -----------------------------------------

                try:

                    j = make_job()

                except Exception:

                    if not is_url:

                        Path(source).unlink(
                            missing_ok=True
                        )

                    raise

                worker = threading.Thread(
                    target=run_job,
                    args=(
                        j,
                        mode,
                        source,
                        is_url,
                        opts
                    ),
                    daemon=False
                )

                try:

                    worker.start()

                except Exception:

                    with LOCK:
                        JOBS.pop(j, None)

                    if not is_url:
                        Path(source).unlink(missing_ok=True)

                    raise

                print(
                    f"Job accepted in "
                    f"{time.monotonic() - request_start:.2f}s",
                    flush=True
                )

                self.reply(
                    {"job": j},
                    202
                )

                return

            self.reply(
                {"error": "Not found."},
                404
            )

        except (
            ValueError,
            KeyError,
            TypeError,
            json.JSONDecodeError
        ) as e:

            self.reply(
                {"error": str(e)[:250]},
                400
            )

        except Exception as e:

            print(
                f"Request failed ({type(e).__name__})",
                flush=True
            )

            self.reply(
                {"error": "Request failed. Check input or server."},
                500
            )


# =========================================================
# START APPLICATION
# =========================================================

if __name__ == "__main__":

    port = int(
        os.environ.get("PROCTODESK_PORT", "8765")
    )

    server = ThreadingHTTPServer(
        ("127.0.0.1", port),
        Handler
    )

    address = f"http://127.0.0.1:{port}"

    print(
        "\n==========================================",
        flush=True
    )

    print(
        "ProctoDesk V1 - Performance Diagnostic Mode",
        flush=True
    )

    print(
        f"Dashboard : {address}",
        flush=True
    )

    print(
        "API key   : " +
        (
            "Configured"
            if os.environ.get("ASSEMBLYAI_API_KEY")
            else "Not configured in environment"
        ),
        flush=True
    )

    print(
        "Press Ctrl+C to stop.",
        flush=True
    )

    print(
        "==========================================\n",
        flush=True
    )

    if "--no-browser" not in sys.argv:

        threading.Timer(
            0.7,
            lambda: webbrowser.open(address)
        ).start()

    try:

        server.serve_forever()

    except KeyboardInterrupt:

        print(
            "\nStopping ProctoDesk...",
            flush=True
        )

    finally:

        server.server_close()
