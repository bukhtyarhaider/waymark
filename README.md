<img src="assets/loop/calm.png" width="180" alt="Loop, a teal felt ball holding a glowing cursor and a clipboard" align="right">

# Waymark

Waymark is a floating desktop recorder and player for **macOS and Windows**. Loop, the brother who left Zoop & Co. to work for himself, watches a job once, repeats it, and counts the time you got back. It runs locally. The release number lives in [VERSION](VERSION). No Node.js, browser, server, or API key is required.

## Downloads

[Download Waymark for Windows and macOS](https://github.com/bukhtyarhaider/waymark/releases/latest) · [MIT License](LICENSE) · [Code signing policy](#code-signing-policy)

### Code signing policy

Windows installers through v1.4.0 are unsigned. We are applying for free Windows signing through the SignPath Foundation. Approval is pending. The following attribution applies only to releases explicitly marked as signed under this program.

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

[Bukhtyar Haider Khan](https://github.com/bukhtyarhaider) is the committer, reviewer and release approver. External contributions require review. Signing requires multi-factor authentication for project members, a verifiable GitHub Actions build and manual approval of each signing request. The Foundation would appear as the Windows certificate publisher. macOS builds use an ad hoc signature.

### Privacy policy

Waymark stores recordings and settings locally. It does not send recordings or telemetry to a server. Recording can capture typed text, clipboard contents, pointer movements and window details. Avoid recording passwords. Dictation is off until you switch it on; the microphone is open only while you hold the key, sound is never saved, and speech is recognized on your computer. Exported files may contain that data. Share them only with trusted recipients.

Playback can enter data into websites or other apps you choose. Those services handle that data under their own policies. Opening the project or support link takes you to [GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). To remove saved data, quit Waymark and remove the recordings and profiles you no longer need from the local folders listed below. Delete any exported copies separately.

## Build

Run commands from the repository root. Builds write to `build/` and leave the installed app and recordings alone.

| Goal | Double-click | Terminal |
| --- | --- | --- |
| Mac app on a Mac | [Build-Mac.command](Build-Mac.command) | `python3 build.py mac` |
| Windows installer on Windows | [Build-Windows.bat](Build-Windows.bat) | `py -3 build.py windows` |
| Mac app and Windows build kit on a Mac | | `python3 build.py` |

### Mac

1. Install Xcode Command Line Tools 26 or newer once with `xcode-select --install`. Check `python3 --version` and `xcrun swiftc --version`.
2. Double-click **Build-Mac.command**. If Finder cannot run it, use `python3 build.py mac`.
3. Open `build/Waymark-<version>-macOS-arm64.zip` on Apple silicon or the corresponding `x86_64` archive on Intel. The build targets the current Mac architecture.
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

Loop runs Waymark. He grew up at Zoop & Co. with fifteen brothers who make films, was the one doing the same thing over and over in the corner, and moved out to do that for a living. The first start introduces him; **i** on the card brings the introduction back.

1. Choose **Test** to check motion and trails. Type how many **Rounds**, from 1 to 500, or use − and +. Leaving the field blank restores the last valid count. Start with 1 for a new job.
2. Choose **Record**, do the job once, and choose **Done**. Name the job to keep it under **Jobs**. Review where Loop may click under **Areas**.
3. Restore the target window and choose **Start**. **F8** pauses and resumes. **Escape** or **Stop** ends the run. Moving the mouse stops playback on Mac and pauses it on Windows.
4. Choose **−** to fold the card into a small bar. Drag it to move it, click it to open the card again. Its playback button works on both platforms.

The card shows what Loop is doing, what he thinks about it, the current and next step, the time saved so far and, after the first round, about how long the run still takes.

Both platforms support saved jobs, click areas, drags, clipboard actions, playback, trails, the time sheet and the family wall. Windows also records keyboard taps, shortcuts, right and middle clicks and scrolling. The Mac app also provides Accessibility target matching. Record jobs on the platform where they will run; Windows rejects Mac takes rather than replaying Mac shortcuts or targets incorrectly.

### Dictation

Hold **`** (the key under Esc), talk, and let go. Loop hops up with a paw at his ear while he listens, then types what you said where your cursor is. A short tap still types the character, **Esc** while holding cancels, and the clipboard stays as it was.

The microphone button on the card switches it on and off and picks the language. It is off at first. While it is off nothing of it runs: no key hook, no microphone, no speech model.

| | Mac | Windows |
| --- | --- | --- |
| Needs | macOS 26 or newer, Accessibility, Microphone | A one-time download, 574 MB or 190 MB |
| Recognizer | Apple's on-device model, in a small helper process that ends when you switch dictation off | [whisper.cpp](https://github.com/ggml-org/whisper.cpp) in a process of its own. It leaves memory after five minutes without a word and when you switch dictation off |
| Languages | English · Roman Urdu and Hindi with English mixed in · Hindi script, which is rougher | English · Roman Urdu and Hindi · Urdu script · Hindi script |

On Mac, macOS fetches a language from Apple the first time you pick it. On Windows the model and the engine come from huggingface.co and github.com, are checked against known SHA-256 sums, and live in `%LOCALAPPDATA%\Waymark\ears`. **Delete the downloaded model** in the same menu and the uninstaller both remove them.

### Time sheet and family wall

Waymark tracks how long it works (without pauses and **Test** runs) and compares that with an estimate of the same work by hand, based on each step's recorded timing, pointer distance, action type and the overhead of repeating.

- **Saved** on the card opens the time sheet: today, the last 7 and 30 days, everything since the start, the jobs that saved the most, the latest runs, and an estimate for the loaded job.
- After the first saved minute, hour and day, Loop celebrates with confetti, a chime and his voice. **Replay** and **Preview celebration** show it again. **Voice and chime** and **Confetti** switch them off separately. The confetti stays away when the system is set to reduce motion.
- **Home** on the card opens the family wall. Each brother sends one postcard when Loop reaches a number of runs, steps or saved time. New mail turns the button into **Mail**. Runs from before 2.0.0 count.
- **Write home** copies a short report of the week to the clipboard. Nothing is sent anywhere.
- The history is stored in `~/.waymark/time-saved.json` on Mac and `%LOCALAPPDATA%\Waymark\time-saved.json` on Windows and survives upgrades. **Reset** clears it and leaves the jobs alone.

### Review areas and drags

On Windows, open **Areas**. **Selected step**, **Show all areas**, **Marked areas**, and **Hide markers** control the desktop preview. Select a click and choose **Mark area** or **Adjust area**. Drag inside an existing box to move it or use a corner to resize. Select a recorded drag and choose **Edit drag** to move its pickup or drop marker. **Undo** reverses the last edit and **Save changes** applies the draft.

On Mac, drag a marked area's blue border to move it or a corner to resize it in either **Selected step** or **All areas**.

### Windows movement, speed and recovery

**Speed** offers **0.75×**, **1×**, **1.25×** and **1.5×**, matching Mac. It changes pointer travel for playback and Test. Recorded waits, click settling, clipboard timeouts and drag durations keep their timing. The preference is saved on this computer.

**Smarter** movement uses varied acceleration and deceleration, subtle path/timing variation and occasional short corrections before landing. Unmarked clicks still land at the exact recorded position; click areas retain their explicit bounds. This is a movement style, not a guarantee that movement is indistinguishable from a person's.

Mouse sensitivity sits in the **Speed** menu. It defaults to **Balanced**, with **Strict** and **Tolerant** choices. Detection accounts for display scale and accumulates external movement over a short window to tolerate brief jitter. Waymark tags its own mouse input so it does not count toward interference detection. This does not change Windows mouse settings or block your input.

Mouse interference pauses the flow at its current step. Check the target and choose **Resume** (or **F8**) to restore focus and pointer position, then continue after a three-second countdown. Finished clicks and clipboard actions are not repeated. An interrupted drag releases its button and offers **Retry step**; restore the affected control before explicitly retrying. **Restart** begins again at the first step. **Escape** or **Stop** cancels playback immediately. These playback controls require the target app's layout to remain suitable for the pending action.

### Import, export and developer information

Use **Import** on the card or under **Jobs** to open a `.waymark.json` file. Each import creates a new job with a new ID; repeated names receive a numeric suffix. Importing loads the job for review and never starts it automatically. Existing profile JSON and take JSON are also accepted.

Use **Export** in the menu under the job name, or for a selected job under **Jobs**, to save its name, steps, click areas, screen size and motion settings. Exports can include typed or clipboard text. Keep shared files private. Flows are intended for the platform where they were recorded; the other platform rejects them. Files over 20 MB, unsupported format versions and invalid actions are rejected.

Choose **i** on the card for the version, developer **Bukhtyar Haider**, and a link to the project. The Windows setup title, Installed apps publisher, and executable company fields use [APP_INFO.json](APP_INFO.json). The Windows build checks both executables and the installed publisher before packaging. Unsigned builds may still show “Unknown publisher” in Windows security prompts. Verified publisher identity requires trusted code signing.

### Windows jobs, areas and steps

- Choose **Record**, perform the task, then **Done**. Name the job to keep it under **Jobs**, or cancel to retain just the latest take. **Save as** creates a named copy. **Jobs** loads, renames and deletes saved jobs; the menu under the job name switches between them.
- Open **Areas** to inspect the numbered actions and their times. Select a click and choose **Mark area**, then drag a safe rectangle on the primary display. Escape cancels drawing. **Remove**, **Undo**, **Save changes** and **Cancel** apply to the edit session. Saving updates the loaded job and latest take; a new recording needs **Save as** to keep it under Jobs.
- Record **Ctrl+C**, **Ctrl+X**, **Ctrl+V**, typing, Tab, Enter and other keyboard shortcuts in the target app. Playback copies fresh data from the source and pastes the current clipboard. A recorded copy button creates a clipboard checkpoint. A copy that does not change the clipboard stops playback after five seconds instead of silently pasting stale data.
- Playback preserves the recorded gaps between actions. Unmarked clicks use their exact position; only explicitly marked areas allow different landing points. Rounds default to 1. Escape stops playback, and held drag buttons and shortcut modifiers are released when playback is interrupted.
- Windows profiles live in `%LOCALAPPDATA%\Waymark\profiles\`. Existing click-only Windows takes remain loadable. Keep the target app and controls in the same positions, on the primary display, and move the Waymark card away from targets. Areas scale with screen size; they do not follow moving windows.

Windows stores keyboard input in local profile files, including typed text. Avoid recording passwords or other private text. This version records key taps and click/drag actions, rather than arbitrary simultaneous held-key gestures or IME composition.

### Mac click areas

- Open **Areas** on the card or choose a numbered click under **Jobs**. The original step numbers include intervening clipboard actions and drags.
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
| [macos/Ears](macos/Ears) | The Mac helper that listens. It is the only part that uses the Speech framework |
| [windows](windows) | Tkinter card, Windows overlay, input controller, and motion calculations |
| [assets](assets) | Loop, his brothers and the fonts for both apps. [family.json](assets/family.json) holds the story, every line Loop says, and when each postcard comes |
| [build.py](build.py) | Version management, packaging, and checks |
| [tests](tests) | Version, packaging, motion, geometry, speed, and desktop window tests |

Run `python3 build.py check` on Mac or `py -3 build.py check` on Windows from a full checkout. Both run Python checks. Mac also type-checks the Swift app and tests area geometry and playback speed. On a logged-in Mac desktop run `python3 build.py ui-test` to exercise dragging, window order, click-through regions, hiding markers, and undo with fixture clicks. It briefly opens test windows without replaying a saved take.

`WAYMARK_DATA` points the Mac app at another data folder for testing. The Doto and Geist fonts are included under the SIL Open Font License; the license texts sit next to them in [assets/fonts](assets/fonts).
