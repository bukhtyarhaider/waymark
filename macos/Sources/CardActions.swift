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

  func updateUI(customSub: String? = nil, mood customMood: String? = nil) {
    if mode != .idle && repeatField.currentEditor() != nil { panel.makeFirstResponder(nil) }
    repeatField.isEnabled = mode == .idle
    if repeatField.currentEditor() == nil { repeatField.stringValue = String(repeatCount) }
    styleBtn.setStyle(title: styleLabels[styleIdx])
    speedBtn.setStyle(title: "Speed " + playbackSpeed.multiplier + " ▾")
    speedBtn.setAccessibilityLabel("Playback speed, " + playbackSpeed.label + ", " + playbackSpeed.multiplier)
    linesBtn.setStyle(title: overlayView.showLines ? "Lines: On" : "Lines: Off")
    let readyForInput = hasPermission && canMonitorInput
    permBtn.isHidden = readyForInput || mode != .idle
    runBtn.isHidden = !permBtn.isHidden
    idleControls.forEach { $0.isEnabled = mode == .idle }
    areasBtn.isEnabled = mode == .idle && take?.clicks.contains(where: { $0.canMarkArea }) == true
    let round = "\(currentRep)/\(repeatCount)"
    let done = replaySteps.isEmpty ? 0 : (Double(currentRep - 1) + Double(stepIdx) / Double(replaySteps.count)) / Double(repeatCount)

    let status: String
    let color: NSColor
    let defaultSub: String
    var newMood: String
    var progress = 0.0

    switch mode {
    case .recording:
      status = "Recording · " + countLabel(recClicks.filter { $0.isClick }.count, "click")
      color = Look.rec
      newMood = "recording"
      defaultSub = "Click through the job in order, then press Done."
      runBtn.setStyle(title: "Start", bg: colBtn, fg: colMuted)
      runBtn.isEnabled = false
      stopBtn.isEnabled = true
      recBtn.setStyle(title: "Done", bg: Look.rec, fg: Look.hex("#2b0500"))
      recBtn.isEnabled = true
      miniPlayBtn.setStyle(title: "■", bg: Look.rec, fg: Look.hex("#2b0500"))
    case .replaying:
      status = "Round " + round
      color = Look.teal
      newMood = "running"
      progress = done
      defaultSub = replayFact
      runBtn.setStyle(title: "Pause", bg: Look.warn, fg: Look.hex("#2b1a00"))
      runBtn.isEnabled = true
      stopBtn.isEnabled = true
      recBtn.setStyle(title: "Record", bg: colBtn, fg: colMuted)
      recBtn.isEnabled = false
      miniPlayBtn.setStyle(title: "❚❚", bg: Look.warn, fg: Look.hex("#2b1a00"))
    case .paused:
      status = "Paused · " + round
      color = Look.warn
      newMood = "paused"
      progress = done
      defaultSub = "Resume to go on from here, or Stop to end it."
      runBtn.setStyle(title: "Resume", bg: Look.teal, fg: Look.ink)
      runBtn.isEnabled = true
      stopBtn.isEnabled = true
      recBtn.setStyle(title: "Record", bg: colBtn, fg: colMuted)
      recBtn.isEnabled = false
      miniPlayBtn.setStyle(title: "▶", bg: Look.teal, fg: Look.ink)
    case .testing:
      status = "Testing"
      color = Look.teal
      newMood = "testing"
      defaultSub = "Drawing a sample curve beside this card. No clicks."
      runBtn.isEnabled = false
      stopBtn.isEnabled = true
      recBtn.isEnabled = false
      miniPlayBtn.setStyle(title: "■", bg: colBtn, fg: Look.text)
    case .idle:
      if !readyForInput {
        status = hasPermission ? "Can't see input" : "Needs access"
        color = Look.warn
        newMood = "access"
        defaultSub = hasPermission ? "Turn on Input Monitoring, then reopen Waymark." : "Turn on Waymark under Privacy & Security, Accessibility."
      } else if let t = take {
        status = "Ready"
        color = Look.teal
        newMood = timeSavedStore.record.unreadPostcards > 0 ? "mail" : "ready"
        if newMood == "mail" {
          defaultSub = mailFact
        } else if !t.hasRecordedInput {
          defaultSub = "Only clipboard changes were captured. Record the clicks again."
        } else if let id = activeProfileId, let job = timeSavedStore.record.jobs[id], job.runs > 0 {
          defaultSub = "This job saved you \(TimeSavedFormatter.format(job.savedSeconds)) in \(countLabel(job.runs, "run"))."
        } else {
          defaultSub = "\(countLabel(repeatCount, "round")) would save you about \(TimeSavedFormatter.format(TimeSavedEstimator.estimateRunHumanSeconds(steps: t.clicks, repeats: repeatCount)))."
        }
      } else {
        status = "Ready"
        color = Look.teal
        newMood = "empty"
        defaultSub = "Press Record, do the job, press Done."
      }
      runBtn.setStyle(title: repeatCount > 1 ? "Start \(repeatCount)×" : "Start", bg: Look.teal, fg: Look.ink)
      runBtn.isEnabled = readyForInput && take?.hasRecordedInput == true
      stopBtn.isEnabled = false
      recBtn.setStyle(title: "Record", bg: colBtn, fg: Look.rec)
      recBtn.isEnabled = readyForInput
      miniPlayBtn.setStyle(title: "▶", bg: Look.teal, fg: Look.ink)
    }
    if let custom = customMood { newMood = custom }

    statusLabel.stringValue = status
    statusLabel.textColor = color
    statusDot.layer?.backgroundColor = color.cgColor
    speak(newMood)
    subLabel.stringValue = customSub ?? defaultSub
    subLabel.toolTip = subLabel.stringValue
    progressTrack.isHidden = mode != .replaying && mode != .paused
    progressFill.frame.size.width = progressTrack.bounds.width * CGFloat(clamp(progress, 0, 1))
    miniBtn.setStyle(title: mode == .idle && newMood == "mail" ? "Mail from home" : status)
    miniPlayBtn.isEnabled = mode != .idle || runBtn.isEnabled
    miniPlayBtn.setAccessibilityLabel(mode == .recording ? "Finish recording" : mode == .testing ? "Stop test" : runBtn.title)
    testBtn.isEnabled = mode == .idle && hasPermission
    profileBtn.setStyle(title: "\(activeProfileName) ▾", bg: colBtn, fg: Look.text)
    profileBtn.toolTip = activeProfileName + " · Job menu"
    profileBtn.isEnabled = (mode == .idle)
    saveProfileBtn.isEnabled = mode == .idle && take?.hasRecordedInput == true
    updateTimeSavedBadge()

    if mode == .recording {
      if recClicks.isEmpty {
        feedLabel.stringValue = "Waiting for your first click, ⌘C or ⌘V."
      } else {
        let lastTwo = recClicks.suffix(2).enumerated().map { (offset, item) -> String in
          let idx = recClicks.count - min(2, recClicks.count) + offset + 1
          return item.shortSummary(index: idx)
        }
        feedLabel.stringValue = lastTwo.joined(separator: "\n")
      }
    } else if mode == .replaying || mode == .paused {
      if stepIdx < replaySteps.count {
        let curStr = "Now   " + replaySteps[stepIdx].shortSummary(index: stepIdx + 1)
        let nextStr: String
        if stepIdx + 1 < replaySteps.count {
          nextStr = "Next   " + replaySteps[stepIdx + 1].shortSummary(index: stepIdx + 2)
        } else if currentRep < repeatCount {
          nextStr = "Next   Round \(currentRep + 1) of \(repeatCount)"
        } else {
          nextStr = "Next   Finish"
        }
        feedLabel.stringValue = curStr + "\n" + nextStr
      } else {
        feedLabel.stringValue = "Back to the start for the next round."
      }
    } else if let t = take, !t.clicks.isEmpty {
      let first = t.hasRecordedInput ? "First   " + t.clicks[0].shortSummary(index: 1) : "Record again to capture clicks."
      feedLabel.stringValue = t.overview + "\n" + first
    } else {
      feedLabel.stringValue = "No job loaded.\nRecord one and its steps show up here."
    }
  }

  // MARK: - Loop

  /// What the run has brought so far, and how long it still takes once a full round has been timed.
  private var replayFact: String {
    let saved = sessionHumanSeconds + pendingRepHumanSeconds
    var parts = [saved >= 1 ? "\(TimeSavedFormatter.format(saved)) saved so far." : "Esc or your mouse stops me. F8 pauses."]
    if sessionReps > 0 {
      let left = sessionWorkSeconds / Double(sessionReps) * Double(repeatCount - sessionReps) - pendingRepWorkSeconds
      if left >= 1 { parts.append("About \(TimeSavedFormatter.format(left, compact: true)) to go.") }
    }
    return parts.joined(separator: " ")
  }

  private var mailFact: String {
    let record = timeSavedStore.record
    let names = FamilyStory.shared.crew.filter { record.postcards[$0.id] != nil && !record.postcardsRead.contains($0.id) }.map { $0.name }
    guard let first = names.first else { return "" }
    return names.count == 1 ? "A postcard from \(first)." : "Postcards from \(first) and \(names.count - 1) more."
  }

  /// Keeps one line for as long as the mood lasts.
  private func speak(_ mood: String) {
    if mood != self.mood {
      self.mood = mood
      moodSince = CACurrentMediaTime()
      loopLine = FamilyStory.shared.line(mood, not: loopLine)
      switch mood {
      case "recording", "running", "testing": loopView.show(.focus, busy: mood != "recording")
      case "paused": loopView.show(.blink, busy: false)
      case "done": loopView.cheer()
      default: loopView.show(.calm, busy: false)
      }
      loopWindow.ignoresMouseEvents = mode != .idle
    }
    lineLabel.stringValue = loopLine
  }

  /// With nothing to do for a while, his thoughts go home. The fact below stays as it is.
  func dayDream() {
    guard mode == .idle, !collapsed, panel.isVisible, ["ready", "done", "empty"].contains(mood),
          CACurrentMediaTime() - moodSince > 180 else { return }
    moodSince = CACurrentMediaTime()
    loopLine = FamilyStory.shared.line("homesick", not: loopLine)
    lineLabel.stringValue = loopLine
  }

  func pokeLoop() {
    if collapsed { onToggleCollapse(); return }
    guard mode == .idle else { return }
    moodSince = CACurrentMediaTime()
    loopLine = FamilyStory.shared.line(Bool.random() ? "poke" : "homesick", not: loopLine)
    lineLabel.stringValue = loopLine
    loopView.cheer(for: 1.1)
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
    updateUI(customSub: "Switch Waymark on. After an update, off and on again.")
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
    seatLoop()
  }

  func updateTimeSavedBadge() {
    guard timeSavedBtn != nil else { return }
    let rec = timeSavedStore.record
    let saved = TimeSavedFormatter.format(rec.totalSavedSeconds, compact: true)
    let next = timeSavedStore.nextMilestone.map { "   \($0.milestone.badge) next, \(Int(($0.progress * 100).rounded(.down)))%" } ?? "   and counting"
    timeSavedBtn.setTitle([("Saved ", Look.font(11.5, .medium), Look.mute), (saved, Look.dots(15), Look.teal), (next, Look.font(11.5, .medium), Look.mute)])
    let unread = rec.unreadPostcards
    mailBtn.setStyle(title: unread > 0 ? "Mail · \(unread)" : "Home", bg: unread > 0 ? Look.home : Look.card, fg: unread > 0 ? Look.hex("#2b0c00") : Look.home)
    mailBtn.toolTip = "Postcards from Loop's brothers · \(rec.postcards.count) of \(FamilyStory.shared.crew.count)"
    mailBtn.setAccessibilityLabel(unread > 0 ? "\(countLabel(unread, "new postcard")) from home" : "Family wall")
    let todaySaved = TimeSavedFormatter.format(timeSavedStore.summary(days: 1).savedSeconds, compact: true)
    var tip = "Open the time sheet · Today: \(todaySaved) · Worked: \(TimeSavedFormatter.format(rec.totalWorkSeconds, compact: true))"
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
    ears?.close()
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
      updateUI(customSub: "The hand and the trails both work.")
    }
  }
}
