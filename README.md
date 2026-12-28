# Waymark

Waymark is a floating desktop recorder and player for **macOS and Windows**. It runs locally. The release number lives in [VERSION](VERSION), starting at **1.0.0**. No Node.js, browser, server, or API key is required.

## Downloads

[Download Waymark for Windows and macOS](https://github.com/bukhtyarhaider/waymark/releases/latest) · [MIT License](LICENSE) · [Code signing policy](#code-signing-policy)

### Code signing policy

Windows installers through v1.3.1 are unsigned. We are applying for free Windows signing through the SignPath Foundation. Approval is pending. The following attribution applies only to releases explicitly marked as signed under this program.

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

[Bukhtyar Haider Khan](https://github.com/bukhtyarhaider) is the committer, reviewer and release approver. External contributions require review. Signing requires multi-factor authentication for project members, a verifiable GitHub Actions build and manual approval of each signing request. The Foundation would appear as the Windows certificate publisher. macOS builds use an ad hoc signature.

### Privacy policy

Waymark stores recordings and settings locally. It does not send recordings or telemetry to a server. Recording can capture typed text, clipboard contents, pointer movements and window details. Avoid recording passwords. Exported files may contain that data. Share them only with trusted recipients.

Playback can enter data into websites or other apps you choose. Those services handle that data under their own policies. Opening the project or support link takes you to [GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). To remove saved data, quit Waymark and remove the recordings and profiles you no longer need from the local folders listed below. Delete any exported copies separately.

## Build

Run commands from the repository root. Builds write to `build/` and leave the installed app and recordings alone.

| Goal | Double-click | Terminal |
| --- | --- | --- |
| Mac app on a Mac | [Build-Mac.command](Build-Mac.command) | `python3 build.py mac` |
| Windows installer on Windows | [Build-Windows.bat](Build-Windows.bat) | `py -3 build.py windows` |
| Mac app and Windows build kit on a Mac | | `python3 build.py` |

### Mac

1. Install Xcode Command Line Tools once with `xcode-select --install`. Check `python3 --version` and `xcrun swiftc --version`.
2. Double-click **Build-Mac.command**. If Finder cannot run it, use `python3 build.py mac`.
3. Open `build/Waymark-1.0.0-macOS-arm64.zip` on Apple silicon or the corresponding `x86_64` archive on Intel. The build targets the current Mac architecture.
4. Quit the old Waymark, move **Waymark.app** to `~/Applications/`, and open it. The local build uses an ad hoc signature. Public distribution requires separate Developer ID signing and notarization.
5. Under **System Settings → Privacy & Security**, enable Waymark in **Accessibility** and **Input Monitoring**. If an update shows **Needs access** or **Input unavailable**, toggle the corresponding entry off and on and reopen Waymark.

### Windows

For end users, run **Waymark-<version>-Windows-Setup.exe**. Setup installs the app under `%LOCALAPPDATA%\Programs\Waymark`, adds a Start Menu shortcut, offers a desktop shortcut, and registers an uninstaller in Windows Settings. Python is not required on the destination PC. Uninstalling preserves recordings and profiles in `%LOCALAPPDATA%\Waymark`.

To build it yourself:

1. Install 64-bit Python 3.12 with Tkinter, pip and the Python launcher, plus [Inno Setup 6](https://jrsoftware.org/isinfo.php).
2. Open this repository or extract the Windows build kit and open its **Waymark** folder.
3. Run **Build-Windows.bat**. The build installs pinned dependencies into `build/.venv`, packages the app as a directory, scans the payload and installer with Microsoft Defender, and tests installation, native recording/copy/paste/playback, and uninstallation with profile preservation.
4. A successful build produces `build/Waymark-<version>-Windows-Setup.exe` and its SHA-256 checksum. Defender must be available with current signatures. Scan failures, detections and unavailable protection block distribution.

The build kit contains source, not an installer. Compile it on Windows. Without the Python launcher use `python build.py windows`.

The earlier 1.1.0 portable EXE was reported as `Trojan:Win32/Bearfoos.B!ml` on a user's Windows device. That report is unresolved; do not restore or allowlist that file. Packaging changes and a clean scan do not establish that every Defender version will accept a build. Report suspected incorrect detections through [Microsoft's submission portal](https://www.microsoft.com/en-us/wdsi/filesubmission). Builds remain unsigned until a trusted Windows code-signing identity is configured.

### Build both native apps with GitHub Actions

Once [the workflow](.github/workflows/desktop.yml) is on your repository's default branch, pushes to `main` or manual runs from `main` (**Actions → Build Waymark → Run workflow**) build both **Waymark-macOS** and **Waymark-Windows** on separate Mac and Windows runners and automatically publish or update the `v<VERSION>` GitHub Release with `Waymark-<version>-macOS-<arch>.zip` and `Waymark-<version>-Windows-Setup.exe` and its checksum attached. Pull request runs and manual runs from other branches only verify checks and upload workflow artifacts. Tag pushes do not trigger this workflow.

## Versions

Builds read [VERSION](VERSION) without changing it. Bump once per release, commit the updated file, and build both platforms from the same commit. Each example starts from 1.0.0. On Windows replace `python3` with `py -3`.

| Change | Command | Example |
| --- | --- | --- |
| Bug fix, polish, or small update | `python3 build.py version --bump patch` | 1.0.1 |
| New feature | `python3 build.py version --bump minor` | 1.1.0 |
| Major redesign or new generation | `python3 build.py version --bump major` | 2.0.0 |

For a future major release, first create a separate branch, for example `git switch -c feat/waymark-v2`. Use `python3 build.py version` to check the current number. The filename and native app metadata use the same value.

## Use Waymark

1. Choose **Test** to check motion and trails. Type a **Repeat** count from 1 to 500 or use − and +. The field accepts whole numbers only. Leaving it blank restores the last valid count. Start with 1 for a new workflow.
2. Choose **Record**, click a harmless control, and check the counter before choosing **Done**. On Mac, save the profile and optionally review its click areas.
3. Restore the target window and choose **Start**. Move the pointer, press **Escape**, or use **Stop** to stop playback, or press **F8** to pause and resume.
4. Choose **−** in the header to minimize. Drag the compact status text to move it. Click the text to expand. The separate playback button stays usable on both Mac and Windows.

Both platforms support saved profiles (with renaming in Library), click areas, drag gestures, clipboard actions, workflow playback, trails, and **Time Saved & Milestones** tracking. Windows also records keyboard taps, shortcuts, right/middle clicks and scrolling. The Mac app also provides Accessibility target matching, playback speed controls and its on-screen area review tools. Record workflows on the platform where they will run; Windows rejects Mac takes rather than replaying Mac shortcuts or targets incorrectly.

### Time saved, milestones, confetti and voice celebrations

Waymark tracks how long it actively executes workflows (excluding pauses and **Test** runs) and compares that against an estimated manual human duration based on each step's recorded timing, pointer travel distance, action type, and multi-repetition overhead.

- Click the **★ Saved** strip on the card (or choose **Time Saved & Milestones…** from the Mac profile menu) to view **Today**, **Last 7 Days**, **Last 30 Days**, and **All Time** totals, active work time vs. manual pace, an estimate for the currently loaded workflow, and recent run history.
- Waymark celebrates three milestones — **1 Minute**, **1 Hour**, and **24 Hours (1 Full Day)** — with a click-through, non-activating confetti and banner overlay plus an ascending sparkle chime and spoken voice announcement.
- Use **Preview celebration** or **Replay** on unlocked badges to test the overlay and voice anytime, or toggle **Voice & chime** and **Confetti overlay** independently in the Time Saved window.
- History is stored locally in `~/.waymark/time-saved.json` on Mac and `%LOCALAPPDATA%\Waymark\time-saved.json` on Windows and is preserved across upgrades.

### Review areas and drags

On Windows, open **Areas & drags**. **Selected step**, **Show all areas**, **Marked areas**, and **Hide markers** control the desktop preview. Select a click and choose **Mark area** or **Adjust area**. Drag inside an existing box to move it or use a corner to resize. Select a recorded drag and choose **Edit drag** to move its pickup or drop marker. **Undo** reverses the last edit and **Save changes** applies the draft.

On Mac, drag a marked area's blue border to move it or a corner to resize it in either **Selected step** or **All areas**.

### Windows movement, speed and recovery (1.3.0)

**Speed** offers **0.75×**, **1×**, **1.25×** and **1.5×**, matching Mac. It changes pointer travel for playback and Test. Recorded waits, click settling, clipboard timeouts and drag durations keep their timing. The preference is saved on this computer.

**Smarter** movement uses varied acceleration and deceleration, subtle path/timing variation and occasional short corrections before landing. Unmarked clicks still land at the exact recorded position; click areas retain their explicit bounds. This is a movement style, not a guarantee that movement is indistinguishable from a person's.

**Mouse** sensitivity defaults to **Balanced**, with **Strict** and **Tolerant** choices. Detection accounts for display scale and accumulates external movement over a short window to tolerate brief jitter. Waymark tags its own mouse input so it does not count toward interference detection. This does not change Windows mouse settings or block your input.

Mouse interference pauses the flow at its current step. Check the target and choose **Resume** (or **F8**) to restore focus and pointer position, then continue after a three-second countdown. Finished clicks and clipboard actions are not repeated. An interrupted drag releases its button and offers **Retry step**; restore the affected control before explicitly retrying. **Restart flow** begins again at the first step. **Escape** or **Stop** cancels playback immediately. These playback controls require the target app's layout to remain suitable for the pending action.

### Import, export and developer information (1.2.0)

Use **Import** on the card or **Import flow** in Library to open a `.waymark.json` file. Each import creates a new Library entry with a new ID; repeated names receive a numeric suffix. Importing loads the flow for review and never starts it automatically. Existing profile JSON and take JSON are also accepted.

Use **Export** on Windows, **Export flow** in the Mac profile menu, or **Export** for a selected Library profile to save its name, steps, click areas, screen size and motion settings. Exports can include typed or clipboard text. Keep shared files private. Flows are intended for the platform where they were recorded; the other platform rejects them. Files over 20 MB, unsupported format versions and invalid actions are rejected.

Choose **About** on Windows or the **i** button on Mac for the version, developer **Bukhtyar Haider**, and a **Project / Support** link. The Windows setup title, Installed apps publisher, and executable company fields use [APP_INFO.json](APP_INFO.json). The Windows build checks both executables and the installed publisher before packaging. Unsigned builds may still show “Unknown publisher” in Windows security prompts. Verified publisher identity requires trusted code signing.

### Windows profiles, areas and steps (1.1.0)

- Choose **Record**, perform the task, then **Done**. Enter a profile name to keep it in **Library**, or cancel to retain just the latest take. **Save profile** creates a named copy. **Library** loads, renames and deletes saved profiles.
- Open **Steps / Areas** to inspect the numbered actions and their times. Select a click and choose **Mark / redraw area**, then drag a safe rectangle on the primary display. Escape cancels drawing. **Remove area**, **Undo**, **Save changes** and **Cancel** apply to the edit session. Saving updates the loaded profile and latest take; a new recording needs **Save profile** to keep it in Library.
- Record **Ctrl+C**, **Ctrl+X**, **Ctrl+V**, typing, Tab, Enter and other keyboard shortcuts in the target app. Playback copies fresh data from the source and pastes the current clipboard. A recorded copy button creates a clipboard checkpoint. A copy that does not change the clipboard stops playback after five seconds instead of silently pasting stale data.
- Playback preserves the recorded gaps between actions. Unmarked clicks use their exact position; only explicitly marked areas allow different landing points. Repeat defaults to **1×**. Escape stops playback, and held drag buttons and shortcut modifiers are released when playback is interrupted.
- Windows profiles live in `%LOCALAPPDATA%\Waymark\profiles\`. Existing click-only Windows takes remain loadable. Keep the target app and controls in the same positions, on the primary display, and move the Waymark card away from targets. Areas scale with screen size; they do not follow moving windows.

Windows stores keyboard input in local profile files, including typed text. Avoid recording passwords or other private text. This version records key taps and click/drag actions, rather than arbitrary simultaneous held-key gestures or IME composition.

### Mac click areas

- Open **Areas** on the card or choose a numbered click in **Library**. The original step numbers include intervening clipboard actions and drags.
- **All areas** shows every marked box. Click through the interiors and empty desktop to use other apps. Only numbered badges and the selected blue border take editing gestures. Drag a badge or blue edge to move a target, or drag a corner to resize.
- **Hide markers** temporarily removes the boxes, badges, and handles without discarding edits.
- **Mark area** or **Redraw area** temporarily captures a drag on the main display. Press Escape or **Cancel drawing** to return to normal input. **Undo** reverses an edit. **Save changes** commits it.
- Mark only a region where any point is safe. Boxes scale with display resolution and stay at their screen positions when a window moves. Check the layout before replay. Waymark checks the recorded app when known, but a different control in the same app can occupy the box.

### Data and upgrades

Mac data stays in `~/.waymark/`, including `profiles/` and `waymark-take.json`. Windows uses `%LOCALAPPDATA%\Waymark\`. Back up these folders before changing computers. Mac recordings can contain clipboard text and Accessibility labels. Keep them private. Build packages exclude these folders.

## Development

| Path | Purpose |
| --- | --- |
| [macos/Sources](macos/Sources) | Swift sources for the AppKit card, SwiftUI library, area editor, recording, and playback |
| [windows](windows) | Tkinter card, Windows overlay, input controller, and motion calculations |
| [build.py](build.py) | Version management, packaging, and checks |
| [tests](tests) | Version, packaging, motion, geometry, speed, and desktop window tests |

Run `python3 build.py check` on Mac or `py -3 build.py check` on Windows from a full checkout. Both run Python checks. Mac also type-checks the Swift app and tests area geometry and playback speed. On a logged-in Mac desktop run `python3 build.py ui-test` to exercise dragging, window order, click-through regions, hiding markers, and undo with fixture clicks. It briefly opens test windows without replaying a saved take.
