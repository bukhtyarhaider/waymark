import Cocoa

/// Dictation: hold `, talk, let go. This object exists only while dictation is switched on. It owns the key
/// tap, the popup and the helper process that hears; `close()` ends all three.
final class Ears {
  enum Language: String, CaseIterable {
    case english, roman, hindi
    var title: String {
      switch self {
      case .english: return "English"
      case .roman: return "Roman Urdu and Hindi, English mixed in"
      case .hindi: return "हिन्दी, Hindi script (rougher)"
      }
    }
    var short: String { self == .english ? "English" : self == .roman ? "Roman Urdu and Hindi" : "Hindi" }
  }
  enum Phase: Equatable { case starting, missing, fetching(Double), ready, failed(String) }

  static let onKey = "waymark.ears.on", languageKey = "waymark.ears.language", graveKey: Int64 = 50
  static var savedLanguage: Language { Language(rawValue: UserDefaults.standard.string(forKey: languageKey) ?? "") ?? .english }
  static var helperURL: URL { Bundle.main.bundleURL.appendingPathComponent("Contents/MacOS/WaymarkEars") }

  private(set) var phase = Phase.starting { didSet { if phase != oldValue { onChange?() } } }
  private(set) var language: Language
  var onChange: (() -> Void)?
  var mayListen: () -> Bool = { true }
  var onPopup: ((Bool) -> Void)?
  var write: (String) -> Void = { Ears.type($0) }
  var isHeld: () -> Bool = { CGEventSource.keyState(.hidSystemState, key: CGKeyCode(Ears.graveKey)) }

  private var key = HoldKey()
  private var hold: Timer?
  private var watch: Timer?
  private var tap: CFMachPort?
  private var tapSource: CFRunLoopSource?
  private var helper: Process?
  private var orders: FileHandle?
  private(set) var popup: EarsPopup?
  private var awaiting = false

  init(language: Language) {
    self.language = language
  }

  // MARK: The helper

  func open(helper url: URL = Ears.helperURL) {
    let process = Process(), input = Pipe(), output = Pipe()
    process.executableURL = url
    process.standardInput = input
    process.standardOutput = output
    process.standardError = FileHandle.nullDevice
    var rest = Data()
    output.fileHandleForReading.readabilityHandler = { [weak self] handle in
      let data = handle.availableData
      guard !data.isEmpty else { handle.readabilityHandler = nil; return }
      rest.append(data)
      while let end = rest.firstIndex(of: 0x0A) {
        let line = rest[rest.startIndex..<end]
        rest = Data(rest[rest.index(after: end)...])
        guard let note = try? JSONSerialization.jsonObject(with: line) as? [String: Any] else { continue }
        DispatchQueue.main.async { self?.hear(note) }
      }
    }
    process.terminationHandler = { [weak self] ended in
      DispatchQueue.main.async {
        guard let self = self, self.helper === ended else { return }
        self.helper = nil
        self.settle()
        self.phase = .failed("My ears stopped working. Switch dictation off and on again.")
      }
    }
    do { try process.run() } catch {
      phase = .failed("This copy of Waymark came without ears.")
      return
    }
    helper = process
    orders = input.fileHandleForWriting
    // A write to a helper that has just died must not take Waymark down with it.
    if let handle = orders { _ = fcntl(handle.fileDescriptor, F_SETNOSIGPIPE, 1) }
    order("prepare")
  }

  private func order(_ cmd: String) {
    guard let line = try? JSONSerialization.data(withJSONObject: ["cmd": cmd, "language": language.rawValue]) else { return }
    try? orders?.write(contentsOf: line + Data([0x0A]))
  }

  func choose(_ language: Language) {
    self.language = language
    UserDefaults.standard.set(language.rawValue, forKey: Self.languageKey)
    phase = .starting
    order("prepare")
  }

  func fetch() {
    phase = .fetching(0)
    order("install")
  }

