import Foundation
import CoreGraphics

struct ClickableArea: Codable {
  let x: Double
  let y: Double
  let width: Double
  let height: Double

  var rect: CGRect { CGRect(x: x, y: y, width: width, height: height) }

  init(_ rect: CGRect) {
    x = rect.minX
    y = rect.minY
    width = rect.width
    height = rect.height
  }
}


struct MarkedArea: Codable {
  // In recording coordinates, like the original click. Older profiles already
  // contain the full selection alongside a clipped relativeToControl value.
  let selection: ClickableArea

  init(visible: CGRect, scale: CGSize) {
    selection = ClickableArea(CGRect(x: visible.minX / scale.width, y: visible.minY / scale.height,
                                    width: visible.width / scale.width, height: visible.height / scale.height))
  }

  func visible(in bounds: CGRect, scale: CGSize) -> CGRect? {
    let s = selection
    guard s.width > 0, s.height > 0 else { return nil }
    let rect = CGRect(x: s.x * scale.width, y: s.y * scale.height,
                      width: s.width * scale.width, height: s.height * scale.height)
    guard [rect.minX, rect.minY, rect.maxX, rect.maxY].allSatisfy({ $0.isFinite }) else { return nil }
    let result = rect.intersection(bounds)
    return result.isNull || result.isEmpty ? nil : result
  }

  static func landing(in rect: CGRect, rigid: Bool, avoiding card: CGRect,
                      allowed: (CGPoint) -> Bool) -> CGPoint? {
    // Leave a point of clearance for pixel rounding. Never fall back to
    // coordinates outside the box if another application covers it.
    guard rect.width > 2, rect.height > 2 else { return nil }
    let safe = rect.insetBy(dx: 1, dy: 1)
    let center = CGPoint(x: safe.midX, y: safe.midY)
    func valid(_ point: CGPoint) -> Bool {
      rect.contains(point) && !card.contains(point) && allowed(point)
    }
    if !rigid {
      for _ in 0..<6 {
        let point = CGPoint(x: CGFloat.random(in: safe.minX...safe.maxX),
                            y: CGFloat.random(in: safe.minY...safe.maxY))
        if valid(point) { return point }
      }
    }
    if valid(center) { return center }
    for x in [safe.minX, safe.midX, safe.maxX] {
      for y in [safe.minY, safe.midY, safe.maxY] {
        let point = CGPoint(x: x, y: y)
        if valid(point) { return point }
      }
    }
    return nil
  }
}

struct ReviewBox {
  let index: Int
  let rect: CGRect

  var edges: [CGRect] {
    let grip = min(5, rect.width / 4, rect.height / 4)
    return [CGRect(x: rect.minX, y: rect.minY, width: rect.width, height: grip),
            CGRect(x: rect.minX, y: rect.maxY - grip, width: rect.width, height: grip),
            CGRect(x: rect.minX, y: rect.minY, width: grip, height: rect.height),
            CGRect(x: rect.maxX - grip, y: rect.minY, width: grip, height: rect.height)]
  }

  var corners: [CGPoint] {
    [CGPoint(x: rect.minX, y: rect.minY), CGPoint(x: rect.maxX, y: rect.minY),
     CGPoint(x: rect.minX, y: rect.maxY), CGPoint(x: rect.maxX, y: rect.maxY)]
  }
}

enum AreaGesture {
  case draw(CGPoint)
  case move(CGRect, CGPoint)
  case resize(CGPoint)

  static func begin(at point: CGPoint, boxes: [ReviewBox], selected: Int) -> (Int, AreaGesture) {
    // The selected box is painted last, so it wins when several steps overlap.
    for box in boxes.reversed() {
      if box.index == selected, let corner = box.corners.firstIndex(where: {
        abs(point.x - $0.x) <= min(7, box.rect.width / 3) &&
        abs(point.y - $0.y) <= min(7, box.rect.height / 3)
      }) {
        return (box.index, .resize(box.corners[3 - corner]))
      }
      if box.rect.contains(point) { return (box.index, .move(box.rect, point)) }
    }
    return (selected, .draw(point))
  }

  func rect(to point: CGPoint, in bounds: CGRect) -> CGRect {
    switch self {
    case .draw(let anchor), .resize(let anchor):
      return CGRect(x: min(point.x, anchor.x), y: min(point.y, anchor.y),
                    width: abs(point.x - anchor.x), height: abs(point.y - anchor.y)).intersection(bounds)
    case .move(let rect, let start):
      let x = max(bounds.minX, min(bounds.maxX - rect.width, rect.minX + point.x - start.x))
      let y = max(bounds.minY, min(bounds.maxY - rect.height, rect.minY + point.y - start.y))
      return CGRect(origin: CGPoint(x: x, y: y), size: rect.size)
    }
  }
}


func clampedOrigin(_ point: CGPoint, size: CGSize, in screen: CGRect) -> CGPoint {
  CGPoint(x: max(screen.minX, min(point.x, screen.maxX - size.width)),
          y: max(screen.minY, min(point.y, screen.maxY - size.height)))
}
