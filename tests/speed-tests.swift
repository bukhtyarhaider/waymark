import Foundation
let suite = "waymark.speed-tests." + UUID().uuidString
let prefs = UserDefaults(suiteName: suite)!
defer { prefs.removePersistentDomain(forName: suite) }
precondition(PlaybackSpeed.saved(in: prefs) == .normal)
precondition(PlaybackSpeed.normal.motionTime(0.016) == 0.016)
precondition(PlaybackSpeed.allCases.map { $0.motionTime(4) } == [3, 4, 5, 6])
for speed in PlaybackSpeed.allCases {
  prefs.set(speed.rawValue, forKey: PlaybackSpeed.preferenceKey)
  precondition(PlaybackSpeed.saved(in: prefs) == speed)
}
prefs.set(0, forKey: PlaybackSpeed.preferenceKey)
precondition(PlaybackSpeed.saved(in: prefs) == .normal)
print("Playback speed checks passed.")
