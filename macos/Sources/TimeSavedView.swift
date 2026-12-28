import SwiftUI

final class TimeSavedViewModel: ObservableObject {
  @Published var totalSavedSeconds: Double = 0
  @Published var totalWorkSeconds: Double = 0
  @Published var totalRuns: Int = 0
  @Published var totalSteps: Int = 0
  @Published var today = TimeSavedBucket()
  @Published var last7Days = TimeSavedBucket()
  @Published var last30Days = TimeSavedBucket()
  @Published var milestones: [MilestoneProgress] = []
  @Published var sessions: [TimeSavedSession] = []
  @Published var voiceEnabled: Bool = true
  @Published var overlayEnabled: Bool = true
  @Published var currentFlowEstimate: String?

  func refresh(from store: TimeSavedStore, currentTake: DesktopTake?, repeatCount: Int) {
    let rec = store.record
    totalSavedSeconds = rec.totalSavedSeconds
    totalWorkSeconds = rec.totalWorkSeconds
    totalRuns = rec.totalRuns
    totalSteps = rec.totalSteps
    today = store.summary(days: 1)
    last7Days = store.summary(days: 7)
    last30Days = store.summary(days: 30)
    milestones = store.milestoneProgress()
    sessions = rec.sessions
    voiceEnabled = rec.celebrationVoice
    overlayEnabled = rec.celebrationOverlay

    if let take = currentTake, take.hasRecordedInput {
      let oneRun = TimeSavedEstimator.estimateRunHumanSeconds(steps: take.clicks, repeats: 1)
      let allRuns = TimeSavedEstimator.estimateRunHumanSeconds(steps: take.clicks, repeats: repeatCount)
      currentFlowEstimate = "Loaded flow: ~\(TimeSavedFormatter.format(oneRun))/run  ·  \(repeatCount)× saves ~\(TimeSavedFormatter.format(allRuns)) of manual effort"
    } else {
      currentFlowEstimate = nil
    }
  }
}

struct TimeSavedView: View {
  @ObservedObject var model: TimeSavedViewModel
  let onToggleVoice: (Bool) -> Void
  let onToggleOverlay: (Bool) -> Void
  let onCelebrate: (Milestone) -> Void
  let onReset: () -> Void
  let onDismiss: () -> Void

  private var efficiencyText: String {
    guard model.totalWorkSeconds >= 0.5, model.totalSavedSeconds > 0 else {
      return "Run a workflow to measure pace"
    }
    let ratio = model.totalSavedSeconds / model.totalWorkSeconds
    return String(format: "%.2f× vs manual pace", ratio)
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      // Hero banner
      HStack(spacing: 14) {
        ZStack {
          Circle()
            .fill(Color.orange.opacity(0.18))
            .frame(width: 52, height: 52)
          Image(systemName: "clock.badge.checkmark")
            .font(.system(size: 24, weight: .semibold))
            .foregroundColor(.orange)
        }
        VStack(alignment: .leading, spacing: 3) {
          Text("TOTAL MANUAL TIME SAVED")
            .font(.system(size: 10.5, weight: .bold))
            .foregroundColor(.secondary)
          Text(TimeSavedFormatter.format(model.totalSavedSeconds))
            .font(.system(size: 28, weight: .bold, design: .rounded))
          Text("Waymark worked \(TimeSavedFormatter.format(model.totalWorkSeconds))  ·  \(efficiencyText)")
            .font(.caption)
            .foregroundColor(.secondary)
        }
        Spacer()
        VStack(alignment: .trailing, spacing: 4) {
          Text("\(countLabel(model.totalRuns, "run"))")
            .font(.system(size: 13, weight: .semibold))
          Text("\(countLabel(model.totalSteps, "step")) automated")
            .font(.caption)
            .foregroundColor(.secondary)
        }
      }
      .padding(14)
      .background(Color(NSColor.controlBackgroundColor))
      .cornerRadius(12)

      // Period breakdown
      HStack(spacing: 10) {
        periodCard(title: "Today", bucket: model.today)
        periodCard(title: "Last 7 Days", bucket: model.last7Days)
        periodCard(title: "Last 30 Days", bucket: model.last30Days)
        periodCard(
          title: "All Time",
          bucket: TimeSavedBucket(
            savedSeconds: model.totalSavedSeconds,
            workSeconds: model.totalWorkSeconds,
            runs: model.totalRuns,
            steps: model.totalSteps
          )
        )
      }

      if let estimate = model.currentFlowEstimate {
        HStack(spacing: 8) {
          Image(systemName: "sparkles")
            .foregroundColor(.accentColor)
          Text(estimate)
            .font(.caption)
            .foregroundColor(.secondary)
          Spacer()
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 6)
        .background(Color.accentColor.opacity(0.08))
        .cornerRadius(8)
      }

      // Milestones
      VStack(alignment: .leading, spacing: 8) {
        HStack {
          Text("Milestones")
            .font(.headline)
          Spacer()
          Button("Preview celebration") {
            let target = model.milestones.last(where: { $0.isUnlocked })?.milestone ?? Milestone.all[0]
            onCelebrate(target)
          }
          .font(.caption)
        }
        HStack(spacing: 10) {
          ForEach(model.milestones, id: \.milestone.id) { item in
            milestoneCard(item)
          }
        }
      }

      // Recent runs
      VStack(alignment: .leading, spacing: 6) {
        Text("Recent Runs")
          .font(.headline)
        if model.sessions.isEmpty {
          Text("Complete a replay run to start recording time saved. Test mode does not count.")
            .font(.caption)
            .foregroundColor(.secondary)
            .frame(maxWidth: .infinity, minHeight: 70, alignment: .center)
            .background(Color(NSColor.controlBackgroundColor))
            .cornerRadius(8)
        } else {
          ScrollView {
            LazyVStack(spacing: 0) {
              ForEach(model.sessions) { session in
                HStack {
                  VStack(alignment: .leading, spacing: 2) {
                    Text(session.profileName)
                      .font(.system(size: 12.5, weight: .semibold))
                      .lineLimit(1)
                    Text("\(session.reps > 0 ? countLabel(session.reps, "run") + " · " : "")\(countLabel(session.steps, "step"))  ·  worked \(TimeSavedFormatter.format(session.workSeconds))")
                      .font(.caption2)
                      .foregroundColor(.secondary)
                  }
                  Spacer()
                  Text("+\(TimeSavedFormatter.format(session.savedSeconds))")
                    .font(.system(size: 12.5, weight: .bold, design: .rounded))
                    .foregroundColor(.green)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
                Divider()
              }
            }
          }
          .frame(height: 112)
          .background(Color(NSColor.controlBackgroundColor))
          .cornerRadius(8)
        }
      }

      Divider()

      // Footer toggles & actions
      HStack(spacing: 14) {
        Toggle("Voice & chime", isOn: Binding(
          get: { model.voiceEnabled },
          set: { model.voiceEnabled = $0; onToggleVoice($0) }
        ))
        .toggleStyle(CheckboxToggleStyle())
        .font(.caption)

        Toggle("Confetti overlay", isOn: Binding(
          get: { model.overlayEnabled },
          set: { model.overlayEnabled = $0; onToggleOverlay($0) }
        ))
        .toggleStyle(CheckboxToggleStyle())
        .font(.caption)

        Spacer()
        Button("Reset stats…", action: onReset)
          .disabled(model.totalSteps == 0 && model.totalSavedSeconds == 0)
        Button("Close", action: onDismiss)
          .keyboardShortcut(.cancelAction)
      }
    }
    .padding(18)
    .frame(width: 640)
  }

