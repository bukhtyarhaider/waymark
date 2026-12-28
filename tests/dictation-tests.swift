import Foundation

func check(_ result: Bool, line: Int = #line) {
  if !result { print("Dictation check failed at line", line); exit(1) }
}
/// Presses the key by hand and notes what Loop makes of it.
func play(_ events: HoldKey.Event...) -> [HoldKey.Action] {
  var key = HoldKey()
  return events.map { key.handle($0) }
}
let down = HoldKey.Event.down(plain: true), other = HoldKey.Event.other(escape: false)
check(play(down, .up) == [.swallow, .tap]) // a tap types `
check(play(down, .up, down, .up) == [.swallow, .tap, .swallow, .tap])
check(play(down, .held, .down(plain: false), .up) == [.swallow, .listen, .swallow, .finish])
check(play(down, other, .up) == [.swallow, .tapFirst, .pass]) // quick typing keeps its order
check(play(down, .held, .other(escape: true), .up) == [.swallow, .listen, .cancel, .pass])
check(play(down, .held, other, .up) == [.swallow, .listen, .pass, .finish])
check(play(.down(plain: false), .up) == [.pass, .pass]) // Cmd ` and friends, or while a job runs
check(play(.held, other, .up) == [.pass, .pass, .pass])

func tidy(_ text: String, _ language: String = "english", after: Character? = nil) -> String { Wording.tidy(text, language: language, after: after) }
check(tidy("Um, hello there. Uh, the umbrella is, um, mine.") == "Hello there. The umbrella is, mine.")
check(tidy("uh-huh, yes") == "Uh-huh, yes")
check(tidy("  um ") == "" && tidy("") == "")
check(tidy("mujhe  kal subah", "roman") == "Mujhe kal subah")
check(tidy("and more", after: "x") == " and more" && tidy("and more", after: " ") == "and more")
check(tidy("next one", after: ".") == " Next one" && tidy("next", after: "\n") == "Next" && tidy("this", after: "(") == "this")
check(tidy("नमस्ते सारा", "hindi") == "नमस्ते सारा")

let long = String(repeating: "क्षत्रिय 👨‍👩‍👧 done ", count: 20)
check(Wording.pieces(long).joined() == long && Wording.pieces(long).allSatisfy { $0.utf16.count <= 20 && !$0.isEmpty })
check(Wording.pieces("").isEmpty)
print("Dictation key and wording checks passed")
