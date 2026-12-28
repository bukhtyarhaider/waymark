import Cocoa

extension AppController {
  static let loopSize = CGSize(width: 160, height: 160)
  static let miniLoopSize = CGSize(width: 76, height: 76)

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

  private func makeLabel(_ text: String, _ font: NSFont, _ color: NSColor = Look.text, lines: Int = 1) -> NSTextField {
    let lbl = lines == 1 ? NSTextField(labelWithString: text) : NSTextField(wrappingLabelWithString: text)
    lbl.font = font
    lbl.textColor = color
    lbl.isSelectable = false
    lbl.maximumNumberOfLines = lines
    lbl.lineBreakMode = lines == 1 ? .byTruncatingTail : .byWordWrapping
    lbl.cell?.truncatesLastVisibleLine = true
    return lbl
  }

  func setupPanel() {
    let vis = NSScreen.screens.first?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
    let w: CGFloat = 362
    let h: CGFloat = 406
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
    panel.appearance = NSAppearance(named: .darkAqua)

    let root = NSView(frame: NSRect(origin: .zero, size: rect.size))
    root.wantsLayer = true
    root.layer?.backgroundColor = NSColor.clear.cgColor
    panel.contentView = root

    // Fixed-size panels use top-left design coordinates.
    func surface(_ size: NSSize, radius: CGFloat) -> NSView {
      let view = NSView(frame: NSRect(origin: .zero, size: size))
      view.wantsLayer = true
      view.layer?.backgroundColor = Look.matPattern.cgColor
      view.layer?.cornerRadius = radius
      view.layer?.masksToBounds = true
      view.layer?.borderWidth = 1
      view.layer?.borderColor = Look.line.cgColor
      root.addSubview(view)
      return view
    }
    expandedBox = surface(rect.size, radius: 26)
    miniBox = surface(NSSize(width: 256, height: 48), radius: 24)
    miniBox.isHidden = true

    func place(_ view: NSView, _ x: CGFloat, _ y: CGFloat, _ width: CGFloat, _ height: CGFloat, in parent: NSView? = nil) {
      let host = parent ?? expandedBox!
      view.translatesAutoresizingMaskIntoConstraints = true
      view.frame = CGRect(x: x, y: host.bounds.height - y - height, width: width, height: height)
      host.addSubview(view)
    }
    func button(_ title: String, _ action: Selector, _ x: CGFloat, _ y: CGFloat, _ width: CGFloat,
                _ height: CGFloat = 28, size: CGFloat = 12, quiet: Bool = false) -> CardButton {
      let b = CardButton(title: title, target: self, action: action, fontSize: size, weight: quiet ? .medium : .semibold)
      b.setStyle(bg: quiet ? .clear : colBtn, fg: quiet ? colMuted : Look.text)
      b.layer?.cornerRadius = height / 2
      place(b, x, y, width, height)
      return b
    }
    func box(_ color: NSColor, radius: CGFloat, _ x: CGFloat, _ y: CGFloat, _ width: CGFloat, _ height: CGFloat) -> NSView {
      let view = NSView()
      view.wantsLayer = true
      view.layer?.backgroundColor = color.cgColor
      view.layer?.cornerRadius = radius
      place(view, x, y, width, height)
      return view
    }

    // Loop leans on the top left corner of the card. His name and what he says stand beside him.
    place(makeLabel("Loop", Look.dots(27), Look.teal), 142, 11, 84, 32)
    let about = button("i", #selector(onAbout), 262, 12, 26, 26, quiet: true)
    about.toolTip = "About Loop and Waymark"
    about.setAccessibilityLabel("About Loop and Waymark")
    earsBtn = button("", #selector(onEarsMenu), 234, 12, 26, 26, quiet: true)
    earsBtn.image = NSImage(systemSymbolName: "mic.fill", accessibilityDescription: nil)
    earsBtn.imagePosition = .imageOnly
    paintEars()
    let minimize = button("−", #selector(onToggleCollapse), 290, 12, 26, 26, size: 16, quiet: true)
    minimize.toolTip = "Compact mode"
    minimize.setAccessibilityLabel("Compact mode")
    let quit = button("×", #selector(onQuit), 320, 12, 26, 26, size: 16, quiet: true)
    quit.toolTip = "Quit Waymark v\(WAYMARK_VERSION)"
    quit.setAccessibilityLabel("Quit Waymark")
    statusDot = box(Look.teal, radius: 4, 144, 50, 8, 8)
    statusLabel = makeLabel("", Look.font(11.5, .semibold))
    place(statusLabel, 156, 45, 192, 17)

    bubble = box(Look.up, radius: 15, 140, 68, 208, 72)
    bubble.layer?.maskedCorners = [.layerMinXMinYCorner, .layerMaxXMinYCorner, .layerMaxXMaxYCorner] // the square corner points at Loop
    lineLabel = makeLabel("", Look.font(13, .semibold))
    place(lineLabel, 10, 9, 190, 18, in: bubble)
    subLabel = makeLabel("", Look.font(11.5), Look.hex("#c3d0d0"), lines: 2)
    place(subLabel, 10, 28, 190, 34, in: bubble)

    // The clipboard: the job in hand.
    _ = box(Look.card, radius: 18, 12, 150, 338, 96)
    profileBtn = button("Unsaved job ▾", #selector(onOpenProfileMenu), 22, 159, 170, 29, size: 13)
    libraryBtn = button("Jobs", #selector(onLibrary), 198, 159, 66, 29)
    libraryBtn.toolTip = "Every job Loop knows"
    areasBtn = button("Areas", #selector(onReviewClickAreas), 270, 159, 70, 29)
    areasBtn.toolTip = "Where Loop may click"
    feedLabel = makeLabel("", Look.font(11.5), Look.hex("#d4dddc"), lines: 2)
    place(feedLabel, 26, 196, 312, 34)
    progressTrack = box(Look.up, radius: 2, 28, 236, 306, 4)
    progressFill = NSView(frame: CGRect(x: 0, y: 0, width: 0, height: 4))
    progressFill.wantsLayer = true
    progressFill.layer?.backgroundColor = Look.teal.cgColor
    progressFill.layer?.cornerRadius = 2
    progressTrack.addSubview(progressFill)

    runBtn = button("Start", #selector(onRunOrPause), 12, 256, 150, 40, size: 14)
    stopBtn = button("Stop", #selector(onStop), 170, 256, 70, 40, size: 13)
    recBtn = button("Record", #selector(onToggleRecord), 248, 256, 102, 40, size: 13)
    permBtn = button("Hand over keys", #selector(onOpenSettings), 12, 256, 150, 40, size: 13)
    permBtn.setStyle(bg: Look.teal, fg: Look.ink)
    place(makeLabel("Rounds", Look.font(11.5, .medium), colMuted), 18, 311, 46, 18)
    let minus = button("−", #selector(onRepMinus), 64, 305, 28, 28, size: 15)
    minus.setAccessibilityLabel("Decrease repeat count")
    repeatField = NSTextField(string: String(repeatCount))
    repeatField.delegate = self
    repeatField.formatter = RepeatFormatter()
    repeatField.alignment = .center
    repeatField.font = Look.font(13, .semibold)
    repeatField.textColor = Look.text
    repeatField.isBezeled = false
    repeatField.drawsBackground = false
    repeatField.focusRingType = .none
    repeatField.setAccessibilityLabel("Repeat count")
    repeatField.toolTip = "Type how many rounds, from 1 to 500"
    place(repeatField, 93, 310, 34, 18)
    let plus = button("+", #selector(onRepPlus), 128, 305, 28, 28, size: 15)
    plus.setAccessibilityLabel("Increase repeat count")
    styleBtn = button("Style", #selector(onCycleStyle), 164, 305, 88, 28, size: 11.5)
    styleBtn.toolTip = "How the hand moves: Smarter, Learned, Explore or Rigid"
    speedBtn = button("Speed", #selector(onSpeedMenu), 258, 305, 92, 28, size: 11.5)
    speedBtn.toolTip = "Pointer speed for playback and Test. Clicks, waits and drags keep their timing."
    timeSavedBtn = button("Saved 0s", #selector(onOpenTimeSaved), 12, 341, 236, 28, size: 11.5)
    timeSavedBtn.setStyle(bg: Look.card)
    timeSavedBtn.dims = false
    timeSavedBtn.setAccessibilityLabel("Time sheet")
    mailBtn = button("Home", #selector(onOpenFamilyWall), 254, 341, 96, 28, size: 11.5)
    testBtn = button("Test", #selector(onTest), 10, 373, 53, 26, quiet: true)
    linesBtn = button("Lines: On", #selector(onToggleLines), 64, 373, 78, 26, quiet: true)
    clearBtn = button("Clear", #selector(onClearLines), 144, 373, 55, 26, quiet: true)
    clearBtn.toolTip = "Clear on-screen trails"
    loadBtn = button("Import", #selector(onImportFlow), 203, 373, 66, 26, quiet: true)
    saveProfileBtn = button("Save as", #selector(onSaveProfilePrompt), 271, 373, 78, 26, quiet: true)
    idleControls = [minus, plus, styleBtn, speedBtn, libraryBtn, loadBtn, about, mailBtn, earsBtn]

    miniBtn = CardButton(title: "Loop", target: self, action: #selector(onToggleCollapse), fontSize: 12, weight: .semibold)
    miniBtn.setStyle(bg: .clear)
    miniBtn.layer?.cornerRadius = 16
    miniBtn.draggable = true
    miniBtn.toolTip = "Drag to move · Click to expand"
    place(miniBtn, 62, 8, 146, 32, in: miniBox)
    miniPlayBtn = CardButton(title: "▶", target: self, action: #selector(onRunOrPause))
    miniPlayBtn.layer?.cornerRadius = 17
    place(miniPlayBtn, 215, 7, 34, 34, in: miniBox)

    // His own small window lets him stick out over the edge. Clicks pass through him while he works.
    loopWindow = NSPanel(contentRect: NSRect(origin: .zero, size: Self.loopSize), styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    loopWindow.isOpaque = false
    loopWindow.backgroundColor = .clear
    loopWindow.hasShadow = false
    loopWindow.level = panel.level
    loopWindow.hidesOnDeactivate = false
    loopWindow.collectionBehavior = panel.collectionBehavior
    loopView = LoopView(frame: NSRect(origin: .zero, size: Self.loopSize))
    loopView.autoresizingMask = [.width, .height]
    loopView.onPoke = { [weak self] in self?.pokeLoop() }
    loopWindow.contentView?.addSubview(loopView)
    panel.companion = loopWindow
    seatLoop()
    panel.orderFrontRegardless()
  }

  /// Puts Loop on the corner of the card, or at the head of the compact bar.
  func seatLoop() {
    let size = collapsed ? Self.miniLoopSize : Self.loopSize
    let top = collapsed ? 13.0 : 44.0
    loopWindow.setFrame(NSRect(x: panel.frame.minX - (collapsed ? 6 : 8), y: panel.frame.maxY + top - size.height,
                               width: size.width, height: size.height), display: true)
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
