use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    time::Duration,
};
use tokio::time::timeout;

pub const REPO_SLUG: &str = "developsfrosty-byte/ZeroScript-Free";
pub const CURRENT_VERSION: &str = env!("CARGO_PKG_VERSION");

fn parse_semver(raw: &str) -> (u64, u64, u64) {
    let cleaned = raw.trim().trim_start_matches('v').trim_start_matches('V');
    let core = cleaned.split('-').next().unwrap_or(cleaned);
    let mut parts = core.split('.').map(|p| p.parse::<u64>().unwrap_or(0));
    (
        parts.next().unwrap_or(0),
        parts.next().unwrap_or(0),
        parts.next().unwrap_or(0),
    )
}

pub fn is_newer(latest: &str, current: &str) -> bool {
    parse_semver(latest) > parse_semver(current)
}

async fn curl_get_json(url: &str) -> Result<Value, String> {
    let mut cmd = tokio::process::Command::new("curl");
    cmd.args([
        "-fsSL",
        "--max-time",
        "15",
        "-H",
        "Accept: application/vnd.github+json",
        "-H",
        "User-Agent: ZeroScript-Updater/2.0",
        url,
    ]);
    #[cfg(windows)]
    cmd.creation_flags(0x08000000);
    let output = timeout(Duration::from_secs(20), cmd.output())
        .await
        .map_err(|_| "Update check timed out".to_string())?
        .map_err(|e| format!("Failed to run curl: {e}"))?;
    if !output.status.success() {
        return Err("No GitHub release found or network unavailable".to_string());
    }
    serde_json::from_slice(&output.stdout).map_err(|e| format!("Invalid release JSON: {e}"))
}

async fn curl_download(url: &str, dest: &Path) -> Result<(), String> {
    if let Some(parent) = dest.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let mut cmd = tokio::process::Command::new("curl");
    cmd.args([
        "-fsSL",
        "--max-time",
        "180",
        "-H",
        "User-Agent: ZeroScript-Updater/2.0",
        "-o",
        &dest.to_string_lossy(),
        url,
    ]);
    #[cfg(windows)]
    cmd.creation_flags(0x08000000);
    let output = timeout(Duration::from_secs(190), cmd.output())
        .await
        .map_err(|_| "Update download timed out".to_string())?
        .map_err(|e| format!("Download failed: {e}"))?;
    if !output.status.success() {
        return Err("Could not download release package".to_string());
    }
    Ok(())
}

pub async fn check_latest() -> Value {
    let url = format!("https://api.github.com/repos/{REPO_SLUG}/releases/latest");
    match curl_get_json(&url).await {
        Ok(rel) => {
            let tag = rel["tag_name"].as_str().unwrap_or("").to_string();
            let name = rel["name"].as_str().unwrap_or(&tag).to_string();
            let notes = rel["body"].as_str().unwrap_or("").chars().take(1200).collect::<String>();
            let html_url = rel["html_url"]
                .as_str()
                .unwrap_or("https://github.com/developsfrosty-byte/ZeroScript-Free/releases")
                .to_string();

            let assets = rel["assets"].as_array().cloned().unwrap_or_default();
            let mut download_url = String::new();
            let mut asset_name = String::new();

            // Prefer full Windows update zip, then any Windows/ZeroScript zip, then ZeroScript.exe.
            for pass in 0..3 {
                for a in &assets {
                    let aname = a["name"].as_str().unwrap_or("");
                    let lower = aname.to_ascii_lowercase();
                    let aurl = a["browser_download_url"].as_str().unwrap_or("");
                    if aurl.is_empty() {
                        continue;
                    }
                    let matched = match pass {
                        0 => lower == "zeroscript-windows-update.zip",
                        1 => lower.ends_with(".zip") && (lower.contains("windows") || lower.contains("zeroscript")),
                        _ => lower == "zeroscript.exe",
                    };
                    if matched {
                        download_url = aurl.to_string();
                        asset_name = aname.to_string();
                        break;
                    }
                }
                if !download_url.is_empty() {
                    break;
                }
            }

            if download_url.is_empty() {
                if let Some(zb) = rel["zipball_url"].as_str() {
                    download_url = zb.to_string();
                    asset_name = "ZeroScript-Update.zip".to_string();
                }
            }

            let available = !tag.is_empty() && is_newer(&tag, CURRENT_VERSION);
            json!({
                "ok": true,
                "currentVersion": CURRENT_VERSION,
                "latestVersion": tag,
                "updateAvailable": available,
                "releaseName": name,
                "notes": notes,
                "downloadUrl": download_url,
                "assetName": asset_name,
                "htmlUrl": html_url,
            })
        }
        Err(err) => json!({
            "ok": false,
            "currentVersion": CURRENT_VERSION,
            "updateAvailable": false,
            "error": err,
        }),
    }
}

