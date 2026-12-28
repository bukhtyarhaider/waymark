import Foundation

struct Milestone: Equatable, Identifiable {
  let id: String
  let thresholdSeconds: Double
  let badge: String
  let shortLabel: String
  let title: String
  let subtitle: String
  let voiceLine: String

  static let all: [Milestone] = [
    Milestone(
      id: "first_minute",
      thresholdSeconds: 60,
      badge: "1m",
      shortLabel: "1 Minute",
      title: "First minute saved",
      subtitle: "My first one on my own.",
      voiceLine: "That's one minute saved. My first one on my own. Somebody tell Zoop."
    ),
    Milestone(
      id: "first_hour",
      thresholdSeconds: 3600,
      badge: "1h",
      shortLabel: "1 Hour",
      title: "First hour saved",
      subtitle: "An hour you never had to click.",
      voiceLine: "One whole hour saved. I'd call home about it, but I'm on the clock."
    ),
    Milestone(
      id: "first_day",
      thresholdSeconds: 86400,
      badge: "24h",
      shortLabel: "24 Hours",
      title: "A whole day saved",
      subtitle: "Go outside. I'll hold the cursor.",
      voiceLine: "Twenty-four hours. I saved you a whole day. Go outside. I'll hold the cursor."
    )
  ]

  static func byId(_ id: String) -> Milestone? {
    all.first { $0.id == id }
  }
}

struct TimeSavedBucket: Codable, Equatable {
  var savedSeconds: Double = 0
  var workSeconds: Double = 0
  var runs: Int = 0
  var steps: Int = 0

  var efficiencyRatio: Double? {
    guard workSeconds >= 0.5, savedSeconds > 0 else { return nil }
    return savedSeconds / workSeconds
  }
}

struct TimeSavedSession: Codable, Equatable, Identifiable {
  let finishedAt: String
  let profileName: String
  let reps: Int
  let steps: Int
  let workSeconds: Double
  let savedSeconds: Double

  var id: String { "\(finishedAt)-\(profileName)-\(steps)" }
}

struct TimeSavedRecord: Codable, Equatable {
  var schema: String = "waymark-time-saved"
  var version: Int = 1
  var totalSavedSeconds: Double = 0
  var totalWorkSeconds: Double = 0
  var totalRuns: Int = 0
  var totalSteps: Int = 0
  var celebrationVoice: Bool = true
  var celebrationOverlay: Bool = true
  var unlockedMilestones: [String: String] = [:]
  var daily: [String: TimeSavedBucket] = [:]
  var sessions: [TimeSavedSession] = []
  var jobs: [String: TimeSavedBucket] = [:]   // by saved job id
  var postcards: [String: String] = [:]       // brother id: day it arrived
  var postcardsRead: [String] = []

  enum CodingKeys: String, CodingKey {
    case schema, version, totalSavedSeconds, totalWorkSeconds, totalRuns, totalSteps
    case celebrationVoice, celebrationOverlay, unlockedMilestones, daily, sessions
    case jobs, postcards, postcardsRead
  }

  init() {}

  init(from decoder: Decoder) throws {
    let c = try decoder.container(keyedBy: CodingKeys.self)
    schema = (try? c.decode(String.self, forKey: .schema)) ?? "waymark-time-saved"
    version = (try? c.decode(Int.self, forKey: .version)) ?? 1
    totalSavedSeconds = max(0, Self.finite((try? c.decode(Double.self, forKey: .totalSavedSeconds)) ?? 0))
    totalWorkSeconds = max(0, Self.finite((try? c.decode(Double.self, forKey: .totalWorkSeconds)) ?? 0))
    totalRuns = max(0, (try? c.decode(Int.self, forKey: .totalRuns)) ?? 0)
    totalSteps = max(0, (try? c.decode(Int.self, forKey: .totalSteps)) ?? 0)
    celebrationVoice = (try? c.decode(Bool.self, forKey: .celebrationVoice)) ?? true
    celebrationOverlay = (try? c.decode(Bool.self, forKey: .celebrationOverlay)) ?? true
    unlockedMilestones = (try? c.decode([String: String].self, forKey: .unlockedMilestones)) ?? [:]
    daily = (try? c.decode([String: TimeSavedBucket].self, forKey: .daily)) ?? [:]
    sessions = (try? c.decode([TimeSavedSession].self, forKey: .sessions)) ?? []
    jobs = (try? c.decode([String: TimeSavedBucket].self, forKey: .jobs)) ?? [:]
    postcards = (try? c.decode([String: String].self, forKey: .postcards)) ?? [:]
    postcardsRead = (try? c.decode([String].self, forKey: .postcardsRead)) ?? []
  }

