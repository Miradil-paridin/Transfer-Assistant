import { invoke } from "@tauri-apps/api/core";

type AppStatus = {
  ip: string;
  uploadUrl: string;
  localApiUrl: string;
  receiveFolder: string;
  shareFolder: string;
  serverStarted: boolean;
  serverError: string | null;
  qrSvg: string;
};

type SharedFile = {
  name: string;
  sizeLabel: string;
  modifiedLabel: string;
  downloadUrl: string;
};

type Device = {
  ip: string;
  deviceLabel: string;
  lastSeen: string;
  lastAction: string;
};

type ActivityItem = {
  timestamp: string;
  action: string;
  direction: string;
  deviceLabel: string;
  ip: string;
  files: string[];
  fileCount: number;
  note: string;
};

type Dashboard = {
  sharedFiles: SharedFile[];
  recentDevices: Device[];
  recentActivity: ActivityItem[];
};

const uploadUrlEl = document.querySelector<HTMLElement>("#uploadUrl");
const statusTextEl = document.querySelector<HTMLElement>("#statusText");
const statusDotEl = document.querySelector<HTMLElement>("#statusDot");
const qrFrameEl = document.querySelector<HTMLElement>("#qrFrame");
const hintTextEl = document.querySelector<HTMLElement>("#hintText");
const sharedFilesListEl =
  document.querySelector<HTMLElement>("#sharedFilesList");
const devicesListEl = document.querySelector<HTMLElement>("#devicesList");
const activityListEl = document.querySelector<HTMLElement>("#activityList");
const copyButton = document.querySelector<HTMLButtonElement>("#copyButton");
const openReceiveButton =
  document.querySelector<HTMLButtonElement>("#openReceiveButton");
const openShareButton =
  document.querySelector<HTMLButtonElement>("#openShareButton");
const pickShareFilesButton = document.querySelector<HTMLButtonElement>(
  "#pickShareFilesButton"
);
const shareFilesInput =
  document.querySelector<HTMLInputElement>("#shareFilesInput");
const refreshDashboardButton = document.querySelector<HTMLButtonElement>(
  "#refreshDashboardButton"
);
const clearActivityButton = document.querySelector<HTMLButtonElement>(
  "#clearActivityButton"
);
const shareProgressWrap = document.querySelector<HTMLElement>(
  "#shareProgressWrap"
);
const shareProgressLabel = document.querySelector<HTMLElement>(
  "#shareProgressLabel"
);
const shareProgressText = document.querySelector<HTMLElement>(
  "#shareProgressText"
);
const shareProgressBar = document.querySelector<HTMLElement>("#shareProgressBar");

let currentStatus: AppStatus | null = null;
let dashboardTimer: number | null = null;

function setHint(text: string) {
  if (hintTextEl) hintTextEl.textContent = text;
}

function renderEmpty(target: HTMLElement | null, text: string) {
  if (!target) return;
  target.innerHTML = `<div class="empty-state">${text}</div>`;
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    setHint("地址已复制，可以直接发给手机或让手机扫码打开。");
  } catch {
    setHint(`复制失败，请手动复制这个地址：${text}`);
  }
}

async function openFolder(command: "open_receive_folder" | "open_share_folder") {
  try {
    await invoke(command);
  } catch (error) {
    setHint(`打开目录失败：${String(error)}`);
  }
}

async function removeSharedFile(fileName: string) {
  if (!currentStatus) return;

  try {
    const response = await fetch(
      `${currentStatus.localApiUrl}/api/shared-files/${encodeURIComponent(fileName)}`,
      { method: "DELETE" }
    );

    if (!response.ok) {
      throw new Error("移除共享文件失败");
    }

    setHint(`已从共享队列移除 ${fileName}。`);
    await loadDashboard();
  } catch (error) {
    setHint(String(error));
  }
}

