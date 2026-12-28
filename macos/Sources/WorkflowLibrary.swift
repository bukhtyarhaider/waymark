import SwiftUI

enum LibraryAction {
  case load
  case review(Int?)
}

final class LibraryFilter: ObservableObject {
  @Published var profiles: [SavedProfile] = []
  @Published var activeID: String?
  @Published var search = ""
  @Published var selection: String?
  @Published var stats: [String: TimeSavedBucket] = [:]
}

struct WorkflowLibrary: View {
  @ObservedObject var filter: LibraryFilter
  private var profiles: [SavedProfile] { filter.profiles }
  private var activeID: String? { filter.activeID }
  let open: (SavedProfile, LibraryAction) -> Void
  let rename: (SavedProfile) -> Void
  let delete: (SavedProfile) -> Void
  let dismiss: () -> Void
  let importFlow: () -> Void
  let exportFlow: (SavedProfile) -> Void

  private var matches: [SavedProfile] {
    let query = filter.search.trimmingCharacters(in: .whitespacesAndNewlines)
    return profiles.filter { query.isEmpty || $0.name.localizedCaseInsensitiveContains(query) }
  }

  var body: some View {
    let filtered = matches
    let selected = filtered.first { $0.id == (filter.selection ?? activeID) } ?? filtered.first
    HStack(spacing: 0) {
      VStack(alignment: .leading, spacing: 12) {
        Text("Jobs I know").font(Look.font(15, .semibold).ui)
        TextField("Find a job", text: $filter.search).textFieldStyle(RoundedBorderTextFieldStyle())
        List(filtered, id: \.id, selection: Binding(get: { selected?.id }, set: { filter.selection = $0 })) { profile in
          VStack(alignment: .leading, spacing: 4) {
            Text(profile.name).fontWeight(.medium).lineLimit(1)
            Text(countLabel(profile.take.clicks.count, "step") + (profile.id == activeID ? "   ·   loaded" : ""))
              .font(Look.font(11.5).ui).foregroundColor(Look.mute.ui)
          }.padding(.vertical, 5).tag(profile.id)
        }.listStyle(SidebarListStyle()).scrollContentBackground(.hidden).padding(.horizontal, -10)
        Button("Import…", action: importFlow).buttonStyle(PillButton())
      }.padding(16).frame(width: 224).background(Look.card.ui)
      if let profile = selected {
        detail(profile).id(profile.id)
      } else {
        VStack(spacing: 12) {
          Image(nsImage: Look.image("loop/calm")).resizable().scaledToFit().frame(width: 130, height: 130)
          Text(profiles.isEmpty ? "I don't know any jobs yet." : "I don't know a job by that name.").font(Look.font(15, .semibold).ui)
          Text(profiles.isEmpty ? "Record one, save it, and it hangs here." : "Try another word.").foregroundColor(Look.mute.ui)
          if !profiles.isEmpty { Button("Clear search") { filter.search = "" }.buttonStyle(PillButton()) }
          Button("Close", action: dismiss).buttonStyle(PillButton()).keyboardShortcut(.cancelAction)
        }.frame(maxWidth: .infinity, maxHeight: .infinity)
      }
    }.frame(minWidth: 670, minHeight: 410).background(DeskMat()).font(Look.font(12.5).ui).foregroundColor(Look.text.ui).preferredColorScheme(.dark)
  }

  private func detail(_ profile: SavedProfile) -> some View {
    let steps = profile.take.clicks
    let editable = steps.filter { $0.canMarkArea }
    return VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text(profile.name).font(Look.font(19, .semibold).ui).lineLimit(1).help(profile.name)
        Spacer()
        Button(action: { rename(profile) }) {
          Text("Rename")
        }.buttonStyle(PillButton()).help("Rename this job")
        Button(action: { delete(profile) }) {
          Text("Delete")
        }.buttonStyle(PillButton(ink: Look.rec)).help("Move this job to the Trash")
      }
      Text(profile.take.overview + saved(profile)).foregroundColor(Look.mute.ui)
      if !profile.take.hasRecordedInput {
        Text("No clicks were recorded. Record this job again.").foregroundColor(Look.warn.ui)
      }
      ScrollView {
        LazyVStack(spacing: 0) {
          ForEach(steps.indices, id: \.self) { index in
            stepRow(steps[index], index: index) { open(profile, .review(index)) }
            Rectangle().fill(Look.line.ui).frame(height: 1)
          }
        }.padding(.horizontal, 14)
      }.tile()
      HStack {
        Button("Close", action: dismiss).buttonStyle(PillButton()).keyboardShortcut(.cancelAction)
        Button("Export…") { exportFlow(profile) }.buttonStyle(PillButton())
        Spacer()
        Button("Review areas") { open(profile, .review(nil)) }.buttonStyle(PillButton()).disabled(editable.isEmpty)
        Button("Load job") { open(profile, .load) }.buttonStyle(PillButton(fill: Look.teal, ink: Look.ink)).keyboardShortcut(.defaultAction)
      }
    }.padding(20).frame(maxWidth: .infinity, maxHeight: .infinity)
  }

  private func saved(_ profile: SavedProfile) -> String {
    guard let job = filter.stats[profile.id], job.runs > 0 else { return "" }
    return "   ·   saved you \(TimeSavedFormatter.format(job.savedSeconds)) in \(countLabel(job.runs, "run"))"
  }

  private func stepRow(_ step: RecordedClick, index: Int, edit: @escaping () -> Void) -> some View {
    let kind = step.canMarkArea ? "Click" : step.isClick ? "Drag" :
      step.actionKind == "clipboardWait" ? "Wait for clipboard" : step.actionKind.capitalized
    return HStack(spacing: 12) {
      Text("\(index + 1)").font(Look.font(12, .semibold).ui)
        .frame(width: 28, height: 28).background(Look.up.ui).clipShape(Circle())
      VStack(alignment: .leading, spacing: 3) {
        Text(kind).fontWeight(.medium)
        if step.isClick {
          Text(step.title ?? step.appName ?? "Screen position").lineLimit(1).foregroundColor(Look.mute.ui)
        }
      }
      Spacer()
      if step.canMarkArea {
        Button(step.markedArea == nil ? "Mark area" : "Edit area", action: edit).buttonStyle(PillButton())
          .accessibilityLabel("Review step \(index + 1)")
      }
    }.padding(.vertical, 9).padding(.trailing, 10)
  }
}