  var unreadPostcards: Int { postcards.keys.filter { !postcardsRead.contains($0) }.count }

  /// Saved jobs by time saved, best first. Jobs that were deleted since are left out.
  func topJobs(names: [String: String]) -> [(id: String, name: String, stats: TimeSavedBucket)] {
    jobs.compactMap { id, stats in names[id].map { (id: id, name: $0, stats: stats) } }
      .sorted { ($0.stats.savedSeconds, $1.name) > ($1.stats.savedSeconds, $0.name) }
  }

  private static func finite(_ v: Double) -> Double { v.isFinite ? v : 0 }
}

struct MilestoneProgress: Equatable {
  let milestone: Milestone
  let unlockedAt: String?
  let progress: Double
  let remainingSeconds: Double
  var isUnlocked: Bool { unlockedAt != nil }
}

enum TimeSavedEstimator {
  static let maxRecordedGapSeconds: Double = 15.0
  static let repResetOverheadSeconds: Double = 0.55

  /// Estimates how long a human would take to manually perform step `index`
  /// on repetition `rep` (1-based), combining Fitts's Law / KLM-GOMS baselines
  /// with actual recorded human timing and mild multi-rep fatigue overhead.
  static func estimateStepHumanSeconds(steps: [RecordedClick], index: Int, rep: Int = 1) -> Double {
    guard steps.indices.contains(index) else { return 0 }
    let step = steps[index]
    let prev = index > 0 ? steps[index - 1] : nil
    let kind = step.actionKind

    let klm: Double
    if step.isClick {
      let reach: Double
      if let p = prev {
        let dist = hypot(step.x - p.x, step.y - p.y)
        reach = min(1.40, max(0.25, 0.20 + 0.16 * log2(dist / 40.0 + 1.0)))
      } else {
        reach = 0.65
      }
      if let dx = step.dragEndX, let dy = step.dragEndY {
        let dragDist = hypot(dx - step.x, dy - step.y)
        let dragMove = min(2.20, max(0.45, 0.35 + 0.18 * log2(dragDist / 30.0 + 1.0)))
        klm = max(1.45, reach + dragMove + 0.45)
      } else {
        klm = reach + 0.50
      }
    } else if kind == "copy" || kind == "cut" || kind == "paste" {
      klm = 0.70
    } else if kind == "clipboardWait" {
      klm = 0.65
    } else {
      klm = 0.55
    }

    let recordedGap: Double
    if let p = prev {
      recordedGap = min(maxRecordedGapSeconds, max(0.0, (step.t - p.t) / 1000.0))
    } else {
      recordedGap = min(maxRecordedGapSeconds, max(0.0, step.t / 1000.0))
    }

    let base = max(klm, recordedGap)
    let cycleReset = (index == 0 && rep > 1) ? repResetOverheadSeconds : 0.0
    let fatigue = 1.0 + min(0.15, max(0.0, Double(rep - 1)) * 0.015)
    return (base + cycleReset) * fatigue
  }

  static func estimateRunHumanSeconds(steps: [RecordedClick], repeats: Int = 1) -> Double {
    guard !steps.isEmpty, repeats > 0 else { return 0 }
    // Every round takes the same base time. Only the reset and the fatigue grow, so count the steps once.
    let base = steps.indices.reduce(0.0) { $0 + estimateStepHumanSeconds(steps: steps, index: $1, rep: 1) }
    var total = 0.0
    for round in 0..<repeats {
      let reset: Double = round > 0 ? repResetOverheadSeconds : 0
      let fatigue: Double = 1 + min(0.15, Double(round) * 0.015)
      total += (base + reset) * fatigue
    }
    return total
  }
}