async function clearActivityHistory() {
  if (!currentStatus) return;

  try {
    const response = await fetch(`${currentStatus.localApiUrl}/api/activity/clear`, {
      method: "POST",
    });

    if (!response.ok) {
      throw new Error("清空历史失败");
    }

    setHint("活动历史已清空。");
    await loadDashboard();
  } catch (error) {
    setHint(String(error));
  }
}

function renderSharedFiles(files: SharedFile[]) {
  if (!sharedFilesListEl) return;
  if (!files.length) {
    renderEmpty(
      sharedFilesListEl,
      "共享队列还是空的。点上面的“选择要共享的文件”，或者手动往共享文件夹里放文件。"
    );
    return;
  }

  sharedFilesListEl.innerHTML = files
    .map(
      (file) => `
        <article class="list-item">
          <div>
            <p class="item-title">${file.name}</p>
            <p class="item-meta">${file.sizeLabel} · ${file.modifiedLabel}</p>
          </div>
          <div class="item-actions">
            <a class="mini-link" href="${currentStatus?.localApiUrl ?? ""}${file.downloadUrl}" target="_blank" rel="noreferrer">文件链接</a>
            <button class="ghost small remove-shared-button" type="button" data-file-name="${encodeURIComponent(file.name)}">移除</button>
          </div>
        </article>
      `
    )
    .join("");

  document.querySelectorAll<HTMLButtonElement>(".remove-shared-button").forEach(
    (button) => {
      button.addEventListener("click", () => {
        const fileName = button.dataset.fileName;
        if (fileName) {
          void removeSharedFile(decodeURIComponent(fileName));
        }
      });
    }
  );
}

function renderDevices(devices: Device[]) {
  if (!devicesListEl) return;
  if (!devices.length) {
    renderEmpty(
      devicesListEl,
      "还没有设备访问过传输页。等手机打开页面后，这里会自动出现。"
    );
    return;
  }

  devicesListEl.innerHTML = devices
    .map(
      (device) => `
        <article class="list-item">
          <div>
            <p class="item-title">${device.deviceLabel}</p>
            <p class="item-meta">${device.ip} · ${device.lastSeen}</p>
          </div>
          <span class="pill">${device.lastAction}</span>
        </article>
      `
    )
    .join("");
}

function renderActivity(items: ActivityItem[]) {
  if (!activityListEl) return;
  if (!items.length) {
    renderEmpty(
      activityListEl,
      "还没有历史记录。完成一次上传、下载或页面访问后，这里会出现时间线。"
    );
    return;
  }

  activityListEl.innerHTML = items
    .map((item) => {
      const fileText =
        item.files.length > 0
          ? item.files.slice(0, 3).join("、")
          : "无文件详情";
      return `
        <article class="timeline-item">
          <div class="timeline-dot ${item.direction}"></div>
          <div class="timeline-body">
            <div class="timeline-top">
              <p class="item-title">${item.action}</p>
              <span class="item-meta">${item.timestamp}</span>
            </div>
            <p class="item-meta">${item.deviceLabel} · ${item.ip}</p>
            <p class="item-note">${item.note || fileText}</p>
          </div>
        </article>
      `;
    })
    .join("");
}

async function loadDashboard() {
  if (!currentStatus?.serverStarted) {
    return;
  }

  try {
    const response = await fetch(`${currentStatus.localApiUrl}/api/dashboard`);
    const dashboard = (await response.json()) as Dashboard;
    renderSharedFiles(dashboard.sharedFiles);
    renderDevices(dashboard.recentDevices);
    renderActivity(dashboard.recentActivity);
  } catch (error) {
    renderEmpty(sharedFilesListEl, "共享列表读取失败。");
    renderEmpty(devicesListEl, "最近设备读取失败。");
    renderEmpty(activityListEl, `最近活动读取失败：${String(error)}`);
  }
}

