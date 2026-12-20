# Changelog

What changed in each version of Mouse Keeper. Every release gets a new version
number; a published version is never replaced.

## [1.3.2] - 2026-12-20

### Added

- A paused desktop cat left alone for a while now naps, then wakes up, hops
  down onto the taskbar and wanders along it, sitting, stretching and batting
  at the air, before curling up there to sleep. Move the mouse and it beams
  back to its spot.

### Changed

- While paused, the cat's eyes and head follow your real mouse pointer instead
  of the little mouse beside it, and its head turns further.

## [1.3.1] - 2026-12-18

### Fixed

- With the pointer resting against the right edge of the screen, each nudge
  could leave it one pixel to the left. It now always ends up where it was.

## [1.3.0] - 2026-12-18

### Added

- Update from the panel. When a new version is out, click **Update to … now**:
  Mouse Keeper downloads it from this project's GitHub releases, checks it
  against the published SHA-256, installs it and restarts, keeping it running
  or paused as it was. If anything goes wrong, the current version stays as it
  is. This works from version 1.3.0 on, so getting to 1.3.0 itself is still a
  manual download.
- Double-click the desktop cat to start or pause; right-click it to open the
  panel. Both also work when its position is locked.

### Changed

- The tray icon is loaded at the exact size the taskbar uses, so it looks
  sharper at 125 %, 150 % and other scaling levels.

### Fixed

- Mouse Keeper could crash instead of closing when another program asked it
  to quit (as an update does).
- Quitting very early during start-up could show an error.

## [1.2.1] - 2026-12-18

### Added

- An optional cat, off by default. Turn on **Pet settings → Show pet** and it
  sits on top of the panel; **Show pet on desktop** keeps it on the desktop too,
  where you can drag it or lock it in place. Running, it keeps a paw on the
  mouse; paused, it watches your pointer and eventually naps.
- Hover over the tray icon to see when Mouse Keeper stops or resumes and how
  long is left, without opening the panel.

### Changed

- The desktop cat hides while the screen is off or locked, and while a
  full-screen app, video, game or presentation is in front.
- While paused, the desktop cat reacts to your mouse clicks. Windows only tells
  Mouse Keeper which button was pressed — not where or in which program — and
  nothing is recorded or sent. This stops as soon as the desktop cat is off.

## [1.2.0] - 2026-12-16

### Added

- The status card at the top of the panel counts down to the next auto-stop or
  resume, e.g. **Stop at 13:00 · 00:47:30 left**. A weekday appears when the
  time falls on another day, and the line disappears when nothing is scheduled.

### Removed

- The quick timers, custom durations and **Prevent sleep only** mode of an early
  1.2.0 download. If you had chosen **Prevent sleep only**, Mouse Keeper
  switches to **Smart**.

## [1.1.2] - 2026-12-16

### Changed

- If you pause until 13:30, set auto-stop for 18:00 and wake the PC at 19:00,
  Mouse Keeper stays stopped instead of running overnight. You can still start
  it by hand.
- Locking the PC or turning off **Also block screen-off / sleep** releases the
  power request.
- New default hotkey for new installs: `Ctrl+Alt+M`. Upgrades keep your saved
  hotkey.

### Fixed

- A malformed settings file is backed up, and failed saves are reported. You
  can still quit if the settings folder is read-only.
- Failed mouse input and power requests are shown in the panel and retried less
  often. A failed first nudge no longer triggers a reverse one.
- Better detection of disconnected Remote Desktop sessions.
- The panel scrolls on small screens, and the language menu can go back to
  **Follow system**.
- Less background polling, and the log file no longer grows without limit.

## [1.1.1] - 2026-12-16

### Added

- Keyboard support in the panel: arrow keys or `Tab` to move, `Enter` to
  choose, `Esc` to close.

### Changed

- Auto-stop now stops at a time of day you choose (18:00 by default) instead of
  after 2, 4, 8 or 12 hours. Click the row's text to switch it on or off, and
  use − / + to set the time. Your on / off choice is kept.
- Work hours were removed; auto-stop and **Pause until** cover what it did.

### Fixed

- The tray icon comes back by itself after Windows Explorer restarts.
- Starting with Windows before the taskbar is ready no longer fails.
- Pressing `Alt+F4` with the panel open no longer breaks right-click until a
  restart.
- The update check retries sooner after a failed attempt (for example when
  starting offline), and sleep no longer stretches the daily check into several
  days.
- Several users signed in to the same PC can each run their own copy.

## [1.1.0] - 2026-11-13

### Added

- **Pause until**: pick a time (say 13:30) and click Pause. Mouse Keeper pauses
  now and resumes by itself at that time; **Resume now** ends the break early.
- Change the hotkey from the panel: click the Hotkey row and press the new
  combination. `Esc` cancels, `Backspace` turns the hotkey off.
- A notice when a new version is out, with a panel row that opens the download
  page. The check can be switched off in the panel.
- Work hours: switch on and off at set times, e.g. Mon–Fri 09:00–18:00
  (removed again in 1.1.1).

### Fixed

- The panel always opens fully on screen with several monitors, including a
  taskbar on a second screen and screens with different scaling.

## [1.0.0] - 2026-07-31

### Added

- First public release.
- Smart mode, which only moves the mouse once you have stepped away, and Always
  mode.
- A tray panel that follows the Windows light / dark theme, and a tray icon that
  matches the taskbar.
- 10 languages, picked from your Windows display language.
- Pauses while the PC is locked and resumes on unlock; recovers by itself after
  sleep.
- Optional start with Windows and a global pause / resume hotkey.
