#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{env, net::IpAddr, path::PathBuf, process::Command};

use tauri::{
    ipc::CapabilityBuilder,
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    webview::NewWindowResponse,
    window::Color,
    AppHandle, Manager, State, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent,
};
use tauri_plugin_dialog::DialogExt;

mod files;
mod placement;
use placement::{IslandPlacement, IslandSide};

const ISLAND: &str = "island";
const WORKSPACE: &str = "workspace";

struct DesktopPaths {
    reports: PathBuf,
}

#[tauri::command]
fn resize_island(
    window: WebviewWindow,
    placement: State<'_, IslandPlacement>,
    width: f64,
    height: f64,
) -> Result<(), String> {
    placement.resize(&window, width, height)
}

#[tauri::command]
fn island_side(placement: State<'_, IslandPlacement>) -> Option<IslandSide> {
    placement.side()
}

#[tauri::command]
fn drag_island(window: WebviewWindow, placement: State<'_, IslandPlacement>) -> Result<(), String> {
    if window.label() != ISLAND {
        return Err("只能拖动悬浮栏".into());
    }
    placement.drag(&window)
}

#[tauri::command]
fn reset_island_position(
    window: WebviewWindow,
    placement: State<'_, IslandPlacement>,
) -> Result<(), String> {
    placement.reset(&window)
}

#[tauri::command]
fn hide_island(window: WebviewWindow) -> Result<(), String> {
    window.hide().map_err(|error| error.to_string())
}

#[tauri::command]
fn show_workspace(app: AppHandle) -> Result<(), String> {
    let window = app
        .get_webview_window(WORKSPACE)
        .ok_or_else(|| "无法打开规划台".to_string())?;
    window.unminimize().map_err(|error| error.to_string())?;
    window.show().map_err(|error| error.to_string())?;
    window.set_focus().map_err(|error| error.to_string())
}

#[tauri::command]
async fn pick_docx(window: WebviewWindow) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let selection = window
            .dialog()
            .file()
            .set_parent(&window)
            .set_title("选择要追踪的论文")
            .add_filter("Word 文档", &["docx"])
            .blocking_pick_file();
        selection
            .map(|path| {
                let path = path.into_path().map_err(|error| error.to_string())?;
                if !path
                    .extension()
                    .and_then(|ext| ext.to_str())
                    .is_some_and(|ext| ext.eq_ignore_ascii_case("docx"))
                {
                    return Err("请选择 Word .docx 文档".to_string());
                }
                Ok(path.to_string_lossy().into_owned())
            })
            .transpose()
    })
    .await
    .map_err(|error| error.to_string())?
}

#[tauri::command]
fn open_reports(paths: State<'_, DesktopPaths>) -> Result<(), String> {
    if !paths.reports.is_dir() {
        return Err("日报目录还没有建立".into());
    }
    Command::new("explorer.exe")
        .arg(&paths.reports)
        .spawn()
        .map(|_| ())
        .map_err(|error| error.to_string())
}

fn local_url(value: &str) -> Result<Url, String> {
    let url = Url::parse(value).map_err(|_| "无效的 ActivityWatch 地址".to_string())?;
    let host = url.host_str().unwrap_or_default();
    let loopback = host == "localhost"
        || host
            .trim_matches(['[', ']'])
            .parse::<IpAddr>()
            .is_ok_and(|address| address.is_loopback());
    if !matches!(url.scheme(), "http" | "https")
        || !loopback
        || !url.username().is_empty()
        || url.password().is_some()
    {
        return Err("ActivityWatch 地址须指向本机".into());
    }
    Ok(url)
}

#[tauri::command]
fn open_activity(url: String) -> Result<(), String> {
    let url = local_url(&url)?;
    Command::new("explorer.exe")
        .arg(url.as_str())
        .spawn()
        .map(|_| ())
        .map_err(|error| error.to_string())
}

fn desktop_window<'a>(
    app: &'a AppHandle,
    origin: &Url,
    route: &'static str,
) -> WebviewWindowBuilder<'a, tauri::Wry, AppHandle> {
    let url = origin.join(route).expect("static desktop route");
    let document_origin = url.origin();
    WebviewWindowBuilder::new(app, route, WebviewUrl::External(url))
        .on_navigation(move |target| {
            target.origin() == document_origin && target.path().strip_prefix('/') == Some(route)
        })
        .on_new_window(|_, _| NewWindowResponse::Deny)
        .on_download(|_, _| false)
}

