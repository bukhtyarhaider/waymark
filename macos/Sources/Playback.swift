import Cocoa

extension AppController {
  @objc func onRunOrPause() {
    if mode == .testing {
      stopPlayback(message: "Stopped by you.")
      return
    }
    if mode == .recording {
      finishRecording()
      return
    }
    if mode == .replaying {
      mode = .paused
      overlayView.needsDisplay = true
      updateUI()
      return
    }
    if mode == .paused {
      mode = .replaying
      lastTick = CACurrentMediaTime()
      if let cur = CGEvent(source: nil)?.location {
        lastPostedPt = cur
        lastPostedTime = lastTick
        if case .move = phase, stepIdx < replaySteps.count {
          prepareSegment(from: cur, to: segTargetPt, targetW: max(replaySteps[stepIdx].rectW, 36.0))
        }
      }
      updateUI()
      return
    }
    refreshPermissionAndTap(prompt: false)
    guard hasPermission && canMonitorInput else { onOpenSettings(); return }
    guard let t = take, !t.clicks.isEmpty else {
      updateUI(customSub: "Record a job or import one first.")
      return
    }
    guard t.hasRecordedInput else {
      updateUI(customSub: "This one only has clipboard changes. Record the clicks again.")
      return
    }
    replaySteps = t.clicks
    currentRep = 1
    mode = .replaying
    beginReplayTimeSession()
    replayStartedAt = CACurrentMediaTime()
    lastTick = replayStartedAt
    if let cur = CGEvent(source: nil)?.location {
      lastPostedPt = cur
      lastPostedTime = replayStartedAt
    }
    overlayView.ghostTrails.removeAll()
    beginRepetition(withCountdown: true)

    runTimer?.invalidate()
    runTimer = Timer.scheduledTimer(withTimeInterval: 1.0 / 60.0, repeats: true) { [weak self] _ in
      self?.tickReplay()
    }
  }

  @objc func onStop() {
    if mode == .recording {
      finishRecording()
      return
    }
    stopPlayback(message: "Stopped by you.")
  }

  func stopPlayback(message: String?, mood: String = "stopped") {
    let wasReplay = mode == .replaying || mode == .paused
    runTimer?.invalidate()
    runTimer = nil
    clipboardBaseline = nil
    if overlayView != nil {
      overlayView.cursorPt = nil
      overlayView.targetArea = nil
      overlayView.needsDisplay = true
    }
    if wasReplay {
      finishReplayTimeSession()
    }
    if mode == .replaying || mode == .paused || mode == .testing {
      mode = .idle
      updateUI(customSub: message, mood: message == nil ? nil : mood)
    }
  }

  private func beginReplayTimeSession() {
    sessionWorkSeconds = 0
    sessionHumanSeconds = 0
    sessionReps = 0
    sessionSteps = 0
    pendingRepWorkSeconds = 0
    pendingRepHumanSeconds = 0
    pendingRepSteps = 0
    replayProfileName = activeProfileName
    replayProfileId = activeProfileId
  }

  private func recordCompletedStep(at index: Int) {
    pendingRepHumanSeconds += TimeSavedEstimator.estimateStepHumanSeconds(
      steps: replaySteps, index: index, rep: currentRep
    )
    pendingRepSteps += 1
  }

  private func flushTimeProgress(completedRep: Bool) {
    guard pendingRepSteps > 0 || pendingRepWorkSeconds > 0 else { return }
    let reps = completedRep ? 1 : 0
    let unlocked = timeSavedStore.recordProgress(
      workSeconds: pendingRepWorkSeconds,
      humanSeconds: pendingRepHumanSeconds,
      runs: reps,
      steps: pendingRepSteps
    )
    sessionWorkSeconds += pendingRepWorkSeconds
    sessionHumanSeconds += pendingRepHumanSeconds
    sessionReps += reps
    sessionSteps += pendingRepSteps
    pendingRepWorkSeconds = 0
    pendingRepHumanSeconds = 0
    pendingRepSteps = 0
    updateTimeSavedBadge()
    timeSavedViewModel?.refresh(from: timeSavedStore, currentTake: take, repeatCount: repeatCount)
    for milestone in unlocked {
      triggerMilestoneCelebration(milestone)
    }
  }

