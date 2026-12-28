import Foundation

func expect(_ cond: Bool, _ msg: String = "", line: Int = #line) {
  if !cond {
    print("TimeSaved check failed at line \(line): \(msg)")
    exit(1)
  }
}

// 1. Duration formatting
expect(TimeSavedFormatter.format(0) == "0s")
expect(TimeSavedFormatter.format(42.4) == "42s")
expect(TimeSavedFormatter.format(60) == "1m")
expect(TimeSavedFormatter.format(75) == "1m 15s")
expect(TimeSavedFormatter.format(3600) == "1h")
expect(TimeSavedFormatter.format(3720) == "1h 2m")
expect(TimeSavedFormatter.format(86400) == "1d")
expect(TimeSavedFormatter.format(90060) == "1d 1h 1m")
expect(TimeSavedFormatter.format(90060, compact: true) == "1d 1h")

// 2. Human equivalent time estimation
let c1 = RecordedClick(x: 100, y: 100, t: 0, relX: 0, relY: 0, rectW: 40, rectH: 20)
let c2 = RecordedClick(x: 500, y: 400, t: 800, relX: 0, relY: 0, rectW: 40, rectH: 20)
let c3 = RecordedClick(x: 500, y: 400, t: 1200, relX: 0, relY: 0, rectW: 0, rectH: 0, kind: "copy")
let c4 = RecordedClick(x: 200, y: 200, t: 60000, relX: 0, relY: 0, rectW: 40, rectH: 20, dragEndX: 600, dragEndY: 200)
let steps = [c1, c2, c3, c4]

let s0 = TimeSavedEstimator.estimateStepHumanSeconds(steps: steps, index: 0, rep: 1)
let s1 = TimeSavedEstimator.estimateStepHumanSeconds(steps: steps, index: 1, rep: 1)
let s2 = TimeSavedEstimator.estimateStepHumanSeconds(steps: steps, index: 2, rep: 1)
let s3 = TimeSavedEstimator.estimateStepHumanSeconds(steps: steps, index: 3, rep: 1)
expect(abs(s0 - 1.15) < 0.01, "first click baseline")
expect(s1 > 1.0 && s1 < 2.0, "Fitts click step")
expect(abs(s2 - 0.70) < 0.01, "copy shortcut baseline")
// 60s recorded gap is capped at 15s so recording pauses do not distort stats
expect(abs(s3 - 15.0) < 0.01, "recorded gap cap")

let rep1 = TimeSavedEstimator.estimateRunHumanSeconds(steps: steps, repeats: 1)
let rep2 = TimeSavedEstimator.estimateRunHumanSeconds(steps: steps, repeats: 2)
expect(rep2 > rep1 * 2.0, "multi-rep includes cycle reset and fatigue")

// 3. Store persistence, period breakdowns, and milestones (1m, 1h, 24h)
let tmpDir = FileManager.default.temporaryDirectory.appendingPathComponent("waymark-ts-\(UUID().uuidString)")
try FileManager.default.createDirectory(at: tmpDir, withIntermediateDirectories: true)
defer { try? FileManager.default.removeItem(at: tmpDir) }
let storeURL = tmpDir.appendingPathComponent("time-saved.json")

// Corrupt JSON falls back cleanly
try "{broken".write(to: storeURL, atomically: true, encoding: .utf8)
let store = TimeSavedStore(fileURL: storeURL)
expect(store.record.totalSavedSeconds == 0)
expect(store.nextMilestone?.milestone.id == "first_minute")

let cal = Calendar(identifier: .gregorian)
let now = Date()
let d3 = cal.date(byAdding: .day, value: -3, to: now)!
let d15 = cal.date(byAdding: .day, value: -15, to: now)!
let d45 = cal.date(byAdding: .day, value: -45, to: now)!

// Add progress across periods: 45d ago (20s), 15d ago (15s), 3d ago (15s) -> total 50s (< 60s)
expect(store.recordProgress(workSeconds: 12, humanSeconds: 20, runs: 1, steps: 4, at: d45).isEmpty)
expect(store.recordProgress(workSeconds: 10, humanSeconds: 15, runs: 1, steps: 3, at: d15).isEmpty)
expect(store.recordProgress(workSeconds: 10, humanSeconds: 15, runs: 1, steps: 3, at: d3).isEmpty)
expect(store.record.unlockedMilestones.isEmpty)

// Cross 1 minute today (+15s -> 65s total)
let u1 = store.recordProgress(workSeconds: 9, humanSeconds: 15, runs: 1, steps: 3, at: now)
expect(u1.map { $0.id } == ["first_minute"], "1 minute unlocked")
expect(store.nextMilestone?.milestone.id == "first_hour")

