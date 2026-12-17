import Cocoa

extension AppController {
  @objc func onToggleRecord() {
    refreshPermissionAndTap(prompt: false)
    guard hasPermission && canMonitorInput else {
      onOpenSettings()
      return
    }
    if mode == .replaying || mode == .paused || mode == .testing { return }
    if mode == .recording {
      finishRecording()
    } else {
      recPoints = []
      recClicks = []
      recAppName = "macOS"
      recStart = CACurrentMediaTime()
      lastPasteboardChangeCount = NSPasteboard.general.changeCount
      lastCmdCopyTime = 0
      pasteboardTimer?.invalidate()
      pasteboardTimer = Timer.scheduledTimer(withTimeInterval: 0.15, repeats: true) { [weak self] _ in
        self?.pollPasteboardDuringRecording()
      }
      overlayView.ghostTrails.removeAll()
      overlayView.activePoints.removeAll()
      overlayView.clickMarkers.removeAll()
      overlayView.clipBadges.removeAll()
      overlayView.targetArea = nil
      overlayView.activeColor = colRed
      overlayView.activeDashed = false
      overlayView.cursorPt = nil
      overlayView.needsDisplay = true
      mode = .recording
      startRecordingMouseMonitor()
      updateUI()
    }
  }

  func pollPasteboardDuringRecording() {
    guard mode == .recording, !overlayView.isPickingArea else { return }
    let cc = NSPasteboard.general.changeCount
    guard cc != lastPasteboardChangeCount else { return }
    lastPasteboardChangeCount = cc
    let now = CACurrentMediaTime()
    if now - lastCmdCopyTime < 0.28 { return }
    // A clipboard change is a replay checkpoint only after a recorded click can trigger it.
    guard recClicks.last?.canMarkArea == true else { return }
    let tMs = ((now - recStart) * 1000.0).rounded()
    let pt = CGEvent(source: nil)?.location ?? .zero
    recClicks.append(RecordedClick(
      x: (Double(pt.x) * 10).rounded() / 10,
      y: (Double(pt.y) * 10).rounded() / 10,
      t: tMs,
      appName: recAppName,
      role: nil,
      title: "CLIPBOARD CHANGE",
      identifier: nil,
      relX: 0,
      relY: 0,
      rectW: 0,
      rectH: 0,
      kind: "clipboardWait"
    ))
    overlayView.clipBadges.append((pt, "Copy", colCobalt))
    overlayView.needsDisplay = true
    updateUI()
  }

  func finishRecording() {
    stopRecordingMouseMonitor()
    pasteboardTimer?.invalidate()
    pasteboardTimer = nil
    pendingDragStartIdx = nil
    mode = .idle
    guard recClicks.contains(where: { $0.isRecordedInput }), let lastClick = recClicks.last else {
      onClearLines()
      updateUI(customSub: "No clicks or shortcuts captured · try Record again")
      return
    }
    var trimmed = recPoints.filter { $0.t <= lastClick.t + 160.0 }
    if trimmed.count < 2 {
      trimmed = recClicks.map { TracePoint(x: $0.x, y: $0.y, t: $0.t) }
    }
    let t0 = trimmed[0].t
    let pts = trimmed.map { TracePoint(x: $0.x, y: $0.y, t: max(0, $0.t - t0)) }
    let clicks = recClicks.map { click in
      var normalized = click
      normalized.t = max(0, click.t - t0)
      return normalized
    }
    model = fitModelFromTake(points: pts, clicks: clicks, base: model)
    let bounds = CGDisplayBounds(CGMainDisplayID())
    let newTake = DesktopTake(
      schema: "waymark-mac-take",
      recordedAt: ISO8601DateFormatter().string(from: Date()),
      platform: "darwin",
      appName: recAppName,
      screenW: Double(bounds.width),
      screenH: Double(bounds.height),
      points: pts,
      clicks: clicks
    )
    take = newTake
    activeProfileId = nil
    activeProfileName = "Unsaved"
    UserDefaults.standard.removeObject(forKey: "waymark.activeProfileId")
    let enc = JSONEncoder()
    enc.outputFormatting = [.prettyPrinted]
    if let data = try? enc.encode(newTake) {
      try? data.write(to: takeURL)
    }
    let clipCount = clicks.filter { !$0.isClick }.count
    let clickCount = clicks.filter { $0.isClick }.count
    let summary = clipCount > 0 ? "\(clickCount) clicks, \(clipCount) copy/paste" : "\(clickCount) clicks"
    updateUI(customSub: "Recorded \(summary) · save as profile or press Start")
    promptSaveProfile(defaultName: "\(recAppName) · \(clicks.count) steps")
  }
}
