import Cocoa

final class FloatingPanel: NSPanel {
  override var canBecomeKey: Bool { return true }
  override var canBecomeMain: Bool { return false }
}

final class CardButton: NSButton {
  private var bgNormal: NSColor = NSColor(srgbRed: 0.12, green: 0.16, blue: 0.22, alpha: 1.0)
  private var fgColor: NSColor = .white
  private var fontObj: NSFont = NSFont.systemFont(ofSize: 11.5, weight: .medium)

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
      layer?.opacity = isHighlighted ? 0.72 : (isEnabled ? 1.0 : 0.42)
    }
  }

  override var isEnabled: Bool {
    didSet {
      layer?.opacity = isEnabled ? 1.0 : 0.42
    }
  }

  init(title: String, target: AnyObject?, action: Selector?, fontSize: CGFloat = 11.5, weight: NSFont.Weight = .medium) {
    super.init(frame: .zero)
    self.fontObj = NSFont.systemFont(ofSize: fontSize, weight: weight)
    self.isBordered = false
    self.bezelStyle = .regularSquare
    self.wantsLayer = true
    self.layer?.cornerRadius = 9
    self.target = target
    self.action = action
    self.translatesAutoresizingMaskIntoConstraints = false
    self.setStyle(title: title, bg: bgNormal, fg: fgColor)
  }

  required init?(coder: NSCoder) { return nil }

  func setStyle(title: String? = nil, bg: NSColor? = nil, fg: NSColor? = nil) {
    if let b = bg {
      bgNormal = b
      layer?.backgroundColor = b.cgColor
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
