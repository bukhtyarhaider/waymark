import Cocoa
import UniformTypeIdentifiers

extension AppController {
  @objc func onImportFlow() {
    guard mode == .idle, areaDraft == nil else { return }
    NSApp.activate(ignoringOtherApps: true)
    let dialog = NSOpenPanel()
    dialog.title = "Import a job"
    dialog.level = panel.level
    dialog.allowedContentTypes = [.json]
    dialog.canChooseDirectories = false
    dialog.allowsMultipleSelection = false
    guard dialog.runModal() == .OK, let url = dialog.url else { return }
    do {
      let file = try FileHandle(forReadingFrom: url)
      defer { try? file.close() }
      let data = try file.read(upToCount: FlowFile.maxBytes + 1) ?? Data()
      let imported = try FlowFile.decode(data)
      reloadSavedProfiles()
      let names = Set(savedProfiles.map { $0.profile.name })
      var name = imported.name
      var suffix = 2
      while names.contains(name) { name = "\(String(imported.name.prefix(185))) (\(suffix))"; suffix += 1 }
      let profile = SavedProfile(id: UUID().uuidString.lowercased(), name: name,
        createdAt: ISO8601DateFormatter().string(from: Date()), take: imported.take, model: imported.model)
      try FileManager.default.createDirectory(at: profilesDir, withIntermediateDirectories: true)
      try writeSavedJSON(profile, to: profilesDir.appendingPathComponent(profile.id + ".json"))
      reloadSavedProfiles()
      loadProfile(profile)
      updateUI(customSub: "Imported '\(name)'. Look it over before Start.")
    } catch { showFlowError("Could not import flow", error) }
  }

  @objc func onExportFlow() {
    guard mode == .idle, areaDraft == nil, let take = take else { return }
    let profile = SavedProfile(id: activeProfileId ?? "", name: activeProfileId == nil ? "Unsaved job" : activeProfileName,
      createdAt: "", take: take, model: model)
    exportFlow(profile)
  }

  func exportFlow(_ profile: SavedProfile) {
    guard mode == .idle, areaDraft == nil else { return }
    NSApp.activate(ignoringOtherApps: true)
    let dialog = NSSavePanel()
    dialog.title = "Export this job"
    dialog.level = panel.level
    dialog.message = "Includes steps, click areas and motion settings. Flows may contain clipboard text; share only with people you trust."
    dialog.allowedContentTypes = [.json]
    dialog.nameFieldStringValue = String(profile.name.map { "/:\\".contains($0) ? "_" : $0 }.prefix(80)) + ".waymark.json"
    guard dialog.runModal() == .OK, let url = dialog.url else { return }
    do {
      let flow = FlowFile(name: profile.name, take: profile.take, model: profile.model, appVersion: WAYMARK_VERSION)
      try flow.validate()
      let encoder = JSONEncoder()
      encoder.outputFormatting = [.prettyPrinted]
      let data = try encoder.encode(flow)
      guard data.count <= FlowFile.maxBytes else { throw FlowError("Flow file exceeds 20 MB.") }
      try data.write(to: url, options: .atomic)
      updateUI(customSub: "Exported as \(url.lastPathComponent).")
    } catch { showFlowError("Could not export flow", error) }
  }

  func showFlowError(_ title: String, _ error: Error) {
    let alert = NSAlert()
    alert.window.level = panel.level
    alert.messageText = title
    alert.informativeText = error.localizedDescription
    alert.runModal()
  }

  @objc func onAbout() {
    guard mode == .idle else { return }
    NSApp.activate(ignoringOtherApps: true)
    let developer = Bundle.main.object(forInfoDictionaryKey: "WaymarkDeveloper") as? String ?? "Bukhtyar Haider"
    let project = Bundle.main.object(forInfoDictionaryKey: "WaymarkProjectURL") as? String ?? "https://github.com/bukhtyarhaider/waymark"
    let alert = NSAlert()
    alert.window.level = panel.level
    alert.messageText = "Loop, at Waymark \(WAYMARK_VERSION)"
    alert.icon = Look.image("loop/calm")
    alert.informativeText = "I learn a job once and repeat it. Everything stays on this Mac.\n\nMy brothers work at Zoop & Co. I send my regards.\n\nDeveloped by \(developer)\n\(project)"
    alert.addButton(withTitle: "Close")
    alert.addButton(withTitle: "Project / Support")
    alert.addButton(withTitle: "Meet Loop again")
    switch alert.runModal() {
    case .alertSecondButtonReturn: if let url = URL(string: project) { NSWorkspace.shared.open(url) }
    case .alertThirdButtonReturn: showWelcome()
    default: break
    }
  }
}
