import Cocoa

extension AppController {
  func refreshPermissionAndTap(prompt: Bool) {
    hasPermission = checkAccessibility(prompt: prompt)
    if !hasPermission || !CGPreflightListenEventAccess() {
      if let tap = eventTap { CFMachPortInvalidate(tap) }
      eventTap = nil
    } else if !canMonitorInput {
      if let tap = eventTap { CFMachPortInvalidate(tap) }
      installEventTap()
    }
  }

  func startRecordingMouseMonitor() {
    if let monitor = recordingMouseMonitor { NSEvent.removeMonitor(monitor) }
    lastMouseEvents.removeAll()
    recordingMouseMonitor = NSEvent.addGlobalMonitorForEvents(matching: [.mouseMoved, .leftMouseDown, .leftMouseUp, .leftMouseDragged]) { [weak self] event in
      guard let self = self, self.mode == .recording, let cgEvent = event.cgEvent else { return }
      self.captureRecordingMouse(type: cgEvent.type, event: cgEvent)
    }
  }

  func stopRecordingMouseMonitor() {
    if let monitor = recordingMouseMonitor { NSEvent.removeMonitor(monitor) }
    recordingMouseMonitor = nil
  }

  private func installEventTap() {
    let mouseMask: CGEventMask =
      (1 << CGEventType.mouseMoved.rawValue) |
      (1 << CGEventType.leftMouseDragged.rawValue) |
      (1 << CGEventType.leftMouseDown.rawValue) |
      (1 << CGEventType.leftMouseUp.rawValue)

    if globalKeyMonitor == nil {
      globalKeyMonitor = NSEvent.addGlobalMonitorForEvents(matching: .keyDown) { [weak self] ev in
        guard let self = self else { return }
        if self.mode == .replaying || self.mode == .paused || self.mode == .testing {
          self.handlePlaybackHotkey(keyCode: Int64(ev.keyCode))
          return
        }
        guard self.mode == .recording else { return }
        let mods = ev.modifierFlags.intersection(.deviceIndependentFlagsMask)
        let hasCmd = mods.contains(.command) && !mods.contains(.control) && !mods.contains(.option)
        if hasCmd && (ev.keyCode == 8 || ev.keyCode == 7 || ev.keyCode == 9) {
          let loc = CGEvent(source: nil)?.location ?? .zero
          self.recordKeyCommand(keyCode: Int64(ev.keyCode), at: loc)
        }
      }
    }

    let cb: CGEventTapCallBack = { _, type, event, refcon in
      guard let refcon = refcon else { return Unmanaged.passUnretained(event) }
      let ctrl = Unmanaged<AppController>.fromOpaque(refcon).takeUnretainedValue()
      ctrl.handleTapEvent(type: type, event: event)
      return Unmanaged.passUnretained(event)
    }

    func makeTap(mask: CGEventMask) -> CFMachPort? {
      CGEvent.tapCreate(
        tap: .cgSessionEventTap,
        place: .headInsertEventTap,
        options: .listenOnly,
        eventsOfInterest: mask,
        callback: cb,
        userInfo: Unmanaged.passUnretained(self).toOpaque()
      )
    }
    let fullMask = mouseMask | (1 << CGEventType.keyDown.rawValue)
    guard let tap = makeTap(mask: fullMask) ?? makeTap(mask: mouseMask) else { return }
    eventTap = tap
    let src = CFMachPortCreateRunLoopSource(kCFAllocatorDefault, tap, 0)
    CFRunLoopAddSource(CFRunLoopGetMain(), src, .commonModes)
    CGEvent.tapEnable(tap: tap, enable: true)
  }

  private func handleTapEvent(type: CGEventType, event: CGEvent) {
    if type == .tapDisabledByTimeout || type == .tapDisabledByUserInput {
      if let tap = eventTap { CGEvent.tapEnable(tap: tap, enable: true) }
      return
    }

    let loc = event.location
    let isSynthetic = event.getIntegerValueField(.eventSourceUserData) == WAYMARK_EVENT_TAG
    let now = CACurrentMediaTime()

    if mode == .replaying || mode == .paused || mode == .testing {
      // Ignore our own posted events and brief startup grace period
      if isSynthetic { return }
      if type == .keyDown {
        handlePlaybackHotkey(keyCode: event.getIntegerValueField(.keyboardEventKeycode))
        return
      }
      if mode == .paused { return }
      if now - replayStartedAt < 0.2 { return }
      if now - lastPostedTime < 0.035 && distCG(loc, lastPostedPt) < 22.0 { return }
      // Any physical hand movement (> 26pt) or click outside our panel immediately stops replay
      if distCG(loc, lastPostedPt) > 26.0 || (type == .leftMouseDown && !panelRectInCG().contains(loc)) {
        stopPlayback(message: "You moved the mouse, so I let go.")
      }
      return
    }

    guard mode == .recording else { return }
    guard !overlayView.isPickingArea else { return }

    if type == .keyDown {
      if isSynthetic { return }
      let flags = event.flags
      let hasCmd = flags.contains(.maskCommand) && !flags.contains(.maskControl) && !flags.contains(.maskAlternate)
      let keyCode = event.getIntegerValueField(.keyboardEventKeycode)
      if hasCmd && (keyCode == 8 || keyCode == 7 || keyCode == 9) {
        recordKeyCommand(keyCode: keyCode, at: CGEvent(source: nil)?.location ?? loc)
      }
      return
    }

    captureRecordingMouse(type: type, event: event)
  }