enum TimeSavedFormatter {
  /// The local day of a stored UTC time. Windows writes fractions of a second, so read only up to the seconds.
  static func day(_ stamp: String) -> String {
    guard let date = ISO8601DateFormatter().date(from: stamp.prefix(19) + "Z") else { return String(stamp.prefix(10)) }
    let local = DateFormatter()
    local.locale = Locale(identifier: "en_US_POSIX")
    local.dateFormat = "yyyy-MM-dd"
    return local.string(from: date)
  }

  static func format(_ seconds: Double, compact: Bool = false) -> String {
    let total = max(0, Int(seconds.rounded()))
    if total < 60 {
      return "\(total)s"
    }
    let days = total / 86400
    let hours = (total % 86400) / 3600
    let mins = (total % 3600) / 60
    let secs = total % 60
    if days > 0 {
      if compact { return hours > 0 ? "\(days)d \(hours)h" : "\(days)d" }
      if hours > 0 && mins > 0 { return "\(days)d \(hours)h \(mins)m" }
      if hours > 0 { return "\(days)d \(hours)h" }
      if mins > 0 { return "\(days)d \(mins)m" }
      return "\(days)d"
    }
    if hours > 0 {
      if compact { return mins > 0 ? "\(hours)h \(mins)m" : "\(hours)h" }
      return mins > 0 ? "\(hours)h \(mins)m" : "\(hours)h"
    }
    if compact {
      return secs > 0 && mins < 10 ? "\(mins)m \(secs)s" : "\(mins)m"
    }
    return secs > 0 ? "\(mins)m \(secs)s" : "\(mins)m"
  }

  static func dateKey(for date: Date = Date(), calendar: Calendar = .current) -> String {
    let comps = calendar.dateComponents([.year, .month, .day], from: date)
    return String(format: "%04d-%02d-%02d", comps.year ?? 1970, comps.month ?? 1, comps.day ?? 1)
  }
}

final class TimeSavedStore {
  let fileURL: URL
  private(set) var record: TimeSavedRecord
  private let iso = ISO8601DateFormatter()
  private let maxDailyEntries = 400
  private let maxSessions = 30

  init(fileURL: URL) {
    self.fileURL = fileURL
    self.record = Self.load(from: fileURL)
  }

  private static func load(from url: URL) -> TimeSavedRecord {
    guard let data = try? Data(contentsOf: url),
          let decoded = try? JSONDecoder().decode(TimeSavedRecord.self, from: data) else {
      return TimeSavedRecord()
    }
    return decoded
  }

  func save() {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
    guard let data = try? encoder.encode(record) else { return }
    try? FileManager.default.createDirectory(at: fileURL.deletingLastPathComponent(), withIntermediateDirectories: true)
    try? data.write(to: fileURL, options: .atomic)
  }

  @discardableResult
  func recordProgress(workSeconds: Double, humanSeconds: Double, runs: Int, steps: Int, at date: Date = Date()) -> [Milestone] {
    let safeWork = workSeconds.isFinite ? max(0, workSeconds) : 0
    let safeHuman = humanSeconds.isFinite ? max(0, humanSeconds) : 0
    let safeRuns = max(0, runs)
    let safeSteps = max(0, steps)
    guard safeWork > 0 || safeHuman > 0 || safeRuns > 0 || safeSteps > 0 else { return [] }

    record.totalWorkSeconds += safeWork
    record.totalSavedSeconds += safeHuman
    record.totalRuns += safeRuns
    record.totalSteps += safeSteps

    let key = TimeSavedFormatter.dateKey(for: date)
    var day = record.daily[key] ?? TimeSavedBucket()
    day.workSeconds += safeWork
    day.savedSeconds += safeHuman
    day.runs += safeRuns
    day.steps += safeSteps
    record.daily[key] = day
    pruneDaily()

    var newlyUnlocked: [Milestone] = []
    let stamp = iso.string(from: date)
    for m in Milestone.all {
      if record.unlockedMilestones[m.id] == nil && record.totalSavedSeconds >= m.thresholdSeconds {
        record.unlockedMilestones[m.id] = stamp
        newlyUnlocked.append(m)
      }
    }
    deliverPostcards(at: date, saving: false)
    save()
    return newlyUnlocked
  }

