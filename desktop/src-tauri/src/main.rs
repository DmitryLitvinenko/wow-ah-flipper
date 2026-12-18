#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::process::{Child, Command};
use std::sync::Mutex;
use tauri::Manager;

struct BackendState(Mutex<Option<Child>>);

fn main() {
  tauri::Builder::default()
    .manage(BackendState(Mutex::new(None)))
    .setup(|app| {
      // Spawn local Python API server alongside the native window.
      let child = Command::new("python3")
        .args(["desktop/backend/server.py", "--port", "8741"])
        .spawn()
        .ok();
      if let Some(state) = app.try_state::<BackendState>() {
        *state.0.lock().unwrap() = child;
      }
      Ok(())
    })
    .on_window_event(|window, event| {
      if let tauri::WindowEvent::Destroyed = event {
        if let Some(state) = window.try_state::<BackendState>() {
          if let Some(mut child) = state.0.lock().unwrap().take() {
            let _ = child.kill();
          }
        }
      }
    })
    .run(tauri::generate_context!())
    .expect("error while running tauri application");
}
