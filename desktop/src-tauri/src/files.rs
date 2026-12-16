use std::{fs::OpenOptions, io::Write, path::Path};

use tauri::{AppHandle, Emitter, Manager, WebviewWindow};
use tauri_plugin_dialog::DialogExt;

#[tauri::command]
pub fn show_island(app: AppHandle) -> Result<(), String> {
    let view = app
        .get_webview_window(super::ISLAND)
        .ok_or("未找到悬浮栏")?;
    view.show().map_err(|error| error.to_string())?;
    view.emit("welcome", ()).map_err(|error| error.to_string())
}

#[tauri::command]
pub async fn pick_folder(window: WebviewWindow) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        window
            .dialog()
            .file()
            .set_parent(&window)
            .set_title("选择存放论文章节的文件夹")
            .blocking_pick_folder()
            .map(|p| {
                p.into_path()
                    .map(|path| path.to_string_lossy().into_owned())
                    .map_err(|err| err.to_string())
            })
            .transpose()
    })
    .await
    .map_err(|err| err.to_string())?
}

fn filename(name: &str, extension: &str) -> bool {
    name.len() < 512
        && !name.contains(['/', '\\', ':', '\0'])
        && Path::new(name)
            .extension()
            .is_some_and(|ext| ext.eq_ignore_ascii_case(extension))
}

#[tauri::command]
pub async fn save_docx(window: WebviewWindow, name: String) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let proposed = if filename(&name, "docx") {
            &name
        } else {
            "论文副本.docx"
        };
        window
            .dialog()
            .file()
            .set_parent(&window)
            .set_title("将历史版本另存为新文件")
            .set_file_name(proposed)
            .add_filter("Word 文档", &["docx"])
            .blocking_save_file()
            .map(|p| {
                p.into_path()
                    .map(|path| path.to_string_lossy().into_owned())
                    .map_err(|err| err.to_string())
            })
            .transpose()
    })
    .await
    .map_err(|err| err.to_string())?
}

// Exports require a native user-selected destination. The webview cannot supply a path.
#[tauri::command]
pub async fn save_export(
    window: WebviewWindow,
    name: String,
    bytes: Vec<u8>,
) -> Result<bool, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let extension = if bytes.starts_with(b"\x89PNG\r\n\x1a\n") && bytes.len() <= 8_000_000 {
            "png"
        } else if bytes.len() <= 100_000
            && serde_json::from_slice::<serde_json::Value>(&bytes).is_ok()
        {
            "json"
        } else {
            return Err("导出内容格式不正确".into());
        };
        if !filename(&name, extension) {
            return Err("导出文件名无效".into());
        }
        let Some(path) = window
            .dialog()
            .file()
            .set_parent(&window)
            .set_title("另存为新文件")
            .set_file_name(&name)
            .add_filter(extension, &[extension])
            .blocking_save_file()
        else {
            return Ok(false);
        };
        let path = path.into_path().map_err(|err| err.to_string())?;
        if !path
            .extension()
            .is_some_and(|ext| ext.eq_ignore_ascii_case(extension))
        {
            return Err(format!("请保存为 .{extension} 文件"));
        }
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)
            .map_err(|_| "请使用新文件名，并确认目录可写。")?;
        if file.write_all(&bytes).is_err() {
            drop(file);
            let _ = std::fs::remove_file(path);
            return Err("保存失败，请检查剩余磁盘空间。".into());
        }
        Ok(true)
    })
    .await
    .map_err(|err| err.to_string())?
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn export_names_are_leaf_names_only() {
        assert!(filename("写作战报.PNG", "png"));
        assert!(!filename("a.png.exe", "png"));
        assert!(!filename("..\\a.png", "png"));
        assert!(!filename("a:stream.png", "png"));
    }
}