  func handlePlaybackHotkey(keyCode: Int64) {
    let now = CACurrentMediaTime()
    guard now - lastHotkeyTime > 0.20 else { return }
    if keyCode == 53 { // Escape
      lastHotkeyTime = now
      stopPlayback(message: "Stopped with Escape.")
    } else if keyCode == 100 && (mode == .replaying || mode == .paused) { // F8
      lastHotkeyTime = now
      onRunOrPause()
    }
  }

  private func captureRecordingMouse(type: CGEventType, event: CGEvent) {
    guard mode == .recording, !overlayView.isPickingArea,
          event.getIntegerValueField(.eventSourceUserData) != WAYMARK_EVENT_TAG else { return }
    let loc = event.location
    if panelRectInCG().insetBy(dx: -4, dy: -4).contains(loc) {
      if type == .leftMouseUp { pendingDragStartIdx = nil }
      return
    }
    let timestamp = event.timestamp
    if timestamp > 0 {
      // Both macOS event streams can deliver the same hardware event.
      guard timestamp > (lastMouseEvents[type] ?? 0) else { return }
      lastMouseEvents[type] = timestamp
    }

    let now = CACurrentMediaTime()
    let tMs = ((now - recStart) * 1000.0).rounded()

    if type == .mouseMoved || type == .leftMouseDragged {
      if let prev = recPoints.last {
        let d = hypot(Double(loc.x) - prev.x, Double(loc.y) - prev.y)
        if d < 1.5 && (tMs - prev.t) < 35.0 { return }
      }
      recPoints.append(TracePoint(x: (Double(loc.x) * 10).rounded() / 10, y: (Double(loc.y) * 10).rounded() / 10, t: tMs))
      overlayView.activePoints.append(loc)
      if now - lastDrawTime > 0.016 {
        lastDrawTime = now
        overlayView.needsDisplay = true
      }
    } else if type == .leftMouseDown {
      pollPasteboardDuringRecording()
      recPoints.append(TracePoint(x: (Double(loc.x) * 10).rounded() / 10, y: (Double(loc.y) * 10).rounded() / 10, t: tMs))
      overlayView.activePoints.append(loc)
      let info = inspectElement(at: loc)
      if let app = info.app { recAppName = app }
      var relX = 0.0, relY = 0.0, rw = 0.0, rh = 0.0
      if let r = info.rect, r.width > 0, r.height > 0 {
        rw = Double(r.width)
        rh = Double(r.height)
        relX = clamp((Double(loc.x - r.origin.x) / rw - 0.5) * 2.0, -1.0, 1.0)
        relY = clamp((Double(loc.y - r.origin.y) / rh - 0.5) * 2.0, -1.0, 1.0)
      }
      pendingDragStartIdx = recClicks.count
      recClicks.append(RecordedClick(
        x: (Double(loc.x) * 10).rounded() / 10,
        y: (Double(loc.y) * 10).rounded() / 10,
        t: tMs,
        appName: info.app,
        role: info.role,
        title: info.title,
        identifier: info.id,
        relX: (relX * 1000).rounded() / 1000,
        relY: (relY * 1000).rounded() / 1000,
        rectW: rw.rounded(),
        rectH: rh.rounded(),
        targetArea: info.area.map(ClickableArea.init),
        targetBundleId: info.bundleId
      ))
      overlayView.targetArea = info.area
      overlayView.clickMarkers.append((loc, recClicks.count, colRed))
      overlayView.ripples.append(RippleItem(pt: loc, born: now, color: colRed))
      overlayView.needsDisplay = true
      updateUI()
    } else if type == .leftMouseUp {
      if let idx = pendingDragStartIdx, idx < recClicks.count {
        pendingDragStartIdx = nil
        let dx = Double(loc.x) - recClicks[idx].x
        let dy = Double(loc.y) - recClicks[idx].y
        if hypot(dx, dy) > 6.0 {
          recClicks[idx].dragEndX = (Double(loc.x) * 10).rounded() / 10
          recClicks[idx].dragEndY = (Double(loc.y) * 10).rounded() / 10
          updateUI()
        }
      }
    }
  }

  private func recordKeyCommand(keyCode: Int64, at pt: CGPoint) {
    guard !overlayView.isPickingArea else { return }
    let now = CACurrentMediaTime()
    if now - lastKeyRecordTime < 0.12 { return }
    lastKeyRecordTime = now
    if keyCode == 9 { pollPasteboardDuringRecording() }
    let tMs = ((now - recStart) * 1000.0).rounded()
    let actKind = keyCode == 8 ? "copy" : (keyCode == 7 ? "cut" : "paste")
    let badge = keyCode == 8 ? "⌘C" : (keyCode == 7 ? "⌘X" : "⌘V")
    let idx = recClicks.count
    let initialClip = NSPasteboard.general.string(forType: .string)
    recClicks.append(RecordedClick(
      x: (Double(pt.x) * 10).rounded() / 10,
      y: (Double(pt.y) * 10).rounded() / 10,
      t: tMs,
      appName: recAppName,
      role: nil,
      title: actKind.uppercased(),
      identifier: nil,
      relX: 0,
      relY: 0,
      rectW: 0,
      rectH: 0,
      kind: actKind,
      clipText: initialClip
    ))
    overlayView.clipBadges.append((pt, badge, colCobalt))
    overlayView.needsDisplay = true
    if actKind == "copy" || actKind == "cut" {
      lastCmdCopyTime = now
      DispatchQueue.main.asyncAfter(deadline: .now() + 0.08) { [weak self] in
        guard let self = self else { return }
        self.lastPasteboardChangeCount = NSPasteboard.general.changeCount
        if idx < self.recClicks.count, let updated = NSPasteboard.general.string(forType: .string) {
          self.recClicks[idx].clipText = updated
          self.updateUI()
        }
      }
    }
    updateUI()
  }
}