  private func hear(_ note: [String: Any]) {
    guard helper != nil else { return }
    let text = note["text"] as? String ?? ""
    switch note["event"] as? String {
    case "ready": phase = .ready
    case "missing": phase = .missing
    case "progress": phase = .fetching(note["value"] as? Double ?? 0)
    case "level": popup?.level(note["value"] as? Double ?? 0)
    case "partial" where key.isTalking || awaiting: popup?.words(text)
    case "final" where awaiting:
      awaiting = false
      let words = Wording.tidy(text, language: language.rawValue, after: Self.characterBeforeCaret())
      if words.isEmpty { popup?.show(.unheard); settle(after: 1.4) } else {
        write(words)
        popup?.show(.written, words: words)
        settle(after: 1.5)
      }
    case "error":
      if note["code"] as? String == "microphone" {
        phase = .failed("I can't hear you. Allow the microphone for Waymark.")
      } else if note["code"] as? String == "language" {
        phase = .failed("I could not get \(language.short): \(text)")
      }
      if popup != nil { awaiting = false; popup?.show(.unheard); settle(after: 1.4) }
    default: break
    }
  }

  // MARK: The key

  /// Needs Accessibility. Called again every second until macOS lets it through.
  func arm() {
    if let tap = tap, CFMachPortIsValid(tap) {
      if !CGEvent.tapIsEnabled(tap: tap) { CGEvent.tapEnable(tap: tap, enable: true) }
      return
    }
    let mask = CGEventMask(1 << CGEventType.keyDown.rawValue | 1 << CGEventType.keyUp.rawValue)
    tap = CGEvent.tapCreate(tap: .cgSessionEventTap, place: .headInsertEventTap, options: .defaultTap, eventsOfInterest: mask, callback: { _, type, event, me in
      guard let me = me else { return Unmanaged.passUnretained(event) }
      return Unmanaged<Ears>.fromOpaque(me).takeUnretainedValue().pressed(type, event) ? Unmanaged.passUnretained(event) : nil
    }, userInfo: Unmanaged.passUnretained(self).toOpaque())
    guard let tap = tap else { return }
    tapSource = CFMachPortCreateRunLoopSource(kCFAllocatorDefault, tap, 0)
    CFRunLoopAddSource(CFRunLoopGetMain(), tapSource, .commonModes)
  }

  /// True when the app in front should get the event.
  func pressed(_ type: CGEventType, _ event: CGEvent) -> Bool {
    if type == .tapDisabledByTimeout || type == .tapDisabledByUserInput {
      if let tap = tap { CGEvent.tapEnable(tap: tap, enable: true) }
      return true
    }
    guard event.getIntegerValueField(.eventSourceUserData) != WAYMARK_EVENT_TAG else { return true }
    let code = event.getIntegerValueField(.keyboardEventKeycode), down = type == .keyDown
    let step: HoldKey.Event
    if code == Self.graveKey {
      let plain = event.flags.isDisjoint(with: [.maskCommand, .maskControl, .maskAlternate, .maskShift])
        && event.getIntegerValueField(.keyboardEventAutorepeat) == 0 && phase == .ready && !awaiting && mayListen()
      step = down ? .down(plain: plain) : .up
    } else if down { step = .other(escape: code == 53) } else { return true }
    return act(key.handle(step), event)
  }

  private func act(_ action: HoldKey.Action, _ event: CGEvent?) -> Bool {
    if action != .swallow { hold?.invalidate() }
    switch action {
    case .pass: return true
    case .swallow:
      if key.isWaiting && hold?.isValid != true {
        let timer = Timer(timeInterval: HoldKey.delay, repeats: false) { [weak self] _ in
          guard let self = self else { return }
          _ = self.act(self.key.handle(.held), nil)
        }
        RunLoop.main.add(timer, forMode: .common)
        hold = timer
      }
    case .tap: Self.strike(Self.graveKey)
    case .tapFirst:
      Self.strike(Self.graveKey)
      // The other key waits behind the character it followed.
      if let copy = event?.copy() { Self.send(copy) }
    case .listen: listen()
    case .finish:
      watch?.invalidate()
      awaiting = true
      popup?.show(.writing)
      order("stop")
    case .cancel:
      order("cancel")
      settle()
    }
    return false
  }

