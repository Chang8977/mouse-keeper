# Mouse Keeper

**English** · [<span lang="zh-CN">简体中文</span>](README.zh-CN.md) · [<span lang="ja">日本語</span>](README.ja.md)

A Windows tray utility that moves the mouse slightly at set intervals to keep the PC awake.

<img src="docs/screenshot-en.png" alt="Mouse Keeper's tray panel" width="360">

- Two modes: **Smart** (only acts once you have actually stepped away) and
  **Always** (acts on a fixed interval).
- Also keeps the screen on and stops the PC from going to sleep.
- **Pause until**: take a break and have it resume by itself at a set time, e.g. 13:30.
- **Auto-stop**: stops by itself at a time you choose, e.g. 18:00, so it never runs all night.
- Pauses itself while the PC is locked and resumes when you unlock.
- Recovers on its own after sleep.
- Global hotkey to pause / resume, which you can change from the panel.
- Optional start with Windows, and one-click updates when a new version is out.
- **10 languages**, picked automatically from your Windows display language.

---

## Pet

An optional cat to keep you company, off by default.

<table>
  <tr>
    <td align="center"><img src="docs/cat-running.gif" width="240" alt="The cat with a paw on the mouse"><br><b>Running</b>: a paw on the mouse</td>
    <td align="center"><img src="docs/cat-paused.gif" width="240" alt="The cat watching the pointer"><br><b>Paused</b>: watching your pointer</td>
  </tr>
</table>

Turn on **Show pet** under **Pet settings** in the panel and it sits on top of
the panel; left alone for a while, it falls asleep. Also turn on **Show pet on
desktop** and it stays on the desktop: drag it anywhere, or tick **Lock
position** to keep it in place. While paused and left alone, the desktop cat
naps, then hops down onto the taskbar to play; move the mouse and it comes
back. Double-click it to start or pause, right-click it to open the panel. It hides by itself while the screen is off or locked, or
a full-screen app is in front.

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

> **See "Windows protected your PC"?** This appears because the program is not
> code-signed. Click **More info**, then **Run anyway**. To avoid it, right-click
> the zip *before* unzipping it → **Properties** → tick **Unblock** → **OK**.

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
| Pet settings | Show the cat on the panel or on the desktop (see above) |
| Open config folder | Opens the folder holding the settings file |
| Quit | Saves the settings and exits |

Settings are saved automatically, and changing one keeps the panel open, so you
can adjust several in a row.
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

### Languages

English, <span lang="zh-CN">简体中文</span>, <span lang="zh-TW">繁體中文</span>, <span lang="ja">日本語</span>, <span lang="ko">한국어</span>, Deutsch, Français, Español,
Português, Русский. By default it follows your Windows display language and
falls back to English; you can change it any time from the panel.

---

## How it works

By default, Mouse Keeper requests a one-pixel movement followed by a return movement. If Windows refuses the first request, the return is skipped. A failure appears in the panel and retries are rate-limited.

---

## Privacy

Mouse Keeper only goes online to check for updates: once a day it asks GitHub
which version is the latest, and sends nothing about you. A new version is only
downloaded when you click **Update to … now**. Untick **Check for updates** to
turn the check off.

While paused, the desktop cat reacts to mouse clicks. It only learns which
button was pressed, not where; nothing is recorded or sent.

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
  wrongly flag small unsigned programs like this one. If yours blocks it, ask
  your IT department to allow it.
- Currently Windows only.

---

## License

[MIT](LICENSE).
