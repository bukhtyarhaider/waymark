import Foundation

struct FlowFile: Codable {
  let schema: String
  let version: Int
  let name: String
  let take: DesktopTake
  let model: MotionModel
  let exportedAt: String
  let appVersion: String

  init(name: String, take: DesktopTake, model: MotionModel, appVersion: String) {
    schema = "waymark-flow"
    version = 1
    self.name = name
    self.take = take
    self.model = model
    self.appVersion = appVersion
    exportedAt = ISO8601DateFormatter().string(from: Date())
  }

  static let maxBytes = 20 * 1024 * 1024

  static func decode(_ data: Data) throws -> FlowFile {
    guard data.count <= maxBytes else { throw FlowError("Flow file exceeds 20 MB.") }
    let decoder = JSONDecoder()
    let object = try JSONSerialization.jsonObject(with: data) as? [String: Any]
    let flow: FlowFile
    if object?["schema"] as? String == "waymark-flow" {
      flow = try decoder.decode(FlowFile.self, from: data)
      guard flow.version == 1 else { throw FlowError("This flow format needs a newer Waymark version.") }
    } else if object?["take"] != nil {
      let profile = try decoder.decode(SavedProfile.self, from: data)
      flow = FlowFile(name: profile.name, take: profile.take, model: profile.model, appVersion: "legacy")
    } else {
      let take = try decoder.decode(DesktopTake.self, from: data)
      flow = FlowFile(name: "Imported flow", take: take, model: .fallback, appVersion: "legacy")
    }
    try flow.validate()
    return flow
  }

  func validate() throws {
    guard take.platform == "darwin" else {
      throw FlowError("This flow was recorded on another platform. Import it on its original platform.")
    }
    guard !name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, name.count <= 200,
          take.screenW.isFinite, take.screenH.isFinite, take.screenW > 0, take.screenH > 0,
          !take.clicks.isEmpty, take.clicks.count <= 50000, take.hasRecordedInput else {
      throw FlowError("Invalid flow name, display size or steps.")
    }
    var previous: Double = 0
    for step in take.clicks {
      guard [step.x, step.y, step.t, step.relX, step.relY, step.rectW, step.rectH].allSatisfy({ $0.isFinite }),
            step.t >= previous,
            ["click", "copy", "cut", "paste", "clipboardWait"].contains(step.actionKind),
            (step.dragEndX == nil) == (step.dragEndY == nil),
            step.dragEndX?.isFinite != false, step.dragEndY?.isFinite != false else {
        throw FlowError("Unsupported or invalid recorded step.")
      }
      previous = step.t
      for area in [step.markedArea?.selection, step.targetArea].compactMap({ $0 }) {
        guard [area.x, area.y, area.width, area.height].allSatisfy({ $0.isFinite }), area.width > 2, area.height > 2 else {
          throw FlowError("Invalid click area.")
        }
      }
    }
    let values = [model.medianSpeedPxS, model.fittsInterceptMs, model.fittsSlopeMs, model.arcMeanRatio,
                  model.arcStdRatio, model.preClickDwellMs, model.interStepPauseMs, model.overshootMeanPx,
                  model.overshootProbability] + model.landingOffsetMean + model.landingOffsetStd
    guard values.allSatisfy({ $0.isFinite && abs($0) <= 1_000_000 }), model.medianSpeedPxS > 0,
          model.landingOffsetMean.count == 2, model.landingOffsetStd.count == 2,
          (0...1).contains(model.overshootProbability) else { throw FlowError("Invalid motion settings.") }
  }
}

struct FlowError: LocalizedError {
  let message: String
  init(_ message: String) { self.message = message }
  var errorDescription: String? { message }
}
