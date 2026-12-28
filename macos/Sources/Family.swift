import Foundation

/// Who Loop is, what he says, and the brothers who write to him. Both platforms read assets/family.json.
struct FamilyStory: Decodable {
  struct Loop: Decodable {
    let name: String
    let role: String
    let color: String
    let story: [String]
    let lines: [String: [String]]
  }

  struct Brother: Decodable, Identifiable, Equatable {
    let id: String
    let name: String
    let role: String
    let color: String
    let metric: String // runs, steps or saved (seconds)
    let at: Double
    let postcard: String

    func value(in record: TimeSavedRecord) -> Double {
      switch metric {
      case "runs": return Double(record.totalRuns)
      case "steps": return Double(record.totalSteps)
      default: return record.totalSavedSeconds
      }
    }

    /// What it takes for this card to be written, in words.
    var condition: String {
      switch metric {
      case "runs": return countLabel(Int(at), "run")
      case "steps": return Int(at).formatted(.number.locale(Locale(identifier: "en_US"))) + " steps"
      default: return TimeSavedFormatter.format(at) + " saved"
      }
    }
  }

  let loop: Loop
  let crew: [Brother]

  static let shared: FamilyStory = {
    guard let data = try? Data(contentsOf: assetURL("family.json")),
          let story = try? JSONDecoder().decode(FamilyStory.self, from: data) else {
      return FamilyStory(loop: Loop(name: "Loop", role: "", color: "#39c6c2", story: [], lines: [:]), crew: [])
    }
    return story
  }()

  /// Tests run without a bundle and point WAYMARK_ASSETS at the repository's folder.
  static func assetURL(_ path: String) -> URL {
    let root = ProcessInfo.processInfo.environment["WAYMARK_ASSETS"].map { URL(fileURLWithPath: $0) }
      ?? Bundle.main.resourceURL?.appendingPathComponent("assets")
      ?? URL(fileURLWithPath: "assets")
    return root.appendingPathComponent(path)
  }

  func line(_ mood: String, not previous: String? = nil) -> String {
    let all = loop.lines[mood] ?? []
    return all.filter { $0 != previous }.randomElement() ?? all.first ?? ""
  }

  /// Loop's weekly report, ready to paste. Every number comes from the record.
  func letter(record: TimeSavedRecord, week: TimeSavedBucket, jobNames: [String: String]) -> String {
    guard record.totalRuns > 0 || record.totalSteps > 0 else {
      return "Dear all,\n\nNothing to report yet. The shop is open and the clipboard is clean.\n\nLoop"
    }
    var lines = ["Dear all,", ""]
    if week.runs > 0 || week.steps > 0 {
      lines.append("This week I did \(countLabel(week.runs, "run")) and \(countLabel(week.steps, "step")). "
        + "That is \(TimeSavedFormatter.format(week.savedSeconds)) of clicking nobody had to do.")
    } else {
      lines.append("A quiet week. No runs, so I dusted the clipboard.")
    }
    if let best = record.topJobs(names: jobNames).first {
      lines.append("The job I know best is \"\(best.name)\": \(countLabel(best.stats.runs, "run")), "
        + "\(TimeSavedFormatter.format(best.stats.savedSeconds)) saved.")
    }
    lines.append("Since I moved out: \(TimeSavedFormatter.format(record.totalSavedSeconds)) saved in \(countLabel(record.totalRuns, "run")).")
    let cards = record.postcards.count
    lines += ["", cards == 0 ? "The wall is still empty. Write soon." :
      cards >= crew.count ? "All of you are on the wall now. It looks like home." :
      "\(countLabel(cards, "postcard")) on the wall. There is room for more.", "", "Loop"]
    return lines.joined(separator: "\n")
  }
}
