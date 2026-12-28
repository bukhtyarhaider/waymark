import Cocoa
import AVFoundation

enum CelebrationAudio {
  private static var activeSound: NSSound?
  private static let synthesizer = AVSpeechSynthesizer()
  private static var pendingSpeech: DispatchWorkItem?

  /// Synthesizes a pleasant ascending C-major sparkle arpeggio WAV in memory
  /// (no external sound files required).
  static func makeFanfareWav(sampleRate: Int = 44100) -> Data {
    let notes: [(freq: Double, start: Double, dur: Double, amp: Double)] = [
      (523.25, 0.00, 0.24, 0.22), // C5
      (659.25, 0.09, 0.25, 0.22), // E5
      (783.99, 0.18, 0.28, 0.24), // G5
      (1046.50, 0.27, 0.44, 0.28) // C6
    ]
    let totalDuration = 0.74
    let sampleCount = Int(Double(sampleRate) * totalDuration)
    var pcm = Data(capacity: sampleCount * 2)

    for i in 0..<sampleCount {
      let t = Double(i) / Double(sampleRate)
      var sample = 0.0
      for note in notes {
        let local = t - note.start
        if local >= 0 && local < note.dur {
          let attack = min(1.0, local / 0.012)
          let decay = exp(-local * 5.8)
          let env = attack * decay
          let fundamental = sin(2.0 * .pi * note.freq * local)
          let overtone = 0.25 * sin(2.0 * .pi * note.freq * 2.0 * local)
          sample += (fundamental + overtone) * note.amp * env
        }
      }
      let clamped = max(-0.95, min(0.95, sample))
      var intSample = Int16(clamped * Double(Int16.max)).littleEndian
      withUnsafeBytes(of: &intSample) { pcm.append(contentsOf: $0) }
    }

    var wav = Data(capacity: 44 + pcm.count)
    func appendLE(_ value: UInt32) {
      var v = value.littleEndian
      withUnsafeBytes(of: &v) { wav.append(contentsOf: $0) }
    }
    func appendLE16(_ value: UInt16) {
      var v = value.littleEndian
      withUnsafeBytes(of: &v) { wav.append(contentsOf: $0) }
    }
    wav.append("RIFF".data(using: .ascii)!)
    appendLE(UInt32(36 + pcm.count))
    wav.append("WAVE".data(using: .ascii)!)
    wav.append("fmt ".data(using: .ascii)!)
    appendLE(16)
    appendLE16(1) // PCM
    appendLE16(1) // Mono
    appendLE(UInt32(sampleRate))
    appendLE(UInt32(sampleRate * 2))
    appendLE16(2)
    appendLE16(16)
    wav.append("data".data(using: .ascii)!)
    appendLE(UInt32(pcm.count))
    wav.append(pcm)
    return wav
  }

  static func play(voiceLine: String) {
    pendingSpeech?.cancel()
    if synthesizer.isSpeaking {
      synthesizer.stopSpeaking(at: .immediate)
    }
    if let sound = NSSound(data: makeFanfareWav()) {
      activeSound = sound
      sound.volume = 0.85
      sound.play()
    } else {
      NSSound(named: NSSound.Name("Hero"))?.play()
    }
    let work = DispatchWorkItem {
      let utterance = AVSpeechUtterance(string: voiceLine)
      utterance.rate = 0.50
      utterance.pitchMultiplier = 1.04
      utterance.volume = 0.92
      if let voice = AVSpeechSynthesisVoice(language: "en-US") {
        utterance.voice = voice
      }
      synthesizer.speak(utterance)
    }
    pendingSpeech = work
    DispatchQueue.main.asyncAfter(deadline: .now() + 0.42, execute: work)
  }

  static func stop() {
    pendingSpeech?.cancel()
    pendingSpeech = nil
    activeSound?.stop()
    activeSound = nil
    if synthesizer.isSpeaking {
      synthesizer.stopSpeaking(at: .immediate)
    }
  }
}

private struct ConfettiPiece {
  var x: CGFloat
  var y: CGFloat
  var vx: CGFloat
  var vy: CGFloat
  var size: CGFloat
  var aspect: CGFloat
  var angle: CGFloat
  var spin: CGFloat
  var wobblePhase: CGFloat
  var wobbleSpeed: CGFloat
  var shape: Int // 0 = rect, 1 = circle, 2 = star
  var color: NSColor
}

