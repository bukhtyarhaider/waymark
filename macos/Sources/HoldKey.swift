import Foundation

/// Decides what the ` key means. A short tap still types it; holding it means "listen".
/// Knows nothing about the system, so the tests can press it by hand. windows/dictation.py follows the same rules.
struct HoldKey {
  enum Event { case down(plain: Bool), up, other(escape: Bool), held }
  enum Action: Equatable {
    case pass      // not ours, the app in front gets it
    case swallow   // ours, nobody else sees it
    case tap       // it was a short tap after all: type the character
    case tapFirst  // another key came quickly: type the character, then that key
    case listen, finish, cancel
  }
  static let delay = 0.22

  private enum State { case idle, waiting, talking }
  private var state = State.idle
  var isTalking: Bool { state == .talking }
  var isWaiting: Bool { state == .waiting }

  mutating func handle(_ event: Event) -> Action {
    switch (state, event) {
    case (.idle, .down(plain: true)): state = .waiting; return .swallow
    case (.idle, _): return .pass
    case (.waiting, .held): state = .talking; return .listen
    case (.waiting, .up): state = .idle; return .tap
    case (.waiting, .other): state = .idle; return .tapFirst
    case (.talking, .up): state = .idle; return .finish
    case (.talking, .other(escape: true)): state = .idle; return .cancel
    case (.talking, .other): return .pass
    case (_, .down): return .swallow // the key repeats while it is held
    case (.talking, .held): return .swallow
    }
  }
}

/// Small repairs before the words are typed.
enum Wording {
  static func tidy(_ text: String, language: String, after previous: Character? = nil) -> String {
    var words = text
    if language == "english" {
      // "um" and "uh" on their own, with the comma they brought along. A capital moves on to the next word.
      while let um = words.range(of: "(?i)(?<![\\p{L}'’-])(?:u+m+|u+h+m*|e+r+m+)(?![\\p{L}'’-])[,.…]*\\s*", options: .regularExpression) {
        let capital = words[um].first!.isUppercase
        words.removeSubrange(um)
        if capital, um.lowerBound < words.endIndex {
          let next = words.index(after: um.lowerBound)
          words.replaceSubrange(um.lowerBound..<next, with: words[um.lowerBound].uppercased())
        }
      }
    }
    words = words.replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression).trimmingCharacters(in: .whitespaces)
    words = words.replacingOccurrences(of: "\\s*,\\s*$", with: "", options: .regularExpression)
    guard let first = words.first else { return "" }
    let sentenceStart = previous == nil || previous!.isNewline || ".!?।۔".contains(previous!)
    if sentenceStart { words = first.uppercased() + words.dropFirst() }
    return previous.map { !$0.isWhitespace && !"([{\"'“‘/@#".contains($0) } == true ? " " + words : words
  }

  /// Keyboard events carry at most 20 UTF-16 units. Letters and their vowel signs stay together.
  static func pieces(_ text: String) -> [String] {
    var all: [String] = [], piece = ""
    for letter in text {
      if !piece.isEmpty && piece.utf16.count + letter.utf16.count > 20 { all.append(piece); piece = "" }
      piece.append(letter)
    }
    return piece.isEmpty ? all : all + [piece]
  }
}