  private func finishReplayTimeSession() {
    flushTimeProgress(completedRep: false)
    if sessionSteps > 0 {
      timeSavedStore.appendSession(
        profileName: replayProfileName,
        jobID: replayProfileId,
        reps: sessionReps,
        steps: sessionSteps,
        workSeconds: sessionWorkSeconds,
        savedSeconds: sessionHumanSeconds
      )
      timeSavedViewModel?.refresh(from: timeSavedStore, currentTake: take, repeatCount: repeatCount)
    }
    sessionWorkSeconds = 0
    sessionHumanSeconds = 0
    sessionReps = 0
    sessionSteps = 0
  }

  func triggerMilestoneCelebration(_ milestone: Milestone, forceOverlay: Bool = false, silent: Bool = false) {
    let rec = timeSavedStore.record
    celebration.celebrate(
      milestone: milestone,
      totalSavedSeconds: rec.totalSavedSeconds,
      voiceEnabled: rec.celebrationVoice,
      overlayEnabled: forceOverlay ? true : rec.celebrationOverlay,
      silent: silent
    )
  }

  private func beginRepetition(withCountdown: Bool) {
    runCounter += 1
    didCopyInCurrentRep = false
    clipboardBaseline = nil
    let isRigid = styles[styleIdx] == "rigid"
    activeRunColor = isRigid ? colAmber : palette[(runCounter - 1) % palette.count]
    stepIdx = 0
    if overlayView.activePoints.count >= 2 && overlayView.activeColor != colRed {
      overlayView.ghostTrails.append((overlayView.activePoints, overlayView.activeColor))
      if overlayView.ghostTrails.count > 6 { overlayView.ghostTrails.removeFirst() }
    }
    overlayView.activePoints = []
    overlayView.clickMarkers = []
    overlayView.clipBadges = []
    overlayView.targetArea = nil
    overlayView.activeColor = activeRunColor
    overlayView.activeDashed = isRigid
    overlayView.cursorColor = activeRunColor
    if withCountdown {
      phase = .countdown(1, CACurrentMediaTime() + 0.65)
      updateUI(customSub: "Starting round 1 of \(repeatCount). Move the mouse to stop me.")
    } else {
      startCurrentStep()
    }
    overlayView.needsDisplay = true
  }

