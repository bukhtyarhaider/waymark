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
        Label("Profiles", systemImage: "square.stack.3d.up").font(.headline)
        TextField("Search profiles", text: $filter.search).textFieldStyle(RoundedBorderTextFieldStyle())
        List(filtered, id: \.id, selection: Binding(get: { selected?.id }, set: { filter.selection = $0 })) { profile in
          VStack(alignment: .leading, spacing: 4) {
            Text(profile.name).fontWeight(.medium).lineLimit(1)
            Text(countLabel(profile.take.clicks.count, "step") + (profile.id == activeID ? "   •   Current" : ""))
              .font(.caption).opacity(0.8)
          }.padding(.vertical, 5).tag(profile.id)
        }.listStyle(SidebarListStyle())
        Button("Import flow…", action: importFlow)
      }.padding(16).frame(width: 224).background(Color(NSColor.controlBackgroundColor))
      Divider()
      if let profile = selected {
        detail(profile).id(profile.id)
      } else {
        VStack(spacing: 12) {
          Image(systemName: "tray").font(.largeTitle).foregroundColor(.secondary)
          Text(profiles.isEmpty ? "No profiles yet" : "No matching profiles").font(.headline)
          Text(profiles.isEmpty ? "Record a workflow and save it to see its steps here." : "Try a different profile name.")
            .foregroundColor(.secondary)
          if !profiles.isEmpty { Button("Clear search") { filter.search = "" } }
          Button("Close", action: dismiss).keyboardShortcut(.cancelAction)
        }.frame(maxWidth: .infinity, maxHeight: .infinity)
      }
    }.frame(minWidth: 670, minHeight: 410)
  }

  private func detail(_ profile: SavedProfile) -> some View {
    let steps = profile.take.clicks
    let editable = steps.filter { $0.canMarkArea }
    return VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text(profile.name).font(.title2).bold().lineLimit(1).help(profile.name)
        Spacer()
        Button(action: { rename(profile) }) {
          Label("Rename", systemImage: "pencil")
        }.help("Rename this saved profile")
        Button(action: { delete(profile) }) {
          Label("Delete", systemImage: "trash").foregroundColor(.red)
        }.help("Move this saved profile to Trash")
      }
      Text(profile.take.overview)
        .foregroundColor(.secondary)
      if !profile.take.hasRecordedInput {
        Label("No recorded input. Record this workflow again.", systemImage: "exclamationmark.triangle")
          .foregroundColor(.orange)
      }
      Divider()
      ScrollView {
        LazyVStack(spacing: 0) {
          ForEach(steps.indices, id: \.self) { index in
            stepRow(steps[index], index: index) { open(profile, .review(index)) }
            Divider()
          }
        }
      }
      Divider()
      HStack {
        Button("Close", action: dismiss).keyboardShortcut(.cancelAction)
        Button("Export flow…") { exportFlow(profile) }
        Spacer()
        Button("Review areas") { open(profile, .review(nil)) }.disabled(editable.isEmpty)
        Button("Load profile") { open(profile, .load) }.keyboardShortcut(.defaultAction)
      }
    }.padding(20).frame(maxWidth: .infinity, maxHeight: .infinity)
  }

  private func stepRow(_ step: RecordedClick, index: Int, edit: @escaping () -> Void) -> some View {
    let kind = step.canMarkArea ? "Click" : step.isClick ? "Drag" :
      step.actionKind == "clipboardWait" ? "Wait for clipboard" : step.actionKind.capitalized
    return HStack(spacing: 12) {
      Text("\(index + 1)").font(.system(size: 12, weight: .semibold, design: .rounded))
        .frame(width: 28, height: 28).background(Color.accentColor.opacity(0.13)).clipShape(Circle())
      VStack(alignment: .leading, spacing: 3) {
        Text(kind).fontWeight(.medium)
        if step.isClick {
          Text(step.title ?? step.appName ?? "Screen position").lineLimit(1).foregroundColor(.secondary)
        }
      }
      Spacer()
      if step.canMarkArea {
        Button(step.markedArea == nil ? "Mark area" : "Edit area", action: edit)
          .accessibilityLabel("Review step \(index + 1)")
      }
    }.padding(.vertical, 9).padding(.trailing, 10)
  }
}
