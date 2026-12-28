import Cocoa

// App-local events only. No global event tap, replay or profile writes.
func check(_ result: Bool, line: Int = #line) {
  if !result {
    print("Window check failed at line", line)
    exit(1)
  }
}
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let controller = AppController()
controller.timeSavedStore = TimeSavedStore(fileURL: FileManager.default.temporaryDirectory.appendingPathComponent("waymark-card-\(UUID().uuidString).json"))
controller.setupOverlay()
controller.setupPanel()
controller.updateUI()
let field = controller.repeatField!
field.selectText(nil)
let editor = field.currentEditor() as! NSTextView
editor.insertText("500", replacementRange: editor.selectedRange())
check(controller.repeatCount == 500)
for invalid in ["501", "0", "-1", "2.5", "abc", "1000"] {
  editor.selectAll(nil)
  editor.insertText(invalid, replacementRange: editor.selectedRange())
  check(field.stringValue == "500" && controller.repeatCount == 500)
}
controller.onRepPlus()
check(field.stringValue == "500")
field.selectText(nil)
let nextEditor = field.currentEditor() as! NSTextView
nextEditor.insertText("425", replacementRange: nextEditor.selectedRange())
check(controller.repeatCount == 425)
nextEditor.selectAll(nil)
nextEditor.deleteBackward(nil)
controller.updateUI()
check(field.stringValue.isEmpty)
controller.onRepPlus()
check(field.stringValue == "426")
controller.onRepMinus()
check(field.stringValue == "425")
controller.onToggleCollapse()
let panel = controller.panel!
let original = panel.frame
check(original.size == controller.miniBox.frame.size)
check(controller.loopWindow.isVisible && controller.loopWindow.frame.width == AppController.miniLoopSize.width)

func event(_ type: NSEvent.EventType, _ point: CGPoint, in window: NSWindow) -> NSEvent {
  NSEvent.mouseEvent(with: type, location: point, modifierFlags: [], timestamp: 1,
                     windowNumber: window.windowNumber, context: nil, eventNumber: 1,
                     clickCount: 1, pressure: 1)!
}
let start = CGPoint(x: 90, y: 20)
app.postEvent(event(.leftMouseUp, start, in: panel), atStart: true)
app.postEvent(event(.leftMouseDragged, CGPoint(x: 40, y: 40), in: panel), atStart: true)
controller.miniBtn.mouseDown(with: event(.leftMouseDown, start, in: panel))
check(controller.collapsed && panel.frame.minX == original.minX - 50)
app.postEvent(event(.leftMouseUp, start, in: panel), atStart: true)
controller.miniBtn.mouseDown(with: event(.leftMouseDown, start, in: panel))
check(!controller.collapsed)

let bounds = controller.overlayView.bounds
let box = CGRect(x: 200, y: 150, width: 140, height: 60)
let area = MarkedArea(visible: box, scale: CGSize(width: 1, height: 1))
let click = RecordedClick(x: 270, y: 180, t: 0, relX: 0, relY: 0, rectW: 0, rectH: 0, markedArea: area)
controller.take = DesktopTake(schema: "test", recordedAt: "", platform: "", appName: "",
                              screenW: bounds.width, screenH: bounds.height, points: [], clicks: [click, click])
controller.showReview(at: 1)
check(!controller.loopWindow.isVisible) // Loop leaves the screen with his card
let control = controller.areaViewMode!
func select(_ mode: Int) {
  control.selectedSegment = mode
  control.sendAction(control.action, to: control.target)
}
check(controller.overlayView.reviewBoxes.count == 1)
check(controller.areaEdges.allSatisfy { $0.isVisible })
let selectedEdge = controller.areaEdges[0]
selectedEdge.sendEvent(event(.leftMouseDown, CGPoint(x: 2, y: 2), in: selectedEdge))
selectedEdge.sendEvent(event(.leftMouseUp, CGPoint(x: 22, y: 2), in: selectedEdge))
check(controller.areaDraft!.clicks[1].markedArea!.selection.rect.width < box.width)
controller.areaUndoButton.performClick(nil)
select(1)
check(controller.overlayWin.ignoresMouseEvents)
check(controller.overlayView.reviewBoxes.count == 2)
print("Overlay, markers, card and editor levels", controller.overlayWin.level.rawValue,
      controller.reviewPins[0].level.rawValue, panel.level.rawValue, controller.areaReview!.level.rawValue)