final class NonActivatingOverlayPanel: NSPanel {
  override var canBecomeKey: Bool { false }
  override var canBecomeMain: Bool { false }
}

final class CelebrationView: NSView {
  override var isFlipped: Bool { true }

  private var pieces: [ConfettiPiece] = []
  private var milestone: Milestone?
  private var totalSavedText: String = ""
  private var elapsed: Double = 0
  private let duration: Double = 5.4

  private let confettiColors: [NSColor] = [
    NSColor(srgbRed: 0.98, green: 0.75, blue: 0.14, alpha: 1.0), // Gold
    NSColor(srgbRed: 0.23, green: 0.51, blue: 0.96, alpha: 1.0), // Cobalt
    NSColor(srgbRed: 0.06, green: 0.73, blue: 0.51, alpha: 1.0), // Emerald
    NSColor(srgbRed: 0.96, green: 0.25, blue: 0.37, alpha: 1.0), // Coral
    NSColor(srgbRed: 0.66, green: 0.33, blue: 0.97, alpha: 1.0), // Violet
    NSColor(srgbRed: 0.93, green: 0.28, blue: 0.60, alpha: 1.0), // Pink
    NSColor(srgbRed: 0.02, green: 0.71, blue: 0.83, alpha: 1.0)  // Cyan
  ]

  func start(milestone: Milestone, totalSavedSeconds: Double) {
    self.milestone = milestone
    self.totalSavedText = TimeSavedFormatter.format(totalSavedSeconds)
    self.elapsed = 0
    self.pieces = []

    let w = max(bounds.width, 800)
    let origins: [(CGFloat, CGFloat, CGFloat)] = [
      (w * 0.22, -14, 1.0),
      (w * 0.50, -18, 0.0),
      (w * 0.78, -14, -1.0)
    ]
    for i in 0..<140 {
      let origin = origins[i % origins.count]
      let spreadX = CGFloat.random(in: -260...260) + origin.2 * CGFloat.random(in: 40...180)
      let speedY = CGFloat.random(in: 120...420)
      pieces.append(ConfettiPiece(
        x: origin.0 + CGFloat.random(in: -90...90),
        y: origin.1 - CGFloat.random(in: 0...140),
        vx: spreadX,
        vy: speedY,
        size: CGFloat.random(in: 7...14),
        aspect: CGFloat.random(in: 0.45...0.85),
        angle: CGFloat.random(in: 0...(2 * .pi)),
        spin: CGFloat.random(in: -7.5...7.5),
        wobblePhase: CGFloat.random(in: 0...(2 * .pi)),
        wobbleSpeed: CGFloat.random(in: 3.5...7.5),
        shape: i % 9 == 0 ? 2 : (i % 4 == 0 ? 1 : 0),
        color: confettiColors[i % confettiColors.count]
      ))
    }
    needsDisplay = true
  }

  /// Advances physics by `dt` seconds. Returns `false` when animation finishes.
  func step(dt: Double) -> Bool {
    elapsed += dt
    let g: CGFloat = 340
    let drag: CGFloat = pow(0.62, CGFloat(dt))
    for i in pieces.indices {
      pieces[i].vx *= drag
      pieces[i].vy = min(pieces[i].vy + g * CGFloat(dt), 460)
      pieces[i].wobblePhase += pieces[i].wobbleSpeed * CGFloat(dt)
      let sway = sin(pieces[i].wobblePhase) * 65
      pieces[i].x += (pieces[i].vx + sway) * CGFloat(dt)
      pieces[i].y += pieces[i].vy * CGFloat(dt)
      pieces[i].angle += pieces[i].spin * CGFloat(dt)
    }
    needsDisplay = true
    return elapsed < duration
  }

