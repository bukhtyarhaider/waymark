import Cocoa

// Each small panel intercepts just its badge. The desktop between badges stays usable.
final class ReviewPin: NSPanel {
  let index: Int
  private let number = NSTextField(labelWithString: "")
  private var start: CGPoint?
  var onRelease: ((Int, CGPoint?) -> Void)?

  init(index: Int) {
    self.index = index
    super.init(contentRect: CGRect(x: 0, y: 0, width: 30, height: 30),
               styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    isOpaque = false
    backgroundColor = .clear
    hidesOnDeactivate = false
    isMovable = false
    isReleasedWhenClosed = false
    collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
    number.stringValue = String(index + 1)
    number.font = .monospacedDigitSystemFont(ofSize: index < 99 ? 13 : 10, weight: .bold)
    number.textColor = .white
    number.alignment = .center
    number.frame = CGRect(x: 0, y: 6, width: 30, height: 18)
    contentView?.addSubview(number)
    contentView?.wantsLayer = true
    contentView?.layer?.cornerRadius = 15
    contentView?.layer?.borderColor = NSColor.white.cgColor
    setAccessibilityLabel("Step \(index + 1)")
  }

  func style(selected: Bool, assigned: Bool) {
    let color = selected ? Look.deepTeal : (assigned ? Look.hex("#5b7f81") : NSColor(white: 0.16, alpha: 1))
    contentView?.layer?.backgroundColor = color.cgColor
    contentView?.layer?.borderWidth = selected ? 3 : 1
  }

  override func sendEvent(_ event: NSEvent) {
    let point = convertPoint(toScreen: event.locationInWindow)
    switch event.type {
    case .leftMouseDown:
      start = point
    case .leftMouseDragged:
      guard let origin = start, distCG(origin, point) >= 4 else { return }
      setFrameOrigin(CGPoint(x: point.x - 15, y: point.y - 15))
    case .leftMouseUp:
      guard let origin = start else { return }
      start = nil
      onRelease?(index, distCG(origin, point) >= 4 ? point : nil)
    default: super.sendEvent(event)
    }
  }

  // Fan out repeated clicks without moving the dots that mark their actual targets.
  static func center(near point: CGPoint, bounds: CGRect, occupied: [CGPoint], avoiding protected: [CGRect]) -> CGPoint {
    let safe = bounds.insetBy(dx: 16, dy: 16)
    for ring in 1...max(1, Int(max(bounds.width, bounds.height) / 32)) {
      for i in 0..<(ring * 8) {
        let angle = CGFloat(i) * .pi / CGFloat(ring * 4) - .pi / 4
        let radius = CGFloat(ring * 34)
        let candidate = CGPoint(x: point.x + cos(angle) * radius, y: point.y + sin(angle) * radius)
        if safe.contains(candidate), !protected.contains(where: { $0.contains(candidate) }),
           !occupied.contains(where: { abs($0.x - candidate.x) < 32 && abs($0.y - candidate.y) < 32 }) {
          return candidate
        }
      }
    }
    return CGPoint(x: min(max(point.x, safe.minX), safe.maxX), y: min(max(point.y, safe.minY), safe.maxY))
  }
}
