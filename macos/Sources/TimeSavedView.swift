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
  @Published var topJobs: [(id: String, name: String, stats: TimeSavedBucket)] = []
  @Published var postcards: [String: String] = [:]
  @Published var unread: Set<String> = []
  @Published var record = TimeSavedRecord()
  @Published var showsWall = false
  @Published var openCard: String?
  var jobNames: [String: String] = [:]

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
    record = rec
    topJobs = rec.topJobs(names: jobNames)
    postcards = rec.postcards
    unread = Set(rec.postcards.keys).subtracting(rec.postcardsRead)

    if let take = currentTake, take.hasRecordedInput {
      let oneRun = TimeSavedEstimator.estimateRunHumanSeconds(steps: take.clicks, repeats: 1)
      let allRuns = TimeSavedEstimator.estimateRunHumanSeconds(steps: take.clicks, repeats: repeatCount)
      currentFlowEstimate = "The loaded job takes about \(TimeSavedFormatter.format(oneRun)) by hand, so \(countLabel(repeatCount, "round")) save about \(TimeSavedFormatter.format(allRuns))."
    } else {
      currentFlowEstimate = nil
    }
  }
}

/// Loop's time sheet, and the wall with the cards his brothers send.
struct TimeSavedView: View {
  @ObservedObject var model: TimeSavedViewModel
  let onToggleVoice: (Bool) -> Void
  let onToggleOverlay: (Bool) -> Void
  let onCelebrate: (Milestone) -> Void
  let onReset: () -> Void
  let onDismiss: () -> Void
  let onRead: (String) -> Void

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(spacing: 8) {
        tab("Time sheet", wall: false)
        tab(model.unread.isEmpty ? "Family wall" : "Family wall · \(model.unread.count) new", wall: true)
        Spacer()
        Button("Close", action: onDismiss).buttonStyle(PillButton()).keyboardShortcut(.cancelAction)
      }
      if model.showsWall { FamilyWall(model: model, onRead: onRead) } else { sheet }
    }
    .padding(18)
    .frame(width: 700, height: 676, alignment: .top)
    .background(DeskMat())
    .foregroundColor(Look.text.ui)
    .font(Look.font(12.5).ui)
    .preferredColorScheme(.dark)
  }

  private func tab(_ title: String, wall: Bool) -> some View {
    let on = model.showsWall == wall
    return Button(title) { model.showsWall = wall }
      .buttonStyle(PillButton(fill: on ? (wall ? Look.home : Look.teal) : Look.card, ink: on ? Look.ink : Look.mute))
      .accessibilityAddTraits(on ? .isSelected : [])
  }

  private var sheet: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack(spacing: 12) {
        Image(nsImage: Look.image(model.today.runs > 0 ? "loop/cheer" : "loop/calm")).resizable().scaledToFit()
          .frame(width: 150, height: 150).padding(.vertical, -14).accessibilityHidden(true)
        VStack(alignment: .leading, spacing: 2) {
          Text("I saved you").foregroundColor(Look.mute.ui)
          Text(TimeSavedFormatter.format(model.totalSavedSeconds)).font(Look.dots(46).ui).foregroundColor(Look.teal.ui).lineLimit(1).minimumScaleFactor(0.6)
          Text(pace).foregroundColor(Look.mute.ui)
        }
        Spacer()
      }.padding(.horizontal, 12).padding(.vertical, 6).tile(22)

      HStack(spacing: 10) {
        period("Today", model.today)
        period("Last 7 days", model.last7Days)
        period("Last 30 days", model.last30Days)
        period("Since I moved out", TimeSavedBucket(savedSeconds: model.totalSavedSeconds, workSeconds: model.totalWorkSeconds,
                                                    runs: model.totalRuns, steps: model.totalSteps))
      }
      if let estimate = model.currentFlowEstimate {
        Text(estimate).font(Look.font(12).ui).foregroundColor(Look.hex("#c3d0d0").ui)
      }
      HStack(spacing: 10) { ForEach(model.milestones, id: \.milestone.id) { milestone($0) } }
      HStack(alignment: .top, spacing: 10) {
        list("Jobs I know best", empty: "Save a job and run it. I'll keep count of what each one saves you.",
             rows: model.topJobs.map { ($0.id, $0.name, countLabel($0.stats.runs, "run"), TimeSavedFormatter.format($0.stats.savedSeconds, compact: true)) })
        list("Latest shifts", empty: "No shifts yet. Test runs don't count.",
             rows: model.sessions.enumerated().map { ("\($0.offset)", $0.element.profileName,
               ($0.element.reps > 0 ? countLabel($0.element.reps, "run") : countLabel($0.element.steps, "step")),
               "+" + TimeSavedFormatter.format($0.element.savedSeconds, compact: true)) })
      }.frame(maxHeight: .infinity)
      HStack(spacing: 14) {
        Toggle("Voice and chime", isOn: Binding(get: { model.voiceEnabled }, set: { model.voiceEnabled = $0; onToggleVoice($0) }))
        Toggle("Confetti", isOn: Binding(get: { model.overlayEnabled }, set: { model.overlayEnabled = $0; onToggleOverlay($0) }))
        Spacer()
        Button("Preview celebration") { onCelebrate(model.milestones.last(where: { $0.isUnlocked })?.milestone ?? Milestone.all[0]) }.buttonStyle(PillButton())
        Button("Reset…", action: onReset).buttonStyle(PillButton(ink: Look.rec))
          .disabled(model.totalSteps == 0 && model.totalSavedSeconds == 0)
      }.toggleStyle(CheckboxToggleStyle()).foregroundColor(Look.mute.ui)
    }
  }

  private var pace: String {
    guard let ratio = model.record.totalWorkSeconds >= 0.5 && model.totalSavedSeconds > 0 ? model.totalSavedSeconds / model.totalWorkSeconds : nil else {
      return "Give me a job and I'll start the clock."
    }
    return "It took me \(TimeSavedFormatter.format(model.totalWorkSeconds)), \(String(format: "%.1f", ratio))× your pace. \(countLabel(model.totalRuns, "run")), \(countLabel(model.totalSteps, "step"))."
  }

  private func period(_ title: String, _ bucket: TimeSavedBucket) -> some View {
    VStack(alignment: .leading, spacing: 3) {
      Text(title).font(Look.font(11.5).ui).foregroundColor(Look.mute.ui)
      Text(TimeSavedFormatter.format(bucket.savedSeconds, compact: true)).font(Look.font(18, .semibold).ui)
      Text(countLabel(bucket.runs, "run")).font(Look.font(11.5).ui).foregroundColor(Look.mute.ui)
    }.padding(12).frame(maxWidth: .infinity, alignment: .leading).tile()
  }

  private func milestone(_ item: MilestoneProgress) -> some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack {
        Text(item.milestone.title).font(Look.font(12.5, .semibold).ui)
        Spacer()
        if item.isUnlocked {
          Button("Replay") { onCelebrate(item.milestone) }.buttonStyle(.plain).foregroundColor(Look.teal.ui).font(Look.font(11.5, .medium).ui)
        }
      }
      GeometryReader { geo in
        ZStack(alignment: .leading) {
          Capsule().fill(Look.up.ui)
          Capsule().fill(Look.teal.ui).frame(width: max(item.progress > 0 ? 5 : 0, geo.size.width * CGFloat(item.progress)))
        }
      }.frame(height: 5)
      Text(item.isUnlocked ? item.milestone.subtitle : "\(TimeSavedFormatter.format(item.remainingSeconds, compact: true)) to go")
        .font(Look.font(11.5).ui).foregroundColor(Look.mute.ui).lineLimit(1)
    }.padding(12).frame(maxWidth: .infinity, alignment: .leading).tile()
  }

  private func list(_ title: String, empty: String, rows: [(String, String, String, String)]) -> some View {
    VStack(alignment: .leading, spacing: 4) {
      Text(title).font(Look.font(13, .semibold).ui)
      if rows.isEmpty {
        Text(empty).foregroundColor(Look.mute.ui).fixedSize(horizontal: false, vertical: true)
        Spacer(minLength: 0)
      } else {
        ScrollView {
          LazyVStack(spacing: 0) {
            ForEach(rows, id: \.0) { row in
              HStack(spacing: 8) {
                Text(row.1).lineLimit(1)
                Spacer(minLength: 4)
                Text(row.2).font(Look.font(11.5).ui).foregroundColor(Look.mute.ui)
                Text(row.3).font(Look.font(12.5, .semibold).ui).foregroundColor(Look.teal.ui).frame(minWidth: 52, alignment: .trailing)
              }.padding(.vertical, 4)
            }
          }
        }
      }
    }.padding(12).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading).tile()
  }
}

