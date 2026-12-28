import Cocoa

final class RepeatFormatter: Formatter {
  static let range = 1...500

  override func string(for obj: Any?) -> String? { obj as? String }

  override func getObjectValue(_ obj: AutoreleasingUnsafeMutablePointer<AnyObject?>?,
                               for string: String, errorDescription error: AutoreleasingUnsafeMutablePointer<NSString?>?) -> Bool {
    obj?.pointee = string as NSString
    return true
  }

  override func isPartialStringValid(_ value: String, newEditingString: AutoreleasingUnsafeMutablePointer<NSString?>?,
                                     errorDescription: AutoreleasingUnsafeMutablePointer<NSString?>?) -> Bool {
    if value.isEmpty { return true }
    guard let count = Int(value) else { return false }
    return Self.range.contains(count) && value == String(count)
  }
}

extension AppController: NSTextFieldDelegate {
  func controlTextDidChange(_ notification: Notification) {
    guard mode == .idle, let count = Int(repeatField.stringValue), RepeatFormatter.range.contains(count) else { return }
    repeatCount = count
    updateUI()
  }

  func controlTextDidEndEditing(_ notification: Notification) {
    repeatField.stringValue = String(repeatCount)
  }

  func updateUI(customSub: String? = nil) {
    if mode != .idle && repeatField.currentEditor() != nil { panel.makeFirstResponder(nil) }
    repeatField.isEnabled = mode == .idle
    if repeatField.currentEditor() == nil { repeatField.stringValue = String(repeatCount) }
    styleBtn.setStyle(title: "Style: \(styleLabels[styleIdx])")
    speedBtn.setStyle(title: "Speed " + playbackSpeed.multiplier + " ▾")
    speedBtn.setAccessibilityLabel("Playback speed, " + playbackSpeed.label + ", " + playbackSpeed.multiplier)
    linesBtn.setStyle(title: overlayView.showLines ? "Lines: On" : "Lines: Off")
    let readyForInput = hasPermission && canMonitorInput
    permBtn.isHidden = readyForInput || mode != .idle
    runBtn.isHidden = !permBtn.isHidden
    idleControls.forEach { $0.isEnabled = mode == .idle }
    areasBtn.isEnabled = mode == .idle && take?.clicks.contains(where: { $0.canMarkArea }) == true

    let statusText: String
    let statusColor: NSColor
    let dotColor: NSColor
    let defaultSub: String

    switch mode {
    case .recording:
      statusText = "Recording · " + countLabel(recClicks.filter { $0.isClick }.count, "click")
      statusColor = NSColor(srgbRed: 0.99, green: 0.65, blue: 0.65, alpha: 1.0)
      dotColor = colRed
      defaultSub = "Click the controls in order · Done to save"
      runBtn.setStyle(title: "Start", bg: colBtn, fg: colMuted)
      runBtn.isEnabled = false
      stopBtn.isEnabled = true
      recBtn.setStyle(title: "Done", bg: colRed, fg: .white)
      recBtn.isEnabled = true
      miniPlayBtn.setStyle(title: "■", bg: colRed, fg: .white)
    case .replaying:
      statusText = "Running · \(currentRep)/\(repeatCount)"
      statusColor = NSColor(srgbRed: 0.43, green: 0.91, blue: 0.72, alpha: 1.0)
      dotColor = NSColor(srgbRed: 0.06, green: 0.73, blue: 0.51, alpha: 1.0)
      defaultSub = "\(styleLabels[styleIdx]) · \(playbackSpeed.multiplier) · Esc/mouse stops · F8 pauses"
      runBtn.setStyle(title: "Pause", bg: colAmber, fg: .white)
      runBtn.isEnabled = true
      stopBtn.isEnabled = true
      recBtn.setStyle(title: "Record", bg: colBtn, fg: colMuted)
      recBtn.isEnabled = false
      miniPlayBtn.setStyle(title: "❚❚", bg: colAmber, fg: .white)
    case .paused:
      statusText = "Paused · \(currentRep)/\(repeatCount)"
      statusColor = NSColor(srgbRed: 0.99, green: 0.83, blue: 0.30, alpha: 1.0)
      dotColor = colAmber
      defaultSub = "Click Resume to continue or Stop to cancel"
      runBtn.setStyle(title: "Resume", bg: colCobalt, fg: .white)
      runBtn.isEnabled = true
      stopBtn.isEnabled = true
      recBtn.setStyle(title: "Record", bg: colBtn, fg: colMuted)
      recBtn.isEnabled = false
      miniPlayBtn.setStyle(title: "▶", bg: colCobalt, fg: .white)
    case .testing:
      statusText = "Testing"
      statusColor = NSColor(srgbRed: 0.58, green: 0.77, blue: 0.99, alpha: 1.0)
      dotColor = colCobalt
      defaultSub = "Drawing a sample curve beside this card (no clicks)"
      runBtn.isEnabled = false
      stopBtn.isEnabled = true
      recBtn.isEnabled = false
      miniPlayBtn.setStyle(title: "■", bg: colBtn, fg: .white)
    case .idle:
      if !hasPermission {
        statusText = "Needs access"
        statusColor = NSColor(srgbRed: 0.99, green: 0.83, blue: 0.30, alpha: 1.0)
        dotColor = colAmber
        defaultSub = "Enable Waymark in Privacy & Security → Accessibility"
      } else if !canMonitorInput {
        statusText = "Input unavailable"
        statusColor = NSColor(srgbRed: 0.99, green: 0.83, blue: 0.30, alpha: 1.0)
        dotColor = colAmber
        defaultSub = "Enable Input Monitoring, then reopen Waymark"
      } else if let t = take {
        statusText = "Ready"
        statusColor = NSColor(srgbRed: 0.58, green: 0.77, blue: 0.99, alpha: 1.0)
        dotColor = NSColor(srgbRed: 0.06, green: 0.73, blue: 0.51, alpha: 1.0)
        let count = t.clicks.filter { $0.isClick }.count
        if !t.hasRecordedInput {
          defaultSub = "Only clipboard changes captured · record the clicks again"
        } else if count == 0 {
          defaultSub = "Keyboard actions only · no click areas to review"
        } else {
          defaultSub = "Move the pointer during replay to stop."
        }
      } else {
        statusText = "Ready"
        statusColor = NSColor(srgbRed: 0.58, green: 0.77, blue: 0.99, alpha: 1.0)
        dotColor = NSColor(srgbRed: 0.37, green: 0.51, blue: 0.70, alpha: 1.0)
        defaultSub = "Click Test to verify, or Record to teach a task"
      }
      runBtn.setStyle(title: repeatCount > 1 ? "Start \(repeatCount)×" : "Start", bg: colCobalt, fg: .white)
      runBtn.isEnabled = readyForInput && take?.hasRecordedInput == true
      stopBtn.isEnabled = false
      recBtn.setStyle(title: "Record", bg: colBtn, fg: NSColor(srgbRed: 0.99, green: 0.65, blue: 0.65, alpha: 1.0))
      recBtn.isEnabled = readyForInput
      miniPlayBtn.setStyle(title: "▶", bg: colCobalt, fg: .white)
    }

    statusLabel.stringValue = statusText
    statusLabel.textColor = statusColor
    statusDot.layer?.backgroundColor = dotColor.cgColor
    subLabel.stringValue = customSub ?? defaultSub
    miniBtn.setStyle(title: "Waymark · \(statusText)")
    subLabel.toolTip = subLabel.stringValue
    miniPlayBtn.isEnabled = mode != .idle || runBtn.isEnabled
    miniPlayBtn.setAccessibilityLabel(mode == .recording ? "Finish recording" : mode == .testing ? "Stop test" : runBtn.title)
    testBtn.isEnabled = mode == .idle && hasPermission
    profileBtn.setStyle(title: "\(activeProfileName) ▾", bg: colBtn, fg: .white)
    profileBtn.toolTip = activeProfileName + " · Profile menu"
    profileBtn.isEnabled = (mode == .idle)
    saveProfileBtn.isEnabled = mode == .idle && take?.hasRecordedInput == true
    updateTimeSavedBadge()

    if mode == .recording {
      if recClicks.isEmpty {
        feedLabel.stringValue = "Live: waiting for clicks or ⌘C / ⌘V…"
      } else {
        let lastTwo = recClicks.suffix(2).enumerated().map { (offset, item) -> String in
          let idx = recClicks.count - min(2, recClicks.count) + offset + 1
          return item.shortSummary(index: idx)
        }
        feedLabel.stringValue = lastTwo.joined(separator: "\n")
      }
    } else if mode == .replaying || mode == .paused {
      if stepIdx < replaySteps.count {
        let curStr = "Now: " + replaySteps[stepIdx].shortSummary(index: stepIdx + 1)
        let nextStr: String
        if stepIdx + 1 < replaySteps.count {
          nextStr = "Next: " + replaySteps[stepIdx + 1].shortSummary(index: stepIdx + 2)
        } else if currentRep < repeatCount {
          nextStr = "Next: Run \(currentRep + 1)/\(repeatCount) (step #1)"
        } else {
          nextStr = "Next: Finish"
        }
        feedLabel.stringValue = curStr + "\n" + nextStr
      } else {
        feedLabel.stringValue = "Preparing next repetition…"
      }
    } else if let t = take, !t.clicks.isEmpty {
      let first = t.hasRecordedInput ? "First   " + t.clicks[0].shortSummary(index: 1) : "Record again to capture clicks."
      feedLabel.stringValue = t.overview + "\n" + first
    } else {
      feedLabel.stringValue = "No steps loaded yet"
    }
  }

