# Mouse Keeper

**English** · [<span lang="zh-CN">简体中文</span>](README.zh-CN.md) · [<span lang="ja">日本語</span>](README.ja.md)

A Windows tray utility that moves the mouse slightly at set intervals to keep the PC awake. Apps such as Teams determine availability independently.

<img src="docs/screenshot-en.png" alt="Mouse Keeper's tray panel" width="360">

- Two modes: **Smart** (only acts once you have actually stepped away) and
  **Always** (acts on a fixed interval).
- Small relative movements can shift the cursor at a screen edge.
- Also keeps the screen on and stops the PC from going to sleep.
- **Pause until**: take a break and have it resume by itself at a set time, e.g. 13:30.
- **Auto-stop**: stops by itself at a time you choose, e.g. 18:00, so it never runs all night.
- Pauses itself while the PC is locked and resumes when you unlock.
- Recovers on its own after sleep.
- Global hotkey to pause / resume, which you can change from the panel.
- Optional start with Windows, and one-click updates when a new version is out.
- A modern panel that follows the Windows light / dark theme.
- An optional cat that keeps you company on the panel or the desktop (off by default).
- **10 languages**, picked automatically from your Windows display language.

---

## Download and run

1. Download `MouseKeeper-<version>-win64.zip` from the
   [latest release](https://github.com/Chang8977/mouse-keeper/releases/latest).
2. Unzip it anywhere and run `MouseKeeper\MouseKeeper.exe`.
3. Nothing pops up — look for the icon in the **system tray** at the bottom
   right of the taskbar (it may be tucked away behind the `^` arrow).
   **Left-click** it to start / pause, **right-click** it to open the panel.

No installer and no admin rights are needed. If you move the program later,
move the whole `MouseKeeper` folder, not just the exe.

When a new version is out, an **Update to … now** row appears in the panel,
just above **Quit**. Click it and Mouse Keeper downloads the update, checks it, installs
it and restarts by itself. If something goes wrong, nothing changes.

> **See "Windows protected your PC"?** Click **More info**, then **Run anyway**.

Release builds are produced automatically by GitHub Actions from the published
source code, so the download matches what is in this repository.

---

## Using it

### The two modes

| | Smart (default) | Always |
|---|---|---|
| When it acts | After the PC has been idle for the interval (60 s by default) | Every interval, no matter what (45 s by default) |
| While you are using the PC | Does nothing at all | Keeps acting in the background |
| Best for | Everyday use — pick this unless you have a reason not to | When you want completely predictable behaviour |

### The panel

Right-click the tray icon to open the panel shown in the screenshot above:

| Item | What it does |
|---|---|
| Status card | Shows the current state and counts down to auto-stop or resume. Click to start or pause |
| Pause until | Set a time with − / + and click **Pause**; it resumes by itself at that time (see below) |
| Mode | Smart / Always (see above) |
| Interval | 30 / 45 / 60 / 90 / 120 / 180 seconds |
| Auto-stop at | Click the text to tick it on or off, set the time with − / +. Stops by itself at that time (see below) |
| Also block screen-off / sleep | Keeps the screen on and stops the PC from sleeping while running |
| Start with Windows | Starts Mouse Keeper when you sign in |
| Hotkey | Click, then press the new key combination. `Esc` cancels, `Backspace` turns the hotkey off |
| Update to … now | Only shown when a new version is out: installs it and restarts (see above) |
| Check for updates | Lets you know when a new version is out (see [Privacy](#privacy)) |
| Write log file | Keeps a log for troubleshooting |
| Language | Choose from the 10 languages |
| Pet settings | Show the cat on the panel or on the desktop (see below) |
| Open config folder | Opens the folder holding the settings file |
| Quit | Saves the settings and exits |

Changing a setting keeps the panel open, so you can adjust several in a row.
The panel also works from the keyboard: arrow keys or `Tab` to move, `Enter`
to choose, `Esc` to close.

The tray icon shows the current state: **green arrow** (running), **grey pause**
(paused), **amber padlock** (PC locked). Hover over it to see when Mouse Keeper
will stop or resume, and how long is left.

### Pause until

Going to lunch? Set the time on the **Pause until** row (− / + move it by 15
minutes) and click **Pause**. Mouse Keeper pauses right away and resumes by
itself at that time, with a notification. While paused, the button changes to
**Resume now** if you are back early. If the time has already passed today, it
means tomorrow.

Starting or pausing by hand, or with the hotkey, cancels the timer.

### Auto-stop

So that a forgotten Mouse Keeper does not keep you green all evening, it stops
by itself at the time on the **Auto-stop at** row (18:00 by default) and lets
you know. Click the row's text to switch this on or off; − / + move the time by
15 minutes. If you start it again after that time — for an evening call, say —
it runs until the same time the next day, so pause it by hand when you are done.

### Hotkey

`Ctrl+Alt+M` pauses / resumes at any time — handy right before you share your
screen. To change it, click the **Hotkey** row in the panel and press the new
combination. It has to include `Ctrl`, `Alt` or `Win`, so it cannot get in the
way of normal typing (function keys also work with `Shift`, and `F13`–`F24` on
their own). If another program already uses that combination, you get a
notification and the old hotkey stays.

### Pet

<img src="docs/pet.png" alt="The cat sitting on top of the panel" width="200">

An optional cat, off by default. Turn on **Show pet** under **Pet settings** and
it sits on top of the panel: while Mouse Keeper is running it keeps a paw on the
mouse, while paused it watches your pointer, and if it is left alone for a while
it falls asleep.

Also turn on **Show pet on desktop** to keep it on the desktop when the panel is
closed. Drag it wherever you like, or tick **Lock position** to keep it in
place. Double-click it to start or pause, and right-click it to open the panel. It hides by itself while the screen is off or locked, and while a
full-screen app, video, game or presentation is in front.

### Languages

English, <span lang="zh-CN">简体中文</span>, <span lang="zh-TW">繁體中文</span>, <span lang="ja">日本語</span>, <span lang="ko">한국어</span>, Deutsch, Français, Español,
Português, Русский. By default it follows your Windows display language and
falls back to English; you can change it any time from the panel.

---

## Settings file

Everything in the panel is saved automatically to
`%APPDATA%\MouseKeeper\config.json` (**Open config folder** takes you there).
You only need to edit the file for the few options the panel does not show;
restart Mouse Keeper afterwards.

| Key | Default | Meaning |
|---|---|---|
| `mode` | `"smart"` | `smart` / `force` (Always) |
| `idle_threshold_sec` | `60` | Smart mode interval, 10–280 seconds |
| `interval_sec` | `45` | Always mode interval, 5–280 seconds |
| `move_pixels` | `1` | How far each tiny movement goes (it is undone immediately) |
| `keep_display_on` | `true` | Also keep the screen on and the PC awake |
| `auto_stop_enabled` | `true` | Stop by itself at `auto_stop_at` |
| `auto_stop_at` | `"18:00"` | Auto-stop time (`HH:MM`) |
| `language` | `"auto"` | `auto` or a language code such as `ja`, `de`, `zh-Hans` |
| `hotkey` | `"ctrl+alt+m"` | Pause / resume hotkey, `""` = none |
| `check_updates` | `true` | Look for new versions |
| `pause_until` | `"13:30"` | Last time chosen in the Pause until row |
| `start_active` | `true` | Start keeping you active right after launch |
| `log_enabled` | `false` | Write a log file |
| `show_pet` | `false` | Show the cat |
| `desktop_pet` | `false` | Keep the cat on the desktop |
| `desktop_pet_position` | `null` | Where the desktop cat sits (saved when you drag it) |
| `desktop_pet_locked` | `false` | Stop the desktop cat from being dragged |

Intervals stop at 280 seconds because Teams switches you to "Away" after about
five minutes without input.

Existing shortcuts are preserved. If sleep covers both the scheduled resume and stop, Mouse Keeper stays stopped. Locking the PC or clearing the power option releases the power request. Mouse events can still affect idle timers.

---

## How it works

By default, Mouse Keeper requests a one-pixel movement followed by a return movement. If Windows refuses the first request, the return is skipped. A failure appears in the panel and retries are rate-limited.

---

## Privacy

Checking for updates is the only time Mouse Keeper goes online: one request to
GitHub about 20 seconds after it starts, then once a day, asking which version
is the latest. Nothing else is sent apart from what every web request includes
(your IP address and the program's name and version). It never downloads
anything by itself: only when you click **Update to … now** does it download
the new version from this project's GitHub releases, and it checks the file
against the published SHA-256 before installing it. Untick **Check for updates**
to turn the check off completely.

The desktop cat reacts to your mouse clicks while Mouse Keeper is paused. For
that, Windows tells Mouse Keeper whenever a mouse button is pressed — only which
button, not where or in which program. Nothing is recorded or sent anywhere.
This only happens while the desktop cat is shown; turn it off and it stops.

---

## Known limits

- **It cannot keep you active while the PC is locked.** Once you press `Win+L`,
  Windows does not accept input from programs, so your status will go "Away"
  during the lock. Mouse Keeper notices, shows "Locked", and carries on as soon
  as you unlock.
- **Windows running as administrator get in the way.** While such a window is in
  front, Windows blocks the input. This is a Windows security rule, not a bug.
- **Disconnected Remote Desktop sessions** are treated the same as a locked PC.
- **Antivirus warnings.** Some antivirus programs, especially on company PCs,
  wrongly flag small unsigned programs like this one. If yours blocks it, you can
  run it from source instead (below).
- Windows only.

---

## Please check this first

Your Teams status is meant to show whether you are really available. At some
companies, keeping it green with a tool like this goes against IT or HR policy,
and on company-managed PCs this kind of input can usually be seen by IT. Mouse
Keeper has no features for hiding from company monitoring and never will.
Decide for yourself whether it is appropriate where you work.

---

## Running from source

You need **Python 3.10 or newer** (tick "Add python.exe to PATH" when installing
it) and Git. The commands below work in PowerShell, Command Prompt and Windows
Terminal.

```bash
git clone https://github.com/Chang8977/mouse-keeper.git
```

```bash
cd mouse-keeper
```

**Option A — build your own exe (recommended)**

```bash
powershell -ExecutionPolicy Bypass -File build.ps1
```

This sets everything up by itself the first time. The result is
`dist\MouseKeeper\MouseKeeper.exe`.

**Option B — run the source directly**

```bash
python -m venv .venv
```

```bash
.venv\Scripts\pip install -r requirements.txt
```

```bash
.venv\Scripts\pythonw main.py
```

**Self-check.** To make sure the approach works on your PC (useful on a company
machine), run this after either option:

```bash
.venv\Scripts\python main.py --check
```

The self-check tests local input, cursor position and the Windows idle timer. It cannot verify availability in other apps. Moving the mouse or resting it at a screen edge may affect the result.

---

## License

[MIT](LICENSE).