struct FamilyWall: View {
  @ObservedObject var model: TimeSavedViewModel
  let onRead: (String) -> Void
  @State private var copied = false
  private let story = FamilyStory.shared

  private var open: FamilyStory.Brother? {
    story.crew.first { $0.id == model.openCard } ??
      story.crew.first { model.unread.contains($0.id) } ??
      story.crew.first { model.postcards[$0.id] != nil } ?? story.crew.first
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack(alignment: .firstTextBaseline) {
        Text("My brothers at Zoop & Co. write when I get something done.").foregroundColor(Look.hex("#c3d0d0").ui)
        Spacer()
        Text("\(model.postcards.count) of \(story.crew.count)").font(Look.dots(20).ui).foregroundColor(Look.home.ui)
          .accessibilityLabel("\(model.postcards.count) of \(story.crew.count) postcards")
      }
      LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 10), count: 5), spacing: 10) {
        ForEach(story.crew) { frame($0) }
      }
      if let brother = open { postcard(brother) }
      HStack {
        Text("Write home puts this week's report on your clipboard.").foregroundColor(Look.mute.ui)
        Spacer()
        Button(copied ? "Copied" : "Write home") {
          NSPasteboard.general.clearContents()
          NSPasteboard.general.setString(story.letter(record: model.record, week: model.last7Days, jobNames: model.jobNames), forType: .string)
          copied = true
          DispatchQueue.main.asyncAfter(deadline: .now() + 2) { copied = false }
        }.buttonStyle(PillButton(fill: Look.home, ink: Look.hex("#2b0c00")))
      }
    }
    .onAppear { if let id = open?.id { read(id) } }
  }

  private func read(_ id: String) {
    model.openCard = id
    if model.postcards[id] != nil { onRead(id) }
  }

  private func frame(_ brother: FamilyStory.Brother) -> some View {
    let here = model.postcards[brother.id] != nil, chosen = open?.id == brother.id
    let color = Look.hex(brother.color).ui
    return Button { read(brother.id) } label: {
      VStack(spacing: 2) {
        Image(nsImage: Look.image("crew/\(brother.id)")).resizable().scaledToFit().frame(height: 72)
          .saturation(here ? 1 : 0).brightness(here ? 0 : -0.12).opacity(here ? 1 : 0.38)
        Text(brother.name).font(Look.font(12, .semibold).ui).foregroundColor(here ? Look.text.ui : Look.mute.ui)
        Text(here ? brother.role : brother.condition).font(Look.font(11).ui).foregroundColor(Look.mute.ui).lineLimit(1)
      }
      .padding(.vertical, 7).frame(maxWidth: .infinity)
      .background(RoundedRectangle(cornerRadius: 14).fill(Look.card.ui))
      .background(RoundedRectangle(cornerRadius: 14).fill(color))
      .overlay(RoundedRectangle(cornerRadius: 14).fill(color.opacity(here ? 0.13 : 0)))
      .overlay(RoundedRectangle(cornerRadius: 14).stroke(chosen ? color : Look.line.ui, lineWidth: chosen ? 2 : 1))
      .overlay(alignment: .topTrailing) {
        if model.unread.contains(brother.id) { Circle().fill(Look.home.ui).frame(width: 9, height: 9).padding(9) }
      }
      .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
    .accessibilityLabel("\(brother.name), \(here ? "postcard arrived" : "writes at \(brother.condition)")")
  }

  private func postcard(_ brother: FamilyStory.Brother) -> some View {
    let arrived = model.postcards[brother.id]
    let now = min(1, brother.value(in: model.record) / brother.at)
    return HStack(spacing: 16) {
      if let day = arrived {
        Text(brother.postcard).font(Look.hand(17).ui).foregroundColor(Look.paperInk.ui)
          .fixedSize(horizontal: false, vertical: true).frame(maxWidth: .infinity, alignment: .leading)
        Rectangle().fill(Look.paperInk.ui.opacity(0.18)).frame(width: 1)
        VStack(alignment: .trailing, spacing: 3) {
          Image(nsImage: Look.image("crew/\(brother.id)")).resizable().scaledToFit().frame(width: 50, height: 50)
            .background(Look.hex(brother.color).ui.opacity(0.35)).border(Look.paperInk.ui.opacity(0.35), width: 1)
          Text(brother.name).font(Look.font(12, .semibold).ui)
          Text("\(brother.condition) · \(TimeSavedFormatter.day(day))").font(Look.font(11).ui).opacity(0.75)
        }.foregroundColor(Look.paperInk.ui)
      } else {
        VStack(alignment: .leading, spacing: 8) {
          Text("Nothing from \(brother.name) yet.").font(Look.font(14, .semibold).ui)
          Text("The card comes at \(brother.condition). \(Int((now * 100).rounded(.down)))% of the way.").foregroundColor(Look.mute.ui)
        }.frame(maxWidth: .infinity, alignment: .leading)
      }
    }
    .padding(14).frame(height: 108)
    .background(RoundedRectangle(cornerRadius: 8).fill(arrived == nil ? Look.card.ui : Look.paper.ui))
  }
}
