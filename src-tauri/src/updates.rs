//! Finds newer versions and installs them, only when the student asks for it.
//!
//! Release builds get a public key and an address in `plugins.updater`, from
//! scripts/updates.py. Builds without them, such as a developer's, have no updates.

use std::time::Duration;

use tauri::{ipc::Channel, AppHandle, Config, Manager};
use tauri_plugin_updater::{Error, Update, UpdaterExt};

pub fn enabled(config: &Config) -> bool {
    let updater = config.plugins.0.get("updater");
    updater
        .and_then(|updater| updater["pubkey"].as_str())
        .is_some_and(|key| !key.is_empty())
}

async fn find(app: &AppHandle) -> Result<Option<Update>, Error> {
    if !enabled(app.config()) {
        return Err(Error::EmptyEndpoints);
    }
    let handle = app.clone();
    app.updater_builder()
        .timeout(Duration::from_secs(20)) // for finding a version, not for downloading it
        .configure_client(|client| client.read_timeout(Duration::from_secs(60)))
        // Windows can't replace files in use, and the installer ends the app without
        // the usual exit event.
        .on_before_exit(move || {
            crate::stop_backend(&handle);
            handle.cleanup_before_exit();
        })
        .build()?
        .check()
        .await
}

/// The newest version, if it is newer than this one.
#[tauri::command]
pub async fn check_for_update(app: AppHandle) -> Result<Option<String>, String> {
    let update = find(&app).await.map_err(|e| e.to_string())?;
    Ok(update.map(|u| u.version))
}

/// Downloads the newest version, checks its signature, installs it and restarts the app.
/// Reports the percentage downloaded.
#[tauri::command]
pub async fn install_update(app: AppHandle, on_progress: Channel<u64>) -> Result<(), String> {
    let update = find(&app)
        .await
        .map_err(|e| e.to_string())?
        .ok_or("There is no newer version.")?;
    let (mut received, mut shown) = (0, 0);
    let package = update
        .download(
            |chunk, total| {
                received += chunk as u64;
                let percent = total.map_or(0, |total| received * 100 / total.max(1));
                if percent != shown {
                    shown = percent;
                    let _ = on_progress.send(percent);
                }
            },
            || {},
        )
        .await
        .map_err(|e| e.to_string())?;
    update.install(package).map_err(|e| e.to_string())?;
    app.restart()
}