  private func startCurrentStep() {
    guard stepIdx < replaySteps.count, let t = take else {
      flushTimeProgress(completedRep: true)
      if currentRep < repeatCount {
        currentRep += 1
        let gap = styles[styleIdx] == "rigid" ? 0.4 : clamp(randNormal(0.55, 0.12), 0.3, 0.95)
        phase = .repGap(CACurrentMediaTime() + gap)
        updateUI()
      } else {
        let total = repeatCount
        let savedStr = TimeSavedFormatter.format(sessionHumanSeconds)
        stopPlayback(message: "\(countLabel(total, "run")) finished. That saved you about \(savedStr).", mood: "done")
      }
      return
    }

    let step = replaySteps[stepIdx]
    let style = styles[styleIdx]
    let isRigid = style == "rigid"
    segTargetElement = nil
    overlayView.targetArea = nil

    if step.actionKind == "clipboardWait" {
      guard let baseline = clipboardBaseline else {
        stopPlayback(message: "Clipboard source is unavailable", mood: "stuck")
        return
      }
      phase = .waitForClipboard(CACurrentMediaTime() + 5, baseline)
      updateUI(customSub: "Waiting for the clipboard to change.")
      return
    }

    if !step.isClick {
      let kind = step.actionKind
      let curPt = CGEvent(source: nil)?.location ?? lastPostedPt
      if kind == "copy" {
        postCmdKey(8)
        didCopyInCurrentRep = true
        overlayView.clipBadges.append((curPt, "⌘C", activeRunColor))
      } else if kind == "cut" {
        postCmdKey(7)
        didCopyInCurrentRep = true
        overlayView.clipBadges.append((curPt, "⌘X", activeRunColor))
      } else if kind == "paste" {
        if !didCopyInCurrentRep, let txt = step.clipText, !txt.isEmpty {
          NSPasteboard.general.clearContents()
          NSPasteboard.general.setString(txt, forType: .string)
        }
        postCmdKey(9)
        overlayView.clipBadges.append((curPt, "⌘V", activeRunColor))
      }
      overlayView.needsDisplay = true
      let recordedPause: Double = {
        if stepIdx + 1 < replaySteps.count {
          return clamp((replaySteps[stepIdx + 1].t - step.t) / 1000.0, 0.16, 2.5)
        }
        return 0.18
      }()
      let minSettle = (kind == "copy" || kind == "cut") ? 0.18 : 0.14
      let pause = max(minSettle, recordedPause)
      phase = .postPause(CACurrentMediaTime() + pause)
      updateUI()
      return
    }

    let bounds = CGDisplayBounds(CGMainDisplayID())
    let scale = t.scale(to: bounds)
    let sx = scale.width, sy = scale.height

    var dest = CGPoint(x: step.x * sx, y: step.y * sy)
    var targetW = max(step.rectW, 38.0)

    if let dx = step.dragEndX, let dy = step.dragEndY {
      segDragEndPt = CGPoint(x: dx * sx, y: dy * sy)
    } else {
      segDragEndPt = nil
    }

    if step.canMarkArea, let marked = step.markedArea {
      guard let area = marked.visible(in: bounds, scale: scale),
            let point = MarkedArea.landing(in: area, rigid: isRigid, avoiding: panelRectInCG(),
              allowed: { matchesMarkedApp(step, at: $0) }) else {
        stopPlayback(message: "Step \(stepIdx + 1) · Uncover the marked area in \(step.appName ?? "the recorded app")", mood: "stuck")
        return
      }
      dest = point
      overlayView.targetArea = area
      targetW = min(area.width, area.height * 2.2)
    } else if step.targetArea != nil && segDragEndPt == nil {
      guard let target = findAXTarget(in: step) else {
        stopPlayback(message: "Target unavailable or ambiguous · step \(stepIdx + 1)", mood: "stuck")
        return
      }
      let aimArea = target.rect
      let visible = aimArea.intersection(bounds)
      guard !visible.isNull, !visible.isEmpty else {
        stopPlayback(message: "Target is off the main display · step \(stepIdx + 1)", mood: "stuck")
        return
      }
      if isRigid {
        guard visible.contains(dest) else {
          stopPlayback(message: "Target moved from the recorded position · step \(stepIdx + 1)", mood: "stuck")
          return
        }
      } else {
        dest = CGPoint(x: visible.midX, y: visible.midY)
      }
      segTargetElement = target.element
      overlayView.targetArea = aimArea
      targetW = min(Double(visible.width), Double(visible.height) * 2.2)
    } else if !isRigid && segDragEndPt == nil, let rect = findAXTarget(in: step)?.rect {
      let mx = model.landingOffsetMean.first ?? 0.0
      let my = model.landingOffsetMean.count > 1 ? model.landingOffsetMean[1] : 0.0
      let stdX = model.landingOffsetStd.first ?? 0.2
      let stdY = model.landingOffsetStd.count > 1 ? model.landingOffsetStd[1] : 0.18
      let spread = style == "smarter" ? 0.6 : (style == "explore" ? 1.4 : 1.0)
      let rx = clamp(randNormal(mx, stdX * spread), -0.6, 0.6)
      let ry = clamp(randNormal(my, stdY * spread), -0.56, 0.56)
      dest = CGPoint(x: Double(rect.origin.x) + Double(rect.width) * (0.5 + rx * 0.5),
                     y: Double(rect.origin.y) + Double(rect.height) * (0.5 + ry * 0.5))
      targetW = min(Double(rect.width), Double(rect.height) * 2.2)
    } else if !isRigid {
      let spread = style == "smarter" ? 0.55 : (style == "explore" ? 1.35 : 1.0)
      dest = CGPoint(
        x: clamp(Double(dest.x) + randNormal(0, 4.5 * spread), 2, Double(bounds.width) - 2),
        y: clamp(Double(dest.y) + randNormal(0, 3.5 * spread), 2, Double(bounds.height) - 2)
      )
    }

    let start = CGEvent(source: nil)?.location ?? lastPostedPt
    if overlayView.activePoints.isEmpty {
      overlayView.activePoints.append(start)
    }
    segTargetPt = dest
    prepareSegment(from: start, to: dest, targetW: targetW)
    phase = .move
    updateUI()
  }

