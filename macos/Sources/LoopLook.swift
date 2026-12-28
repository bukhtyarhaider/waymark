import SwiftUI
import QuartzCore

/// Loop's place: a teal desk mat at night. Text, type and felt come from the family; the orange is only for home.
enum Look {
  static func hex(_ value: String, _ alpha: CGFloat = 1) -> NSColor {
    let v = UInt32(value.dropFirst(), radix: 16) ?? 0
    return NSColor(srgbRed: CGFloat(v >> 16 & 255) / 255, green: CGFloat(v >> 8 & 255) / 255, blue: CGFloat(v & 255) / 255, alpha: alpha)
  }
  static let mat = hex("#0d1819"), card = hex("#142325"), up = hex("#1d3134"), line = hex("#2b4447")
  static let text = hex("#f2f0eb"), mute = hex("#9cb0b1"), teal = hex("#39c6c2"), ink = hex("#04201f")
  static let glow = hex("#b9f3ff"), home = hex("#ff8160"), rec = hex("#ff6a5c"), warn = hex("#f3bd57")
  static let paper = hex("#ece5d6"), paperInk = hex("#2a211a")
  static let deepTeal = hex("#0c8f8c") // strokes over other apps, readable on white

  private static let fontsReady: Bool = {
    for name in ["Doto-ExtraBold", "Geist-Regular", "Geist-Medium", "Geist-SemiBold"] {
      CTFontManagerRegisterFontsForURL(FamilyStory.assetURL("fonts/\(name).ttf") as CFURL, .process, nil)
    }
    return true
  }()

  static func font(_ size: CGFloat, _ weight: NSFont.Weight = .regular) -> NSFont {
    _ = fontsReady
    let name = weight >= .semibold ? "Geist-SemiBold" : weight >= .medium ? "Geist-Medium" : "Geist-Regular"
    return NSFont(name: name, size: size) ?? .systemFont(ofSize: size, weight: weight)
  }
  static func dots(_ size: CGFloat) -> NSFont {
    _ = fontsReady
    return NSFont(name: "DotoBlack-ExtraBold", size: size) ?? .monospacedSystemFont(ofSize: size, weight: .heavy)
  }
  static func hand(_ size: CGFloat) -> NSFont { NSFont(name: "Noteworthy-Light", size: size) ?? font(size) }

  private static var cache: [String: NSImage] = [:]
  static func image(_ path: String) -> NSImage {
    if let hit = cache[path] { return hit }
    let image = NSImage(contentsOf: FamilyStory.assetURL(path + ".png")) ?? NSImage(size: NSSize(width: 1, height: 1))
    cache[path] = image
    return image
  }

  /// The desk mat: a flat colour with a fine grid of dots.
  static let matPattern: NSColor = {
    let step: CGFloat = 18
    return NSColor(patternImage: NSImage(size: NSSize(width: step, height: step), flipped: false) { rect in
      mat.setFill()
      rect.fill()
      teal.withAlphaComponent(0.17).setFill()
      NSBezierPath(ovalIn: NSRect(x: step / 2 - 0.8, y: step / 2 - 0.8, width: 1.6, height: 1.6)).fill()
      return true
    })
  }()
}

extension NSColor { var ui: Color { Color(self) } }
extension NSFont { var ui: Font { Font(self as CTFont) } }

enum LoopPose: String { case calm, focus, cheer, blink, listen }

/// Loop himself. He breathes, blinks, and can be poked or dragged.
final class LoopView: NSView {
  private let figure = CALayer()
  private var images: [LoopPose: CGImage] = [:]
  private var blinkTimer: Timer?
  private var cheerEnd: DispatchWorkItem?
  private(set) var pose: LoopPose = .calm
  private var busy = false
  var onPoke: (() -> Void)?

  override init(frame: NSRect) {
    super.init(frame: frame)
    wantsLayer = true
    figure.contentsGravity = .resizeAspect
    figure.minificationFilter = .trilinear
    figure.frame = bounds
    layer?.addSublayer(figure)
    show(.calm, busy: false)
    setAccessibilityElement(true)
    setAccessibilityRole(.button)
    setAccessibilityLabel("Loop")
    toolTip = "Loop"
  }
  required init?(coder: NSCoder) { nil }
  deinit { blinkTimer?.invalidate() }

  override func layout() {
    super.layout()
    CATransaction.begin()
    CATransaction.setDisableActions(true)
    figure.bounds = CGRect(origin: .zero, size: bounds.size)
    figure.position = CGPoint(x: bounds.midX, y: bounds.midY)
    CATransaction.commit()
  }

  private func draw(_ pose: LoopPose) {
    CATransaction.begin()
    CATransaction.setDisableActions(true)
    if images[pose] == nil { images[pose] = Look.image("loop/\(pose.rawValue)").cgImage(forProposedRect: nil, context: nil, hints: nil) }
    figure.contents = images[pose]
    CATransaction.commit()
  }

