#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
mod audit;
mod audiolab;
mod chat;
mod discord;
mod mcp;
mod service;
mod store;
use serde_json::Value;
use std::{path::PathBuf, sync::Arc};
use tauri::Manager;

#[tauri::command]
async fn request(
    app: tauri::AppHandle,
    action: String,
    params: Option<Value>,
    state: tauri::State<'_, Arc<service::Service>>,
) -> Result<Value, String> {
    if action == "quit"
        || action == "api"
            && params
                .as_ref()
                .map(|p| p["path"] == "/api/quit")
                .unwrap_or(false)
    {
        let _ = tokio::time::timeout(std::time::Duration::from_secs(2), state.shutdown()).await;
        app.exit(0);
        return Ok(serde_json::json!({"ok":true}));
    }
    state
        .request(&action, params.unwrap_or(serde_json::json!({})))
        .await
}

fn should_minimize_to_tray() -> bool {
    let raw = std::fs::read_to_string(project_root().join("app_settings.json")).unwrap_or_default();
    serde_json::from_str::<Value>(&raw)
        .ok()
        .and_then(|v| v["minimizeToTray"].as_bool())
        .unwrap_or(true)
}

#[tauri::command]
async fn window_control(
    app: tauri::AppHandle,
    action: String,
    state: tauri::State<'_, Arc<service::Service>>,
) -> Result<Value, String> {
    let Some(w) = app.get_webview_window("main") else {
        return Err("Main window unavailable".into());
    };
    match action.as_str() {
        "minimize" => {
            w.minimize().map_err(|e| e.to_string())?;
        }
        "toggle_maximize" | "maximize" => {
            if w.is_maximized().unwrap_or(false) {
                w.unmaximize().map_err(|e| e.to_string())?;
            } else {
                w.maximize().map_err(|e| e.to_string())?;
            }
        }
        "start_drag" => {
            w.start_dragging().map_err(|e| e.to_string())?;
        }
        "hide" => {
            w.hide().map_err(|e| e.to_string())?;
        }
        "close" => {
            if should_minimize_to_tray() {
                w.hide().map_err(|e| e.to_string())?;
            } else {
                let _ = tokio::time::timeout(std::time::Duration::from_secs(2), state.shutdown()).await;
                app.exit(0);
            }
        }
        "quit" => {
            let _ = tokio::time::timeout(std::time::Duration::from_secs(2), state.shutdown()).await;
            app.exit(0);
        }
        _ => {}
    }
    Ok(serde_json::json!({
        "ok": true,
        "maximized": w.is_maximized().unwrap_or(false)
    }))
}
fn project_root() -> PathBuf {
    if let Some(root) = std::env::var_os("ZS_ROOT") {
        return PathBuf::from(root);
    }
    let exe = std::env::current_exe().unwrap_or_default();
    for base in [
        exe.parent().map(PathBuf::from).unwrap_or_default(),
        PathBuf::from(env!("CARGO_MANIFEST_DIR")),
    ] {
        for dir in base.ancestors() {
            if dir.join("config.json").is_file() {
                return dir.to_path_buf();
            }
            let res = dir.join("Resources");
            if res.join("config.json").is_file() {
                return res;
            }
        }
    }
    exe.parent()
        .unwrap_or(std::path::Path::new("."))
        .to_path_buf()
}
fn main() {
    if std::env::args().any(|arg| arg == "--bridge-only") {
        tokio::runtime::Runtime::new()
            .expect("Tokio runtime unavailable")
            .block_on(Arc::new(service::Service::new(project_root())).run());
        return;
    }
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.show();
                let _ = window.set_focus();
            }
        }))
        .setup(|app| {
            let service = Arc::new(service::Service::new(project_root()));
            app.manage(service.clone());
            tauri::async_runtime::spawn(service.run());
            let show =
                tauri::menu::MenuItem::with_id(app, "show", "Open ZeroScript", true, None::<&str>)?;
            let quit =
                tauri::menu::MenuItem::with_id(app, "quit", "Quit ZeroScript", true, None::<&str>)?;
            let menu = tauri::menu::Menu::with_items(app, &[&show, &quit])?;
            let mut tray = tauri::tray::TrayIconBuilder::new()
                .tooltip("ZeroScript — local bridge")
                .menu(&menu)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "show" => {
                        if let Some(w) = app.get_webview_window("main") {
                            let _ = w.show();
                            let _ = w.set_focus();
                        }
                    }
                    "quit" => {
                        let handle = app.clone();
                        let service = app.state::<Arc<service::Service>>().inner().clone();
                        tauri::async_runtime::spawn(async move {
                            let _ = tokio::time::timeout(
                                std::time::Duration::from_secs(2),
                                service.shutdown(),
                            )
                            .await;
                            handle.exit(0);
                        });
                    }
                    _ => {}
                });
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            tray.build(app)?;
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .invoke_handler(tauri::generate_handler![request, window_control])
        .build(tauri::generate_context!())
        .expect("ZeroScript could not start")
        .run(|app, event| {
            #[cfg(target_os = "macos")]
            if let tauri::RunEvent::Reopen {
                has_visible_windows: false,
                ..
            } = event
            {
                if let Some(w) = app.get_webview_window("main") {
                    let _ = w.show();
                    let _ = w.set_focus();
                }
            }
            let _ = (app, event);
        });
}
