import Cocoa

let WAYMARK_EVENT_TAG: Int64 = 0x574D41524B
let WAYMARK_VERSION = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "dev"

enum AppMode {
  case idle
  case recording
  case replaying
  case paused
  case testing
}

enum ReplayPhase {
  case countdown(Int, CFTimeInterval)
  case move
  case dwell(CFTimeInterval)
  case waitForClipboard(CFTimeInterval, Int)
  case postPause(CFTimeInterval)
  case repGap(CFTimeInterval)
}

final class AppController: NSObject, NSApplicationDelegate, NSWindowDelegate {
  let styles = ["smarter", "learned", "explore", "rigid"]
  let styleLabels = ["Smarter", "Learned", "Explore", "Rigid"]
  // Trails cross other people's windows, so they are the deep versions of Loop's teal.
  let palette: [NSColor] = [Look.deepTeal, Look.hex("#0a7f9c"), Look.hex("#167a63"), Look.hex("#2c6fa6")]
  let colBtn = Look.up
  let colCobalt = Look.teal
  let colAmber = Look.hex("#b5700f")
  let colRed = Look.hex("#e0483a")
  let colMuted = Look.mute

  // WAYMARK_DATA keeps a trial run away from your own recordings.
  private let dataDir = ProcessInfo.processInfo.environment["WAYMARK_DATA"].map { URL(fileURLWithPath: $0, isDirectory: true) }
    ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".waymark")
  var takeURL: URL { dataDir.appendingPathComponent("waymark-take.json") }
  var profileURL: URL { dataDir.appendingPathComponent("waymark-profile.json") }
  var timeSavedURL: URL { dataDir.appendingPathComponent("time-saved.json") }
  var profilesDir: URL { dataDir.appendingPathComponent("profiles", isDirectory: true) }
  lazy var timeSavedStore = TimeSavedStore(fileURL: timeSavedURL)
  let celebration = CelebrationOverlayController()

  var panel: FloatingPanel!
  var overlayWin: NSWindow!
  var overlayView: OverlayView!

  var expandedBox: NSView!
  var miniBox: NSView!
  var miniBtn: CardButton!
  var miniPlayBtn: CardButton!

  var loopWindow: NSPanel!
  var loopView: LoopView!
  var bubble: NSView!
  var lineLabel: NSTextField!
  var mood = ""
  var moodSince: CFTimeInterval = 0
  var loopLine = ""
  var progressTrack: NSView!
  var progressFill: NSView!
  var mailBtn: CardButton!
  var welcomeWindow: FloatingPanel?
  var statusDot: NSView!
  var statusLabel: NSTextField!
  var subLabel: NSTextField!
  var feedLabel: NSTextField!
  var libraryWindow: FloatingPanel?
  var timeSavedWindow: FloatingPanel?
  var timeSavedViewModel: TimeSavedViewModel?
  let welcomeModel = WelcomeModel()
  var libraryBtn: CardButton!
  var areasBtn: CardButton!
  var timeSavedBtn: CardButton!
  var idleControls: [CardButton] = []
  var earsBtn: CardButton!
  var ears: Ears? // only while dictation is on
  var earsNews = false
  var profileBtn: CardButton!
  var saveProfileBtn: CardButton!
  var runBtn: CardButton!
  var stopBtn: CardButton!
  var recBtn: CardButton!
  var repeatField: NSTextField!
  var styleBtn: CardButton!
  var speedBtn: CardButton!
  var linesBtn: CardButton!
  var clearBtn: CardButton!
  var loadBtn: CardButton!
  var testBtn: CardButton!
  var permBtn: CardButton!

  var mode: AppMode = .idle
  var collapsed: Bool = false
  var hasPermission: Bool = false
  var repeatCount: Int = 3
  var styleIdx: Int = 0
  var playbackSpeed = PlaybackSpeed.saved()
  var model: MotionModel = MotionModel.fallback
  var take: DesktopTake? = nil
  var savedProfiles: [(url: URL, profile: SavedProfile)] = []
  var activeProfileId: String? = nil
  var activeProfileName: String = "Unsaved job"
  var areaDraft: DesktopTake?
  var areaProfileId: String?
  var areaEdges: [AreaEdge] = []
  var reviewPins: [ReviewPin] = []
  var areaUndo: [(Int, RecordedClick)] = []
  var areaUndoButton: NSButton!
  var areaReview: FloatingPanel?
  var areaStepPicker: NSPopUpButton!
  var areaStatus: NSTextField!
  var areaViewMode: NSSegmentedControl!
  var areaHelp: NSTextField!
  var areaCount: NSTextField!
  var areaMarkButton: NSButton!
  var areaRemoveButton: NSButton!
  var areaPreviousButton: NSButton!
  var areaNextButton: NSButton!
  var areaDoneButton: NSButton!

  var eventTap: CFMachPort? = nil
  var canMonitorInput: Bool {
    CGPreflightListenEventAccess() && (eventTap.map { CFMachPortIsValid($0) && CGEvent.tapIsEnabled(tap: $0) } ?? false)
  }
  var globalKeyMonitor: Any? = nil
  var recordingMouseMonitor: Any?
  var lastMouseEvents: [CGEventType: CGEventTimestamp] = [:]
  var runTimer: Timer? = nil
  private var permTimer: Timer? = nil
  var pasteboardTimer: Timer? = nil
  var lastDrawTime: CFTimeInterval = 0
  var lastPostedPt: CGPoint = .zero
  var lastPostedTime: CFTimeInterval = 0
  var replayStartedAt: CFTimeInterval = 0

  // Recording buffers
  var recPoints: [TracePoint] = []
  var recClicks: [RecordedClick] = []
  var recStart: CFTimeInterval = 0
  var recAppName: String = "macOS"
  var lastPasteboardChangeCount: Int = 0
  var lastCmdCopyTime: CFTimeInterval = 0
  var lastKeyRecordTime: CFTimeInterval = 0
  var pendingDragStartIdx: Int? = nil
  var didCopyInCurrentRep: Bool = false
  var clipboardBaseline: Int?

  // Non-blocking replay state machine
  var replaySteps: [RecordedClick] = []
  var currentRep: Int = 1
  var stepIdx: Int = 0
  var phase: ReplayPhase = .move
  var segPoints: [CGPoint] = []
  var segDurations: [Double] = []
  var segFrameIdx: Int = 0
  var segStartPt: CGPoint = .zero
  var segTargetPt: CGPoint = .zero
  var segTargetElement: AXUIElement?
  var segDragEndPt: CGPoint? = nil
  var segAccum: Double = 0
  var lastTick: CFTimeInterval = 0
  var activeRunColor: NSColor = .systemBlue
  var runCounter: Int = 0
  var lastHotkeyTime: CFTimeInterval = 0

  // Time Saved replay session tracking
  var sessionWorkSeconds: Double = 0
  var sessionHumanSeconds: Double = 0
  var sessionReps: Int = 0
  var sessionSteps: Int = 0
  var pendingRepWorkSeconds: Double = 0
  var pendingRepHumanSeconds: Double = 0
  var pendingRepSteps: Int = 0
  var replayProfileName: String = "Unsaved"
  var replayProfileId: String?

  func applicationDidFinishLaunching(_ notification: Notification) {
    NSApp.setActivationPolicy(.accessory)
    try? FileManager.default.createDirectory(at: dataDir, withIntermediateDirectories: true)
    loadSavedFiles()
    setupOverlay()
    setupPanel()
    refreshPermissionAndTap(prompt: false)
    timeSavedStore.deliverPostcards()
    updateUI()
    if !UserDefaults.standard.bool(forKey: "waymark.metLoop") { showWelcome() }
    if UserDefaults.standard.bool(forKey: Ears.onKey) { startEars() }

    // Periodically check Accessibility status and animate fading ripples
    permTimer = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
      guard let self = self else { return }
      let prev = self.hasPermission
      let couldMonitor = self.canMonitorInput
      self.refreshPermissionAndTap(prompt: false)
      if prev != self.hasPermission || couldMonitor != self.canMonitorInput {
        self.updateUI()
        self.welcomeModel.refresh(self)
      }
      if self.hasPermission { self.ears?.arm() }
      self.dayDream()
      if !self.overlayView.ripples.isEmpty {
        let now = CACurrentMediaTime()
        self.overlayView.ripples.removeAll { now - $0.born > 0.55 }
        self.overlayView.needsDisplay = true
      }
    }
  }

  private func loadSavedFiles() {
    try? FileManager.default.createDirectory(at: profilesDir, withIntermediateDirectories: true)
    if let data = try? Data(contentsOf: profileURL),
       let recipe = try? JSONDecoder().decode(RecipeFile.self, from: data),
       let mm = recipe.motionModel {
      model = mm
    }
    if let data = try? Data(contentsOf: takeURL),
       let loaded = try? JSONDecoder().decode(DesktopTake.self, from: data),
       !loaded.clicks.isEmpty {
      take = loaded
    }
    if let savedStyle = UserDefaults.standard.string(forKey: "waymark.style"),
       let idx = styles.firstIndex(of: savedStyle) {
      styleIdx = idx
    }
    reloadSavedProfiles()
    if let lastId = UserDefaults.standard.string(forKey: "waymark.activeProfileId"),
       let found = savedProfiles.first(where: { $0.profile.id == lastId }) {
      activeProfileId = found.profile.id
      activeProfileName = found.profile.name
      take = found.profile.take
      model = found.profile.model
    }
  }

  func reloadSavedProfiles() {
    try? FileManager.default.createDirectory(at: profilesDir, withIntermediateDirectories: true)
    let urls = (try? FileManager.default.contentsOfDirectory(at: profilesDir, includingPropertiesForKeys: nil)) ?? []
    var items: [(url: URL, profile: SavedProfile)] = []
    for u in urls where u.pathExtension == "json" {
      if let data = try? Data(contentsOf: u),
         let p = try? JSONDecoder().decode(SavedProfile.self, from: data) {
        items.append((url: u, profile: p))
      }
    }
    items.sort { $0.profile.createdAt > $1.profile.createdAt }
    savedProfiles = items
  }
}