  private func prepareSegment(from src: CGPoint, to dst: CGPoint, targetW: Double) {
    segStartPt = src
    let style = styles[styleIdx]
    let isRigid = style == "rigid"
    let isSmarter = style == "smarter"
    let isExplore = style == "explore"
    let d = distCG(src, dst)
    let bounds = CGDisplayBounds(CGMainDisplayID())

    if d < 2.0 {
      segPoints = [dst]
      segDurations = [0.025]
      segFrameIdx = 0
      segAccum = 0
      return
    }

    let stepS = 0.016
    if isRigid {
      let speed = clamp(model.medianSpeedPxS, 240.0, 1800.0)
      let mt = clamp(d / speed, 0.09, 1.8)
      let n = max(2, Int((mt / stepS).rounded()))
      var pts: [CGPoint] = []
      var durs: [Double] = []
      for i in 1...n {
        let u = Double(i) / Double(n)
        pts.append(CGPoint(x: Double(src.x) + Double(dst.x - src.x) * u, y: Double(src.y) + Double(dst.y - src.y) * u))
        durs.append(mt / Double(n))
      }
      segPoints = pts
      segDurations = durs
      segFrameIdx = 0
      segAccum = 0
      return
    }

    let speedMult = isSmarter ? 1.18 : (isExplore ? 0.96 : 1.0)
    let arcMult = isSmarter ? 0.58 : (isExplore ? 1.65 : 1.0)
    let id = log2(d / max(targetW, 24.0) + 1.0)
    let mtMs = clamp((model.fittsInterceptMs + model.fittsSlopeMs * id) * randNormal(1.0, 0.1) / speedMult, 130.0, 1800.0)
    let mt = mtMs / 1000.0

    let ux = Double(dst.x - src.x) / d
    let uy = Double(dst.y - src.y) / d
    let nx = -uy
    let ny = ux

    var arcRatio = randNormal(isExplore ? model.arcMeanRatio * 0.25 : model.arcMeanRatio, max(model.arcStdRatio, 0.055) * arcMult)
    if isExplore && abs(arcRatio) < 0.07 {
      arcRatio = (Bool.random() ? 1.0 : -1.0) * Double.random(in: 0.08...0.2)
    }
    arcRatio = clamp(arcRatio, -0.35, 0.35)
    let bend = arcRatio * d * 1.32
    let t1 = clamp(randNormal(0.32, 0.05), 0.18, 0.45)
    let t2 = clamp(randNormal(0.68, 0.05), 0.55, 0.84)
    let c1x = Double(src.x) + Double(dst.x - src.x) * t1 + nx * bend * randNormal(0.95, 0.2)
    let c1y = Double(src.y) + Double(dst.y - src.y) * t1 + ny * bend * randNormal(0.95, 0.2)
    let c2x = Double(src.x) + Double(dst.x - src.x) * t2 + nx * bend * randNormal(0.72, 0.25)
    let c2y = Double(src.y) + Double(dst.y - src.y) * t2 + ny * bend * randNormal(0.72, 0.25)
    let skew = clamp(randNormal(0.98, 0.09), 0.78, 1.24)

    let n = max(5, Int((mt / stepS).rounded()))
    var pts: [CGPoint] = []
    var durs: [Double] = []
    var ou = 0.0
    for i in 1...n {
      let u = Double(i) / Double(n)
      let su = clamp(pow(u, skew), 0.0, 1.0)
      let s = su * su * su * (10.0 + su * (-15.0 + 6.0 * su))
      ou = ou * 0.84 + randNormal(0, 0.55)
      let env = sin(Double.pi * u)
      let x = clamp(cubicBezier(Double(src.x), c1x, c2x, Double(dst.x), s) + nx * ou * env, 2, Double(bounds.width) - 2)
      let y = clamp(cubicBezier(Double(src.y), c1y, c2y, Double(dst.y), s) + ny * ou * env, 2, Double(bounds.height) - 2)
      pts.append(CGPoint(x: x, y: y))
      durs.append(mt / Double(n))
    }
    segPoints = pts
    segDurations = durs
    segFrameIdx = 0
    segAccum = 0
  }

