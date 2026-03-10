# Transfer Assistant

Transfer Assistant is a local-network file transfer desktop app built with Tauri + TypeScript + FastAPI.
It helps a phone and a computer send files to each other on the same Wi-Fi network.

---

## English

### What it does

- Send files from phone to computer through a browser page
- Send files from computer to phone by selecting files in the desktop app
- Show a QR code so the phone can open the transfer page quickly
- Keep a recent activity timeline
- Show recently discovered LAN devices
- Remove files from the shared queue from the desktop dashboard
- Clear recent activity history from the desktop dashboard
- Automatically create local receive/share folders
- Auto-fallback to another port if port `8000` is occupied

### Folder layout

The app uses this local data directory:

```text
%USERPROFILE%\PhoneDrop
```

Inside it:

```text
PhoneDrop/
  received/   # files uploaded from phone to computer
  shared/     # files selected on desktop for phone download
  activity-log.json
```

### Tech stack

- Tauri 2
- TypeScript + Vite
- Rust
- FastAPI

### Requirements

- Node.js
- Rust toolchain
- Python 3
- Windows

### Install dependencies

Frontend:

```bash
npm install
```

Python service dependencies are expected inside:

```text
PhoneToPC/.venv
```

If you need to recreate that environment manually:

```bash
cd PhoneToPC
python -m venv .venv
.venv\Scripts\pip install fastapi uvicorn python-multipart
```

### Run in development

```bash
npm run tauri dev
```

### Build

```bash
npm run build
cd src-tauri
cargo build
```

### How to use

#### Phone to computer

1. Start the desktop app.
2. Make sure the phone and computer are on the same Wi-Fi.
3. Scan the QR code, or open the URL shown in the app.
4. Choose files on the phone and upload them.
5. Files will be saved to `PhoneDrop/received`.

#### Computer to phone

1. Start the desktop app.
2. Click `选择要共享的文件` in the desktop app.
3. The selected files will be copied into `PhoneDrop/shared`.
4. On the phone page, the files will appear in the shared list.
5. Tap download on the phone.

### Validation used for this version

The current version was checked with:

```bash
npm run build
cd src-tauri && cargo check
cd src-tauri && cargo build
PhoneToPC\.venv\Scripts\python.exe -m py_compile PhoneToPC\server.py
```

Also verified:

- dashboard API
- phone upload flow
- desktop share flow
- phone download flow
- desktop app startup
- automatic port fallback to `8001` when `8000` is already occupied

### Notes

- The mobile page is browser-based. No mobile app installation is required.
- The desktop app prefers `8000`, but will move to another free port in `8000-8010` if needed.
- Recent devices are discovered from actual access and transfer activity on the LAN.

---

## 中文

### 这个项目能做什么

- 手机通过浏览器把文件传到电脑
- 电脑在桌面端直接选文件发给手机
- 用二维码快速让手机打开传输页面
- 记录最近传输历史
- 展示最近访问过的局域网设备
- 可以在桌面端直接移除共享队列中的文件
- 可以在桌面端一键清空传输历史
- 自动创建接收文件夹和共享文件夹
- 当 `8000` 端口被占用时，自动切换到其他可用端口

### 本地文件目录

程序会在下面这个目录保存数据：

```text
%USERPROFILE%\PhoneDrop
```

结构如下：

```text
PhoneDrop/
  received/   # 手机传到电脑的文件
  shared/     # 电脑选给手机下载的文件
  activity-log.json
```

### 技术栈

- Tauri 2
- TypeScript + Vite
- Rust
- FastAPI

### 运行要求

- Node.js
- Rust 工具链
- Python 3
- Windows

### 安装依赖

前端依赖：

```bash
npm install
```

Python 服务默认使用这个虚拟环境：

```text
PhoneToPC/.venv
```

如果你需要手动重建：

```bash
cd PhoneToPC
python -m venv .venv
.venv\Scripts\pip install fastapi uvicorn python-multipart
```

### 开发模式运行

```bash
npm run tauri dev
```

### 构建

```bash
npm run build
cd src-tauri
cargo build
```

### 使用方法

#### 手机发电脑

1. 启动桌面程序。
2. 确保手机和电脑连接同一个 Wi-Fi。
3. 用手机扫描二维码，或者直接打开桌面端显示的地址。
4. 在手机页面选择文件并上传。
5. 文件会保存到 `PhoneDrop/received`。

#### 电脑发手机

1. 启动桌面程序。
2. 在桌面端点击“选择要共享的文件”。
3. 选中的文件会自动复制到 `PhoneDrop/shared`。
4. 手机页面会自动显示这些文件。
5. 在手机上点击下载即可。

### 这个版本已经验证过

执行过以下检查：

```bash
npm run build
cd src-tauri && cargo check
cd src-tauri && cargo build
PhoneToPC\.venv\Scripts\python.exe -m py_compile PhoneToPC\server.py
```

另外还验证了：

- 仪表盘接口
- 手机上传到电脑
- 桌面端一键共享到手机
- 手机下载共享文件
- 桌面程序正常启动
- `8000` 被占用时自动切换到 `8001`

### 说明

- 手机端是浏览器页面，不需要单独安装 App。
- 程序默认优先使用 `8000` 端口，如果被占用，会在 `8000-8010` 中自动找可用端口。
- “最近设备”来自真实访问和传输记录，所以只有设备实际连接后才会显示。