fn install_tray(app: &tauri::App) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "打开规划台", true, None::<&str>)?;
    let island = MenuItem::with_id(app, "island", "显示悬浮看板", true, None::<&str>)?;
    let reset = MenuItem::with_id(app, "reset-island", "重置悬浮栏位置", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "退出 Paper Whip", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &island, &reset, &quit])?;
    let mut tray = TrayIconBuilder::with_id("paper-whip")
        .tooltip("Paper Whip 论文小皮鞭")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "open" => {
                let _ = show_workspace(app.clone());
            }
            "island" => {
                if let Some(window) = app.get_webview_window(ISLAND) {
                    let _ = app.state::<IslandPlacement>().apply(&window);
                    let _ = window.show();
                }
            }
            "reset-island" => {
                if let Some(window) = app.get_webview_window(ISLAND) {
                    let _ = app.state::<IslandPlacement>().reset(&window);
                    let _ = window.show();
                }
            }
            "quit" => {
                app.state::<IslandPlacement>().flush();
                app.exit(0);
            }
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if matches!(
                event,
                TrayIconEvent::Click {
                    button: MouseButton::Left,
                    button_state: MouseButtonState::Up,
                    ..
                }
            ) {
                let _ = show_workspace(tray.app_handle().clone());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.build(app)?;
    Ok(())
}

fn main() {
    let port = env::var("PAPER_WHIP_WEB_PORT")
        .ok()
        .and_then(|value| value.parse::<u16>().ok())
        .filter(|port| *port != 0)
        .unwrap_or(8765);
    let origin = Url::parse(&format!("http://127.0.0.1:{port}/")).expect("loopback URL");
    let reports = env::var_os("PAPER_WHIP_REPORTS_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("reports"));

    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            let _ = show_workspace(app.clone());
        }))
        .plugin(tauri_plugin_dialog::init())
        .manage(DesktopPaths { reports })
        .setup(move |app| {
            let position_path = app
                .path()
                .app_local_data_dir()?
                .join("island-position.json");
            app.manage(IslandPlacement::new(position_path));
            // WebView2 IPC provides the origin without the document path.
            let local_backend = format!("{}/*", origin.origin().ascii_serialization());
            app.add_capability(
                CapabilityBuilder::new("island-local-backend")
                    .local(false)
                    .remote(local_backend.clone())
                    .window(ISLAND)
                    .permission("allow-resize-island")
                    .permission("allow-island-side")
                    .permission("core:event:allow-listen")
                    .permission("core:event:allow-unlisten")
                    .permission("allow-drag-island")
                    .permission("allow-reset-island-position")
                    .permission("allow-show-workspace")
                    .permission("allow-hide-island"),
            )?;
            app.add_capability(
                CapabilityBuilder::new("workspace-local-backend")
                    .local(false)
                    .remote(local_backend)
                    .window(WORKSPACE)
                    .permission("allow-pick-docx")
                    .permission("allow-pick-folder")
                    .permission("allow-save-docx")
                    .permission("allow-save-export")
                    .permission("allow-show-island")
                    .permission("allow-open-reports")
                    .permission("allow-open-activity"),
            )?;
            desktop_window(app.handle(), &origin, WORKSPACE)
                .title("Paper Whip 论文小皮鞭")
                .inner_size(1150.0, 790.0)
                .min_inner_size(780.0, 570.0)
                .prevent_overflow()
                .center()
                .visible(false)
                .build()?;
            let island = desktop_window(app.handle(), &origin, ISLAND)
                .title("论文小皮鞭 · 写作悬浮看板")
                .inner_size(placement::COLLAPSED_WIDTH, placement::COLLAPSED_HEIGHT)
                .visible(false)
                .transparent(true)
                .background_color(Color(0, 0, 0, 0))
                .decorations(false)
                .shadow(false)
                .resizable(false)
                .skip_taskbar(true)
                .always_on_top(true)
                .focused(false)
                .build()?;
            app.state::<IslandPlacement>()
                .apply(&island)
                .map_err(std::io::Error::other)?;
            install_tray(app)?;
            island.show()?;
            if env::var_os("PAPER_WHIP_SHOW_WORKSPACE").is_some() {
                show_workspace(app.handle().clone()).map_err(std::io::Error::other)?;
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
            if window.label() == ISLAND {
                if let (WindowEvent::Moved(position), Some(view)) =
                    (event, window.get_webview_window(ISLAND))
                {
                    window.state::<IslandPlacement>().moved(&view, *position);
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            resize_island,
            island_side,
            drag_island,
            reset_island_position,
            show_workspace,
            hide_island,
            pick_docx,
            files::pick_folder,
            files::save_docx,
            files::save_export,
            files::show_island,
            open_reports,
            open_activity
        ])
        .run(tauri::generate_context!())
        .expect("could not start Paper Whip desktop");
}

#[cfg(test)]
mod tests {
    use super::local_url;

    #[test]
    fn activity_links_stay_on_loopback() {
        assert!(local_url("http://127.0.0.1:15600/#/timeline").is_ok());
        assert!(local_url("http://[::1]:5600/").is_ok());
        assert!(local_url("http://localhost:5600/").is_ok());
        assert!(local_url("https://example.com/").is_err());
        assert!(local_url("http://user@127.0.0.1/").is_err());
        assert!(local_url("file:///C:/").is_err());
    }
}
