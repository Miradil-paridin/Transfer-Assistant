use local_ip_address::local_ip;
use qrcode::{render::svg, QrCode};
use serde::Serialize;
use std::{
    fs,
    io::{Read, Write},
    net::{SocketAddr, TcpListener, TcpStream},
    path::PathBuf,
    process::Command,
    sync::Mutex,
    thread,
    time::Duration,
};
use tauri::Manager;

const BASE_FOLDER_NAME: &str = "PhoneDrop";
const RECEIVE_FOLDER_NAME: &str = "received";
const SHARE_FOLDER_NAME: &str = "shared";
const PORT_RANGE: std::ops::RangeInclusive<u16> = 8000..=8010;

#[derive(Default)]
struct AppState {
    server_started: Mutex<bool>,
    server_error: Mutex<Option<String>>,
    server_port: Mutex<u16>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct AppStatus {
    ip: String,
    upload_url: String,
    local_api_url: String,
    receive_folder: String,
    share_folder: String,
    server_started: bool,
    server_error: Option<String>,
    qr_svg: String,
}

fn local_ip_string() -> String {
    local_ip()
        .map(|ip| ip.to_string())
        .unwrap_or_else(|_| "127.0.0.1".to_string())
}

fn project_root_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .canonicalize()
        .unwrap_or_else(|_| PathBuf::from("."))
}

fn base_data_dir() -> PathBuf {
    dirs::home_dir()
        .unwrap_or_else(project_root_dir)
        .join(BASE_FOLDER_NAME)
}

fn receive_folder_dir() -> PathBuf {
    base_data_dir().join(RECEIVE_FOLDER_NAME)
}

fn share_folder_dir() -> PathBuf {
    base_data_dir().join(SHARE_FOLDER_NAME)
}

fn ensure_data_dirs() -> Result<(), String> {
    fs::create_dir_all(receive_folder_dir()).map_err(|err| format!("创建接收目录失败: {err}"))?;
    fs::create_dir_all(share_folder_dir()).map_err(|err| format!("创建共享目录失败: {err}"))?;
    Ok(())
}

fn python_service_dir() -> PathBuf {
    project_root_dir().join("PhoneToPC")
}

fn python_executable() -> PathBuf {
    let venv_python = python_service_dir().join(".venv").join("Scripts").join("python.exe");
    if venv_python.exists() {
        venv_python
    } else {
        PathBuf::from("python")
    }
}

fn health_check(port: u16) -> bool {
    let addr: SocketAddr = format!("127.0.0.1:{port}").parse().unwrap();
    let mut stream = match TcpStream::connect_timeout(&addr, Duration::from_millis(300)) {
        Ok(stream) => stream,
        Err(_) => return false,
    };

    let _ = stream.set_read_timeout(Some(Duration::from_millis(500)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(500)));

    if stream
        .write_all(b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        .is_err()
    {
        return false;
    }

    let mut response = String::new();
    if stream.read_to_string(&mut response).is_err() {
        return false;
    }

    response.starts_with("HTTP/1.1 200") || response.starts_with("HTTP/1.0 200")
}

fn port_available(port: u16) -> bool {
    TcpListener::bind(("127.0.0.1", port)).is_ok()
}

fn generate_qr_svg(content: &str) -> String {
    match QrCode::new(content.as_bytes()) {
        Ok(code) => code
            .render::<svg::Color<'_>>()
            .min_dimensions(220, 220)
            .dark_color(svg::Color("#0f172a"))
            .light_color(svg::Color("#f8fafc"))
            .build(),
        Err(_) => String::new(),
    }
}

fn existing_service_port() -> Option<u16> {
    PORT_RANGE.clone().find(|port| health_check(*port))
}

fn available_port() -> Option<u16> {
    PORT_RANGE.clone().find(|port| port_available(*port))
}

fn launch_python_server() -> Result<u16, String> {
    ensure_data_dirs()?;

    if let Some(port) = existing_service_port() {
        return Ok(port);
    }

    let launch_port = available_port()
        .ok_or("8000 到 8010 端口都不可用，无法启动传输服务".to_string())?;

    let service_dir = python_service_dir();
    let script_path = service_dir.join("server.py");

    if !script_path.exists() {
        return Err(format!(
            "没有找到 Python 服务脚本: {}",
            script_path.display()
        ));
    }

    Command::new(python_executable())
        .arg("server.py")
        .current_dir(service_dir)
        .env("TRANSFER_ASSISTANT_PORT", launch_port.to_string())
        .spawn()
        .map_err(|err| format!("启动 Python 服务失败: {err}"))?;

    for _ in 0..25 {
        if health_check(launch_port) {
            return Ok(launch_port);
        }
        thread::sleep(Duration::from_millis(200));
    }

    Err(format!(
        "Python 服务启动后没有在 {launch_port} 端口通过健康检查"
    ))
}

fn open_in_explorer(path: PathBuf, create_first: bool) -> Result<(), String> {
    if create_first {
        fs::create_dir_all(&path).map_err(|err| format!("创建目录失败: {err}"))?;
    }

    Command::new("explorer")
        .arg(path)
        .spawn()
        .map(|_| ())
        .map_err(|err| format!("打开目录失败: {err}"))
}

#[tauri::command]
fn get_app_status(state: tauri::State<'_, AppState>) -> AppStatus {
    let ip = local_ip_string();
    let port = *state.server_port.lock().unwrap();
    let upload_url = format!("http://{ip}:{port}");
    let server_started = *state.server_started.lock().unwrap();
    let server_error = state.server_error.lock().unwrap().clone();

    AppStatus {
        ip,
        upload_url: upload_url.clone(),
        local_api_url: format!("http://127.0.0.1:{port}"),
        receive_folder: receive_folder_dir().display().to_string(),
        share_folder: share_folder_dir().display().to_string(),
        server_started,
        server_error,
        qr_svg: generate_qr_svg(&upload_url),
    }
}

#[tauri::command]
fn open_receive_folder() -> Result<(), String> {
    open_in_explorer(receive_folder_dir(), true)
}

#[tauri::command]
fn open_share_folder() -> Result<(), String> {
    open_in_explorer(share_folder_dir(), true)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .manage(AppState::default())
        .plugin(tauri_plugin_opener::init())
        .setup(|app| {
            let state = app.state::<AppState>();
            let server_launch = launch_python_server();

            {
                let mut started = state.server_started.lock().unwrap();
                *started = server_launch.is_ok();
            }
            {
                let mut error = state.server_error.lock().unwrap();
                *error = server_launch.as_ref().err().cloned();
            }
            {
                let mut port = state.server_port.lock().unwrap();
                *port = server_launch.unwrap_or(8000);
            }

            let window = app
                .get_webview_window("main")
                .ok_or("主窗口 main 没有创建出来")?;

            let ip = local_ip_string();
            window.set_title(&format!("Transfer Assistant - {ip}"))?;
            let _ = window.show();
            let _ = window.set_focus();

            let mut tray = tauri::tray::TrayIconBuilder::new();
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }

            tray.tooltip("Transfer Assistant - 点击显示窗口")
                .on_tray_icon_event(|tray, event| {
                    if let tauri::tray::TrayIconEvent::Click { .. } = event {
                        if let Some(window) = tray.app_handle().get_webview_window("main") {
                            let _ = window.show();
                            let _ = window.unminimize();
                            let _ = window.set_focus();
                        }
                    }
                })
                .build(app)?;

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_app_status,
            open_receive_folder,
            open_share_folder
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
