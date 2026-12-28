import Cocoa

/// Loop hops up from the bottom of the screen with a paw at his ear. It never takes the focus or a click.
final class EarsPopup {
  enum Moment { case listening, writing, written, unheard }
  private static let size = CGSize(width: 380, height: 222)

  private let window: NSPanel
  private let stage = NSView(frame: NSRect(origin: .zero, size: size))
  private let loop = LoopView(frame: NSRect(x: 118, y: 44, width: 168, height: 168))
  private let card = NSView(frame: NSRect(x: 20, y: 14, width: 340, height: 50))
  private let label = NSTextField(labelWithString: "")
  private var waves: [CAShapeLayer] = [], bars: [CALayer] = []
  private var moment = Moment.listening
  private var loud = [Double](repeating: 0, count: 5)
  private var line = ""
  private let calm = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion

  init() {
    window = NSPanel(contentRect: NSRect(origin: .zero, size: Self.size), styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
    window.isOpaque = false
    window.backgroundColor = .clear
    window.hasShadow = false
    window.ignoresMouseEvents = true
    window.hidesOnDeactivate = false
    window.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.statusWindow)) + 3)
    window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
    stage.wantsLayer = true
    window.contentView = stage

    // Sound coming in: three arcs that open away from his ear.
    let ear = CGPoint(x: 134, y: 168)
    for n in 0..<3 {
      let wave = CAShapeLayer(), path = CGMutablePath()
      path.addArc(center: .zero, radius: 20 + CGFloat(n) * 15, startAngle: .pi * 0.74, endAngle: .pi * 1.18, clockwise: false)
      wave.path = path
      wave.position = ear
      wave.fillColor = nil
      wave.strokeColor = Look.glow.cgColor
      wave.lineWidth = 5
      wave.lineCap = .round
      wave.opacity = 0.2
      wave.shadowColor = Look.teal.cgColor
      wave.shadowOpacity = 0.9
      wave.shadowRadius = 5
      wave.shadowOffset = .zero
      stage.layer?.addSublayer(wave)
      waves.append(wave)
    }
    stage.addSubview(loop)

    card.wantsLayer = true
    card.layer?.backgroundColor = Look.card.cgColor
    card.layer?.cornerRadius = 25
    card.layer?.borderWidth = 1
    card.layer?.borderColor = Look.line.cgColor
    stage.addSubview(card)
    for n in 0..<5 {
      let bar = CALayer()
      bar.backgroundColor = Look.teal.cgColor
      bar.cornerRadius = 2
      bar.frame = CGRect(x: 20 + CGFloat(n) * 7, y: 23, width: 4, height: 4)
      card.layer?.addSublayer(bar)
      bars.append(bar)
    }
    label.font = Look.font(13.5, .medium)
    label.textColor = Look.text
    label.lineBreakMode = .byTruncatingHead // the newest words stay in view
    label.frame = NSRect(x: 66, y: 15, width: 256, height: 20)
    card.addSubview(label)
  }

  func show(_ moment: Moment, words: String = "") {
    let entering = !window.isVisible || window.alphaValue < 1
    self.moment = moment
    switch moment {
    case .listening:
      line = FamilyStory.shared.line("listening", not: line)
      loop.show(.listen, busy: false)
    case .writing:
      if label.stringValue == line { label.stringValue = FamilyStory.shared.line("writing") }
      loop.show(.focus, busy: true)
    case .written: loop.show(.cheer, busy: false)
    case .unheard:
      line = FamilyStory.shared.line("unheard", not: line)
      loop.show(.calm, busy: false)
    }
    if moment == .listening || moment == .unheard { label.stringValue = line }
    if moment == .written { label.stringValue = words }
    label.lineBreakMode = moment == .written ? .byTruncatingTail : .byTruncatingHead
    label.textColor = moment == .listening ? Look.mute : Look.text
    waves.forEach { $0.isHidden = moment != .listening }
    loud = loud.map { _ in 0 }
    draw()
    if moment == .writing && !calm {
      for (n, bar) in bars.enumerated() {
        let hop = CABasicAnimation(keyPath: "transform.translation.y")
        hop.fromValue = -3
        hop.toValue = 5
        hop.duration = 0.3
        hop.beginTime = CACurrentMediaTime() + Double(n) * 0.07
        hop.autoreverses = true
        hop.repeatCount = .infinity
        bar.add(hop, forKey: "hop")
      }
    } else { bars.forEach { $0.removeAllAnimations() } }
    if entering { enter() }
  }

  private func enter() {
    let screen = (NSScreen.main ?? NSScreen.screens.first)?.visibleFrame ?? .zero
    window.setFrameOrigin(NSPoint(x: screen.midX - Self.size.width / 2, y: screen.minY + 18))
    window.alphaValue = 1
    window.orderFrontRegardless()
    guard !calm else { return }
    let hop = CASpringAnimation(keyPath: "transform.translation.y")
    hop.fromValue = -90
    hop.toValue = 0
    hop.damping = 13
    hop.stiffness = 210
    hop.duration = hop.settlingDuration
    loop.layer?.add(hop, forKey: "hop")
    let fade = CABasicAnimation(keyPath: "opacity")
    fade.fromValue = 0
    fade.toValue = 1
    fade.duration = 0.14
    stage.layer?.add(fade, forKey: "fade")
  }

  /// The words as they come in.
  func words(_ text: String) {
    guard moment == .listening || moment == .writing, !text.isEmpty else { return }
    label.stringValue = text.replacingOccurrences(of: "\n", with: " ")
    label.textColor = Look.text
  }

  /// 0 is silence, 1 is loud.
  func level(_ value: Double) {
    guard moment == .listening else { return }
    loud = Array(loud.dropFirst()) + [value]
    draw()
  }

  private func draw() {
    CATransaction.begin()
    CATransaction.setAnimationDuration(0.09)
    for (n, bar) in bars.enumerated() {
      let height = 4 + CGFloat(loud[n]) * 22
      bar.bounds.size.height = height
    }
    // The newest sound sits at the outer arc and travels to the ear.
    for (n, wave) in waves.enumerated() {
      let value = loud[2 + n]
      wave.opacity = Float(0.16 + 0.84 * value)
      let scale = 1 + (calm ? 0 : CGFloat(value) * 0.12)
      wave.transform = CATransform3DMakeScale(scale, scale, 1)
    }
    CATransaction.commit()
  }

  func hide(_ done: @escaping () -> Void) {
    guard window.isVisible else { return done() }
    NSAnimationContext.runAnimationGroup({ context in
      context.duration = calm ? 0 : 0.16
      window.animator().alphaValue = 0
    }, completionHandler: { [weak self] in
      if let self = self {
        guard self.window.alphaValue == 0 else { return } // he is already back
        self.window.orderOut(nil)
        self.loop.show(.calm, busy: false)
      }
      done()
    })
  }

  func close() { window.orderOut(nil) }
  var picture: NSWindow { window } // for the picture checks
}
