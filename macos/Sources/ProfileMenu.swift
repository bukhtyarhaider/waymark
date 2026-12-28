import Cocoa

extension AppController {
  @objc func onOpenProfileMenu() {
    guard mode == .idle else { return }
    reloadSavedProfiles()
    let menu = NSMenu(title: "Jobs")
    menu.autoenablesItems = false
    if savedProfiles.isEmpty {
      let emptyItem = NSMenuItem(title: "No saved jobs yet", action: nil, keyEquivalent: "")
      emptyItem.isEnabled = false
      menu.addItem(emptyItem)
    } else {
      for (idx, item) in savedProfiles.enumerated() {
        let p = item.profile
        let stepsCount = p.take.clicks.count
        let clipCount = p.take.clicks.filter { !$0.isClick }.count
        let suffix = clipCount > 0 ? "\(stepsCount) steps, \(clipCount) clip" : "\(stepsCount) steps"
        let mi = NSMenuItem(title: "\(p.name) (\(suffix))", action: #selector(onSelectProfileItem(_:)), keyEquivalent: "")
        mi.target = self
        mi.tag = idx
        if p.id == activeProfileId {
          mi.state = .on
        }
        menu.addItem(mi)
      }
    }
    menu.addItem(NSMenuItem.separator())
    let editAreas = NSMenuItem(title: "Review Click Areas…", action: #selector(onReviewClickAreas), keyEquivalent: "")
    editAreas.target = self
    editAreas.isEnabled = take?.clicks.contains(where: { $0.canMarkArea }) == true
    menu.addItem(editAreas)
    if take != nil && !editAreas.isEnabled {
      let noClicks = NSMenuItem(title: "This take has no recorded clicks to review", action: nil, keyEquivalent: "")
      noClicks.isEnabled = false
      menu.addItem(noClicks)
    }
    let saveAs = NSMenuItem(title: "Save Current As…", action: #selector(onSaveProfilePrompt), keyEquivalent: "")
    saveAs.target = self
    saveAs.isEnabled = take?.hasRecordedInput == true
    menu.addItem(saveAs)

    if activeProfileId != nil {
      let del = NSMenuItem(title: "Delete '\(activeProfileName)'", action: #selector(onDeleteActiveProfile), keyEquivalent: "")
      del.target = self
      menu.addItem(del)
    }

    menu.addItem(NSMenuItem.separator())
    let importFlow = NSMenuItem(title: "Import job…", action: #selector(onImportFlow), keyEquivalent: "")
    importFlow.target = self
    menu.addItem(importFlow)
    let exportFlow = NSMenuItem(title: "Export job…", action: #selector(onExportFlow), keyEquivalent: "")
    exportFlow.target = self
    exportFlow.isEnabled = take?.hasRecordedInput == true
    menu.addItem(exportFlow)
    let timeSaved = NSMenuItem(title: "Time sheet…", action: #selector(onOpenTimeSaved), keyEquivalent: "")
    timeSaved.target = self
    menu.addItem(timeSaved)
    let wall = NSMenuItem(title: "Family wall…", action: #selector(onOpenFamilyWall), keyEquivalent: "")
    wall.target = self
    menu.addItem(wall)
    let about = NSMenuItem(title: "About Loop and Waymark…", action: #selector(onAbout), keyEquivalent: "")
    about.target = self
    menu.addItem(about)

    let loc = NSPoint(x: 0, y: profileBtn.bounds.height + 4)
    menu.popUp(positioning: nil, at: loc, in: profileBtn)
  }

  @objc private func onSelectProfileItem(_ sender: NSMenuItem) {
    let idx = sender.tag
    guard idx >= 0 && idx < savedProfiles.count else { return }
    loadProfile(savedProfiles[idx].profile)
  }

  func loadProfile(_ p: SavedProfile) {
    take = p.take
    model = p.model
    activeProfileId = p.id
    activeProfileName = p.name
    UserDefaults.standard.set(p.id, forKey: "waymark.activeProfileId")
    do { try writeSavedJSON(p.take, to: takeURL) }
    catch { updateUI(customSub: "Loaded, but I could not update the recent take."); return }
    updateUI(customSub: nil)
  }

  @objc func onSaveProfilePrompt() {
    guard mode == .idle, take?.hasRecordedInput == true else { return }
    promptSaveProfile(defaultName: activeProfileId != nil ? activeProfileName : nil)
  }

  func promptSaveProfile(defaultName: String?) {
    guard let currentTake = take else { return }
    NSApp.activate(ignoringOtherApps: true)
    let alert = NSAlert()
    alert.messageText = "What do we call this job?"
    alert.informativeText = "I keep it under this name. After saving you can check where I may click."
    alert.addButton(withTitle: "Save")
    alert.addButton(withTitle: "Skip")

    let input = NSTextField(frame: NSRect(x: 0, y: 0, width: 260, height: 24))
    input.placeholderString = "e.g. Copy Invoice to Sheet"
    input.stringValue = defaultName ?? "Job \(savedProfiles.count + 1)"
    alert.accessoryView = input
    alert.window.initialFirstResponder = input

    if alert.runModal() == .alertFirstButtonReturn {
      let rawName = input.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
      let finalName = rawName.isEmpty ? "Job \(savedProfiles.count + 1)" : rawName
      let id = UUID().uuidString.lowercased()
      let profile = SavedProfile(
        id: id,
        name: finalName,
        createdAt: ISO8601DateFormatter().string(from: Date()),
        take: currentTake,
        model: model
      )
      let fileURL = profilesDir.appendingPathComponent("\(id).json")
      do {
        try FileManager.default.createDirectory(at: profilesDir, withIntermediateDirectories: true)
        try writeSavedJSON(profile, to: fileURL)
      } catch {
        updateUI(customSub: "I could not save it. The recording is still loaded.")
        return
      }
      reloadSavedProfiles()
      activeProfileId = id
      activeProfileName = finalName
      UserDefaults.standard.set(id, forKey: "waymark.activeProfileId")
      updateUI(customSub: "Saved as '\(finalName)'.")
      onReviewClickAreas()
    }
  }

  @objc private func onDeleteActiveProfile() {
    if let id = activeProfileId { confirmDelete(id, in: panel) {} }
  }

  func confirmDelete(_ id: String, in window: NSWindow, refresh: @escaping () -> Void) {
    guard let found = savedProfiles.first(where: { $0.profile.id == id }) else { return }
    let confirm = NSAlert()
    confirm.messageText = "Move “" + found.profile.name + "” to Trash?"
    confirm.informativeText = id == activeProfileId ?
      "The recording stays loaded, unsaved." :
      "The loaded job stays. You can put this one back from the Trash."
    confirm.addButton(withTitle: "Cancel")
    confirm.addButton(withTitle: "Move to Trash").hasDestructiveAction = true
    confirm.beginSheetModal(for: window) { [weak self] response in
      guard let self = self, response == .alertSecondButtonReturn else { return }
      do {
        let profile = try JSONDecoder().decode(SavedProfile.self, from: Data(contentsOf: found.url))
        guard profile.id == id else { throw CocoaError(.fileReadCorruptFile) }
        try FileManager.default.trashItem(at: found.url, resultingItemURL: nil)
      } catch {
        let alert = NSAlert()
        alert.messageText = "Could not move this job to the Trash."
        alert.informativeText = error.localizedDescription
        alert.beginSheetModal(for: window)
        return
      }
      self.reloadSavedProfiles()
      if self.activeProfileId == id {
        self.activeProfileId = nil
        self.activeProfileName = "Unsaved job"
        UserDefaults.standard.removeObject(forKey: "waymark.activeProfileId")
      }
      self.updateUI(customSub: "It's in the Trash.")
      refresh()
    }
  }

  @objc func onLoadFile() {
    guard mode == .idle else { return }
    NSApp.activate(ignoringOtherApps: true)
    let dlg = NSOpenPanel()
    dlg.title = "Open Waymark take or recipe JSON"
    dlg.canChooseFiles = true
    dlg.canChooseDirectories = false
    dlg.allowsMultipleSelection = false
    if dlg.runModal() == .OK, let url = dlg.url, let data = try? Data(contentsOf: url) {
      if let loaded = try? JSONDecoder().decode(DesktopTake.self, from: data), !loaded.clicks.isEmpty {
        take = loaded
        activeProfileId = nil
        activeProfileName = "Unsaved job"
        UserDefaults.standard.removeObject(forKey: "waymark.activeProfileId")
        if !loaded.points.isEmpty {
          model = fitModelFromTake(points: loaded.points, clicks: loaded.clicks, base: model)
        }
        updateUI(customSub: "Loaded \(loaded.clicks.count) clicks from \(url.lastPathComponent)")
        return
      }
      if let recipe = try? JSONDecoder().decode(RecipeFile.self, from: data), let mm = recipe.motionModel {
        model = mm
        try? data.write(to: profileURL)
        updateUI(customSub: "Motion profile updated from \(url.lastPathComponent)")
        return
      }
      updateUI(customSub: "File was not a Waymark take or recipe JSON")
    }
  }
}
