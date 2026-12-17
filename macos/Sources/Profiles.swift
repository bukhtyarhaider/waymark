import Cocoa
import SwiftUI

extension AppController {
  // MARK: - Saved Profiles UI

  func writeSavedJSON<T: Encodable>(_ value: T, to url: URL) throws {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.prettyPrinted]
    try encoder.encode(value).write(to: url, options: .atomic)
  }

  @objc func onLibrary() {
    guard mode == .idle, areaDraft == nil, libraryWindow == nil else { return }
    reloadSavedProfiles()
    let library = FloatingPanel(contentRect: NSRect(x: 0, y: 0, width: 740, height: 500),
      styleMask: [.titled, .closable, .resizable], backing: .buffered, defer: false)
    library.title = "Workflow Library  ·  Waymark v\(WAYMARK_VERSION)"
    library.level = panel.level
    library.hidesOnDeactivate = false
    library.isReleasedWhenClosed = false
    library.delegate = self
    library.contentMinSize = NSSize(width: 670, height: 410)
    let filter = LibraryFilter()
    filter.profiles = savedProfiles.map { $0.profile }
    filter.activeID = activeProfileId
    let view = WorkflowLibrary(filter: filter,
      open: { [weak self, weak library] profile, action in
        guard let self = self else { return }
        library?.close()
        if self.activeProfileId != profile.id { self.loadProfile(profile) }
        if case .review(let index) = action { self.showReview(at: index) }
      }, delete: { [weak self, weak library] profile in
        guard let self = self, let library = library else { return }
        self.confirmDelete(profile.id, in: library) {
          filter.profiles = self.savedProfiles.map { $0.profile }
          filter.activeID = self.activeProfileId
          filter.selection = nil
        }
      }, dismiss: { [weak library] in library?.close() },
      importFlow: { [weak self, weak library] in library?.close(); self?.onImportFlow() },
      exportFlow: { [weak self] profile in self?.exportFlow(profile) })
    library.contentView = NSHostingView(rootView: view)
    libraryWindow = library
    library.center()
    panel.orderOut(nil)
    NSApp.activate(ignoringOtherApps: true)
    library.makeKeyAndOrderFront(nil)
  }

  func windowWillClose(_ notification: Notification) {
    guard let window = notification.object as? NSWindow, window === libraryWindow else { return }
    libraryWindow = nil
    panel.orderFrontRegardless()
  }
}
