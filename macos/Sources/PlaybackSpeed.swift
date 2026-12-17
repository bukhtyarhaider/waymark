import Foundation

// Scale the motion clock only. Deadlines for input, clipboard and safety
// checks always use elapsed wall time, independent of the playback style.
enum PlaybackSpeed: Double, CaseIterable {
  case slower = 0.75, normal = 1, brisk = 1.25, fast = 1.5

  static let preferenceKey = "waymark.playbackSpeed"
  static func saved(in defaults: UserDefaults = .standard) -> PlaybackSpeed {
    PlaybackSpeed(rawValue: defaults.double(forKey: preferenceKey)) ?? .normal
  }

  var multiplier: String { self == .normal ? "1×" : String(rawValue) + "×" }
  var label: String {
    switch self {
    case .slower: return "Slower"
    case .normal: return "Normal (default)"
    case .brisk: return "A little faster"
    case .fast: return "Fast"
    }
  }

  func motionTime(_ elapsed: Double) -> Double { elapsed * rawValue }
}
