import AVFoundation
import Speech

// Loop's ears: a separate process that lives only while dictation is on. Waymark itself never links
// the Speech framework, so switching dictation off gives everything back by ending this process.
// One JSON object per line. In: prepare(language), install, start, stop, cancel. Out: see `say`.

private let outLock = NSLock()
func say(_ event: String, _ more: [String: Any] = [:]) {
  guard var data = try? JSONSerialization.data(withJSONObject: more.merging(["event": event]) { a, _ in a }) else { return }
  data.append(0x0A)
  outLock.withLock { try? FileHandle.standardOutput.write(contentsOf: data) }
}

struct Order: Decodable {
  let cmd: String
  var language: String?
}

enum EarsError: Error { case microphone, silent }

/// The transcriber for one language. English and Roman Urdu/Hindi come from the newer model,
/// which writes spoken Hindi and Urdu in Latin letters. Only the older one writes Devanagari.
enum Listener {
  case speech(SpeechTranscriber)
  case script(DictationTranscriber)

  static func make(_ language: String) async -> Listener {
    switch language {
    case "hindi":
      return .script(DictationTranscriber(locale: Locale(identifier: "hi_IN"), contentHints: [], transcriptionOptions: [.punctuation],
                                          reportingOptions: [.volatileResults], attributeOptions: []))
    case "roman":
      return .speech(SpeechTranscriber(locale: Locale(identifier: "ur_IN"), transcriptionOptions: [],
                                       reportingOptions: [.volatileResults], attributeOptions: []))
    default:
      let own = Locale.current.language.languageCode == .english ? await SpeechTranscriber.supportedLocale(equivalentTo: .current) : nil
      return .speech(SpeechTranscriber(locale: own ?? Locale(identifier: "en_US"), transcriptionOptions: [],
                                       reportingOptions: [.volatileResults], attributeOptions: []))
    }
  }

  var module: any SpeechModule {
    switch self {
    case .speech(let m): return m
    case .script(let m): return m
    }
  }

  /// Whether macOS already has the language on disk. A missing one is only fetched after the person agrees.
  func onDisk(_ language: String) async -> Bool {
    let code: Locale.LanguageCode = language == "roman" ? .urdu : language == "hindi" ? .hindi : .english
    switch self {
    case .speech: return await SpeechTranscriber.installedLocales.contains { $0.language.languageCode == code }
    case .script: return await DictationTranscriber.installedLocales.contains { $0.language.languageCode == code }
    }
  }

  func text(_ partial: @escaping (String) -> Void) async throws -> String {
    var done = ""
    func hear(_ words: AttributedString, _ final: Bool) {
      let words = String(words.characters)
      if final { done += words }
      partial(final ? done : done + words)
    }
    switch self {
    case .speech(let m): for try await r in m.results { hear(r.text, r.isFinal) }
    case .script(let m): for try await r in m.results { hear(r.text, r.isFinal) }
    }
    return done.trimmingCharacters(in: .whitespacesAndNewlines)
  }
}

/// One held key: microphone in, words out.
final class Hearing {
  private let engine = AVAudioEngine()
  private let analyzer: SpeechAnalyzer
  private let feed: AsyncStream<AnalyzerInput>.Continuation
  private let words: Task<String, Error>
  private var trial: Task<Void, Never>?

  init(_ language: String) async throws {
    let listener = await Listener.make(language)
    let module = listener.module
    guard let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [module]) else { throw EarsError.silent }
    let (stream, feed) = AsyncStream<AnalyzerInput>.makeStream()
    self.feed = feed
    analyzer = SpeechAnalyzer(modules: [module], options: .init(priority: .userInitiated, modelRetention: .processLifetime))
    words = Task { try await listener.text { say("partial", ["text": $0]) } }