  private func starPath(radius: CGFloat) -> CGPath {
    let path = CGMutablePath()
    let inner = radius * 0.45
    for i in 0..<10 {
      let r = (i % 2 == 0) ? radius : inner
      let theta = CGFloat(i) * (.pi / 5.0) - .pi / 2.0
      let pt = CGPoint(x: cos(theta) * r, y: sin(theta) * r)
      if i == 0 { path.move(to: pt) } else { path.addLine(to: pt) }
    }
    path.closeSubpath()
    return path
  }

  override func draw(_ dirtyRect: NSRect) {
    guard let ctx = NSGraphicsContext.current?.cgContext else { return }
    ctx.clear(bounds)

    let fadeOut = elapsed > (duration - 1.0) ? max(0.0, (duration - elapsed) / 1.0) : 1.0

    for piece in pieces {
      if piece.y > bounds.height + 30 { continue }
      let flutter = max(0.22, abs(cos(piece.wobblePhase * 1.15)))
      ctx.saveGState()
      ctx.translateBy(x: piece.x, y: piece.y)
      ctx.rotate(by: piece.angle)
      ctx.scaleBy(x: flutter, y: 1.0)
      ctx.setFillColor(piece.color.withAlphaComponent(CGFloat(0.95 * fadeOut)).cgColor)
      if piece.shape == 2 {
        ctx.addPath(starPath(radius: piece.size * 0.65))
        ctx.fillPath()
      } else if piece.shape == 1 {
        let r = piece.size * 0.42
        ctx.fillEllipse(in: CGRect(x: -r, y: -r, width: r * 2, height: r * 2))
      } else {
        let w = piece.size
        let h = piece.size * piece.aspect
        ctx.fill(CGRect(x: -w / 2, y: -h / 2, width: w, height: h))
      }
      ctx.restoreGState()
    }

    guard let milestone = milestone else { return }
    let enter = min(1.0, elapsed / 0.36)
    let easeOut = 1.0 - pow(1.0 - enter, 3.0)
    let bannerW: CGFloat = min(468, bounds.width - 40)
    let bannerH: CGFloat = 94
    let targetY: CGFloat = 56
    let y = targetY - CGFloat((1.0 - easeOut) * 34.0)
    let rect = CGRect(x: (bounds.width - bannerW) / 2, y: y, width: bannerW, height: bannerH)
    let alpha = CGFloat(min(enter * 1.6, 1.0) * fadeOut)

    ctx.saveGState()
    ctx.setAlpha(alpha)
    let cardPath = CGPath(roundedRect: rect, cornerWidth: 20, cornerHeight: 20, transform: nil)
    ctx.setShadow(offset: CGSize(width: 0, height: 8), blur: 24, color: NSColor(white: 0, alpha: 0.45).cgColor)
    ctx.setFillColor(NSColor(srgbRed: 0.06, green: 0.09, blue: 0.16, alpha: 0.96).cgColor)
    ctx.addPath(cardPath)
    ctx.fillPath()
    ctx.setShadow(offset: .zero, blur: 0, color: nil)

    ctx.setStrokeColor(NSColor(srgbRed: 0.98, green: 0.75, blue: 0.14, alpha: 0.92).cgColor)
    ctx.setLineWidth(2.0)
    ctx.addPath(cardPath)
    ctx.strokePath()

    // Golden milestone medal badge
    let medalRect = CGRect(x: rect.minX + 18, y: rect.midY - 27, width: 54, height: 54)
    ctx.setFillColor(NSColor(srgbRed: 0.98, green: 0.75, blue: 0.14, alpha: 0.18).cgColor)
    ctx.fillEllipse(in: medalRect)
    ctx.setStrokeColor(NSColor(srgbRed: 0.98, green: 0.75, blue: 0.14, alpha: 0.95).cgColor)
    ctx.setLineWidth(2.0)
    ctx.strokeEllipse(in: medalRect)

    let centerPara = NSMutableParagraphStyle()
    centerPara.alignment = .center
    (milestone.badge as NSString).draw(
      in: CGRect(x: medalRect.minX, y: medalRect.midY - 11, width: medalRect.width, height: 22),
      withAttributes: [
        .font: NSFont.systemFont(ofSize: 16, weight: .heavy),
        .foregroundColor: NSColor(srgbRed: 0.99, green: 0.84, blue: 0.30, alpha: 1.0),
        .paragraphStyle: centerPara
      ]
    )

    let textX = medalRect.maxX + 16
    let textW = rect.maxX - textX - 18
    ("WAYMARK MILESTONE UNLOCKED" as NSString).draw(
      in: CGRect(x: textX, y: rect.minY + 14, width: textW, height: 14),
      withAttributes: [
        .font: NSFont.systemFont(ofSize: 10, weight: .bold),
        .foregroundColor: NSColor(srgbRed: 0.99, green: 0.82, blue: 0.30, alpha: 1.0)
      ]
    )
    (milestone.title as NSString).draw(
      in: CGRect(x: textX, y: rect.minY + 30, width: textW, height: 24),
      withAttributes: [
        .font: NSFont.systemFont(ofSize: 18, weight: .bold),
        .foregroundColor: NSColor.white
      ]
    )
    let detail = "\(milestone.subtitle)  ·  Saved: \(totalSavedText)"
    (detail as NSString).draw(
      in: CGRect(x: textX, y: rect.minY + 57, width: textW, height: 22),
      withAttributes: [
        .font: NSFont.systemFont(ofSize: 11.5, weight: .medium),
        .foregroundColor: NSColor(white: 0.82, alpha: 1.0)
      ]
    )
    ctx.restoreGState()
  }
}

