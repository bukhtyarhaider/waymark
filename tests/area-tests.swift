import Foundation
import CoreGraphics
let bounds = CGRect(x: 0, y: 0, width: 1000, height: 600)
let scale = CGSize(width: 2, height: 0.5)
let rect = CGRect(x: 100, y: 100, width: 160, height: 40)
let area = MarkedArea(visible: rect, scale: scale)
let saved = try JSONEncoder().encode(area)
let decoded = try JSONDecoder().decode(MarkedArea.self, from: saved)
precondition(decoded.visible(in: bounds, scale: scale) == rect)
let legacy = #"{"selection":{"x":50,"y":200,"width":80,"height":80},"relativeToControl":{"x":0,"y":0,"width":0.1,"height":0.2}}"#
let restored = try JSONDecoder().decode(MarkedArea.self, from: Data(legacy.utf8))
precondition(restored.visible(in: bounds, scale: scale) == rect)
precondition(restored.visible(in: CGRect(x: 0, y: 0, width: 10, height: 10), scale: scale) == nil)
let center = CGPoint(x: rect.midX, y: rect.midY)
let box = ReviewBox(index: 4, rect: rect)
let other = ReviewBox(index: 2, rect: rect)
let (index, move) = AreaGesture.begin(at: center, boxes: [other, box], selected: 4)
precondition(index == 4)
precondition(move.rect(to: .zero, in: bounds) == CGRect(origin: .zero, size: rect.size))
let (_, resize) = AreaGesture.begin(at: box.corners.last!, boxes: [box], selected: 4)
precondition(resize.rect(to: center, in: bounds) == CGRect(x: 100, y: 100, width: 80, height: 20))
let (newIndex, draw) = AreaGesture.begin(at: center, boxes: [], selected: 7)
precondition(newIndex == 7 && draw.rect(to: box.corners.first!, in: bounds).width == 80)
precondition(MarkedArea.landing(in: rect, rigid: true, avoiding: .null) { _ in true } == center)
precondition(MarkedArea.landing(in: rect, rigid: false, avoiding: rect) { _ in true } == nil)
precondition(MarkedArea.landing(in: rect, rigid: false, avoiding: .null) { _ in false } == nil)
let card = CGRect(x: 100, y: 100, width: 80, height: 40)
var points = Set<Int>()
for _ in 0..<500 {
  let p = MarkedArea.landing(in: rect, rigid: false, avoiding: card) { _ in true }!
  precondition(rect.contains(p) && !card.contains(p))
  points.insert(Int(p.x))
}
precondition(points.count > 10)
print("Area checks passed.")

// The center and surrounding desktop must remain available to other apps.
for size in [CGSize(width: 6, height: 6), rect.size] {
  let target = ReviewBox(index: 1, rect: CGRect(origin: rect.origin, size: size))
  let middle = CGPoint(x: target.rect.midX, y: target.rect.midY)
  precondition(target.edges.count == 4)
  precondition(target.edges.allSatisfy { target.rect.contains($0) && !$0.contains(middle) })
}
let compact = CGSize(width: 238, height: 46)
precondition(clampedOrigin(CGPoint(x: 990, y: -10), size: compact, in: bounds) == CGPoint(x: 762, y: 0))
let otherScreen = bounds.offsetBy(dx: -1000, dy: 100)
precondition(clampedOrigin(.zero, size: compact, in: otherScreen) == CGPoint(x: -238, y: 100))
print("Overlay and compact player checks passed.")
