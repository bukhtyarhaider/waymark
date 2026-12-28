import Cocoa

final class FloatingPanel: NSPanel {
  override var canBecomeKey: Bool { return true }
  override var canBecomeMain: Bool { return false }

  // Loop's window goes wherever the card goes, also when it is hidden and shown again.
  var companion: NSWindow?
  override func orderOut(_ sender: Any?) {
    if let loop = companion { removeChildWindow(loop); loop.orderOut(sender) }
    super.orderOut(sender)
  }
  override func orderFrontRegardless() {
    super.orderFrontRegardless()
    if let loop = companion, loop.parent == nil { addChildWindow(loop, ordered: .above) }
  }
}

final class CardButton: NSButton {
  private var bgNormal: NSColor = Look.up
  private var fgColor: NSColor = Look.text
  private var hovering = false
  var dims = true // the saved time stays readable while Loop works
  private var fontObj: NSFont = Look.font(11.5, .medium)

  // Keep the play button independent. Only a short click on the status expands the card.
  var draggable = false
  override func mouseDown(with event: NSEvent) {
    guard draggable, let window = window else { super.mouseDown(with: event); return }
    let start = window.convertPoint(toScreen: event.locationInWindow)
    let origin = window.frame.origin
    var dragging = false
    while let next = window.nextEvent(matching: [.leftMouseDragged, .leftMouseUp]) {
      let point = window.convertPoint(toScreen: next.locationInWindow)
      if distCG(start, point) >= 4 { dragging = true }
      if dragging {
        let desired = CGPoint(x: origin.x + point.x - start.x, y: origin.y + point.y - start.y)
        let screen = NSScreen.screens.first { $0.frame.contains(point) } ?? window.screen
        window.setFrameOrigin(clampedOrigin(desired, size: window.frame.size, in: screen?.visibleFrame ?? window.frame))
      }
      if next.type == .leftMouseUp {
        if !dragging { performClick(nil) }
        return
      }
    }
  }

  override var isHighlighted: Bool {
    didSet {
      layer?.opacity = isHighlighted ? 0.72 : (isEnabled || !dims ? 1.0 : 0.42)
    }
  }

  override var isEnabled: Bool {
    didSet {
      layer?.opacity = isEnabled || !dims ? 1.0 : 0.42
    }
  }

  init(title: String, target: AnyObject?, action: Selector?, fontSize: CGFloat = 11.5, weight: NSFont.Weight = .medium) {
    super.init(frame: .zero)
    self.fontObj = Look.font(fontSize, weight)
    self.isBordered = false
    self.bezelStyle = .regularSquare
    self.wantsLayer = true
    self.layer?.cornerRadius = 9
    self.target = target
    self.action = action
    self.translatesAutoresizingMaskIntoConstraints = false
    self.setStyle(title: title, bg: bgNormal, fg: fgColor)
    addTrackingArea(NSTrackingArea(rect: .zero, options: [.mouseEnteredAndExited, .activeAlways, .inVisibleRect], owner: self))
  }

  override func mouseEntered(with event: NSEvent) { hovering = true; paint() }
  override func mouseExited(with event: NSEvent) { hovering = false; paint() }
  private func paint() {
    let lit = hovering && isEnabled
    let color = bgNormal.alphaComponent == 0 ? (lit ? Look.up : .clear) : lit ? bgNormal.blended(withFraction: 0.13, of: .white) ?? bgNormal : bgNormal
    layer?.backgroundColor = color.cgColor
  }

  /// A title made of differently styled parts.
  func setTitle(_ parts: [(String, NSFont, NSColor)]) {
    let text = NSMutableAttributedString()
    for (part, font, color) in parts { text.append(NSAttributedString(string: part, attributes: [.font: font, .foregroundColor: color])) }
    let style = NSMutableParagraphStyle()
    style.alignment = .center
    style.lineBreakMode = .byTruncatingTail
    text.addAttribute(.paragraphStyle, value: style, range: NSRange(location: 0, length: text.length))
    title = text.string
    attributedTitle = text
  }

  required init?(coder: NSCoder) { return nil }

  func setStyle(title: String? = nil, bg: NSColor? = nil, fg: NSColor? = nil) {
    if let b = bg {
      bgNormal = b
      paint()
    }
    if let f = fg { fgColor = f }
    let text = title ?? self.title
    self.title = text
    let para = NSMutableParagraphStyle()
    para.alignment = .center
    para.lineBreakMode = .byTruncatingTail
    let attrs: [NSAttributedString.Key: Any] = [
      .foregroundColor: fgColor,
      .font: fontObj,
      .paragraphStyle: para
    ]
    self.attributedTitle = NSAttributedString(string: text, attributes: attrs)
  }

  override func acceptsFirstMouse(for event: NSEvent?) -> Bool {
    return true
  }

  override var mouseDownCanMoveWindow: Bool {
    return false
  }

  override func resetCursorRects() {
    addCursorRect(bounds, cursor: .pointingHand)
  }
}