  private func periodCard(title: String, bucket: TimeSavedBucket) -> some View {
    VStack(alignment: .leading, spacing: 4) {
      Text(title)
        .font(.caption)
        .foregroundColor(.secondary)
      Text(TimeSavedFormatter.format(bucket.savedSeconds, compact: true))
        .font(.system(size: 16, weight: .bold, design: .rounded))
      Text("Worked \(TimeSavedFormatter.format(bucket.workSeconds, compact: true))")
        .font(.caption2)
        .foregroundColor(.secondary)
    }
    .padding(10)
    .frame(maxWidth: .infinity, alignment: .leading)
    .background(Color(NSColor.controlBackgroundColor))
    .cornerRadius(10)
  }

  private func milestoneCard(_ item: MilestoneProgress) -> some View {
    VStack(alignment: .leading, spacing: 6) {
      HStack {
        Text(item.milestone.badge)
          .font(.system(size: 12, weight: .heavy, design: .rounded))
          .padding(.horizontal, 8)
          .padding(.vertical, 3)
          .background(item.isUnlocked ? Color.orange.opacity(0.22) : Color.secondary.opacity(0.15))
          .foregroundColor(item.isUnlocked ? .orange : .secondary)
          .cornerRadius(6)
        Spacer()
        if item.isUnlocked {
          Button("Replay") { onCelebrate(item.milestone) }
            .font(.caption2)
        } else {
          Text("\(Int((item.progress * 100).rounded()))%")
            .font(.caption2)
            .foregroundColor(.secondary)
        }
      }
      Text(item.milestone.shortLabel)
        .font(.system(size: 13, weight: .semibold))
      GeometryReader { geo in
        ZStack(alignment: .leading) {
          Capsule().fill(Color.secondary.opacity(0.18))
          Capsule()
            .fill(item.isUnlocked ? Color.orange : Color.accentColor)
            .frame(width: max(4, geo.size.width * CGFloat(item.progress)))
        }
      }
      .frame(height: 6)
      Text(item.isUnlocked ? "Unlocked!" : "\(TimeSavedFormatter.format(item.remainingSeconds, compact: true)) to go")
        .font(.caption2)
        .foregroundColor(item.isUnlocked ? .orange : .secondary)
    }
    .padding(10)
    .frame(maxWidth: .infinity, alignment: .leading)
    .background(Color(NSColor.controlBackgroundColor))
    .overlay(
      RoundedRectangle(cornerRadius: 10)
        .stroke(item.isUnlocked ? Color.orange.opacity(0.6) : Color.clear, lineWidth: 1.5)
    )
    .cornerRadius(10)
  }
}
