import Cocoa

struct RippleItem {
  let pt: CGPoint
  let born: CFTimeInterval
  let color: NSColor
}

final class OverlayView: NSView {
  override var isFlipped: Bool { return true }

  var showLines: Bool = true
  var ghostTrails: [([CGPoint], NSColor)] = []
  var activePoints: [CGPoint] = []
  var activeColor: NSColor = NSColor(srgbRed: 0.11, green: 0.31, blue: 0.85, alpha: 0.94)
  var activeDashed: Bool = false
  var clickMarkers: [(CGPoint, Int, NSColor)] = []
  var clipBadges: [(CGPoint, String, NSColor)] = []
  var targetArea: CGRect?
  var reviewBoxes: [ReviewBox] = []
  var reviewIndex = 0
  var editingSelected = false
  var commitArea: ((Int, CGRect) -> Void)?
  private var gesture: AreaGesture?
  private var gestureIndex: Int?
  private var dragStart: CGPoint?
  var reviewPins: [(point: CGPoint, badge: CGPoint, selected: Bool)] = []
  var onMarkArea: ((CGRect) -> Void)?
  var isPickingArea: Bool { onMarkArea != nil }
  var editing: Bool { isPickingArea || editingSelected }
  private var selectionRect: CGRect?
  var ripples: [RippleItem] = []
  var cursorPt: CGPoint? = nil
  var cursorPressing: Bool = false
  var cursorColor: NSColor = NSColor(srgbRed: 0.11, green: 0.31, blue: 0.85, alpha: 1.0)

  override func resetCursorRects() {
    if isPickingArea { addCursorRect(bounds, cursor: .crosshair) }
  }

  override func acceptsFirstMouse(for event: NSEvent?) -> Bool { isPickingArea }

  // Edge panels forward only their own drags. Never intercept the box interior.
  private func location(_ event: NSEvent) -> CGPoint {
    guard let source = event.window, let window = window else { return .zero }
    let screen = source.convertPoint(toScreen: event.locationInWindow)
    return convert(window.convertPoint(fromScreen: screen), from: nil)
  }

  func cancelGesture() {
    dragStart = nil
    gesture = nil
    gestureIndex = nil
    selectionRect = nil
    needsDisplay = true
  }

  override func mouseDown(with event: NSEvent) {
    guard editing else { return }
    let point = location(event)
    let (index, action) = AreaGesture.begin(at: point, boxes: isPickingArea ? [] : reviewBoxes.filter { $0.index == reviewIndex }, selected: reviewIndex)
    guard index == reviewIndex else { return }
    gestureIndex = index
    dragStart = point
    gesture = action
  }

  override func mouseDragged(with event: NSEvent) {
    guard editing, let action = gesture else { return }
    selectionRect = action.rect(to: location(event), in: bounds)
    needsDisplay = true
  }

  override func mouseUp(with event: NSEvent) {
    guard editing, let start = dragStart, let index = gestureIndex else { return }
    let point = location(event)
    let selection = gesture?.rect(to: point, in: bounds) ?? .null
    cancelGesture()
    if distCG(start, point) < 2 { return }
    if let draw = onMarkArea { draw(selection) }
    else { commitArea?(index, selection) }
  }

  private func drawReview(_ ctx: CGContext) {
    if isPickingArea {
      ctx.setFillColor(NSColor.black.withAlphaComponent(0.13).cgColor)
      ctx.fill(bounds)
    }
    var boxes = reviewBoxes.filter { $0.index != gestureIndex || selectionRect == nil }
    if let rect = selectionRect, !rect.isNull {
      boxes.append(ReviewBox(index: reviewIndex, rect: rect))
    }
    for box in boxes {
      let selected = box.index == reviewIndex
      let color: NSColor = selected ? .systemBlue : .systemTeal
      ctx.setFillColor(color.withAlphaComponent(selected ? 0.08 : 0.03).cgColor)
      ctx.fill(box.rect)
      ctx.setStrokeColor(NSColor.white.withAlphaComponent(0.95).cgColor)
      ctx.stroke(box.rect, width: selected ? 4 : 3)
      ctx.setStrokeColor(color.cgColor)
      ctx.stroke(box.rect, width: selected ? 2.5 : 1.5)
      if selected && editingSelected && !isPickingArea {
        for point in box.corners {
          let handle = CGRect(x: point.x - 4, y: point.y - 4, width: 8, height: 8)
          ctx.setFillColor(NSColor.white.cgColor)
          ctx.fill(handle)
          ctx.stroke(handle, width: 1.5)
        }
      }
      if selected && selectionRect != nil {
        let label = "  \(Int(box.rect.width)) × \(Int(box.rect.height))  " as NSString
        label.draw(at: CGPoint(x: min(box.rect.minX, bounds.maxX - 110), y: max(0, box.rect.minY - 21)),
                   withAttributes: [.font: NSFont.monospacedDigitSystemFont(ofSize: 13, weight: .semibold),
                                    .foregroundColor: NSColor.white, .backgroundColor: NSColor.systemBlue])
      }
    }
  }