pub async fn download_and_stage(root: &Path, url: &str, asset_name: &str) -> Result<PathBuf, String> {
    if !url.starts_with("https://") {
        return Err("Update URL must use HTTPS".to_string());
    }
    let tmp_dir = root.join(".update_tmp");
    let _ = fs::remove_dir_all(&tmp_dir);
    fs::create_dir_all(&tmp_dir).map_err(|e| e.to_string())?;
    let safe_name = if asset_name.ends_with(".exe") {
        "ZeroScript.exe"
    } else {
        "update.zip"
    };
    let dest = tmp_dir.join(safe_name);
    curl_download(url, &dest).await?;
    Ok(dest)
}

#[cfg(windows)]
pub fn launch_windows_swap(root: &Path, staged: &Path) -> Result<(), String> {
    let tmp_dir = root.join(".update_tmp");
    let ps_path = tmp_dir.join("apply_update.ps1");
    let root_str = root.to_string_lossy().replace('\'', "''");
    let staged_str = staged.to_string_lossy().replace('\'', "''");
    let is_exe = staged
        .extension()
        .and_then(|e| e.to_str())
        .map(|e| e.eq_ignore_ascii_case("exe"))
        .unwrap_or(false);

    let script = if is_exe {
        format!(
            r#"$ErrorActionPreference = 'SilentlyContinue'
Start-Sleep -Milliseconds 1500
$root = '{root_str}'
$src = '{staged_str}'
Copy-Item -Path $src -Destination (Join-Path $root 'ZeroScript.exe') -Force
Start-Process -FilePath (Join-Path $root 'ZeroScript.exe') -WorkingDirectory $root
Start-Sleep -Milliseconds 800
Remove-Item -Path (Join-Path $root '.update_tmp') -Recurse -Force
"#
        )
    } else {
        format!(
            r#"$ErrorActionPreference = 'SilentlyContinue'
Start-Sleep -Milliseconds 1500
$root = '{root_str}'
$zip = '{staged_str}'
$unpacked = Join-Path $root '.update_tmp\unpacked'
Expand-Archive -Path $zip -DestinationPath $unpacked -Force
$sourceRoot = $unpacked
$dirs = Get-ChildItem -Path $unpacked -Directory
$files = Get-ChildItem -Path $unpacked -File
if ($dirs.Count -eq 1 -and $files.Count -eq 0) {{
  $sourceRoot = $dirs[0].FullName
}}
foreach ($f in @('ZeroScript.exe', 'app.py', 'bridge.py', 'skills_manager.py', 'macos_extras.py')) {{
  $cand = Join-Path $sourceRoot $f
  if (Test-Path $cand) {{ Copy-Item -Path $cand -Destination (Join-Path $root $f) -Force }}
}}
foreach ($d in @('app_ui', 'skills', 'zeroscript-extension', 'luau_modules', 'intelligence_data')) {{
  $cand = Join-Path $sourceRoot $d
  if (Test-Path $cand) {{ Copy-Item -Path $cand -Destination $root -Recurse -Force }}
}}
$exe = Join-Path $root 'ZeroScript.exe'
if (Test-Path $exe) {{
  Start-Process -FilePath $exe -WorkingDirectory $root
}}
Start-Sleep -Milliseconds 800
Remove-Item -Path (Join-Path $root '.update_tmp') -Recurse -Force
"#
        )
    };

    fs::write(&ps_path, script).map_err(|e| e.to_string())?;
    let mut cmd = std::process::Command::new("powershell");
    cmd.args([
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-WindowStyle",
        "Hidden",
        "-File",
        &ps_path.to_string_lossy(),
    ]);
    use std::os::windows::process::CommandExt;
    cmd.creation_flags(0x08000000);
    cmd.spawn().map_err(|e| format!("Failed to launch updater: {e}"))?;
    Ok(())
}

#[cfg(not(windows))]
pub fn launch_windows_swap(_root: &Path, _staged: &Path) -> Result<(), String> {
    Err("Automatic binary swap is currently Windows-only; please download the macOS DMG from Releases.".to_string())
}