  func show(_ pose: LoopPose, busy: Bool) {
    guard pose != self.pose || busy != self.busy || figure.contents == nil else { return }
    cheerEnd?.cancel()
    self.pose = pose
    self.busy = busy
    draw(pose)
    figure.removeAllAnimations()
    blinkTimer?.invalidate()
    guard !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else { return }
    func swing(_ path: String, _ from: CGFloat, _ to: CGFloat, _ seconds: Double) {
      let move = CABasicAnimation(keyPath: path)
      move.fromValue = from
      move.toValue = to
      move.duration = seconds
      move.autoreverses = true
      move.repeatCount = .infinity
      move.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
      figure.add(move, forKey: path)
    }
    if pose == .listen {
      swing("transform.rotation.z", 0.05, 0.11, 1.1) // his head leans towards the paw
    } else if busy {
      swing("transform.rotation.z", -0.028, 0.028, 0.42)
    } else {
      swing("transform.translation.y", 0, 2.5, pose == .cheer ? 0.28 : 2.7)
    }
    if pose == .calm { scheduleBlink() }
  }

  /// Arms up for a moment, then back to calm.
  func cheer(for seconds: Double = 4) {
    show(.cheer, busy: false)
    let end = DispatchWorkItem { [weak self] in self?.show(.calm, busy: false) }
    cheerEnd = end
    DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: end)
  }

  private func scheduleBlink() {
    blinkTimer = Timer.scheduledTimer(withTimeInterval: .random(in: 2.5...6.5), repeats: false) { [weak self] _ in
      guard let self = self, self.pose == .calm else { return }
      self.draw(.blink)
      DispatchQueue.main.asyncAfter(deadline: .now() + 0.13) { [weak self] in
        guard let self = self, self.pose == .calm else { return }
        self.draw(.calm)
        self.scheduleBlink()
      }
    }
  }

  override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
  override func accessibilityPerformPress() -> Bool { onPoke?(); return true }
  // Only the body reacts. The empty corners of the picture belong to whatever is behind them.
  override func hitTest(_ point: NSPoint) -> NSView? {
    let p = convert(point, from: superview)
    let body = bounds.insetBy(dx: bounds.width * 0.14, dy: bounds.height * 0.14)
    return NSBezierPath(ovalIn: body).contains(p) ? self : nil
  }
  override func mouseDown(with event: NSEvent) {
    guard let window = window else { return }
    let card = window.parent ?? window
    let start = window.convertPoint(toScreen: event.locationInWindow), origin = card.frame.origin
    var dragging = false
    while let next = window.nextEvent(matching: [.leftMouseDragged, .leftMouseUp]) {
      let point = window.convertPoint(toScreen: next.locationInWindow)
      if distCG(start, point) >= 4 { dragging = true }
      if dragging {
        let screen = NSScreen.screens.first { $0.frame.contains(point) } ?? card.screen
        card.setFrameOrigin(clampedOrigin(CGPoint(x: origin.x + point.x - start.x, y: origin.y + point.y - start.y),
                                          size: card.frame.size, in: screen?.visibleFrame ?? card.frame))
      }
      if next.type == .leftMouseUp {
        if !dragging { onPoke?() }
        return
      }
    }
  }
}

// MARK: - SwiftUI pieces shared by the windows

struct PillButton: ButtonStyle {
  var fill = Look.up, ink = Look.text
  @Environment(\.isEnabled) private var enabled
  func makeBody(configuration: Configuration) -> some View {
    configuration.label.font(Look.font(12, .semibold).ui).foregroundColor(ink.ui)
      .padding(.horizontal, 13).frame(minHeight: 28)
      .background(Capsule().fill(fill.ui))
      .opacity(!enabled ? 0.4 : configuration.isPressed ? 0.7 : 1)
  }
}

struct DeskMat: View {
  var body: some View {
    Canvas { context, size in
      context.fill(Path(CGRect(origin: .zero, size: size)), with: .color(Look.mat.ui))
      var dots = Path()
      for x in stride(from: 9, to: size.width, by: 18) {
        for y in stride(from: 9, to: size.height, by: 18) {
          dots.addEllipse(in: CGRect(x: x - 0.8, y: y - 0.8, width: 1.6, height: 1.6))
        }
      }
      context.fill(dots, with: .color(Look.teal.ui.opacity(0.17)))
    }
  }
}

extension View {
  func tile(_ radius: CGFloat = 16) -> some View {
    background(RoundedRectangle(cornerRadius: radius).fill(Look.card.ui))
      .overlay(RoundedRectangle(cornerRadius: radius).stroke(Look.line.ui, lineWidth: 1))
  }
}
