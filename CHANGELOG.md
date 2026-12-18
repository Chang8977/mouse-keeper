# Changelog

What changed in each version of Mouse Keeper. Every release gets a new version
number; a published version is never replaced.

## [1.3.1] - 2026-12-18

### Fixed

- With the pointer resting against the right edge of the screen, each nudge
  could leave it one pixel to the left. It now always ends up where it was.

## [1.3.0] - 2026-12-18

### Added

- **Update from the panel.** When a new version is out, click **Update to …
  now** in the panel: Mouse Keeper downloads it from this project's GitHub
  releases, checks it against the published SHA-256, installs it and restarts,
  keeping it running or paused as it was. If anything goes wrong, the current
  version stays as it is. This works from version 1.3.0 on, so getting to 1.3.0
  itself is still a manual download.
- **The desktop cat as a switch.** Double-click it to start or pause; right-click
  it to open the panel. Both also work when its position is locked.

### Changed

- The tray icon is loaded at the exact size the taskbar uses, so it looks
  sharper at 125 %, 150 % and other scaling levels.

### Fixed

- Mouse Keeper could crash instead of closing when another program asked it
  to quit (as an update does).
- Quitting very early during start-up could show an error.

## [1.2.1] - 2026-12-18

### Added

- An optional cat, off by default. It sits on top of the panel, or stays on the
  desktop where you can drag it or lock it in place. Running, it keeps a paw on
  the mouse; paused, it watches your pointer and eventually naps.
- The tray tooltip shows the coming stop or resume time and how long is left.

### Changed

- The desktop cat hides while the screen is off or locked, and while a
  full-screen app, video, game or presentation is in front.

## [1.2.0] - 2026-12-16

### Added

- The status card counts down to the next auto-stop or resume, e.g.
  "Stop at 13:00 · 00:47:30 left", refreshed every second while the panel is
  open.

## [1.1.2] - 2026-12-16

### Changed

- If the PC sleeps through both a scheduled resume and the auto-stop time,
  Mouse Keeper stays stopped instead of running overnight.
- Locking the PC or turning off **Also block screen-off / sleep** releases the
  power request.
- New default hotkey for new installs: `Ctrl+Alt+M`. Existing settings keep
  their hotkey.

### Fixed

- A malformed settings file is backed up, and failed saves are reported.
- Failed mouse input and power requests are shown in the panel and retried
  less often.
- Better detection of disconnected Remote Desktop sessions.
- The panel scrolls on small screens; the language menu can go back to
  **Follow system**.

## [1.1.1] - 2026-12-16

### Changed

- Auto-stop now stops at a time of day you choose (18:00 by default) instead of
  after a fixed number of hours.
- Work hours were removed; auto-stop and Pause until cover what it did.

### Added

- Keyboard support in the panel: arrow keys or `Tab` to move, `Enter` to
  choose, `Esc` to close.

### Fixed

- The tray icon comes back by itself after Windows Explorer restarts.
- Starting with Windows before the taskbar is ready no longer fails.
- `Alt+F4` with the panel open no longer breaks right-click until a restart.
- The update check retries sooner after a failed attempt.
- Several users signed in to the same PC can each run their own copy.

## [1.1.0] - 2026-11-13

### Added

- **Pause until**: pause now and resume by itself at a set time.
- Change the hotkey from the panel.
- A notification when a new version is out.
- Work hours (removed again in 1.1.1).

### Fixed

- The panel always opens fully on screen with several monitors.

## [1.0.0] - 2026-07-31

First public release: Smart and Always modes, a tray panel that follows the
Windows light / dark theme, 10 languages, pausing while the PC is locked,
recovery after sleep, start with Windows and a pause / resume hotkey.