  private func listen() {
    if popup == nil { popup = EarsPopup() }
    onPopup?(true)
    popup?.show(.listening)
    order("start")
    // The release can get lost, for instance when a password field takes the keyboard over.
    let began = CACurrentMediaTime()
    let timer = Timer(timeInterval: 0.5, repeats: true) { [weak self] _ in
      guard let self = self, self.key.isTalking else { return }
      if !self.isHeld() || CACurrentMediaTime() - began > 300 {
        _ = self.act(self.key.handle(.up), nil)
      }
    }
    RunLoop.main.add(timer, forMode: .common)
    watch = timer
  }

  private var leave: DispatchWorkItem?
  private func settle(after seconds: Double = 0) {
    leave?.cancel()
    awaiting = false
    let work = DispatchWorkItem { [weak self] in
      guard let self = self, !self.key.isTalking, !self.awaiting else { return }
      self.popup?.hide { [weak self] in self?.onPopup?(false) }
    }
    leave = work
    if seconds == 0 { work.perform() } else { DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: work) }
  }

  func close() {
    hold?.invalidate()
    watch?.invalidate()
    leave?.cancel()
    if let source = tapSource { CFRunLoopRemoveSource(CFRunLoopGetMain(), source, .commonModes) }
    if let tap = tap { CFMachPortInvalidate(tap) }
    tap = nil
    let process = helper
    helper = nil
    try? orders?.close() // the helper leaves when its orders end
    orders = nil
    process?.terminate()
    popup?.close()
    popup = nil
    onPopup?(false)
  }

  // MARK: Writing

  private static func send(_ event: CGEvent) {
    event.setIntegerValueField(.eventSourceUserData, value: WAYMARK_EVENT_TAG)
    event.post(tap: .cgSessionEventTap)
  }

  private static func strike(_ code: Int64) {
    for down in [true, false] {
      if let event = CGEvent(keyboardEventSource: nil, virtualKey: CGKeyCode(code), keyDown: down) {
        event.flags = []
        send(event)
      }
    }
  }

  /// Types the words like a keyboard, so the clipboard stays as it was.
  static func type(_ text: String) {
    DispatchQueue.global(qos: .userInitiated).async {
      for piece in Wording.pieces(text) {
        let units = Array(piece.utf16)
        for down in [true, false] {
          guard let event = CGEvent(keyboardEventSource: nil, virtualKey: 0, keyDown: down) else { return }
          event.flags = []
          event.keyboardSetUnicodeString(stringLength: units.count, unicodeString: units)
          send(event)
        }
        usleep(6000)
      }
    }
  }

  /// What stands before the caret, when the app tells. Decides about a space and a capital letter.
  static func characterBeforeCaret() -> Character? {
    let system = AXUIElementCreateSystemWide()
    AXUIElementSetMessagingTimeout(system, 0.25)
    func read(_ element: AXUIElement, _ name: String) -> CFTypeRef? {
      var value: CFTypeRef?
      return AXUIElementCopyAttributeValue(element, name as CFString, &value) == .success ? value : nil
    }
    guard let found = read(system, kAXFocusedUIElementAttribute), CFGetTypeID(found) == AXUIElementGetTypeID() else { return nil }
    let field = found as! AXUIElement
    AXUIElementSetMessagingTimeout(field, 0.25)
    guard let selection = read(field, kAXSelectedTextRangeAttribute), CFGetTypeID(selection) == AXValueGetTypeID() else { return nil }
    var range = CFRange()
    guard AXValueGetValue(selection as! AXValue, .cfRange, &range), range.location > 0 else { return nil }
    var before = CFRange(location: range.location - 1, length: 1), text: CFTypeRef?
    guard let ask = AXValueCreate(.cfRange, &before),
          AXUIElementCopyParameterizedAttributeValue(field, kAXStringForRangeParameterizedAttribute as CFString, ask, &text) == .success else { return nil }
    return (text as? String)?.last
  }
}

// MARK: - The switch on Loop's card