function startDashboardPolling() {
  if (dashboardTimer !== null) {
    window.clearInterval(dashboardTimer);
  }

  void loadDashboard();
  dashboardTimer = window.setInterval(() => {
    void loadDashboard();
  }, 10000);
}

async function uploadDesktopFiles(files: FileList | null) {
  if (!files?.length || !currentStatus) {
    return;
  }

  const formData = new FormData();
  for (const file of Array.from(files)) {
    formData.append("files", file);
  }

  if (shareProgressWrap) shareProgressWrap.style.display = "block";
  if (shareProgressLabel) {
    shareProgressLabel.textContent = `正在加入 ${files.length} 个共享文件`;
  }
  if (shareProgressText) shareProgressText.textContent = "0%";
  if (shareProgressBar) shareProgressBar.style.width = "0%";

  const xhr = new XMLHttpRequest();
  xhr.open("POST", `${currentStatus.localApiUrl}/api/share`);

  xhr.upload.onprogress = (event) => {
    if (!event.lengthComputable) return;
    const percent = Math.round((event.loaded / event.total) * 100);
    if (shareProgressText) shareProgressText.textContent = `${percent}%`;
    if (shareProgressBar) shareProgressBar.style.width = `${percent}%`;
  };

  xhr.onload = async () => {
    try {
      const data = JSON.parse(xhr.responseText);
      if (xhr.status === 200) {
        if (shareProgressText) shareProgressText.textContent = "100%";
        if (shareProgressBar) shareProgressBar.style.width = "100%";
        setHint(
          `已把 ${data.savedCount} 个文件放进共享文件夹，手机页面现在可以下载了。`
        );
        await loadDashboard();
      } else {
        setHint(data.detail ?? "共享文件失败，请稍后重试。");
      }
    } catch {
      setHint("共享文件完成，但返回结果解析失败。");
    }
  };

  xhr.onerror = () => {
    setHint("共享文件失败，请检查本地服务是否仍在运行。");
  };

  xhr.send(formData);
  if (shareFilesInput) shareFilesInput.value = "";
}

async function loadStatus() {
  try {
    const status = await invoke<AppStatus>("get_app_status");
    currentStatus = status;

    if (uploadUrlEl) uploadUrlEl.textContent = status.uploadUrl;
    if (qrFrameEl) qrFrameEl.innerHTML = status.qrSvg || "二维码生成失败";

    if (status.serverStarted) {
      statusDotEl?.classList.remove("offline");
      statusDotEl?.classList.add("online");
      if (statusTextEl) statusTextEl.textContent = "互传服务已启动";
      setHint("手机和电脑连到同一 Wi-Fi 后，扫码或输入上面的地址即可开始互传。");
      startDashboardPolling();
    } else {
      statusDotEl?.classList.remove("online");
      statusDotEl?.classList.add("offline");
      if (statusTextEl) statusTextEl.textContent = "互传服务启动失败";
      setHint(status.serverError ?? "请检查 PhoneToPC/server.py 和 Python 环境。");
    }

    copyButton?.addEventListener("click", () => void copyText(status.uploadUrl), {
      once: true,
    });
  } catch (error) {
    statusDotEl?.classList.add("offline");
    if (statusTextEl) statusTextEl.textContent = "桌面端状态读取失败";
    setHint(String(error));
  }
}

window.addEventListener("DOMContentLoaded", () => {
  openReceiveButton?.addEventListener("click", () =>
    void openFolder("open_receive_folder")
  );
  openShareButton?.addEventListener("click", () =>
    void openFolder("open_share_folder")
  );
  pickShareFilesButton?.addEventListener("click", () => shareFilesInput?.click());
  shareFilesInput?.addEventListener("change", () =>
    void uploadDesktopFiles(shareFilesInput.files)
  );
  refreshDashboardButton?.addEventListener("click", () => void loadDashboard());
  clearActivityButton?.addEventListener("click", () => void clearActivityHistory());

  void loadStatus();
});