  // MARK: - Button Actions

  @objc func onOpenSettings() {
    if hasPermission && !canMonitorInput {
      if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent") {
        NSWorkspace.shared.open(url)
      }
      updateUI()
      return
    }
    openAccessibilitySettings()
    updateUI(customSub: "Toggle Waymark on (or off & back on after an update)")
  }

  @objc func onToggleCollapse() {
    panel.makeFirstResponder(nil)
    collapsed.toggle()
    expandedBox.isHidden = collapsed
    miniBox.isHidden = !collapsed
    let size = collapsed ? miniBox.frame.size : expandedBox.frame.size
    let frame = panel.frame
    let screen = panel.screen?.visibleFrame ?? frame
    let desired = CGPoint(x: frame.maxX - size.width, y: frame.minY)
    panel.setFrame(NSRect(origin: clampedOrigin(desired, size: size, in: screen), size: size), display: true)
  }

  func updateTimeSavedBadge() {
    guard timeSavedBtn != nil else { return }
    let rec = timeSavedStore.record
    let saved = TimeSavedFormatter.format(rec.totalSavedSeconds, compact: true)
    let badgeText: String
    if let next = timeSavedStore.nextMilestone {
      let pct = Int((next.progress * 100).rounded())
      badgeText = "★ Saved \(saved)  ·  Next \(next.milestone.badge) (\(pct)%)"
    } else {
      badgeText = "★ Saved \(saved)  ·  All milestones unlocked"
    }
    timeSavedBtn.setStyle(title: badgeText)
    let todaySaved = TimeSavedFormatter.format(timeSavedStore.summary(days: 1).savedSeconds, compact: true)
    var tip = "Click for Time Saved & Milestones · Today: \(todaySaved) · Worked: \(TimeSavedFormatter.format(rec.totalWorkSeconds, compact: true))"
    if let t = take, t.hasRecordedInput {
      let est = TimeSavedEstimator.estimateRunHumanSeconds(steps: t.clicks, repeats: repeatCount)
      tip += " · Current \(repeatCount)× saves ~\(TimeSavedFormatter.format(est))"
    }
    timeSavedBtn.toolTip = tip
    if timeSavedWindow != nil {
      timeSavedViewModel?.refresh(from: timeSavedStore, currentTake: take, repeatCount: repeatCount)
    }
  }

  @objc func onQuit() {
    celebration.stopAll()
    stopPlayback(message: nil)
    if let tap = eventTap { CGEvent.tapEnable(tap: tap, enable: false) }
    NSApp.terminate(nil)
  }

  @objc func onRepMinus() {
    panel.makeFirstResponder(nil)
    guard mode == .idle else { return }
    repeatCount = max(1, repeatCount - 1)
    updateUI()
  }

  @objc func onRepPlus() {
    panel.makeFirstResponder(nil)
    guard mode == .idle else { return }
    repeatCount = min(RepeatFormatter.range.upperBound, repeatCount + 1)
    updateUI()
  }

  @objc func onSpeedMenu() {
    guard mode == .idle else { return }
    let menu = NSMenu(title: "Playback speed")
    let heading = menu.addItem(withTitle: "Pointer speed", action: nil, keyEquivalent: "")
    heading.isEnabled = false
    for (index, speed) in PlaybackSpeed.allCases.enumerated() {
      let item = menu.addItem(withTitle: speed.multiplier + "   " + speed.label,
                              action: #selector(onSelectSpeed(_:)), keyEquivalent: "")
      item.target = self
      item.tag = index
      item.state = speed == playbackSpeed ? .on : .off
    }
    menu.popUp(positioning: nil, at: NSPoint(x: 0, y: speedBtn.bounds.height + 4), in: speedBtn)
  }

  @objc private func onSelectSpeed(_ sender: NSMenuItem) {
    guard mode == .idle, PlaybackSpeed.allCases.indices.contains(sender.tag) else { return }
    playbackSpeed = PlaybackSpeed.allCases[sender.tag]
    UserDefaults.standard.set(playbackSpeed.rawValue, forKey: PlaybackSpeed.preferenceKey)
    updateUI()
  }

  @objc func onCycleStyle() {
    guard mode == .idle else { return }
    styleIdx = (styleIdx + 1) % styles.count
    UserDefaults.standard.set(styles[styleIdx], forKey: "waymark.style")
    updateUI()
  }

  @objc func onToggleLines() {
    overlayView.showLines.toggle()
    overlayView.needsDisplay = true
    linesBtn.setStyle(title: overlayView.showLines ? "Lines: On" : "Lines: Off")
  }

  @objc func onClearLines() {
    overlayView.ghostTrails.removeAll()
    overlayView.activePoints.removeAll()
    overlayView.clickMarkers.removeAll()
    overlayView.clipBadges.removeAll()
    overlayView.targetArea = nil
    overlayView.ripples.removeAll()
    overlayView.cursorPt = nil
    overlayView.needsDisplay = true
    if mode == .recording { updateUI() }
  }

  @objc func onTest() {
    refreshPermissionAndTap(prompt: false)
    guard hasPermission else {
      onOpenSettings()
      return
    }
    guard mode == .idle else { return }
    let bounds = CGDisplayBounds(CGMainDisplayID())
    let pRect = panelRectInCG()
    let bw = Double(bounds.width)
    let bh = Double(bounds.height)
    let placeLeft = Double(pRect.minX) > 290.0
    let sx = placeLeft ? Double(pRect.minX) - 60.0 : Double(pRect.maxX) + 60.0
    let mx = placeLeft ? sx - 180.0 : sx + 180.0
    let ex = placeLeft ? sx - 24.0 : sx + 24.0
    let sy = clamp(Double(pRect.midY), 100.0, bh - 100.0)
    let start = CGPoint(x: clamp(sx, 60.0, bw - 60.0), y: sy)
    let mid = CGPoint(x: clamp(mx, 60.0, bw - 60.0), y: clamp(sy - 95.0, 80.0, bh - 80.0))
    let end = CGPoint(x: clamp(ex, 60.0, bw - 60.0), y: clamp(sy - 20.0, 80.0, bh - 80.0))

    var pts: [CGPoint] = []
    var durs: [Double] = []
    let legs = [(start, mid), (mid, end)]
    for leg in legs {
      let frames = 28
      let ctrl = CGPoint(x: (leg.0.x + leg.1.x) * 0.5 - 24, y: (leg.0.y + leg.1.y) * 0.5 - 38)
      for i in 1...frames {
        let u = Double(i) / Double(frames)
        let s = u * u * u * (10.0 + u * (-15.0 + 6.0 * u))
        let x = cubicBezier(Double(leg.0.x), Double(ctrl.x), Double(ctrl.x), Double(leg.1.x), s)
        let y = cubicBezier(Double(leg.0.y), Double(ctrl.y), Double(ctrl.y), Double(leg.1.y), s)
        pts.append(CGPoint(x: x, y: y))
        durs.append(0.016)
      }
    }

    mode = .testing
    overlayView.showLines = true
    overlayView.activePoints = [start]
    overlayView.activeColor = colCobalt
    overlayView.activeDashed = false
    overlayView.clickMarkers = []
    overlayView.cursorColor = colCobalt
    overlayView.cursorPt = start
    overlayView.cursorPressing = false
    segPoints = pts
    segDurations = durs
    segFrameIdx = 0
    segAccum = 0
    replayStartedAt = CACurrentMediaTime()
    lastTick = replayStartedAt
    postMove(start)
    updateUI()

    runTimer?.invalidate()
    runTimer = Timer.scheduledTimer(withTimeInterval: 1.0 / 60.0, repeats: true) { [weak self] _ in
      self?.tickTest()
    }
  }

  private func tickTest() {
    guard mode == .testing else { return }
    let now = CACurrentMediaTime()
    let dt = min(0.06, now - lastTick)
    lastTick = now
    segAccum += playbackSpeed.motionTime(dt)
    while segFrameIdx < segPoints.count && segAccum >= segDurations[segFrameIdx] {
      segAccum -= segDurations[segFrameIdx]
      let pt = segPoints[segFrameIdx]
      postMove(pt)
      overlayView.activePoints.append(pt)
      overlayView.cursorPt = pt
      segFrameIdx += 1
    }
    overlayView.needsDisplay = true
    if segFrameIdx >= segPoints.count {
      runTimer?.invalidate()
      runTimer = nil
      if let last = segPoints.last {
        overlayView.ripples.append(RippleItem(pt: last, born: now, color: colCobalt))
      }
      overlayView.cursorPt = nil
      overlayView.needsDisplay = true
      mode = .idle
      updateUI(customSub: "Working — cursor movement and screen lines verified")
    }
  }
}
