import Cocoa

extension AppController {
  @objc func onReviewClickAreas() { showReview(at: nil) }

  func showReview(at initialIndex: Int?) {
    guard mode == .idle, areaDraft == nil, let take = take,
          take.clicks.contains(where: { $0.canMarkArea }) else { return }
    // The main display may have changed resolution since the card was opened.
    if let screen = NSScreen.screens.first {
      overlayWin.setFrame(screen.frame, display: true)
      overlayView.frame = CGRect(origin: .zero, size: screen.frame.size)
    }
    areaDraft = take
    areaProfileId = activeProfileId
    areaUndo.removeAll()

    let screen = panel.screen?.visibleFrame ?? NSScreen.screens[0].visibleFrame
    let frame = CGRect(x: screen.maxX - 428, y: screen.minY + 28, width: 404, height: 264)
    let review = FloatingPanel(contentRect: frame, styleMask: [.titled, .nonactivatingPanel], backing: .buffered, defer: false)
    review.title = "Where may I click?"
    review.appearance = NSAppearance(named: .darkAqua)
    review.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
    review.hidesOnDeactivate = false
    review.isReleasedWhenClosed = false
    review.isFloatingPanel = true
    review.level = NSWindow.Level(rawValue: panel.level.rawValue + 1)
    review.isMovableByWindowBackground = true
    areaEdges = (0..<4).map { _ in AreaEdge(overlayView) }
    overlayView.commitArea = { [weak self] index, rect in self?.setArea(rect, at: index) }

    let heading = NSTextField(labelWithString: activeProfileName)
    heading.font = .systemFont(ofSize: 16, weight: .semibold)
    heading.lineBreakMode = .byTruncatingTail
    heading.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
    areaCount = NSTextField(labelWithString: "")
    areaCount.textColor = .secondaryLabelColor
    areaCount.font = .monospacedDigitSystemFont(ofSize: 12, weight: .medium)
    areaCount.setContentHuggingPriority(.required, for: .horizontal)
    let summary = NSStackView(views: [heading, NSView(), areaCount])
    summary.orientation = .horizontal
    areaViewMode = NSSegmentedControl(labels: ["Selected step", "All areas", "Hide markers"], trackingMode: .selectOne,
      target: self, action: #selector(onChangeAreaMode))
    areaViewMode.selectedSegment = 0
    areaViewMode.segmentDistribution = .fillEqually
    areaViewMode.setAccessibilityLabel("Review mode")
    areaHelp = NSTextField(wrappingLabelWithString: "")
    areaHelp.textColor = .secondaryLabelColor
    areaHelp.font = .systemFont(ofSize: 12)
    areaHelp.preferredMaxLayoutWidth = 372
    areaStepPicker = NSPopUpButton(frame: .zero, pullsDown: false)
    areaStepPicker.target = self
    areaStepPicker.action = #selector(onAreaReviewStep)
    areaStepPicker.setAccessibilityLabel("Recorded click")
    areaStatus = NSTextField(wrappingLabelWithString: "")
    areaStatus.font = .systemFont(ofSize: 12, weight: .medium)
    areaStatus.textColor = .labelColor
    areaStatus.preferredMaxLayoutWidth = 372

    areaMarkButton = NSButton(title: "Mark area", target: self, action: #selector(onDrawReviewArea))
    areaRemoveButton = NSButton(title: "Remove area", target: self, action: #selector(onRemoveReviewArea))
    areaPreviousButton = NSButton(title: "Previous", target: self, action: #selector(onNavigateReviewStep(_:)))
    areaPreviousButton.tag = -1
    areaNextButton = NSButton(title: "Next", target: self, action: #selector(onNavigateReviewStep(_:)))
    areaNextButton.tag = 1
    areaDoneButton = NSButton(title: "Done", target: self, action: #selector(onFinishAreaReview))
    areaDoneButton.keyEquivalent = "\r"
    let spacer = NSView()
    spacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
    areaUndoButton = NSButton(title: "Undo", target: self, action: #selector(onUndoArea))
    areaUndoButton.keyEquivalent = "z"
    areaUndoButton.keyEquivalentModifierMask = [.command]
    let cancel = NSButton(title: "Cancel", target: self, action: #selector(onCancelReview))
    cancel.keyEquivalent = "\u{1b}"
    let areaActions = NSStackView(views: [areaMarkButton, areaRemoveButton, areaUndoButton])
    let navigation = NSStackView(views: [areaPreviousButton, areaNextButton, spacer, cancel, areaDoneButton])
    for row in [areaActions, navigation] {
      row.orientation = .horizontal
      row.spacing = 8
    }

    let content = NSStackView(views: [summary, areaViewMode, areaStepPicker, areaStatus, areaActions, areaHelp, navigation])
    content.orientation = .vertical
    content.alignment = .leading
    content.spacing = 9
    content.translatesAutoresizingMaskIntoConstraints = false
    let host = NSView()
    host.addSubview(content)
    review.contentView = host
    NSLayoutConstraint.activate([
      content.leadingAnchor.constraint(equalTo: host.leadingAnchor, constant: 16),
      content.trailingAnchor.constraint(equalTo: host.trailingAnchor, constant: -16),
      content.topAnchor.constraint(equalTo: host.topAnchor, constant: 15),
      summary.widthAnchor.constraint(equalTo: content.widthAnchor),
      areaViewMode.widthAnchor.constraint(equalTo: content.widthAnchor),
      areaHelp.widthAnchor.constraint(equalTo: content.widthAnchor),
      areaHelp.heightAnchor.constraint(greaterThanOrEqualToConstant: 44),
      areaStepPicker.widthAnchor.constraint(equalTo: content.widthAnchor),
      areaStatus.widthAnchor.constraint(equalTo: content.widthAnchor),
      navigation.widthAnchor.constraint(equalTo: content.widthAnchor),
      content.bottomAnchor.constraint(equalTo: host.bottomAnchor, constant: -14)
    ])

    for (index, click) in take.clicks.enumerated() where click.canMarkArea {
      areaStepPicker.addItem(withTitle: click.shortSummary(index: index + 1))
      areaStepPicker.lastItem?.tag = index
      let pin = ReviewPin(index: index)
      pin.level = NSWindow.Level(rawValue: overlayWin.level.rawValue + 1)
      pin.onRelease = { [weak self] index, point in self?.releasePin(index, at: point) }
      reviewPins.append(pin)
    }
    areaStepPicker.selectItem(at: 0)
    if let index = initialIndex { areaStepPicker.selectItem(withTag: index) }
    areaReview = review
    areaMarkButton.bezelColor = Look.deepTeal
    areaHelp.setContentHuggingPriority(.defaultLow, for: .vertical)
    areaHelp.setContentCompressionResistancePriority(.defaultLow, for: .vertical)
    panel.orderOut(nil)
    review.makeKeyAndOrderFront(nil)
    refreshAreaReview()
  }

  private func refreshAreaReview(message: String? = nil) {
    guard let draft = areaDraft, let item = areaStepPicker.selectedItem else { return }
    let click = draft.clicks[item.tag]
    let selecting = overlayView.isPickingArea
    item.title = click.shortSummary(index: item.tag + 1)
    areaStepPicker.isEnabled = !selecting
    areaPreviousButton.isEnabled = !selecting && areaStepPicker.indexOfSelectedItem > 0
    areaNextButton.isEnabled = !selecting && areaStepPicker.indexOfSelectedItem < areaStepPicker.numberOfItems - 1
    areaMarkButton.title = selecting ? "Cancel drawing" : (click.markedArea == nil ? "Mark area" : "Redraw area")
    areaRemoveButton.isEnabled = !selecting && click.markedArea != nil
    areaDoneButton.isEnabled = !selecting
    areaUndoButton.isEnabled = !selecting && !areaUndo.isEmpty
    let all = areaViewMode.selectedSegment == 1
    areaViewMode.isEnabled = !selecting
    let hidden = areaViewMode.selectedSegment == 2
    overlayView.editingSelected = !hidden
    overlayWin.ignoresMouseEvents = !selecting
    areaEdges.forEach { $0.orderOut(nil) }
    if hidden {
      overlayWin.orderOut(nil)
      reviewPins.forEach { $0.orderOut(nil) }
    } else if !overlayWin.isVisible {
      overlayWin.orderFrontRegardless()
    }
    let count = draft.clicks.filter { $0.canMarkArea && $0.markedArea != nil }.count
    areaCount.stringValue = "\(count) of \(reviewPins.count) marked"
    areaDoneButton.title = areaUndo.isEmpty ? "Done" : "Save changes"
    let bounds = overlayView.bounds
    let scale = draft.scale(to: bounds)
    let current = click.markedArea?.visible(in: bounds, scale: scale)
    let size = current.map { "\(Int($0.width.rounded())) × \(Int($0.height.rounded())) pt · Anywhere inside" }
    let hint = selecting ? "Drag to draw the new area" : size ?? (click.markedArea == nil ? "Original click" : "Off screen · Redraw this area")
    areaStatus.textColor = message == nil ? .labelColor : .systemOrange
    areaStatus.stringValue = "Step \(item.tag + 1) · " + (message ?? hint)
    areaHelp.stringValue = selecting ? "Draw anywhere on the main display. The whole box becomes clickable. Press Esc to cancel drawing." :
      hidden ? "Markers are hidden. Use other apps freely. Mark area shows the selected step again." :
      all ? "Click through boxes to use other apps. Drag a number or the teal border to move. Drag a teal corner to resize." :
      "Drag the teal border to move the area or a corner to resize it. To create a box, choose Mark area and draw around the target."

    overlayView.reviewIndex = item.tag
    overlayView.reviewBoxes = []
    overlayView.reviewPins = []
    guard !hidden else { return }
    if !selecting, let rect = current {
      for (edge, strip) in zip(areaEdges, ReviewBox(index: item.tag, rect: rect).edges) {
        edge.level = overlayWin.level
        edge.setFrame(overlayWin.convertToScreen(overlayView.convert(strip, to: nil)), display: true)
        edge.orderFrontRegardless()
      }
    }
    // A badge for one step must not steal clicks from a neighboring target.
    var protected = reviewPins.map { pin -> CGRect in
      let step = draft.clicks[pin.index]
      let area = step.markedArea?.visible(in: bounds, scale: scale) ??
        CGRect(x: step.x * scale.width, y: step.y * scale.height, width: 1, height: 1)
      return area.insetBy(dx: -19, dy: -19)
    }
    if let editor = areaReview {
      let frame = overlayView.convert(overlayWin.convertFromScreen(editor.frame), from: nil)
      protected.append(frame.insetBy(dx: -16, dy: -16))
    }
    var occupied: [CGPoint] = []
    for pin in reviewPins {
      guard all || pin.index == item.tag else { pin.orderOut(nil); continue }
      let step = draft.clicks[pin.index]
      let selected = pin.index == item.tag
      let area = step.markedArea?.visible(in: bounds, scale: scale)
      if let rect = area, all || selected {
        overlayView.reviewBoxes.append(ReviewBox(index: pin.index, rect: rect))
      }
      let point = area.map { CGPoint(x: $0.midX, y: $0.midY) } ??
        CGPoint(x: step.x * scale.width, y: step.y * scale.height)
      let center = ReviewPin.center(near: point, bounds: bounds, occupied: occupied, avoiding: protected)
      occupied.append(center)
      overlayView.reviewPins.append((point, center, selected))
      let screen = overlayWin.convertPoint(toScreen: overlayView.convert(center, to: nil))
      pin.setFrameOrigin(CGPoint(x: screen.x - 15, y: screen.y - 15))
      pin.style(selected: selected, assigned: area != nil)
      pin.ignoresMouseEvents = selecting || protected.contains(where: { $0.contains(center) })
      pin.orderFrontRegardless()
    }
    overlayView.reviewBoxes.sort { $0.index != item.tag && $1.index == item.tag }
    overlayWin.invalidateCursorRects(for: overlayView)
    overlayView.reviewPins.sort { !$0.selected && $1.selected }
    overlayView.needsDisplay = true
  }

  private func releasePin(_ index: Int, at screen: CGPoint?) {
    guard areaDraft != nil else { return }
    areaStepPicker.selectItem(withTag: index)
    guard let screen = screen else { refreshAreaReview(); return }
    let point = overlayView.convert(overlayWin.convertPoint(fromScreen: screen), from: nil)
    guard let draft = areaDraft else { return }
    let bounds = overlayView.bounds
    let previous = draft.clicks[index].markedArea?.visible(in: bounds, scale: draft.scale(to: bounds))
    let size = previous?.size ?? CGSize(width: 24, height: 24)
    let rect = CGRect(x: point.x - size.width / 2, y: point.y - size.height / 2, width: size.width, height: size.height)
    setArea(AreaGesture.move(rect, point).rect(to: point, in: bounds), at: index)
  }

  @objc private func onChangeAreaMode() {
    overlayView.cancelGesture()
    refreshAreaReview()
  }

  @objc private func onUndoArea() {
    guard var draft = areaDraft, let (index, previous) = areaUndo.popLast() else { return }
    draft.clicks[index] = previous
    areaDraft = draft
    areaStepPicker.selectItem(withTag: index)
    refreshAreaReview()
  }

  @objc private func onAreaReviewStep() {
    refreshAreaReview()
  }

  @objc private func onNavigateReviewStep(_ button: NSButton) {
    areaStepPicker.selectItem(at: areaStepPicker.indexOfSelectedItem + button.tag)
    refreshAreaReview()
  }

  @objc private func onDrawReviewArea() {
    overlayView.cancelGesture()
    if overlayView.isPickingArea {
      overlayView.onMarkArea = nil
    } else if let index = areaStepPicker.selectedItem?.tag {
      if areaViewMode.selectedSegment == 2 { areaViewMode.selectedSegment = 0 }
      overlayView.onMarkArea = { [weak self] rect in
        self?.overlayView.onMarkArea = nil
        self?.setArea(rect, at: index)
      }
    }
    refreshAreaReview()
  }

  private func setArea(_ rect: CGRect, at index: Int) {
    guard var draft = areaDraft, draft.clicks.indices.contains(index),
          draft.clicks[index].canMarkArea else { return }
    areaStepPicker.selectItem(withTag: index)
    let bounds = overlayView.bounds
    let selection = rect.intersection(bounds)
    guard !selection.isNull, selection.width >= 6, selection.height >= 6 else {
      refreshAreaReview(message: "Draw a box at least 6 × 6 points.")
      return
    }
    areaUndo.append((index, draft.clicks[index]))
    draft.clicks[index].markedArea = MarkedArea(visible: selection, scale: draft.scale(to: bounds))
    areaDraft = draft
    refreshAreaReview()
  }

  @objc private func onCancelReview() {
    if overlayView.isPickingArea { onDrawReviewArea(); return }
    if !areaUndo.isEmpty {
      let alert = NSAlert()
      alert.messageText = "Discard unsaved area changes?"
      alert.informativeText = "Your previously saved steps will stay unchanged."
      alert.addButton(withTitle: "Keep editing")
      alert.addButton(withTitle: "Discard changes")
      guard let window = areaReview else { return }
      alert.beginSheetModal(for: window) { [weak self] response in
        if response == .alertSecondButtonReturn { self?.closeReview(message: nil) }
      }
    } else { closeReview(message: nil) }
  }

  @objc private func onRemoveReviewArea() {
    guard var draft = areaDraft, let index = areaStepPicker.selectedItem?.tag else { return }
    areaUndo.append((index, draft.clicks[index]))
    draft.clicks[index].markedArea = nil
    areaDraft = draft
    refreshAreaReview()
  }

  @objc private func onFinishAreaReview() {
    guard let draft = areaDraft, !overlayView.isPickingArea else { return }
    var message: String?
    if !areaUndo.isEmpty {
      do {
        if let id = areaProfileId {
          guard let url = savedProfiles.first(where: { $0.profile.id == id })?.url else {
            refreshAreaReview(message: "The saved profile is unavailable. Restore it before saving these areas.")
            return
          }
          var profile = try JSONDecoder().decode(SavedProfile.self, from: Data(contentsOf: url))
          profile.take = draft
          try writeSavedJSON(profile, to: url)
          reloadSavedProfiles()
          do {
            try writeSavedJSON(draft, to: takeURL)
          } catch {
            message = "Areas saved to the profile. The recent-take copy could not be updated."
          }
        } else {
          try writeSavedJSON(draft, to: takeURL)
        }
      } catch {
        refreshAreaReview(message: "Could not save these areas. Check the Waymark data folder and try again.")
        return
      }
      take = draft
      if message == nil { message = "Click areas saved" }
    }
    closeReview(message: message)
  }

  private func closeReview(message: String?) {
    overlayView.cancelGesture()
    overlayView.onMarkArea = nil
    areaEdges.forEach { $0.orderOut(nil) }
    areaEdges.removeAll()
    overlayWin.orderFrontRegardless()
    overlayView.commitArea = nil
    overlayView.editingSelected = false
    overlayWin.ignoresMouseEvents = true
    overlayWin.invalidateCursorRects(for: overlayView)
    overlayView.reviewBoxes = []
    overlayView.reviewPins = []
    reviewPins.forEach { $0.orderOut(nil) }
    reviewPins.removeAll()
    areaUndo.removeAll()
    overlayView.needsDisplay = true
    areaDraft = nil
    areaProfileId = nil
    areaReview?.orderOut(nil)
    areaReview = nil
    panel.orderFrontRegardless()
    updateUI(customSub: message)
  }
}