  private func buildSmoothPath(_ pts: [CGPoint], straight: Bool) -> CGPath {
    let path = CGMutablePath()
    guard let first = pts.first else { return path }
    path.move(to: first)
    if straight || pts.count <= 2 {
      for i in 1..<pts.count { path.addLine(to: pts[i]) }
    } else {
      for i in 1..<(pts.count - 1) {
        let mid = CGPoint(x: (pts[i].x + pts[i + 1].x) * 0.5, y: (pts[i].y + pts[i + 1].y) * 0.5)
        path.addQuadCurve(to: mid, control: pts[i])
      }
      if let last = pts.last { path.addLine(to: last) }
    }
    return path
  }

  override func draw(_ dirtyRect: NSRect) {
    guard let ctx = NSGraphicsContext.current?.cgContext else { return }
    ctx.clear(bounds)
    ctx.setLineCap(.round)
    ctx.setLineJoin(.round)

    if !reviewPins.isEmpty { drawReview(ctx) }
    if showLines && reviewPins.isEmpty {
      if let area = targetArea, !area.isEmpty, !area.isNull {
        let outline = CGPath(roundedRect: area, cornerWidth: 4, cornerHeight: 4, transform: nil)
        ctx.setFillColor(activeColor.withAlphaComponent(0.12).cgColor)
        ctx.addPath(outline)
        ctx.fillPath()
        ctx.setStrokeColor(activeColor.cgColor)
        ctx.setLineWidth(2.0)
        ctx.addPath(outline)
        ctx.strokePath()
      }
    }
    if !reviewPins.isEmpty {
      for pin in reviewPins {
        if pin.selected && selectionRect != nil { continue }
        let color = pin.selected ? NSColor.systemBlue : NSColor(white: 0.15, alpha: 0.85)
        let r: CGFloat = pin.selected ? 7 : 3
        let dot = CGRect(x: pin.point.x - r, y: pin.point.y - r, width: r * 2, height: r * 2)
        for halo in [true, false] {
          ctx.setStrokeColor(halo ? NSColor.white.cgColor : color.cgColor)
          ctx.setLineWidth((pin.selected ? 3 : 1.5) + (halo ? 2 : 0))
          ctx.strokeLineSegments(between: [pin.point, pin.badge])
          ctx.strokeEllipse(in: dot)
        }
      }
      return
    }
    if showLines && !isPickingArea {
      // Ghost trails from earlier repetitions
      let total = ghostTrails.count
      for (idx, item) in ghostTrails.enumerated() {
        let pts = item.0
        guard pts.count >= 2 else { continue }
        let alpha = CGFloat(0.2 + (Double(idx + 1) / Double(max(total, 1))) * 0.25)
        let path = buildSmoothPath(pts, straight: false)
        ctx.saveGState()
        ctx.addPath(path)
        ctx.setStrokeColor(NSColor(white: 1.0, alpha: alpha * 0.65).cgColor)
        ctx.setLineWidth(4.0)
        ctx.strokePath()
        ctx.addPath(path)
        ctx.setStrokeColor(item.1.withAlphaComponent(alpha).cgColor)
        ctx.setLineWidth(2.0)
        ctx.strokePath()
        ctx.restoreGState()
      }

      // Active trajectory line with bright halo so it is visible on both light & dark apps
      if activePoints.count >= 2 {
        let path = buildSmoothPath(activePoints, straight: activeDashed)
        ctx.saveGState()
        if activeDashed { ctx.setLineDash(phase: 0, lengths: [7, 5]) }
        ctx.addPath(path)
        ctx.setStrokeColor(NSColor(white: 1.0, alpha: 0.72).cgColor)
        ctx.setLineWidth(5.8)
        ctx.strokePath()
        ctx.addPath(path)
        ctx.setStrokeColor(activeColor.cgColor)
        ctx.setLineWidth(3.0)
        ctx.strokePath()
        ctx.restoreGState()
      }

      // Numbered click markers
      let numPara = NSMutableParagraphStyle()
      numPara.alignment = .center
      for m in clickMarkers {
        let pt = m.0
        let r: CGFloat = 9.5
        let rect = CGRect(x: pt.x - r, y: pt.y - r, width: r * 2, height: r * 2)
        ctx.saveGState()
        ctx.setShadow(offset: CGSize(width: 0, height: 1), blur: 4, color: NSColor(white: 0, alpha: 0.25).cgColor)
        ctx.setFillColor(NSColor.white.cgColor)
        ctx.fillEllipse(in: rect)
        ctx.setShadow(offset: .zero, blur: 0, color: nil)
        ctx.setStrokeColor(m.2.cgColor)
        ctx.setLineWidth(2.0)
        ctx.strokeEllipse(in: rect)
        let label = NSString(string: "\(m.1)")
        let attrs: [NSAttributedString.Key: Any] = [
          .font: NSFont.monospacedDigitSystemFont(ofSize: 10, weight: .semibold),
          .foregroundColor: m.2,
          .paragraphStyle: numPara
        ]
        label.draw(in: CGRect(x: pt.x - r, y: pt.y - 6.5, width: r * 2, height: 13), withAttributes: attrs)
        ctx.restoreGState()
      }

      // Clipboard badges (⌘C / ⌘X / ⌘V)
      for b in clipBadges {
        let pt = b.0
        let pillRect = CGRect(x: pt.x + 12, y: pt.y - 22, width: 34, height: 18)
        ctx.saveGState()
        let path = CGPath(roundedRect: pillRect, cornerWidth: 6, cornerHeight: 6, transform: nil)
        ctx.addPath(path)
        ctx.setFillColor(b.2.cgColor)
        ctx.fillPath()
        let txt = NSString(string: b.1)
        let attrs: [NSAttributedString.Key: Any] = [
          .font: NSFont.systemFont(ofSize: 10, weight: .bold),
          .foregroundColor: NSColor.white,
          .paragraphStyle: numPara
        ]
        txt.draw(in: CGRect(x: pillRect.origin.x, y: pillRect.origin.y + 2, width: pillRect.width, height: 14), withAttributes: attrs)
        ctx.restoreGState()
      }
    }

    // Expanding click ripples
    let now = CACurrentMediaTime()
    for rip in ripples {
      let age = (now - rip.born) / 0.48
      if age < 0 || age > 1 { continue }
      let ease = 1.0 - pow(1.0 - age, 3.0)
      let r = CGFloat(7.0 + ease * 26.0)
      let rect = CGRect(x: rip.pt.x - r, y: rip.pt.y - r, width: r * 2, height: r * 2)
      ctx.saveGState()
      ctx.setStrokeColor(rip.color.withAlphaComponent(CGFloat(0.8 * (1.0 - age))).cgColor)
      ctx.setLineWidth(CGFloat(2.5 * (1.0 - ease * 0.6)))
      ctx.strokeEllipse(in: rect)
      ctx.restoreGState()
    }

    // Live custom cursor arrow during replay & test
    if let cp = cursorPt {
      ctx.saveGState()
      ctx.translateBy(x: cp.x, y: cp.y)
      let sc: CGFloat = cursorPressing ? 0.84 : 1.08
      ctx.scaleBy(x: sc, y: sc)

      let arrow = CGMutablePath()
      arrow.move(to: CGPoint(x: 0, y: 0))
      arrow.addLine(to: CGPoint(x: 0, y: 20))
      arrow.addLine(to: CGPoint(x: 5.2, y: 15.2))
      arrow.addLine(to: CGPoint(x: 9.2, y: 23))
      arrow.addLine(to: CGPoint(x: 12.2, y: 21.4))
      arrow.addLine(to: CGPoint(x: 8.2, y: 13.6))
      arrow.addLine(to: CGPoint(x: 14.8, y: 13.0))
      arrow.closeSubpath()

      ctx.setShadow(offset: CGSize(width: 0, height: 2), blur: 6, color: NSColor(white: 0, alpha: 0.35).cgColor)
      ctx.addPath(arrow)
      ctx.setFillColor(cursorColor.cgColor)
      ctx.fillPath()
      ctx.setShadow(offset: .zero, blur: 0, color: nil)
      ctx.addPath(arrow)
      ctx.setStrokeColor(NSColor.white.cgColor)
      ctx.setLineWidth(2.2)
      ctx.strokePath()
      ctx.restoreGState()
    }
  }
}

// Only the selected outline owns a narrow strip of mouse input. The overlay
// itself stays click-through, including the centers of every marked control.
final class AreaEdge: NSPanel {
  weak var overlay: OverlayView?

  init(_ overlay: OverlayView) {
    self.overlay = overlay
    super.init(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    isOpaque = false
    backgroundColor = NSColor(white: 1, alpha: 0.02)
    hasShadow = false
    hidesOnDeactivate = false
    isMovable = false
    isReleasedWhenClosed = false
    collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
  }

  override func sendEvent(_ event: NSEvent) {
    switch event.type {
    case .leftMouseDown: overlay?.mouseDown(with: event)
    case .leftMouseDragged: overlay?.mouseDragged(with: event)
    case .leftMouseUp: overlay?.mouseUp(with: event)
    default: super.sendEvent(event)
    }
  }
}