// Period breakdowns
expect(abs(store.summary(days: 1, referenceDate: now, calendar: cal).savedSeconds - 15) < 0.01)
expect(abs(store.summary(days: 7, referenceDate: now, calendar: cal).savedSeconds - 30) < 0.01)
expect(abs(store.summary(days: 30, referenceDate: now, calendar: cal).savedSeconds - 45) < 0.01)
expect(abs(store.summary(days: nil, referenceDate: now, calendar: cal).savedSeconds - 65) < 0.01)

// Re-recording does not double-fire first_minute
expect(store.recordProgress(workSeconds: 5, humanSeconds: 10, runs: 1, steps: 2, at: now).isEmpty)

// Cross 1 hour
let u2 = store.recordProgress(workSeconds: 2400, humanSeconds: 3600, runs: 20, steps: 100, at: now)
expect(u2.map { $0.id } == ["first_hour"], "1 hour unlocked")
expect(store.nextMilestone?.milestone.id == "first_day")

// Cross 24 hours (1 full day)
let u3 = store.recordProgress(workSeconds: 50000, humanSeconds: 83000, runs: 400, steps: 2000, at: now)
expect(u3.map { $0.id } == ["first_day"], "24 hours unlocked")
expect(store.nextMilestone == nil, "all milestones unlocked")

// Sessions capping and newest-first order
for i in 1...35 {
  store.appendSession(profileName: "Flow \(i)", reps: 2, steps: 8, workSeconds: 5, savedSeconds: 9, at: now)
}
expect(store.record.sessions.count == 30)
expect(store.record.sessions.first?.profileName == "Flow 35")

// Preferences + reload roundtrip
store.setCelebrationVoice(false)
store.setCelebrationOverlay(true)
let reloaded = TimeSavedStore(fileURL: storeURL)
expect(reloaded.record.celebrationVoice == false)
expect(reloaded.record.unlockedMilestones.count == 3)
expect(abs(reloaded.record.totalSavedSeconds - store.record.totalSavedSeconds) < 0.01)

// Reset clears totals & milestones but preserves user toggles
reloaded.reset()
expect(reloaded.record.totalSavedSeconds == 0)
expect(reloaded.record.unlockedMilestones.isEmpty)
expect(reloaded.record.celebrationVoice == false)

// 4. Postcards: every brother writes once, old records get their mail, reading and savings per job survive a reload
expect(FamilyStory.shared.crew.count == 15, "family.json is missing")
let mailURL = tmpDir.appendingPathComponent("mail.json")
try #"{"totalRuns": 12, "totalSteps": 90, "totalSavedSeconds": 200}"#.write(to: mailURL, atomically: true, encoding: .utf8)
let mail = TimeSavedStore(fileURL: mailURL)
mail.deliverPostcards(at: now)
expect(Set(mail.record.postcards.keys) == ["zoop", "docred"], "cards earned before the update arrive")
_ = mail.recordProgress(workSeconds: 5, humanSeconds: 10, runs: 1, steps: 10, at: now)
expect(mail.record.postcards["sift"] != nil && mail.record.unreadPostcards == 3, "100 steps")
mail.markPostcardRead("sift")
mail.markPostcardRead("patch") // has not written yet
mail.appendSession(profileName: "Invoices", jobID: "a", reps: 2, steps: 8, workSeconds: 5, savedSeconds: 9, at: now)
mail.appendSession(profileName: "Invoices", jobID: "a", reps: 1, steps: 4, workSeconds: 3, savedSeconds: 6, at: now)
mail.appendSession(profileName: "Deleted", jobID: "b", reps: 1, steps: 4, workSeconds: 3, savedSeconds: 99, at: now)
let again = TimeSavedStore(fileURL: mailURL)
expect(again.record.unreadPostcards == 2 && again.record.postcardsRead == ["sift"])
let best = again.record.topJobs(names: ["a": "Invoice copy"])
expect(best.count == 1 && best[0].stats.runs == 3 && abs(best[0].stats.savedSeconds - 15) < 0.01, "job totals")
let letter = FamilyStory.shared.letter(record: again.record, week: again.summary(days: 7, referenceDate: now), jobNames: ["a": "Invoice copy"])
expect(letter.contains("\"Invoice copy\": 3 runs, 15s saved") && letter.contains("in 13 runs") && letter.hasSuffix("Loop"), letter)
again.reset()
expect(again.record.postcards.isEmpty && again.record.jobs.isEmpty)

// 5. Celebration fanfare WAV synthesis sanity check
let wav = CelebrationAudio.makeFanfareWav()
expect(wav.count > 44000, "fanfare WAV has PCM payload")
expect(String(data: wav.prefix(4), encoding: .ascii) == "RIFF")
expect(String(data: wav[8..<12], encoding: .ascii) == "WAVE")

print("Time saved and celebration checks passed.")
