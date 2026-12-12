// SPDX-License-Identifier: AGPL-3.0-only
// Adapts Fuyu's Windows centering and top work-area inset from its island geometry.
// Source and license: ../THIRD_PARTY.md.

use std::{
    fs,
    path::{Path, PathBuf},
    sync::{mpsc, Mutex},
    time::Duration,
};

use serde::{Deserialize, Serialize};
#[cfg(windows)]
use tauri::Manager;
use tauri::{window::Monitor, Emitter, PhysicalPosition, PhysicalSize, WebviewWindow};
#[cfg(windows)]
use windows_sys::Win32::UI::{
    Input::KeyboardAndMouse::{GetAsyncKeyState, VK_LBUTTON, VK_RBUTTON},
    WindowsAndMessaging::{GetSystemMetrics, SM_SWAPBUTTON},
};

pub const COLLAPSED_WIDTH: f64 = 284.0;
pub const COLLAPSED_HEIGHT: f64 = 54.0;
const DOCK_DISTANCE: f64 = 24.0;
const UNDOCK_DISTANCE: f64 = 40.0;

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum IslandSide {
    Left,
    Right,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
struct Anchor {
    monitor: Option<String>,
    monitor_origin: (i32, i32),
    x: f64,
    y: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    side: Option<IslandSide>,
}

impl Anchor {
    fn capture(
        monitor: Option<String>,
        monitor_origin: (i32, i32),
        work_origin: PhysicalPosition<i32>,
        work_size: PhysicalSize<u32>,
        point: PhysicalPosition<i32>,
        side: Option<IslandSide>,
    ) -> Self {
        Self {
            monitor,
            monitor_origin,
            x: ((f64::from(point.x) - f64::from(work_origin.x))
                / f64::from(work_size.width.max(1)))
            .clamp(0.0, 1.0),
            y: ((f64::from(point.y) - f64::from(work_origin.y))
                / f64::from(work_size.height.max(1)))
            .clamp(0.0, 1.0),
            side,
        }
    }

    fn matches(&self, monitor: &Monitor) -> bool {
        if let Some(name) = &self.monitor {
            monitor.name() == Some(name)
        } else {
            self.monitor_origin == (monitor.position().x, monitor.position().y)
        }
    }
}

fn dock_side(
    work_left: i32,
    work_width: u32,
    window_left: i32,
    window_width: u32,
    scale: f64,
    previous: Option<IslandSide>,
) -> Option<IslandSide> {
    let left_distance = i64::from(window_left) - i64::from(work_left);
    let right_distance = i64::from(work_width) - left_distance - i64::from(window_width);
    let (side, distance) = if left_distance <= right_distance {
        (IslandSide::Left, left_distance)
    } else {
        (IslandSide::Right, right_distance)
    };
    let threshold = if previous == Some(side) {
        UNDOCK_DISTANCE
    } else {
        DOCK_DISTANCE
    };
    (distance as f64 <= (threshold * scale).round()).then_some(side)
}

fn placement(
    work_origin: PhysicalPosition<i32>,
    work_size: PhysicalSize<u32>,
    scale: f64,
    (width, height): (f64, f64),
    anchor: Option<&Anchor>,
) -> (PhysicalPosition<i32>, PhysicalSize<u32>) {
    let margin = (8.0 * scale).round() as u32;
    let reserved_top = if anchor.is_none() { margin } else { 0 };
    let width = ((width * scale).round() as u32).clamp(1, work_size.width.max(1));
    let height = ((height * scale).round() as u32)
        .clamp(1, work_size.height.saturating_sub(reserved_top).max(1));
    let available_x = work_size.width.saturating_sub(width);
    let available_y = work_size.height.saturating_sub(height);
    let (x, y) = if let Some(saved) = anchor {
        let horizontal_offset = match saved.side {
            Some(IslandSide::Left) => 0,
            Some(IslandSide::Right) => available_x,
            None => ((saved.x * f64::from(work_size.width)).round() as u32).min(available_x),
        };
        (
            horizontal_offset,
            ((saved.y * f64::from(work_size.height)).round() as u32).min(available_y),
        )
    } else {
        (available_x / 2, margin.min(available_y))
    };
    (
        PhysicalPosition::new(work_origin.x + x as i32, work_origin.y + y as i32),
        PhysicalSize::new(width, height),
    )
}

enum Save {
    Update(Option<Anchor>),
    Flush(mpsc::Sender<()>),
}

fn write_anchor(path: &Path, anchor: Option<&Anchor>) -> Result<(), Box<dyn std::error::Error>> {
    if let Some(anchor) = anchor {
        if let Some(directory) = path.parent() {
            fs::create_dir_all(directory)?;
        }
        let pending = path.with_extension("tmp");
        fs::write(&pending, serde_json::to_vec(anchor)?)?;
        fs::rename(pending, path)?;
    } else if let Err(error) = fs::remove_file(path) {
        if error.kind() != std::io::ErrorKind::NotFound {
            return Err(error.into());
        }
    }
    Ok(())
}

fn save_positions(path: PathBuf, queue: mpsc::Receiver<Save>) {
    while let Ok(next) = queue.recv() {
        let mut anchor = match next {
            Save::Update(anchor) => anchor,
            Save::Flush(done) => {
                let _ = done.send(());
                continue;
            }
        };
        let flush = loop {
            match queue.recv_timeout(Duration::from_millis(250)) {
                Ok(Save::Update(latest)) => anchor = latest,
                Ok(Save::Flush(done)) => break Some(done),
                Err(_) => break None,
            }
        };
        if let Err(error) = write_anchor(&path, anchor.as_ref()) {
            eprintln!("could not save island position: {error}");
        }
        if let Some(done) = flush {
            let _ = done.send(());
        }
    }
}

struct PositionState {
    requested_size: (f64, f64),
    anchor: Option<Anchor>,
    side: Option<IslandSide>,
    placed_at: Option<PhysicalPosition<i32>>,
    dragging: bool,
}

pub struct IslandPlacement {
    state: Mutex<PositionState>,
    saver: mpsc::Sender<Save>,
}

impl IslandPlacement {
    pub fn new(path: PathBuf) -> Self {
        let anchor = fs::read(&path)
            .ok()
            .and_then(|data| serde_json::from_slice::<Anchor>(&data).ok())
            .filter(|saved| (0.0..=1.0).contains(&saved.x) && (0.0..=1.0).contains(&saved.y));
        let (saver, queue) = mpsc::channel();
        std::thread::spawn(move || save_positions(path, queue));
        Self {
            state: Mutex::new(PositionState {
                requested_size: (COLLAPSED_WIDTH, COLLAPSED_HEIGHT),
                anchor,
                side: None,
                placed_at: None,
                dragging: false,
            }),
            saver,
        }
    }

    pub fn resize(&self, window: &WebviewWindow, width: f64, height: f64) -> Result<(), String> {
        if !(80.0..=720.0).contains(&width) || !(36.0..=680.0).contains(&height) {
            return Err("悬浮窗尺寸超出范围".into());
        }
        self.state.lock().unwrap().requested_size = (width, height);
        self.apply(window)
    }

    pub fn side(&self) -> Option<IslandSide> {
        self.state.lock().unwrap().side
    }

    pub fn apply(&self, window: &WebviewWindow) -> Result<(), String> {
        let (requested_size, mut anchor, first_placement) = {
            let state = self.state.lock().unwrap();
            if state.dragging {
                return Ok(());
            }
            (
                state.requested_size,
                state.anchor.clone(),
                state.placed_at.is_none(),
            )
        };
        let mut anchored_monitor = None;
        if let Some(saved) = &anchor {
            anchored_monitor = window
                .available_monitors()
                .map_err(|error| error.to_string())?
                .into_iter()
                .find(|monitor| saved.matches(monitor));
        }
        let restore = anchored_monitor.is_some();
        let monitor = match anchored_monitor {
            Some(monitor) => monitor,
            None => window
                .primary_monitor()
                .map_err(|error| error.to_string())?
                .ok_or_else(|| "无法定位桌面显示器".to_string())?,
        };
        let area = monitor.work_area();
        let scale = monitor.scale_factor();
        if first_placement && restore {
            if let Some(saved) = anchor.as_mut().filter(|saved| saved.side.is_none()) {
                let (position, size) =
                    placement(area.position, area.size, scale, requested_size, Some(saved));
                saved.side = dock_side(
                    area.position.x,
                    area.size.width,
                    position.x,
                    size.width,
                    scale,
                    None,
                );
                if saved.side.is_some() {
                    self.state.lock().unwrap().anchor = Some(saved.clone());
                    let _ = self.saver.send(Save::Update(Some(saved.clone())));
                }
            }
        }
        let saved = anchor.as_ref().filter(|_| restore);
        let side = saved.and_then(|saved| saved.side);
        let (position, size) = placement(area.position, area.size, scale, requested_size, saved);

        // The resulting move event must not replace the user's anchor when expansion gets clamped.
        let side_changed = {
            let mut state = self.state.lock().unwrap();
            state.placed_at = Some(position);
            std::mem::replace(&mut state.side, side) != side
        };
        if window.outer_position().map_err(|error| error.to_string())? != position {
            window
                .set_position(position)
                .map_err(|error| error.to_string())?;
        }
        // Move first so Windows uses the destination monitor's DPI before setting its pixel size.
        if window.inner_size().map_err(|error| error.to_string())? != size {
            window.set_size(size).map_err(|error| error.to_string())?;
        }
        if side_changed {
            window
                .emit("island-side", side)
                .map_err(|error| error.to_string())?;
        }
        Ok(())
    }

    pub fn moved(&self, window: &WebviewWindow, position: PhysicalPosition<i32>) {
        if window.outer_position().ok() != Some(position) {
            return;
        }
        let (Ok(Some(monitor)), Ok(size)) = (window.current_monitor(), window.outer_size()) else {
            return;
        };
        let area = monitor.work_area();
        let scale = monitor.scale_factor();
        let anchor = {
            let mut state = self.state.lock().unwrap();
            if state.dragging || state.placed_at == Some(position) {
                return;
            }
            let prior_on_monitor = state
                .anchor
                .as_ref()
                .filter(|saved| saved.matches(&monitor))
                .and_then(|saved| saved.side);
            let side = dock_side(
                area.position.x,
                area.size.width,
                position.x,
                size.width,
                scale,
                prior_on_monitor,
            );
            let mut point = position;
            if side.is_none() && state.side == Some(IslandSide::Right) {
                // When the rail becomes horizontal, keep its right edge where the drag ended.
                let horizontal_width =
                    ((COLLAPSED_WIDTH * scale).round() as u32).min(area.size.width);
                point.x = (i64::from(point.x) + i64::from(size.width) - i64::from(horizontal_width))
                    .clamp(i64::from(i32::MIN), i64::from(i32::MAX))
                    as i32;
            }
            let anchor = Anchor::capture(
                monitor.name().cloned(),
                (monitor.position().x, monitor.position().y),
                area.position,
                area.size,
                point,
                side,
            );
            state.anchor = Some(anchor.clone());
            state.placed_at = Some(position);
            anchor
        };
        let _ = self.saver.send(Save::Update(Some(anchor)));
        let _ = self.apply(window);
    }

    #[cfg(windows)]
    pub fn drag(&self, window: &WebviewWindow) -> Result<(), String> {
        // Win32 reports physical button state. Respect the user's primary-button setting.
        let button = if unsafe { GetSystemMetrics(SM_SWAPBUTTON) } == 0 {
            VK_LBUTTON
        } else {
            VK_RBUTTON
        };
        if unsafe { GetAsyncKeyState(i32::from(button)) } >= 0 {
            return Ok(());
        }
        {
            let mut state = self.state.lock().unwrap();
            if state.dragging {
                return Ok(());
            }
            state.dragging = true;
        }
        if let Err(error) = window.start_dragging() {
            self.state.lock().unwrap().dragging = false;
            return Err(error.to_string());
        }
        let window = window.clone();
        std::thread::spawn(move || {
            // Tauri queues the native drag. Its return value does not signal a release.
            while unsafe { GetAsyncKeyState(i32::from(button)) } < 0 {
                std::thread::sleep(Duration::from_millis(16));
            }
            let target = window.clone();
            let _ = window.run_on_main_thread(move || {
                let state = target.state::<IslandPlacement>();
                state.state.lock().unwrap().dragging = false;
                if let Ok(position) = target.outer_position() {
                    state.moved(&target, position);
                }
            });
        });
        Ok(())
    }

    #[cfg(not(windows))]
    pub fn drag(&self, window: &WebviewWindow) -> Result<(), String> {
        window.start_dragging().map_err(|error| error.to_string())
    }

    pub fn reset(&self, window: &WebviewWindow) -> Result<(), String> {
        self.state.lock().unwrap().anchor = None;
        let _ = self.saver.send(Save::Update(None));
        self.apply(window)
    }

    pub fn flush(&self) {
        let (done, result) = mpsc::channel();
        if self.saver.send(Save::Flush(done)).is_ok() {
            let _ = result.recv_timeout(Duration::from_millis(500));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_centers_below_work_area_top_on_negative_monitor() {
        let origin = PhysicalPosition::new(-1920, 48);
        let work = PhysicalSize::new(1920, 1032);
        let (position, size) = placement(
            origin,
            work,
            1.25,
            (COLLAPSED_WIDTH, COLLAPSED_HEIGHT),
            None,
        );
        assert_eq!(position, PhysicalPosition::new(-1138, 58));
        assert_eq!(size, PhysicalSize::new(355, 68));
    }

    #[test]
    fn expands_up_near_end_of_screen_then_shrinks_to_user_anchor() {
        let origin = PhysicalPosition::new(-1920, 40);
        let work = PhysicalSize::new(1920, 1040);
        let point = PhysicalPosition::new(-430, 990);
        let anchor = Anchor::capture(
            Some("Monitor 2".into()),
            (-1920, 0),
            origin,
            work,
            point,
            None,
        );
        let (small, collapsed) = placement(
            origin,
            work,
            1.0,
            (COLLAPSED_WIDTH, COLLAPSED_HEIGHT),
            Some(&anchor),
        );
        let (large, size) = placement(origin, work, 1.0, (COLLAPSED_WIDTH, 390.0), Some(&anchor));
        assert_eq!(small, point);
        assert_eq!(large, PhysicalPosition::new(-430, 690));
        assert_eq!(collapsed, PhysicalSize::new(284, 54));
        assert_eq!(size, PhysicalSize::new(collapsed.width, 390));
    }

    #[test]
    fn keeps_relative_position_on_a_scaled_work_area() {
        let anchor = Anchor::capture(
            None,
            (0, 0),
            PhysicalPosition::new(0, 0),
            PhysicalSize::new(1600, 1000),
            PhysicalPosition::new(600, 300),
            None,
        );
        let (position, size) = placement(
            PhysicalPosition::new(1920, 40),
            PhysicalSize::new(1920, 1000),
            1.5,
            (COLLAPSED_WIDTH, COLLAPSED_HEIGHT),
            Some(&anchor),
        );
        assert_eq!(position, PhysicalPosition::new(2640, 340));
        assert_eq!(size, PhysicalSize::new(426, 81));
    }

    #[test]
    fn clamps_to_small_work_area() {
        let origin = PhysicalPosition::new(10, 40);
        let work = PhysicalSize::new(420, 330);
        let (position, size) = placement(origin, work, 1.5, (460.0, 390.0), None);
        assert_eq!(position, PhysicalPosition::new(10, 52));
        assert_eq!(size, PhysicalSize::new(420, 318));
    }

    #[test]
    fn persists_and_resets_anchor() {
        let path =
            std::env::temp_dir().join(format!("paper-whip-position-{}.json", std::process::id()));
        let first = Anchor {
            monitor: Some("main".into()),
            monitor_origin: (0, 0),
            x: 0.3,
            y: 0.2,
            side: None,
        };
        let second = Anchor {
            x: 0.4,
            side: Some(IslandSide::Right),
            ..first.clone()
        };
        write_anchor(&path, Some(&first)).unwrap();
        assert_eq!(
            serde_json::from_slice::<Anchor>(&fs::read(&path).unwrap()).unwrap(),
            first
        );
        write_anchor(&path, Some(&second)).unwrap();
        assert_eq!(
            serde_json::from_slice::<Anchor>(&fs::read(&path).unwrap()).unwrap(),
            second
        );
        write_anchor(&path, None).unwrap();
        assert!(!path.exists());
    }

    #[test]
    fn docks_on_either_edge_in_logical_pixels_with_hysteresis() {
        let edge = |x, previous| dock_side(-1600, 1600, x, 120, 1.25, previous);
        assert_eq!(edge(-1570, None), Some(IslandSide::Left));
        assert_eq!(edge(-1569, None), None);
        assert_eq!(edge(-1550, Some(IslandSide::Left)), Some(IslandSide::Left));
        assert_eq!(edge(-1549, Some(IslandSide::Left)), None);
        assert_eq!(edge(-150, None), Some(IslandSide::Right));
        assert_eq!(edge(-151, Some(IslandSide::Left)), None);
        assert_eq!(edge(-170, Some(IslandSide::Right)), Some(IslandSide::Right));
        assert_eq!(edge(-171, Some(IslandSide::Right)), None);
        assert_eq!(edge(-800, None), None);
    }

    #[test]
    fn docked_position_keeps_the_same_edge_when_the_panel_opens() {
        let origin = PhysicalPosition::new(-1600, 40);
        let work = PhysicalSize::new(1600, 1000);
        for side in [IslandSide::Left, IslandSide::Right] {
            let saved = Anchor::capture(
                None,
                (-1600, 0),
                origin,
                work,
                PhysicalPosition::new(-200, 200),
                Some(side),
            );
            let (compact, compact_size) =
                placement(origin, work, 1.25, (92.0, 180.0), Some(&saved));
            let (expanded, expanded_size) =
                placement(origin, work, 1.25, (364.0, 400.0), Some(&saved));
            assert_eq!(compact.y, expanded.y);
            if side == IslandSide::Right {
                assert_eq!(compact.x + compact_size.width as i32, 0);
                assert_eq!(expanded.x + expanded_size.width as i32, 0);
            } else {
                assert_eq!(compact.x, origin.x);
                assert_eq!(expanded.x, origin.x);
            }
        }
    }
}
