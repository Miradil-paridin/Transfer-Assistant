import json
import os
from datetime import datetime
from pathlib import Path
from threading import Lock
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
import uvicorn

BASE_DIR = Path.home() / "PhoneDrop"
RECEIVE_DIR = BASE_DIR / "received"
SHARE_DIR = BASE_DIR / "shared"
ACTIVITY_FILE = BASE_DIR / "activity-log.json"
PORT = int(os.environ.get("TRANSFER_ASSISTANT_PORT", "8000"))
MAX_ACTIVITY_ITEMS = 120
ACTIVITY_LOCK = Lock()

for folder in (RECEIVE_DIR, SHARE_DIR):
    folder.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Transfer Assistant")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def sanitize_filename(filename: str | None) -> str:
    cleaned = Path(filename or "").name.strip()
    return cleaned or "unnamed-file"


def split_name(filename: str) -> tuple[str, str]:
    path = Path(filename)
    suffix = "".join(path.suffixes)
    if suffix and filename.endswith(suffix):
        stem = filename[: -len(suffix)]
    else:
        stem = filename
    return stem or "file", suffix


def unique_path(folder: Path, filename: str) -> Path:
    stem, suffix = split_name(filename)
    candidate = folder / f"{stem}{suffix}"
    index = 1

    while candidate.exists():
        candidate = folder / f"{stem} ({index}){suffix}"
        index += 1

    return candidate