  private func tickReplay() {
    guard mode == .replaying else { return }
    let now = CACurrentMediaTime()
    let dt = min(0.06, now - lastTick)
    lastTick = now
    if !overlayView.ripples.isEmpty {
      overlayView.ripples.removeAll { now - $0.born > 0.52 }
    }
    if case .countdown = phase {
      // Do not count pre-run countdown as active automation work.
    } else {
      pendingRepWorkSeconds += dt
    }

    switch phase {
    case .countdown(_, let until):
      if let cur = CGEvent(source: nil)?.location {
        overlayView.cursorPt = cur
        overlayView.needsDisplay = true
      }
      if now >= until {
        if let cur = CGEvent(source: nil)?.location {
          lastPostedPt = cur
          lastPostedTime = now
        }
        startCurrentStep()
      }
    case .move:
      segAccum += playbackSpeed.motionTime(dt)
      while segFrameIdx < segPoints.count && segAccum >= segDurations[segFrameIdx] {
        segAccum -= segDurations[segFrameIdx]
        let pt = segPoints[segFrameIdx]
        postMove(pt)
        overlayView.activePoints.append(pt)
        overlayView.cursorPt = pt
        overlayView.cursorPressing = false
        segFrameIdx += 1
      }
      if segFrameIdx < segPoints.count {
        let from = segFrameIdx == 0 ? segStartPt : segPoints[segFrameIdx - 1]
        let to = segPoints[segFrameIdx]
        let fraction = clamp(segAccum / segDurations[segFrameIdx], 0, 1)
        // Interpolate the drawn cursor between event samples.
        overlayView.cursorPt = CGPoint(x: from.x + (to.x - from.x) * fraction,
                                       y: from.y + (to.y - from.y) * fraction)
      }
      overlayView.needsDisplay = true
      if segFrameIdx >= segPoints.count {
        let isRigid = styles[styleIdx] == "rigid"
        let isSmarter = styles[styleIdx] == "smarter"
        let dwell = isRigid ? 0.05 : clamp(randNormal(model.preClickDwellMs, 26.0) * (isSmarter ? 0.65 : 1.0) / 1000.0, 0.02, 0.28)
        phase = .dwell(now + dwell)
      }
    case .dwell(let until):
      if now >= until {
        let card = panelRectInCG().insetBy(dx: -2, dy: -2)
        guard !card.contains(segTargetPt), segDragEndPt.map({ !card.contains($0) }) ?? true else {
          stopPlayback(message: "This card is on top of the target. Move it and start again.", mood: "stuck")
          return
        }
        if let dragEnd = segDragEndPt {
          postDrag(from: segTargetPt, to: dragEnd)
          overlayView.activePoints.append(dragEnd)
          overlayView.cursorPt = dragEnd
          overlayView.clickMarkers.append((segTargetPt, stepIdx + 1, activeRunColor))
          overlayView.ripples.append(RippleItem(pt: dragEnd, born: now, color: activeRunColor))
          phase = .postPause(now + 0.22)
        } else {
          let step = replaySteps[stepIdx]
          if let marked = step.markedArea, step.canMarkArea {
            let bounds = CGDisplayBounds(CGMainDisplayID())
            guard let current = take,
                  marked.visible(in: bounds, scale: current.scale(to: bounds))?.contains(segTargetPt) == true,
                  matchesMarkedApp(step, at: segTargetPt) else {
              stopPlayback(message: "Step \(stepIdx + 1) · Marked area moved or covered", mood: "stuck")
              return
            }
          } else if let target = segTargetElement {
            guard let hit = axElement(at: segTargetPt),
                  let hitControl = findAXAncestor(of: hit, matching: isAXReplayControl),
                  CFEqual(hitControl, target) else {
              stopPlayback(message: "Target moved or is covered · step \(stepIdx + 1)", mood: "stuck")
              return
            }
          }
          if stepIdx + 1 < replaySteps.count && replaySteps[stepIdx + 1].actionKind == "clipboardWait" {
            clipboardBaseline = NSPasteboard.general.changeCount
          }
          postClick(segTargetPt)
          overlayView.cursorPressing = true
          overlayView.clickMarkers.append((segTargetPt, stepIdx + 1, activeRunColor))
          overlayView.ripples.append(RippleItem(pt: segTargetPt, born: now, color: activeRunColor))
          let isRigid = styles[styleIdx] == "rigid"
          let isSmarter = styles[styleIdx] == "smarter"
          let nextIsClip = (stepIdx + 1 < replaySteps.count) && !replaySteps[stepIdx + 1].isClick
          let pause: Double
          if nextIsClip {
            let recordedGap = (replaySteps[stepIdx + 1].t - replaySteps[stepIdx].t) / 1000.0
            pause = clamp(recordedGap, 0.14, 2.0)
          } else {
            pause = isRigid ? 0.12 : clamp(randNormal(model.interStepPauseMs, 34.0) * (isSmarter ? 0.65 : 1.0) / 1000.0, 0.06, 0.36)
          }
          phase = .postPause(now + pause)
        }
        overlayView.needsDisplay = true
      }
    case .waitForClipboard(let until, let baseline):
      if NSPasteboard.general.changeCount != baseline,
         let text = NSPasteboard.general.string(forType: .string), !text.isEmpty {
        didCopyInCurrentRep = true
        recordCompletedStep(at: stepIdx)
        stepIdx += 1
        startCurrentStep()
      } else if now >= until {
        stopPlayback(message: "Clipboard did not change · replay stopped", mood: "stuck")
      }
    case .postPause(let until):
      overlayView.cursorPressing = false
      overlayView.needsDisplay = true
      if now >= until {
        recordCompletedStep(at: stepIdx)
        stepIdx += 1
        startCurrentStep()
      }
    case .repGap(let until):
      overlayView.needsDisplay = true
      if now >= until {
        beginRepetition(withCountdown: false)
      }
    }
  }