final class CelebrationOverlayController {
  private(set) var window: NonActivatingOverlayPanel?
  private var view: CelebrationView?
  private var timer: Timer?
  private var lastTick: CFTimeInterval = 0
  private var queue: [(Milestone, Double, Bool, Bool, Bool)] = []
  private(set) var isCelebrating: Bool = false

  func celebrate(
    milestone: Milestone,
    totalSavedSeconds: Double,
    voiceEnabled: Bool,
    overlayEnabled: Bool,
    silent: Bool = false
  ) {
    queue.append((milestone, totalSavedSeconds, voiceEnabled, overlayEnabled, silent))
    if !isCelebrating {
      startNext()
    }
  }

  func stopAll() {
    queue.removeAll()
    timer?.invalidate()
    timer = nil
    window?.orderOut(nil)
    isCelebrating = false
    CelebrationAudio.stop()
  }

  private func startNext() {
    guard !queue.isEmpty else {
      isCelebrating = false
      window?.orderOut(nil)
      return
    }
    let (milestone, totalSaved, voiceEnabled, overlayEnabled, silent) = queue.removeFirst()
    isCelebrating = true

    if voiceEnabled && !silent {
      CelebrationAudio.play(voiceLine: milestone.voiceLine)
    }

    guard overlayEnabled else {
      DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) { [weak self] in
        self?.startNext()
      }
      return
    }

    let frame = NSScreen.screens.first?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
    let win: NonActivatingOverlayPanel
    let canvas: CelebrationView
    if let existing = window, let existingView = view {
      win = existing
      canvas = existingView
      win.setFrame(frame, display: true)
      canvas.frame = NSRect(origin: .zero, size: frame.size)
    } else {
      win = NonActivatingOverlayPanel(
        contentRect: frame,
        styleMask: [.borderless, .nonactivatingPanel],
        backing: .buffered,
        defer: false
      )
      win.isMovable = false
      win.hidesOnDeactivate = false
      win.isOpaque = false
      win.backgroundColor = .clear
      win.hasShadow = false
      win.ignoresMouseEvents = true
      win.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.statusWindow)) + 5)
      win.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
      canvas = CelebrationView(frame: NSRect(origin: .zero, size: frame.size))
      win.contentView = canvas
      window = win
      view = canvas
    }

    canvas.start(milestone: milestone, totalSavedSeconds: totalSaved)
    win.orderFrontRegardless()
    lastTick = CACurrentMediaTime()
    timer?.invalidate()
    timer = Timer.scheduledTimer(withTimeInterval: 1.0 / 60.0, repeats: true) { [weak self] _ in
      guard let self = self, let canvas = self.view else { return }
      let now = CACurrentMediaTime()
      let dt = min(0.05, max(0.004, now - self.lastTick))
      self.lastTick = now
      if !canvas.step(dt: dt) {
        self.timer?.invalidate()
        self.timer = nil
        self.startNext()
      }
    }
  }
}
