const COMMANDS: &[&str] = &[
    "resize_island",
    "island_side",
    "drag_island",
    "reset_island_position",
    "show_workspace",
    "hide_island",
    "pick_docx",
    "pick_folder",
    "save_docx",
    "save_export",
    "show_island",
    "open_reports",
    "open_activity",
];

fn main() {
    let manifest = tauri_build::AppManifest::new().commands(COMMANDS);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(manifest))
        .expect("cannot build Paper Whip desktop resources");
}