  /// Puts every card that has been earned in the mailbox, also those from before there was one.
  func deliverPostcards(at date: Date = Date(), saving: Bool = true) {
    let due = FamilyStory.shared.crew.filter { record.postcards[$0.id] == nil && $0.value(in: record) >= $0.at }
    guard !due.isEmpty else { return }
    for brother in due { record.postcards[brother.id] = iso.string(from: date) }
    if saving { save() }
  }

  func markPostcardRead(_ id: String) {
    guard record.postcards[id] != nil, !record.postcardsRead.contains(id) else { return }
    record.postcardsRead.append(id)
    save()
  }

  func appendSession(profileName: String, jobID: String? = nil, reps: Int, steps: Int, workSeconds: Double, savedSeconds: Double, at date: Date = Date()) {
    guard steps > 0 else { return }
    let entry = TimeSavedSession(
      finishedAt: iso.string(from: date),
      profileName: profileName.isEmpty ? "Unsaved" : profileName,
      reps: max(0, reps),
      steps: steps,
      workSeconds: max(0, workSeconds),
      savedSeconds: max(0, savedSeconds)
    )
    record.sessions.insert(entry, at: 0)
    if record.sessions.count > maxSessions {
      record.sessions = Array(record.sessions.prefix(maxSessions))
    }
    if let id = jobID {
      var job = record.jobs[id] ?? TimeSavedBucket()
      job.savedSeconds += entry.savedSeconds
      job.workSeconds += entry.workSeconds
      job.runs += entry.reps
      job.steps += entry.steps
      record.jobs[id] = job
    }
    save()
  }

  func setCelebrationVoice(_ enabled: Bool) {
    record.celebrationVoice = enabled
    save()
  }

  func setCelebrationOverlay(_ enabled: Bool) {
    record.celebrationOverlay = enabled
    save()
  }

  func reset() {
    let voice = record.celebrationVoice
    let overlay = record.celebrationOverlay
    record = TimeSavedRecord()
    record.celebrationVoice = voice
    record.celebrationOverlay = overlay
    save()
  }

  func summary(days: Int?, referenceDate: Date = Date(), calendar: Calendar = .current) -> TimeSavedBucket {
    guard let days = days else {
      return TimeSavedBucket(
        savedSeconds: record.totalSavedSeconds,
        workSeconds: record.totalWorkSeconds,
        runs: record.totalRuns,
        steps: record.totalSteps
      )
    }
    var sum = TimeSavedBucket()
    let startOfToday = calendar.startOfDay(for: referenceDate)
    for offset in 0..<max(1, days) {
      guard let dayDate = calendar.date(byAdding: .day, value: -offset, to: startOfToday) else { continue }
      let key = TimeSavedFormatter.dateKey(for: dayDate, calendar: calendar)
      if let bucket = record.daily[key] {
        sum.savedSeconds += bucket.savedSeconds
        sum.workSeconds += bucket.workSeconds
        sum.runs += bucket.runs
        sum.steps += bucket.steps
      }
    }
    return sum
  }

  func milestoneProgress() -> [MilestoneProgress] {
    Milestone.all.map { m in
      let unlockedAt = record.unlockedMilestones[m.id]
      let ratio = unlockedAt != nil ? 1.0 : min(1.0, max(0.0, record.totalSavedSeconds / m.thresholdSeconds))
      let remaining = unlockedAt != nil ? 0.0 : max(0.0, m.thresholdSeconds - record.totalSavedSeconds)
      return MilestoneProgress(milestone: m, unlockedAt: unlockedAt, progress: ratio, remainingSeconds: remaining)
    }
  }

  var nextMilestone: MilestoneProgress? {
    milestoneProgress().first { !$0.isUnlocked }
  }

  private func pruneDaily() {
    guard record.daily.count > maxDailyEntries else { return }
    let keys = record.daily.keys.sorted()
    for key in keys.prefix(record.daily.count - maxDailyEntries) {
      record.daily.removeValue(forKey: key)
    }
  }
}