extension AppController {
  func startEars(announce: Bool = false) {
    guard ears == nil else { return }
    guard #available(macOS 26.0, *) else {
      UserDefaults.standard.set(false, forKey: Ears.onKey)
      updateUI(customSub: "Dictation needs macOS 26 or newer.")
      return
    }
    let new = Ears(language: Ears.savedLanguage)
    ears = new
    new.mayListen = { [weak self] in self.map { $0.mode == .idle && !$0.overlayView.isPickingArea } ?? false }
    new.onPopup = { [weak self] out in self?.loopWindow.alphaValue = out ? 0 : 1 } // there is only one Loop
    new.onChange = { [weak self] in self?.earsChanged() }
    earsNews = announce
    new.open()
    if hasPermission { new.arm() }
    paintEars()
  }

  func stopEars() {
    ears?.close()
    ears = nil
    paintEars()
  }

  private func earsChanged() {
    guard let ears = ears else { return }
    paintEars()
    switch ears.phase {
    case .ready:
      if earsNews { updateUI(customSub: "Hold ` and talk. Let go, and I type it where your cursor is.", mood: "ears") }
      earsNews = false
    case .fetching(let part): updateUI(customSub: "Getting \(ears.language.short) from Apple. \(Int(part * 100))%")
    case .failed(let why): updateUI(customSub: why, mood: "stuck")
    case .missing: askForLanguage(ears)
    case .starting: break
    }
  }

  private func askForLanguage(_ ears: Ears) {
    earsNews = true
    NSApp.activate(ignoringOtherApps: true)
    let alert = NSAlert()
    alert.messageText = "Get \(ears.language.short) from Apple?"
    alert.informativeText = "macOS downloads this language once. After that I listen without the internet, and what you say stays on this Mac."
    alert.addButton(withTitle: "Download")
    alert.addButton(withTitle: "Not now")
    if alert.runModal() == .alertFirstButtonReturn { ears.fetch() } else { onToggleEars() }
  }

  func paintEars() {
    let on = ears != nil
    earsBtn.contentTintColor = !on ? Look.mute : ears?.phase == .ready ? Look.teal : Look.warn
    earsBtn.toolTip = on ? "Dictation is on: hold ` and talk" : "Dictation is off"
    earsBtn.setAccessibilityLabel(on ? "Dictation, on" : "Dictation, off")
  }

  @objc func onEarsMenu() {
    guard mode == .idle else { return }
    let menu = NSMenu(title: "Dictation")
    menu.autoenablesItems = false
    func add(_ title: String, _ action: Selector?, on: Bool = false, tag: Int = 0) {
      let item = menu.addItem(withTitle: title, action: action, keyEquivalent: "")
      item.target = self
      item.tag = tag
      item.isEnabled = action != nil
      item.state = on ? .on : .off
    }
    add("Hold ` and talk. Let go, and I type it.", nil)
    add("Dictation", #selector(onToggleEars), on: ears != nil)
    menu.addItem(.separator())
    add("I write", nil)
    for (index, language) in Ears.Language.allCases.enumerated() {
      add(language.title, #selector(onChooseLanguage(_:)), on: language == (ears?.language ?? Ears.savedLanguage), tag: index)
    }
    if case .failed = ears?.phase {
      menu.addItem(.separator())
      add("Microphone settings…", #selector(onMicrophoneSettings))
    }
    menu.popUp(positioning: nil, at: NSPoint(x: 0, y: earsBtn.bounds.height + 4), in: earsBtn)
  }

  @objc func onToggleEars() {
    let on = ears == nil
    UserDefaults.standard.set(on, forKey: Ears.onKey)
    if on {
      if !hasPermission { onOpenSettings() }
      startEars(announce: true)
    } else {
      stopEars()
      updateUI(customSub: "Dictation is off. Nothing of it is running.")
    }
  }

  @objc private func onChooseLanguage(_ sender: NSMenuItem) {
    let language = Ears.Language.allCases[sender.tag]
    earsNews = true
    if let ears = ears { ears.choose(language) } else {
      UserDefaults.standard.set(language.rawValue, forKey: Ears.languageKey)
      onToggleEars()
    }
  }

  @objc private func onMicrophoneSettings() {
    if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone") { NSWorkspace.shared.open(url) }
  }
}