    // Open the microphone first. What is said while the model wakes up waits in the stream.
    if let path = ProcessInfo.processInfo.environment["WAYMARK_EARS_FILE"] { // checks run without a microphone
      let file = try AVAudioFile(forReading: URL(fileURLWithPath: path))
      let hear = try Self.converter(from: file.processingFormat, to: format, into: feed)
      trial = Task {
        while !Task.isCancelled, file.framePosition < file.length,
              let part = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: AVAudioFrameCount(file.processingFormat.sampleRate / 10)),
              (try? file.read(into: part)) != nil {
          hear(part)
          try? await Task.sleep(for: .milliseconds(20))
        }
      }
    } else {
      let input = engine.inputNode, native = input.outputFormat(forBus: 0)
      guard native.sampleRate > 0, native.channelCount > 0 else { throw EarsError.microphone }
      let hear = try Self.converter(from: native, to: format, into: feed)
      input.installTap(onBus: 0, bufferSize: 1024, format: native) { buffer, _ in hear(buffer) }
      engine.prepare()
      try engine.start()
    }
    say("listening")
    try await analyzer.start(inputSequence: stream)
  }

  private static func converter(from: AVAudioFormat, to: AVAudioFormat,
                                into feed: AsyncStream<AnalyzerInput>.Continuation) throws -> (AVAudioPCMBuffer) -> Void {
    guard let converter = AVAudioConverter(from: from, to: to) else { throw EarsError.silent }
    converter.primeMethod = .none
    return { buffer in
      if let data = buffer.floatChannelData?[0], buffer.frameLength > 0 {
        var sum: Float = 0
        for i in 0..<Int(buffer.frameLength) { sum += data[i * buffer.stride] * data[i * buffer.stride] }
        // Speech sits between about -50 and -15 dB.
        let level = (20 * log10(max(sqrt(sum / Float(buffer.frameLength)), 1e-6)) + 50) / 35
        say("level", ["value": Double(min(1, max(0, level)))])
      }
      let room = AVAudioFrameCount(Double(buffer.frameLength) * to.sampleRate / from.sampleRate) + 32
      guard let out = AVAudioPCMBuffer(pcmFormat: to, frameCapacity: room) else { return }
      var given = false
      converter.convert(to: out, error: nil) { _, status in
        status.pointee = given ? .noDataNow : .haveData
        defer { given = true }
        return given ? nil : buffer
      }
      if out.frameLength > 0 { feed.yield(AnalyzerInput(buffer: out)) }
    }
  }

  private func close() {
    if engine.isRunning {
      engine.inputNode.removeTap(onBus: 0)
      engine.stop()
    }
    feed.finish()
  }

  func finish() async throws -> String {
    if let trial = trial { await trial.value } else { try? await Task.sleep(for: .milliseconds(180)) } // the tail of the last word
    close()
    try await analyzer.finalizeAndFinishThroughEndOfInput()
    return try await words.value
  }

  func cancel() async {
    trial?.cancel()
    close()
    await analyzer.cancelAndFinishNow()
    words.cancel()
  }
}

func prepare(_ language: String, fetch: Bool) async {
  let trial = ProcessInfo.processInfo.environment["WAYMARK_EARS_FILE"] != nil
  if !trial, !(await AVCaptureDevice.requestAccess(for: .audio)) { return say("error", ["code": "microphone"]) }
  let listener = await Listener.make(language)
  do {
    if !fetch, !(await listener.onDisk(language)) { return say("missing") }
    if let request = try await AssetInventory.assetInstallationRequest(supporting: [listener.module]) {
      let watch = Task {
        while !Task.isCancelled {
          say("progress", ["value": request.progress.fractionCompleted])
          try? await Task.sleep(for: .milliseconds(400))
        }
      }
      defer { watch.cancel() }
      try await request.downloadAndInstall()
    }
    say("ready")
  } catch {
    say("error", ["code": "language", "text": error.localizedDescription])
  }
}

let (orders, desk) = AsyncStream<Order>.makeStream()
Thread.detachNewThread {
  while let line = readLine() {
    if let order = try? JSONDecoder().decode(Order.self, from: Data(line.utf8)) { desk.yield(order) }
  }
  exit(0) // Waymark is gone, or dictation was switched off
}

Task {
  var language = "english"
  var hearing: Hearing?
  for await order in orders {
    switch order.cmd {
    case "prepare", "install":
      language = order.language ?? language
      await prepare(language, fetch: order.cmd == "install")
    case "start":
      await hearing?.cancel()
      hearing = nil
      do { hearing = try await Hearing(language) } catch EarsError.microphone {
        say("error", ["code": "microphone"])
      } catch { say("error", ["code": "listen", "text": error.localizedDescription]) }
    case "stop":
      guard let current = hearing else { say("final", ["text": ""]); continue }
      hearing = nil
      do { say("final", ["text": try await current.finish()]) } catch {
        say("error", ["code": "listen", "text": error.localizedDescription])
      }
    case "cancel":
      await hearing?.cancel()
      hearing = nil
    default: break
    }
  }
}
dispatchMain()