  func postMove(_ pt: CGPoint) {
    lastPostedPt = pt
    lastPostedTime = CACurrentMediaTime()
    if let ev = CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: pt, mouseButton: .left) {
      ev.setIntegerValueField(.eventSourceUserData, value: WAYMARK_EVENT_TAG)
      ev.post(tap: .cgSessionEventTap)
    }
  }

  private func postClick(_ pt: CGPoint) {
    lastPostedPt = pt
    lastPostedTime = CACurrentMediaTime()
    if let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: pt, mouseButton: .left),
       let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: pt, mouseButton: .left) {
      down.setIntegerValueField(.eventSourceUserData, value: WAYMARK_EVENT_TAG)
      up.setIntegerValueField(.eventSourceUserData, value: WAYMARK_EVENT_TAG)
      down.post(tap: .cgSessionEventTap)
      up.post(tap: .cgSessionEventTap)
    }
  }

  private func postDrag(from src: CGPoint, to dst: CGPoint) {
    lastPostedPt = dst
    lastPostedTime = CACurrentMediaTime()
    if let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: src, mouseButton: .left) {
      down.setIntegerValueField(.eventSourceUserData, value: WAYMARK_EVENT_TAG)
      down.post(tap: .cgSessionEventTap)
    }
    let steps = 10
    for i in 1...steps {
      let u = Double(i) / Double(steps)
      let pt = CGPoint(x: Double(src.x) + Double(dst.x - src.x) * u, y: Double(src.y) + Double(dst.y - src.y) * u)
      DispatchQueue.main.asyncAfter(deadline: .now() + Double(i) * 0.014) { [weak self] in
        self?.lastPostedPt = pt
        self?.lastPostedTime = CACurrentMediaTime()
        if let drag = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDragged, mouseCursorPosition: pt, mouseButton: .left) {
          drag.setIntegerValueField(.eventSourceUserData, value: WAYMARK_EVENT_TAG)
          drag.post(tap: .cgSessionEventTap)
        }
        if i == steps {
          if let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: dst, mouseButton: .left) {
            up.setIntegerValueField(.eventSourceUserData, value: WAYMARK_EVENT_TAG)
            up.post(tap: .cgSessionEventTap)
          }
        }
      }
    }
  }

  private func postCmdKey(_ keyCode: CGKeyCode) {
    lastPostedTime = CACurrentMediaTime()
    let src = CGEventSource(stateID: .hidSystemState)
    if let down = CGEvent(keyboardEventSource: src, virtualKey: keyCode, keyDown: true) {
      down.flags = .maskCommand
      down.setIntegerValueField(.eventSourceUserData, value: WAYMARK_EVENT_TAG)
      down.post(tap: .cghidEventTap)
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + 0.025) { [weak self] in
      self?.lastPostedTime = CACurrentMediaTime()
      if let up = CGEvent(keyboardEventSource: src, virtualKey: keyCode, keyDown: false) {
        up.flags = .maskCommand
        up.setIntegerValueField(.eventSourceUserData, value: WAYMARK_EVENT_TAG)
        up.post(tap: .cghidEventTap)
      }
    }
  }
}
