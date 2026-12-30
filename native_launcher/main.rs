// SPDX-License-Identifier: GPL-3.0-or-later
// ZeroScript Native Windows Launcher v3.0.0 (pure Rust stdlib — zero external crates)
#![windows_subsystem = "windows"]

use std::env;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::{exit, Command};
use std::time::Duration;

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const APP_PORT: u16 = 17614;

fn is_server_alive() -> bool {
    let addr: SocketAddr = match format!("127.0.0.1:{}", APP_PORT).parse() {
        Ok(a) => a,
        Err(_) => return false,
    };
    let mut stream = match TcpStream::connect_timeout(&addr, Duration::from_millis(450)) {
        Ok(s) => s,
        Err(_) => return false,
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(800)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(800)));
    let req = format!(
        "GET /api/status HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nConnection: close\r\n\r\n",
        APP_PORT
    );
    if stream.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut buf = [0u8; 512];
    match stream.read(&mut buf) {
        Ok(n) if n > 0 => {
            let txt = String::from_utf8_lossy(&buf[..n]);
            txt.contains("200") && txt.contains("bridge")
        }
        _ => false,
    }
}

fn send_open_window() {
    let addr: SocketAddr = match format!("127.0.0.1:{}", APP_PORT).parse() {
        Ok(a) => a,
        Err(_) => return,
    };
    if let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(500)) {
        let req = format!(
            "POST /api/window/open HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nContent-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{{}}",
            APP_PORT
        );
        let _ = stream.write_all(req.as_bytes());
    }
}

fn find_python() -> Option<String> {
    for candidate in &["pythonw.exe", "python.exe", "py.exe"] {
        if let Ok(out) = Command::new("where.exe")
            .arg(candidate)
            .creation_flags(CREATE_NO_WINDOW)
            .output()
        {
            if out.status.success() {
                let txt = String::from_utf8_lossy(&out.stdout);
                if let Some(first) = txt.lines().next() {
                    let trimmed = first.trim();
                    if !trimmed.is_empty() {
                        return Some(trimmed.to_string());
                    }
                }
            }
        }
    }
    None
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.iter().any(|a| a == "--check") {
        let _ = std::io::stdout().write_all(b"ZeroScript Native Launcher v3.0.0 OK\n");
        let _ = std::io::stdout().flush();
        exit(0);
    }

    let exe_dir = env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.to_path_buf()))
        .unwrap_or_else(|| PathBuf::from("."));

    if is_server_alive() {
        send_open_window();
        return;
    }

    let app_py = exe_dir.join("app.py");
    if !app_py.is_file() {
        return;
    }

    if let Some(py) = find_python() {
        let mut cmd = Command::new(py);
        cmd.current_dir(&exe_dir)
            .arg(&app_py)
            .creation_flags(CREATE_NO_WINDOW);
        let _ = cmd.spawn();
    }
}

