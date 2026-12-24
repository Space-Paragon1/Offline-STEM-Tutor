//! The desktop shell: starts the bundled Python backend, opens the window, and stops the
//! backend again when the app closes.

mod updates;

use std::{
    error::Error,
    fs::{self, File},
    net::TcpListener,
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::Mutex,
    thread,
    time::{Duration, Instant},
};

use tauri::{ipc::Channel, App, AppHandle, Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

struct Backend(Mutex<Option<Child>>);

/// Keep in step with `python_path` in scripts/bundle_backend.py.
fn python(home: &Path) -> PathBuf {
    if cfg!(windows) {
        home.join("python.exe")
    } else {
        home.join("bin").join("python3.12")
    }
}

/// Windows may give paths as `\\?\C:\...`, which Python doesn't fully support.
fn plain(path: PathBuf) -> PathBuf {
    match path.to_str().and_then(|p| p.strip_prefix(r"\\?\")) {
        Some(rest) if !rest.starts_with("UNC") => PathBuf::from(rest),
        _ => path,
    }
}

/// A free port, so the app works while something else, or a second copy, uses 8123.
/// STEM_TUTOR_DESKTOP_PORT fixes it for tests.
fn choose_port() -> Result<u16, Box<dyn Error>> {
    if let Ok(port) = std::env::var("STEM_TUTOR_DESKTOP_PORT") {
        return Ok(port.parse()?);
    }
    Ok(TcpListener::bind(("127.0.0.1", 0))?.local_addr()?.port())
}

/// Starts the backend and returns its address.
fn start_backend(app: &App, home: &Path) -> Result<String, Box<dyn Error>> {
    let port = choose_port()?;
    let logs = app.path().app_log_dir()?;
    fs::create_dir_all(&logs)?;
    let log = File::create(logs.join("backend.log"))?;

    let mut command = Command::new(python(home));
    command
        // -I: ignore the user's own Python settings and packages. -B: write nothing here.
        .args(["-I", "-B", "-X", "utf8", "-m", "stem_tutor.cli", "serve"])
        .args(["--host", "127.0.0.1", "--port", &port.to_string()])
        .arg("--exit-with-parent")
        .current_dir(home)
        // The backend stops when this pipe closes, which happens even if the app crashes.
        .stdin(Stdio::piped())
        .stdout(log.try_clone()?)
        .stderr(log);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    let child = command.spawn()?;
    app.manage(Backend(Mutex::new(Some(child))));
    Ok(format!("http://127.0.0.1:{port}"))
}

fn stop_backend(app: &AppHandle) {
    let Some(state) = app.try_state::<Backend>() else {
        return;
    };
    let child = state.0.lock().ok().and_then(|mut backend| backend.take());
    let Some(mut child) = child else {
        return;
    };
    drop(child.stdin.take()); // asks it to stop
    let deadline = Instant::now() + Duration::from_secs(4);
    while Instant::now() < deadline {
        if matches!(child.try_wait(), Ok(Some(_))) {
            return;
        }
        thread::sleep(Duration::from_millis(50));
    }
    let _ = child.kill();
    let _ = child.wait();
}

fn setup(app: &mut App) -> Result<(), Box<dyn Error>> {
    let home = plain(app.path().resource_dir()?).join("backend");
    let mut window = WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
        .title("Offline STEM Tutor")
        .inner_size(1100.0, 760.0)
        .min_inner_size(360.0, 480.0);
    if python(&home).is_file() {
        let url = start_backend(app, &home)?;
        window = window.initialization_script(format!("window.__STEM_TUTOR_API__ = {url:?};"));
    } else {
        // `npm run tauri dev`: use the backend from `make serve`, on its usual port.
        eprintln!("No bundled backend; expecting one on http://127.0.0.1:8123");
    }
    if updates::enabled(app.config()) {
        app.handle()
            .plugin(tauri_plugin_updater::Builder::new().build())?;
        window = window.initialization_script("window.__STEM_TUTOR_UPDATES__ = true;");
        // For scripts/smoke_update.py, which can't click.
        if std::env::var_os("STEM_TUTOR_DESKTOP_UPDATE").is_some() {
            let handle = app.handle().clone();
            let quiet = Channel::new(|_| Ok(()));
            tauri::async_runtime::spawn(async move {
                let result = updates::install_update(handle, quiet).await;
                eprintln!("Update: {result:?}");
            });
        }
    }
    window.build()?;
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![
            updates::check_for_update,
            updates::install_update
        ])
        .setup(setup)
        .build(tauri::generate_context!())
        .expect("error while starting the app")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                stop_backend(app);
            }
        });
}
