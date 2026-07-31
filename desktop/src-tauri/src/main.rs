#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    tauri::Builder::default()
        .setup(|_app| {
            spawn_backend();
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("error while running Zephyr");
}

/// Launch the FastAPI backend if it ships with a local `.venv`
/// (dev setup). If a backend is already running on the port, the
/// spawned process exits on its own ("address already in use").
fn spawn_backend() {
    let cwd = std::env::current_dir().unwrap_or_default();
    let mut root = None;
    for ancestor in cwd.ancestors() {
        if ancestor.join(".venv").join("bin").join("uvicorn").exists() {
            root = Some(ancestor.to_path_buf());
            break;
        }
    }
    let Some(root) = root else { return };

    let uvicorn = root.join(".venv").join("bin").join("uvicorn");
    let _ = std::process::Command::new(&uvicorn)
        .args(["app.main:app", "--app-dir"])
        .arg(&root)
        .args(["--host", "127.0.0.1", "--port", "8000"])
        .spawn();
}
