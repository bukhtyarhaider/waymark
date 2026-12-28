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
    library.title = "Jobs Loop knows"
    library.appearance = NSAppearance(named: .darkAqua)
    library.level = panel.level
    library.hidesOnDeactivate = false
    library.isReleasedWhenClosed = false
    library.delegate = self
    library.contentMinSize = NSSize(width: 670, height: 410)
    let filter = LibraryFilter()
    filter.profiles = savedProfiles.map { $0.profile }
    filter.activeID = activeProfileId
    filter.stats = timeSavedStore.record.jobs
    let view = WorkflowLibrary(filter: filter,
      open: { [weak self, weak library] profile, action in
        guard let self = self else { return }
        library?.close()
        if self.activeProfileId != profile.id { self.loadProfile(profile) }
        if case .review(let index) = action { self.showReview(at: index) }
      }, rename: { [weak self, weak library] profile in
        guard let self = self, let library = library else { return }
        self.promptRenameProfile(profile, in: library) {
          filter.profiles = self.savedProfiles.map { $0.profile }
          filter.activeID = self.activeProfileId
        }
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

  func promptRenameProfile(_ profile: SavedProfile, in window: NSWindow, refresh: @escaping () -> Void) {
    guard let found = savedProfiles.first(where: { $0.profile.id == profile.id }) else { return }
    let alert = NSAlert()
    alert.messageText = "Rename job"
    alert.informativeText = "Enter a new name for “\(profile.name)”."
    alert.addButton(withTitle: "Rename")
    alert.addButton(withTitle: "Cancel")
    let input = NSTextField(frame: NSRect(x: 0, y: 0, width: 260, height: 24))
    input.stringValue = profile.name
    alert.accessoryView = input
    alert.window.initialFirstResponder = input
    alert.beginSheetModal(for: window) { [weak self] response in
      guard let self = self, response == .alertFirstButtonReturn else { return }
      let updatedName = input.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
      guard !updatedName.isEmpty, updatedName != profile.name else { return }
      do {
        var updated = try JSONDecoder().decode(SavedProfile.self, from: Data(contentsOf: found.url))
        updated.name = String(updatedName.prefix(200))
        try self.writeSavedJSON(updated, to: found.url)
        self.reloadSavedProfiles()
        if self.activeProfileId == profile.id {
          self.activeProfileName = updated.name
          self.updateUI(customSub: "It's called '\(updated.name)' now.")
        }
        refresh()
      } catch {
        let err = NSAlert()
        err.messageText = "Could not rename this job."
        err.informativeText = error.localizedDescription
        err.beginSheetModal(for: window)
      }
    }
  }

  @objc func onOpenTimeSaved() { openTimeSheet(wall: false) }
  @objc func onOpenFamilyWall() { openTimeSheet(wall: true) }

  func openTimeSheet(wall: Bool) {
    guard mode == .idle, areaDraft == nil else { return }
    reloadSavedProfiles()
    let names = Dictionary(savedProfiles.map { ($0.profile.id, $0.profile.name) }, uniquingKeysWith: { first, _ in first })
    if let existing = timeSavedWindow {
      timeSavedViewModel?.jobNames = names
      timeSavedViewModel?.showsWall = wall
      timeSavedViewModel?.refresh(from: timeSavedStore, currentTake: take, repeatCount: repeatCount)
      NSApp.activate(ignoringOtherApps: true)
      existing.makeKeyAndOrderFront(nil)
      return
    }
    let vm = TimeSavedViewModel()
    vm.jobNames = names
    vm.showsWall = wall
    vm.refresh(from: timeSavedStore, currentTake: take, repeatCount: repeatCount)
    timeSavedViewModel = vm
    let win = FloatingPanel(
      contentRect: NSRect(x: 0, y: 0, width: 700, height: 676),
      styleMask: [.titled, .closable],
      backing: .buffered,
      defer: false
    )
    win.title = "Loop's desk"
    win.appearance = NSAppearance(named: .darkAqua)
    win.level = panel.level
    win.hidesOnDeactivate = false
    win.isReleasedWhenClosed = false
    win.delegate = self

    let view = TimeSavedView(
      model: vm,
      onToggleVoice: { [weak self] enabled in
        self?.timeSavedStore.setCelebrationVoice(enabled)
      },
      onToggleOverlay: { [weak self] enabled in
        self?.timeSavedStore.setCelebrationOverlay(enabled)
      },
      onCelebrate: { [weak self] milestone in
        self?.triggerMilestoneCelebration(milestone, forceOverlay: true)
      },
      onReset: { [weak self, weak win] in
        guard let self = self, let win = win else { return }
        let confirm = NSAlert()
        confirm.messageText = "Start the time sheet over?"
        confirm.informativeText = "This clears the saved time, shifts, milestones and postcards on this Mac. Your jobs stay."
        confirm.addButton(withTitle: "Cancel")
        confirm.addButton(withTitle: "Reset").hasDestructiveAction = true
        confirm.beginSheetModal(for: win) { response in
          guard response == .alertSecondButtonReturn else { return }
          self.timeSavedStore.reset()
          vm.refresh(from: self.timeSavedStore, currentTake: self.take, repeatCount: self.repeatCount)
          self.updateUI(customSub: "A clean time sheet.")
        }
      },
      onDismiss: { [weak win] in win?.close() },
      onRead: { [weak self] id in
        guard let self = self else { return }
        self.timeSavedStore.markPostcardRead(id)
        vm.refresh(from: self.timeSavedStore, currentTake: self.take, repeatCount: self.repeatCount)
        self.updateUI()
      }
    )
    win.contentView = NSHostingView(rootView: view)
    timeSavedWindow = win
    win.center()
    NSApp.activate(ignoringOtherApps: true)
    win.makeKeyAndOrderFront(nil)
  }

  func windowWillClose(_ notification: Notification) {
    guard let window = notification.object as? NSWindow else { return }
    if window === libraryWindow {
      libraryWindow = nil
      panel.orderFrontRegardless()
    } else if window === timeSavedWindow {
      timeSavedWindow = nil
      timeSavedViewModel = nil
    } else if window === welcomeWindow {
      welcomeWindow = nil
      UserDefaults.standard.set(true, forKey: "waymark.metLoop")
    }
  }
}