def format_size(size: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def build_device_label(user_agent: str) -> str:
    ua = user_agent.lower()
    if "iphone" in ua:
        return "iPhone"
    if "ipad" in ua:
        return "iPad"
    if "android" in ua:
        return "Android"
    if "windows" in ua:
        return "Windows"
    if "macintosh" in ua or "mac os" in ua:
        return "Mac"
    if "linux" in ua:
        return "Linux"
    if "tauri" in ua:
        return "Desktop App"
    return "Unknown Device"


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def load_activity_entries() -> list[dict]:
    if not ACTIVITY_FILE.exists():
        return []

    try:
        return json.loads(ACTIVITY_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []


def save_activity_entries(entries: list[dict]) -> None:
    ACTIVITY_FILE.write_text(
        json.dumps(entries[-MAX_ACTIVITY_ITEMS:], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def record_activity(
    action: str,
    request: Request,
    *,
    direction: str,
    files: list[str] | None = None,
    note: str | None = None,
) -> None:
    user_agent = request.headers.get("user-agent", "")
    entry = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "action": action,
        "direction": direction,
        "deviceLabel": build_device_label(user_agent),
        "ip": client_ip(request),
        "userAgent": user_agent,
        "files": files or [],
        "fileCount": len(files or []),
        "note": note or "",
    }

    with ACTIVITY_LOCK:
        entries = load_activity_entries()
        entries.append(entry)
        save_activity_entries(entries)


def build_recent_devices(entries: list[dict]) -> list[dict]:
    seen: dict[tuple[str, str], dict] = {}

    for entry in reversed(entries):
        key = (entry.get("ip", "unknown"), entry.get("deviceLabel", "Unknown Device"))
        if key in seen:
            continue

        seen[key] = {
            "ip": entry.get("ip", "unknown"),
            "deviceLabel": entry.get("deviceLabel", "Unknown Device"),
            "lastSeen": entry.get("timestamp", ""),
            "lastAction": entry.get("action", ""),
        }

    return list(seen.values())[:8]


def shared_files() -> list[dict]:
    files: list[dict] = []
    for path in SHARE_DIR.iterdir():
        if not path.is_file():
            continue
        stat = path.stat()
        files.append(
            {
                "name": path.name,
                "size": stat.st_size,
                "sizeLabel": format_size(stat.st_size),
                "modifiedAt": stat.st_mtime,
                "modifiedLabel": datetime.fromtimestamp(stat.st_mtime).strftime(
                    "%Y-%m-%d %H:%M"
                ),
                "downloadUrl": f"/download/{quote(path.name)}",
            }
        )

    files.sort(key=lambda item: item["modifiedAt"], reverse=True)
    for item in files:
        item.pop("modifiedAt", None)
    return files


def dashboard_payload() -> dict:
    entries = list(reversed(load_activity_entries()))
    return {
        "sharedFiles": shared_files(),
        "recentActivity": entries[:14],
        "recentDevices": build_recent_devices(entries),
    }


def delete_shared_file(file_name: str) -> bool:
    safe_name = sanitize_filename(file_name)
    file_path = (SHARE_DIR / safe_name).resolve()

    if file_path.parent != SHARE_DIR.resolve() or not file_path.exists() or not file_path.is_file():
        return False

    file_path.unlink()
    return True


def clear_activity_log() -> None:
    with ACTIVITY_LOCK:
        save_activity_entries([])


async def save_uploaded_files(files: list[UploadFile], folder: Path) -> list[str]:
    saved_files: list[str] = []

    for upload_file in files:
        safe_name = sanitize_filename(upload_file.filename)
        target_path = unique_path(folder, safe_name)

        with target_path.open("wb") as target:
            while chunk := await upload_file.read(1024 * 1024):
                target.write(chunk)

        await upload_file.close()
        saved_files.append(target_path.name)

    return saved_files


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    record_activity("Opened mobile page", request, direction="device_seen")
    return """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Transfer Assistant</title>
    <style>
        :root {
            color-scheme: dark;
            --card: rgba(15, 23, 42, 0.86);
            --line: rgba(148, 163, 184, 0.2);
            --text: #f8fafc;
            --muted: #94a3b8;
        }
        * { box-sizing: border-box; }
        body {
            margin: 0;
            min-height: 100vh;
            font-family: "Segoe UI", "Microsoft YaHei", sans-serif;
            color: var(--text);
            background:
                radial-gradient(circle at top, rgba(56, 189, 248, 0.18), transparent 34%),
                linear-gradient(180deg, #08101d 0%, #0b1324 48%, #091220 100%);
        }
        .page {
            max-width: 980px;
            margin: 0 auto;
            padding: 24px 18px 48px;
        }
        .hero {
            padding: 28px;
            border-radius: 28px;
            background: var(--card);
            border: 1px solid var(--line);
            box-shadow: 0 28px 80px rgba(2, 8, 23, 0.4);
        }
        .badge {
            display: inline-block;
            padding: 6px 12px;
            border-radius: 999px;
            background: rgba(56, 189, 248, 0.14);
            color: #7dd3fc;
            font-size: 12px;
            letter-spacing: 0.08em;
            text-transform: uppercase;
        }
        h1 {
            margin: 16px 0 10px;
            font-size: clamp(32px, 7vw, 52px);
            line-height: 1.05;
        }
        .lead {
            margin: 0;
            color: #cbd5e1;
            font-size: 17px;
            line-height: 1.7;
        }
        .grid {
            display: grid;
            grid-template-columns: 1.15fr 0.85fr;
            gap: 18px;
            margin-top: 22px;
        }
        .card {
            padding: 22px;
            border-radius: 24px;
            background: rgba(15, 23, 42, 0.72);
            border: 1px solid var(--line);
        }
        .card h2 {
            margin: 0 0 8px;
            font-size: 24px;
        }
        .meta {
            margin: 0 0 18px;
            color: var(--muted);
            line-height: 1.6;
        }
        .drop-zone {
            padding: 28px 18px;
            border-radius: 24px;
            border: 2px dashed rgba(56, 189, 248, 0.35);
            background: rgba(8, 15, 28, 0.68);
            text-align: center;
            transition: border-color 0.18s ease, transform 0.18s ease, background 0.18s ease;
        }
        .drop-zone.drag {
            background: rgba(14, 165, 233, 0.12);
            border-color: rgba(34, 197, 94, 0.78);
            transform: translateY(-1px);
        }
        .drop-zone strong {
            display: block;
            font-size: 22px;
            margin-bottom: 10px;
        }
        .drop-zone p {
            margin: 0;
            color: var(--muted);
            line-height: 1.6;
        }
        .button-row {
            display: flex;
            gap: 12px;
            margin-top: 18px;
            flex-wrap: wrap;
        }
        button {
            border: 0;
            border-radius: 16px;
            padding: 13px 18px;
            font: inherit;
            font-weight: 700;
            cursor: pointer;
            color: #08111c;
            background: linear-gradient(135deg, #7dd3fc, #22c55e);
        }
        button.secondary {
            color: var(--text);
            background: rgba(30, 41, 59, 0.95);
            border: 1px solid var(--line);
        }
        .progress-wrap {
            display: none;
            margin-top: 18px;
            padding: 16px;
            border-radius: 18px;
            background: rgba(8, 15, 28, 0.8);
            border: 1px solid rgba(148, 163, 184, 0.14);
        }
        .progress-top {
            display: flex;
            justify-content: space-between;
            gap: 12px;
            margin-bottom: 10px;
            color: #e2e8f0;
            font-size: 14px;
        }
        .progress-bar {
            height: 10px;
            border-radius: 999px;
            overflow: hidden;
            background: rgba(51, 65, 85, 0.85);
        }
        .progress-bar span {
            display: block;
            height: 100%;
            width: 0;
            border-radius: 999px;
            background: linear-gradient(90deg, #38bdf8, #22c55e);
            transition: width 0.15s ease;
        }
        .message {
            margin-top: 14px;
            min-height: 24px;
            color: #cbd5e1;
            line-height: 1.6;
        }
        .message.success { color: #86efac; }
        .message.error { color: #fdba74; }
        .tip {
            margin: 18px 0 0;
            padding: 16px 18px;
            border-radius: 18px;
            background: rgba(245, 158, 11, 0.08);
            border: 1px solid rgba(245, 158, 11, 0.2);
            color: #fde68a;
            line-height: 1.7;
        }
        .shared-list {
            display: grid;
            gap: 12px;
        }
        .shared-item {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            padding: 15px 16px;
            border-radius: 18px;
            background: rgba(8, 15, 28, 0.72);
            border: 1px solid rgba(148, 163, 184, 0.12);
        }
        .shared-name {
            margin: 0;
            font-weight: 700;
            word-break: break-all;
        }
        .shared-meta {
            margin: 6px 0 0;
            color: var(--muted);
            font-size: 13px;
        }
        .shared-link {
            flex-shrink: 0;
            text-decoration: none;
            color: #08111c;
            background: linear-gradient(135deg, #fcd34d, #fb7185);
            padding: 11px 16px;
            border-radius: 14px;
            font-weight: 700;
        }
        .empty-state {
            padding: 20px;
            border-radius: 18px;
            background: rgba(8, 15, 28, 0.65);
            border: 1px dashed rgba(148, 163, 184, 0.24);
            color: var(--muted);
            line-height: 1.7;
        }
        .footer {
            margin-top: 18px;
            color: var(--muted);
            font-size: 14px;
            line-height: 1.7;
        }
        @media (max-width: 760px) {
            .grid { grid-template-columns: 1fr; }
            .shared-item {
                flex-direction: column;
                align-items: flex-start;
            }
            .shared-link {
                width: 100%;
                text-align: center;
            }
        }
    </style>
</head>
<body>
    <main class="page">
        <section class="hero">
            <span class="badge">Transfer Assistant</span>
            <h1>手机电脑互传文件</h1>
            <p class="lead">手机打开这个页面后，可以把文件传到电脑；电脑把文件放进共享文件夹后，手机也能直接下载。</p>

            <div class="grid">
                <section class="card">
                    <h2>发到电脑</h2>
                    <p class="meta">支持任意文件。可以多选，也可以直接拖进下面的区域。</p>

                    <div id="dropZone" class="drop-zone">
                        <strong>拖拽文件到这里</strong>
                        <p>或者点击按钮，从手机里选择要发送的文件</p>
                        <div class="button-row">
                            <button type="button" id="pickButton">选择文件</button>
                            <button type="button" class="secondary" id="refreshButton">刷新共享列表</button>
                        </div>
                        <input id="fileInput" type="file" multiple hidden>
                    </div>

                    <div id="progressWrap" class="progress-wrap">
                        <div class="progress-top">
                            <span id="progressLabel">准备上传...</span>
                            <span id="progressText">0%</span>
                        </div>
                        <div class="progress-bar">
                            <span id="progressBar"></span>
                        </div>
                    </div>

                    <div id="uploadMessage" class="message"></div>

                    <div class="tip">
                        上传完成后，文件会保存到电脑的 <strong>PhoneDrop/received</strong> 文件夹。
                    </div>
                </section>

                <section class="card">
                    <h2>发到手机</h2>
                    <p class="meta">把电脑上想发给手机的文件放进共享文件夹，这里会自动列出来。</p>
                    <div id="sharedList" class="shared-list"></div>
                    <p class="footer">如果这里是空的，就去电脑端的共享文件夹里放几个文件，然后点“刷新共享列表”。</p>
                </section>
            </div>
        </section>
    </main>

    <script>
        const fileInput = document.getElementById("fileInput");
        const pickButton = document.getElementById("pickButton");
        const refreshButton = document.getElementById("refreshButton");
        const dropZone = document.getElementById("dropZone");
        const progressWrap = document.getElementById("progressWrap");
        const progressLabel = document.getElementById("progressLabel");
        const progressText = document.getElementById("progressText");
        const progressBar = document.getElementById("progressBar");
        const uploadMessage = document.getElementById("uploadMessage");
        const sharedList = document.getElementById("sharedList");

        function showMessage(message, kind) {
            uploadMessage.textContent = message;
            uploadMessage.className = "message" + (kind ? " " + kind : "");
        }

        async function loadSharedFiles() {
            sharedList.innerHTML = '<div class="empty-state">正在读取共享文件列表...</div>';
            try {
                const response = await fetch("/api/shared-files");
                const data = await response.json();

                if (!data.files.length) {
                    sharedList.innerHTML = '<div class="empty-state">共享文件夹还是空的。把电脑文件放进 <strong>PhoneDrop/shared</strong> 后，这里就会显示下载按钮。</div>';
                    return;
                }

                sharedList.innerHTML = data.files.map((file) => `
                    <article class="shared-item">
                        <div>
                            <p class="shared-name">${file.name}</p>
                            <p class="shared-meta">${file.sizeLabel} · ${file.modifiedLabel}</p>
                        </div>
                        <a class="shared-link" href="${file.downloadUrl}" download>下载到手机</a>
                    </article>
                `).join("");
            } catch (error) {
                sharedList.innerHTML = '<div class="empty-state">共享列表读取失败，请稍后再试。</div>';
            }
        }

        function uploadFiles(files) {
            if (!files || !files.length) {
                return;
            }

            const formData = new FormData();
            for (const file of files) {
                formData.append("files", file);
            }

            progressWrap.style.display = "block";
            progressLabel.textContent = `正在上传 ${files.length} 个文件`;
            progressText.textContent = "0%";
            progressBar.style.width = "0%";
            showMessage("", "");

            const xhr = new XMLHttpRequest();
            xhr.open("POST", "/upload");

            xhr.upload.onprogress = (event) => {
                if (!event.lengthComputable) {
                    return;
                }
                const percent = Math.round((event.loaded / event.total) * 100);
                progressBar.style.width = percent + "%";
                progressText.textContent = percent + "%";
            };

            xhr.onload = async () => {
                try {
                    const data = JSON.parse(xhr.responseText);
                    if (xhr.status === 200) {
                        progressBar.style.width = "100%";
                        progressText.textContent = "100%";
                        showMessage(`上传完成，已保存 ${data.savedCount} 个文件到电脑。`, "success");
                        await loadSharedFiles();
                    } else {
                        showMessage(data.detail || "上传失败，请重试。", "error");
                    }
                } catch (error) {
                    showMessage("上传完成，但返回结果解析失败。", "error");
                }
            };

            xhr.onerror = () => {
                showMessage("上传失败，请检查电脑端服务是否仍在运行。", "error");
            };

            xhr.send(formData);
        }

        pickButton.addEventListener("click", () => fileInput.click());
        fileInput.addEventListener("change", () => uploadFiles(fileInput.files));
        refreshButton.addEventListener("click", () => loadSharedFiles());

        dropZone.addEventListener("dragover", (event) => {
            event.preventDefault();
            dropZone.classList.add("drag");
        });

        dropZone.addEventListener("dragleave", () => {
            dropZone.classList.remove("drag");
        });

        dropZone.addEventListener("drop", (event) => {
            event.preventDefault();
            dropZone.classList.remove("drag");
            uploadFiles(event.dataTransfer.files);
        });

        loadSharedFiles();
        setInterval(loadSharedFiles, 15000);
    </script>
</body>
</html>
    """


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.get("/api/shared-files")
async def get_shared_files():
    return {"files": shared_files()}


@app.get("/api/dashboard")
async def get_dashboard():
    return dashboard_payload()


@app.delete("/api/shared-files/{file_name}")
async def remove_shared_file(file_name: str):
    if not delete_shared_file(file_name):
        raise HTTPException(status_code=404, detail="文件不存在")
    return {"status": "success"}


@app.post("/api/activity/clear")
async def clear_activity():
    clear_activity_log()
    return {"status": "success"}


@app.get("/download/{file_name}")
async def download_file(file_name: str, request: Request):
    safe_name = sanitize_filename(file_name)
    file_path = (SHARE_DIR / safe_name).resolve()

    if file_path.parent != SHARE_DIR.resolve() or not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")

    record_activity(
        "Downloaded shared file",
        request,
        direction="pc_to_phone",
        files=[safe_name],
        note="Phone downloaded a shared file",
    )
    return FileResponse(file_path, filename=safe_name)


@app.post("/upload")
async def upload(request: Request, files: list[UploadFile] = File(...)):
    saved_files = await save_uploaded_files(files, RECEIVE_DIR)
    record_activity(
        "Uploaded to computer",
        request,
        direction="phone_to_pc",
        files=saved_files,
        note=f"Saved {len(saved_files)} file(s) to the receive folder",
    )
    return {
        "status": "success",
        "savedCount": len(saved_files),
        "files": saved_files,
    }


@app.post("/api/share")
async def share_to_phone(request: Request, files: list[UploadFile] = File(...)):
    saved_files = await save_uploaded_files(files, SHARE_DIR)
    record_activity(
        "Shared from computer",
        request,
        direction="pc_to_phone",
        files=saved_files,
        note=f"Added {len(saved_files)} file(s) to the share folder",
    )
    return {
        "status": "success",
        "savedCount": len(saved_files),
        "files": saved_files,
    }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")