check(controller.reviewPins.allSatisfy { $0.level < panel.level && $0.isVisible })
check(controller.areaReview!.level > panel.level)
check(controller.areaEdges.count == 4)
let middle = controller.overlayWin.convertPoint(toScreen: controller.overlayView.convert(CGPoint(x: 270, y: 180), to: nil))
check(controller.areaEdges.allSatisfy { $0.isVisible && !$0.frame.contains(middle) })
let edge = controller.areaEdges[0]
edge.sendEvent(event(.leftMouseDown, CGPoint(x: 50, y: 2), in: edge))
edge.sendEvent(event(.leftMouseUp, CGPoint(x: 70, y: 2), in: edge))
check(controller.areaDraft!.clicks[1].markedArea?.selection.rect.minX == 220)
check(controller.areaDraft!.clicks[0].markedArea?.selection.rect == box)
controller.areaUndoButton.performClick(nil)
select(2)
check(!controller.overlayWin.isVisible)
check(controller.areaEdges.allSatisfy { !$0.isVisible })
check(controller.reviewPins.allSatisfy { !$0.isVisible })
controller.areaMarkButton.performClick(nil)
check(!controller.overlayWin.ignoresMouseEvents)
controller.areaMarkButton.performClick(nil)
check(controller.overlayWin.ignoresMouseEvents)
check(controller.areaUndo.isEmpty)
controller.areaDoneButton.performClick(nil)
check(controller.areaDraft == nil && panel.isVisible && controller.loopWindow.isVisible)

// Time Saved badge, silent celebration overlay, and Esc/F8 hotkeys
let tsTmp = FileManager.default.temporaryDirectory.appendingPathComponent("waymark-card-ts-\(UUID().uuidString).json")
defer { try? FileManager.default.removeItem(at: tsTmp) }
controller.timeSavedStore = TimeSavedStore(fileURL: tsTmp)
controller.updateUI()
check(controller.timeSavedBtn.title.contains("Saved 0s"))
let unlocked = controller.timeSavedStore.recordProgress(workSeconds: 40, humanSeconds: 65, runs: 5, steps: 20)
check(unlocked.map { $0.id } == ["first_minute"])
controller.updateUI()
check(controller.timeSavedBtn.title.contains("Saved 1m 5s"))
controller.triggerMilestoneCelebration(Milestone.all[0], forceOverlay: true, silent: true)
check(controller.celebration.isCelebrating)
check(controller.celebration.window?.ignoresMouseEvents == true)
check(controller.celebration.window?.canBecomeKey == false)
controller.celebration.stopAll()
check(!controller.celebration.isCelebrating)

// Mail turns the home button orange, and Loop never catches clicks while he works
check(controller.timeSavedStore.record.unreadPostcards == 1 && controller.mailBtn.title == "Mail · 1")
controller.mode = .replaying
controller.updateUI()
check(controller.loopWindow.ignoresMouseEvents && controller.loopView.pose == .focus)
controller.lastHotkeyTime = 0
controller.handlePlaybackHotkey(keyCode: 100) // F8 -> pause
check(controller.mode == .paused)
controller.lastHotkeyTime = 0
controller.handlePlaybackHotkey(keyCode: 53) // Esc -> stop
check(controller.mode == .idle)
check(!controller.loopWindow.ignoresMouseEvents && controller.loopView.pose == .calm)
print("Compact player, area editor, time saved and celebration passed.")
