import Foundation

struct TracePoint: Codable {
  let x: Double
  let y: Double
  let t: Double
}

struct RecordedClick: Codable {
  let x: Double
  let y: Double
  var t: Double
  var appName: String?
  var role: String?
  var title: String?
  var identifier: String?
  let relX: Double
  let relY: Double
  let rectW: Double
  let rectH: Double
  var kind: String?
  var clipText: String?
  var dragEndX: Double?
  var dragEndY: Double?
  var targetArea: ClickableArea?
  var targetBundleId: String?
  var markedArea: MarkedArea?

  var actionKind: String { kind ?? "click" }
  var isClick: Bool { kind == nil || kind == "click" }
  var canMarkArea: Bool { isClick && dragEndX == nil && dragEndY == nil }
  var isRecordedInput: Bool { isClick || actionKind == "copy" || actionKind == "cut" || actionKind == "paste" }

  func shortSummary(index: Int) -> String {
    let k = actionKind
    if k == "clipboardWait" { return "#\(index) Wait for clipboard" }
    if k == "copy" || k == "cut" || k == "paste" {
      let badge = k == "copy" ? "Copy ⌘C" : (k == "cut" ? "Cut ⌘X" : "Paste ⌘V")
      return "#\(index) \(badge)"
    }
    let target = (title?.isEmpty == false ? title! : nil) ?? (appName?.isEmpty == false ? appName! : nil) ?? "Click"
    let shortT = target.count > 16 ? String(target.prefix(16)) + "…" : target
    if let dx = dragEndX, let dy = dragEndY {
      return "#\(index) Drag (\(Int(x)),\(Int(y)))→(\(Int(dx)),\(Int(dy)))"
    }
    if markedArea != nil { return "#\(index) Area · \(shortT)" }
    return "#\(index) Click \(shortT) (\(Int(x)),\(Int(y)))"
  }
}

struct SavedProfile: Codable {
  let id: String
  var name: String
  let createdAt: String
  var take: DesktopTake
  let model: MotionModel
}

func countLabel(_ number: Int, _ noun: String) -> String {
  String(number) + " " + noun + (number == 1 ? "" : "s")
}

struct DesktopTake: Codable {
  let schema: String
  let recordedAt: String
  let platform: String
  let appName: String
  let screenW: Double
  let screenH: Double
  let points: [TracePoint]
  var clicks: [RecordedClick]

  func scale(to bounds: CGRect) -> CGSize {
    CGSize(width: bounds.width / max(screenW, 1), height: bounds.height / max(screenH, 1))
  }

  var overview: String {
    let editable = clicks.filter { $0.canMarkArea }
    let marked = editable.filter { $0.markedArea != nil }.count
    return [countLabel(clicks.count, "step"), countLabel(editable.count, "click"), countLabel(marked, "area")].joined(separator: "   ·   ")
  }

  var hasRecordedInput: Bool { clicks.contains(where: { $0.isRecordedInput }) }
}

struct MotionModel: Codable {
  var medianSpeedPxS: Double
  var fittsInterceptMs: Double
  var fittsSlopeMs: Double
  var arcMeanRatio: Double
  var arcStdRatio: Double
  var preClickDwellMs: Double
  var interStepPauseMs: Double
  var overshootMeanPx: Double
  var overshootProbability: Double
  var landingOffsetMean: [Double]
  var landingOffsetStd: [Double]

  static let fallback = MotionModel(
    medianSpeedPxS: 680,
    fittsInterceptMs: 120,
    fittsSlopeMs: 145,
    arcMeanRatio: 0.06,
    arcStdRatio: 0.09,
    preClickDwellMs: 115,
    interStepPauseMs: 125,
    overshootMeanPx: 7,
    overshootProbability: 0.28,
    landingOffsetMean: [0.04, -0.03],
    landingOffsetStd: [0.24, 0.2]
  )
}

struct RecipeFile: Codable {
  let motionModel: MotionModel?
}
