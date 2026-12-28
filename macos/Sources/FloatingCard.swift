import Cocoa

extension AppController {
  func setupOverlay() {
    let frame = NSScreen.screens.first?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
    let overlay = FloatingPanel(contentRect: frame, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    overlay.becomesKeyOnlyIfNeeded = true
    overlay.isMovable = false
    overlay.hidesOnDeactivate = false
    overlayWin = overlay
    overlayWin.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.statusWindow)))
    overlayWin.isOpaque = false
    overlayWin.backgroundColor = .clear
    overlayWin.hasShadow = false
    overlayWin.ignoresMouseEvents = true
    overlayWin.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
    overlayView = OverlayView(frame: NSRect(origin: .zero, size: frame.size))
    overlayWin.contentView = overlayView
    overlayWin.orderFrontRegardless()
  }

  private func makeLabel(_ text: String, size: CGFloat, weight: NSFont.Weight = .regular, color: NSColor = .white) -> NSTextField {
    let lbl = NSTextField(labelWithString: text)
    lbl.font = NSFont.systemFont(ofSize: size, weight: weight)
    lbl.textColor = color
    lbl.lineBreakMode = .byTruncatingTail
    lbl.translatesAutoresizingMaskIntoConstraints = false
    return lbl
  }

  func setupPanel() {
    let vis = NSScreen.screens.first?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
    let w: CGFloat = 362
    let h: CGFloat = 338
    let rect = NSRect(x: vis.maxX - w - 24, y: vis.minY + 24, width: w, height: h)

    panel = FloatingPanel(contentRect: rect, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
    panel.isFloatingPanel = true
    panel.level = NSWindow.Level(rawValue: overlayWin.level.rawValue + 2)
    panel.hidesOnDeactivate = false
    panel.isMovableByWindowBackground = true
    panel.isOpaque = false
    panel.backgroundColor = .clear
    panel.hasShadow = true
    panel.becomesKeyOnlyIfNeeded = true

    let root = NSView(frame: NSRect(origin: .zero, size: rect.size))
    root.wantsLayer = true
    root.layer?.backgroundColor = NSColor.clear.cgColor
    panel.contentView = root

    // Fixed-size panels use top-left design coordinates.
    func surface(_ size: NSSize, radius: CGFloat) -> NSView {
      let view = NSView(frame: NSRect(origin: .zero, size: size))
      view.wantsLayer = true
      view.layer?.backgroundColor = colBg.cgColor
      view.layer?.cornerRadius = radius
      view.layer?.borderWidth = 1
      view.layer?.borderColor = NSColor(white: 1, alpha: 0.16).cgColor
      root.addSubview(view)
      return view
    }
    expandedBox = surface(rect.size, radius: 20)
    miniBox = surface(NSSize(width: 238, height: 46), radius: 23)
    miniBox.isHidden = true

    func place(_ view: NSView, _ x: CGFloat, _ y: CGFloat, _ width: CGFloat, _ height: CGFloat, in parent: NSView? = nil) {
      let host = parent ?? expandedBox!
      view.translatesAutoresizingMaskIntoConstraints = true
      view.frame = CGRect(x: x, y: host.bounds.height - y - height, width: width, height: height)
      host.addSubview(view)
    }
    func button(_ title: String, _ action: Selector, _ x: CGFloat, _ y: CGFloat, _ width: CGFloat,
                _ height: CGFloat = 28, size: CGFloat = 12, quiet: Bool = false) -> CardButton {
      let b = CardButton(title: title, target: self, action: action, fontSize: size, weight: .semibold)
      b.setStyle(bg: quiet ? .clear : colBtn, fg: quiet ? colMuted : .white)
      place(b, x, y, width, height)
      return b
    }
    let icon = NSImageView(image: NSApp.applicationIconImage)
    place(icon, 12, 10, 30, 30)
    place(makeLabel("Waymark", size: 15, weight: .bold), 46, 15, 79, 21)
    statusDot = NSView()
    statusDot.wantsLayer = true
    statusDot.layer?.cornerRadius = 4
    place(statusDot, 130, 21, 8, 8)
    statusLabel = makeLabel("", size: 11, weight: .semibold)
    place(statusLabel, 144, 17, 122, 17)
    let about = button("i", #selector(onAbout), 268, 11, 22, quiet: true)
    about.toolTip = "About Waymark"
    about.setAccessibilityLabel("About Waymark")
    let minimize = button("−", #selector(onToggleCollapse), 294, 11, 26, size: 16, quiet: true)
    minimize.toolTip = "Compact mode"
    minimize.setAccessibilityLabel("Compact mode")
    let quit = button("×", #selector(onQuit), 324, 11, 26, size: 16, quiet: true)
    quit.toolTip = "Quit Waymark v\(WAYMARK_VERSION)"
    quit.setAccessibilityLabel("Quit Waymark")

    let inset = NSView()
    inset.wantsLayer = true
    inset.layer?.backgroundColor = NSColor(white: 1, alpha: 0.05).cgColor
    inset.layer?.cornerRadius = 13
    place(inset, 14, 49, 334, 95)
    profileBtn = button("Unsaved ▾", #selector(onOpenProfileMenu), 24, 57, 163, 29, size: 13)
    libraryBtn = button("Library", #selector(onLibrary), 193, 57, 73, 29)
    libraryBtn.setStyle(fg: NSColor(srgbRed: 0.60, green: 0.79, blue: 1, alpha: 1))
    areasBtn = button("Areas", #selector(onReviewClickAreas), 272, 57, 66, 29)
    areasBtn.toolTip = "Review click areas for the current take"
    feedLabel = makeLabel("", size: 11.5, weight: .medium, color: NSColor(white: 0.87, alpha: 1))
    feedLabel.maximumNumberOfLines = 2
    feedLabel.cell?.wraps = true
    place(feedLabel, 27, 94, 308, 39)
    subLabel = makeLabel("", size: 11.5, weight: .medium, color: colMuted)
    place(subLabel, 17, 151, 330, 18)
    runBtn = button("Start", #selector(onRunOrPause), 14, 177, 144, 38, size: 14)
    stopBtn = button("Stop", #selector(onStop), 166, 177, 70, 38, size: 13)
    recBtn = button("Record", #selector(onToggleRecord), 244, 177, 104, 38, size: 13)
    permBtn = button("Grant access", #selector(onOpenSettings), 14, 177, 144, 38, size: 13)
    permBtn.setStyle(bg: colCobalt)
    place(makeLabel("Repeat", size: 11.5, weight: .medium, color: colMuted), 15, 232, 44, 18)
    let minus = button("−", #selector(onRepMinus), 60, 226, 26, 29, size: 15)
    minus.setAccessibilityLabel("Decrease repeat count")
    repeatField = NSTextField(string: String(repeatCount))
    repeatField.delegate = self
    repeatField.formatter = RepeatFormatter()
    repeatField.alignment = .center
    repeatField.font = .monospacedDigitSystemFont(ofSize: 13, weight: .semibold)
    repeatField.appearance = NSAppearance(named: .darkAqua)
    repeatField.setAccessibilityLabel("Repeat count")
    repeatField.toolTip = "Type a repeat count from 1 to 500"
    place(repeatField, 86, 230, 34, 21)
    let plus = button("+", #selector(onRepPlus), 120, 226, 26, 29, size: 15)
    plus.setAccessibilityLabel("Increase repeat count")
    styleBtn = button("Style", #selector(onCycleStyle), 152, 226, 93, 29, size: 11.5)
    styleBtn.toolTip = "Cycle through Smarter, Learned, Explore and Rigid"
    speedBtn = button("Speed", #selector(onSpeedMenu), 251, 226, 97, 29, size: 11.5)
    speedBtn.toolTip = "Pointer speed for playback and Test. Clicks, waits and drags keep their timing."
    timeSavedBtn = button("★ Saved 0s · Next 1m (0%)", #selector(onOpenTimeSaved), 14, 263, 334, 28, size: 11.5)
    timeSavedBtn.setStyle(bg: NSColor(white: 1, alpha: 0.06), fg: NSColor(srgbRed: 0.99, green: 0.84, blue: 0.35, alpha: 1.0))
    timeSavedBtn.setAccessibilityLabel("Time saved and milestones")
    let rule = NSBox()
    rule.boxType = .separator
    place(rule, 15, 299, 332, 1)
    testBtn = button("Test", #selector(onTest), 10, 304, 53, quiet: true)
    linesBtn = button("Lines: On", #selector(onToggleLines), 64, 304, 78, quiet: true)
    clearBtn = button("Clear", #selector(onClearLines), 144, 304, 55, quiet: true)
    clearBtn.toolTip = "Clear on-screen trails"
    loadBtn = button("Import", #selector(onImportFlow), 203, 304, 66, quiet: true)
    saveProfileBtn = button("Save as", #selector(onSaveProfilePrompt), 271, 304, 78, quiet: true)
    idleControls = [minus, plus, styleBtn, speedBtn, libraryBtn, loadBtn, about, timeSavedBtn]

    miniBtn = CardButton(title: "Waymark", target: self, action: #selector(onToggleCollapse), fontSize: 12, weight: .semibold)
    miniBtn.setStyle(bg: .clear)
    miniBtn.draggable = true
    miniBtn.toolTip = "Drag to move · Click to expand"
    place(miniBtn, 9, 7, 180, 32, in: miniBox)
    miniPlayBtn = CardButton(title: "▶", target: self, action: #selector(onRunOrPause))
    miniPlayBtn.layer?.cornerRadius = 17
    place(miniPlayBtn, 197, 6, 34, 34, in: miniBox)
    panel.orderFrontRegardless()
  }

  func panelRectInCG() -> CGRect {
    let primaryH = CGDisplayBounds(CGMainDisplayID()).height
    let f = panel.frame
    let box = collapsed ? miniBox.frame : expandedBox.frame
    let wx = f.origin.x + box.origin.x
    let wy = f.origin.y + box.origin.y
    let top = primaryH - (wy + box.height)
    return CGRect(x: wx, y: top, width: box.width, height: box.height)
  }
}
