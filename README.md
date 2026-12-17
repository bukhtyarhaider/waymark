# Waymark

Waymark is a floating desktop recorder and player for **macOS and Windows**. It runs locally. The release number lives in [VERSION](VERSION), starting at **1.0.0**. No Node.js, browser, server, or API key is required.

## Build

Run commands from the repository root. Builds write to `build/` and leave the installed app and recordings alone.

| Goal | Double-click | Terminal |
| --- | --- | --- |
| Mac app on a Mac | [Build-Mac.command](Build-Mac.command) | `python3 build.py mac` |
| Windows executable on Windows | [Build-Windows.bat](Build-Windows.bat) | `py -3 build.py windows` |
| Mac app and Windows build kit on a Mac | | `python3 build.py` |

### Mac

1. Install Xcode Command Line Tools once with `xcode-select --install`. Check `python3 --version` and `xcrun swiftc --version`.
2. Double-click **Build-Mac.command**. If Finder cannot run it, use `python3 build.py mac`.
3. Open `build/Waymark-1.0.0-macOS-arm64.zip` on Apple silicon or the corresponding `x86_64` archive on Intel. The build targets the current Mac architecture.
4. Quit the old Waymark, move **Waymark.app** to `~/Applications/`, and open it. The local build uses an ad hoc signature. Public distribution requires separate Developer ID signing and notarization.
5. Under **System Settings → Privacy & Security**, enable Waymark in **Accessibility** and **Input Monitoring**. If an update shows **Needs access** or **Input unavailable**, toggle the corresponding entry off and on and reopen Waymark.

### Windows

1. On Windows 10 or 11, install 64-bit Python 3.12 with Tkinter, pip, and the Python launcher.
2. Open the repository or extract `Waymark-1.0.0-Windows-build-kit.zip` and open its **Waymark** folder.
3. Double-click **Build-Windows.bat**. The first build needs internet access for the dependencies in [windows/requirements.txt](windows/requirements.txt). It creates an isolated environment in `build/.venv`, packages the app, and briefly opens a test window.
4. Run `build/Waymark-1.0.0-Windows.exe`. You can copy this standalone file to another Windows PC without installing Python there.

The Windows kit contains the build files. The EXE is compiled on Windows. On Windows without the Python launcher, use `python build.py windows`.

### Build both native apps with GitHub Actions

Once [the workflow](.github/workflows/desktop.yml) is on your repository's default branch, open **Actions → Build Waymark → Run workflow**, select your branch, and run it. Download the **Waymark-macOS** and **Waymark-Windows** artifacts from the completed run. The jobs use separate Mac and Windows runners. Manual runs and branch/PR builds only upload workflow artifacts without publishing a release.

To automatically build and publish a GitHub Release with both `Waymark-<version>-macOS-<arch>.zip` and `Waymark-<version>-Windows.exe` attached, push a `v*` tag matching [VERSION](VERSION):

```bash
git tag "v$(cat VERSION)"
git push origin "v$(cat VERSION)"
```

## Versions

Builds read [VERSION](VERSION) without changing it. Bump once per release, commit the updated file, and build both platforms from the same commit. Each example starts from 1.0.0. On Windows replace `python3` with `py -3`.

| Change | Command | Example |
| --- | --- | --- |
| Bug fix, polish, or small update | `python3 build.py version --bump patch` | 1.0.1 |
| New feature | `python3 build.py version --bump minor` | 1.1.0 |
| Major redesign or new generation | `python3 build.py version --bump major` | 2.0.0 |

For a future major release, first create a separate branch, for example `git switch -c feat/waymark-v2`. Use `python3 build.py version` to check the current number. The filename and native app metadata use the same value.

## Use Waymark

1. Choose **Test** to check motion and trails. Set **Repeat** to **1×** for a new workflow.
2. Choose **Record**, click a harmless control, and check the counter before choosing **Done**. On Mac, save the profile and optionally review its click areas.
3. Restore the target window and choose **Start**. Move the pointer to interrupt playback or use **Stop**.
4. Choose **−** in the header to minimize. Drag the compact status text to move it. Click the text to expand. On Mac, the separate playback button stays usable.

Both platforms record pointer movement and left clicks, replay workflows, and display trails. Windows saves the latest take and supports loading click-only JSON. The Mac app also supports drag gestures, clipboard actions, the profile Library, playback speed, and area editing. Record workflows on the platform where they will run.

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
