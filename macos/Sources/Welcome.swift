import SwiftUI

final class WelcomeModel: ObservableObject {
  @Published var hasKeys = false
  func refresh(_ app: AppController) { hasKeys = app.hasPermission && app.canMonitorInput }
}

/// The first meeting: who Loop is, and the three things he needs.
struct WelcomeView: View {
  @ObservedObject var model: WelcomeModel
  let onKeys: () -> Void
  let onStart: () -> Void
  private let story = FamilyStory.shared

  var body: some View {
    HStack(spacing: 0) {
      VStack(spacing: 10) {
        Spacer()
        Image(nsImage: Look.image("loop/calm")).resizable().scaledToFit().frame(width: 250, height: 250)
        Spacer()
        HStack(spacing: -9) {
          ForEach(story.crew.prefix(7)) { Image(nsImage: Look.image("crew/\($0.id)")).resizable().scaledToFit().frame(width: 38, height: 38) }
        }.accessibilityHidden(true)
        Text("The others, back at Zoop & Co.").font(Look.font(11.5).ui).foregroundColor(Look.mute.ui)
      }.padding(.bottom, 20).frame(width: 268)
      VStack(alignment: .leading, spacing: 11) {
        Text("Hi, I'm Loop.").font(Look.dots(34).ui).foregroundColor(Look.teal.ui)
        ForEach(story.loop.story, id: \.self) {
          Text($0).lineSpacing(2).foregroundColor(Look.hex("#c3d0d0").ui).fixedSize(horizontal: false, vertical: true)
        }
        VStack(alignment: .leading, spacing: 11) {
          step("Give me the keys", model.hasKeys ? "Got them. Thank you." : "macOS asks you to allow Accessibility and Input Monitoring. Without them I can't move the mouse.")
          if !model.hasKeys { Button("Open settings", action: onKeys).buttonStyle(PillButton(fill: Look.up)) }
          step("Show me once", "Press Record, do the job the way you always do, press Done.")
          step("Go do something better", "Press Start. I repeat it, count the time you got back, and stop the moment you touch the mouse.")
        }.padding(14).frame(maxWidth: .infinity, alignment: .leading).tile()
        HStack {
          Text("Everything stays on this Mac.").font(Look.font(11.5).ui).foregroundColor(Look.mute.ui)
          Spacer()
          Button("Let's work", action: onStart).buttonStyle(PillButton(fill: Look.teal, ink: Look.ink)).keyboardShortcut(.defaultAction)
        }
      }.padding(.vertical, 22).padding(.trailing, 24)
    }
    .frame(width: 700)
    .fixedSize(horizontal: false, vertical: true)
    .background(DeskMat())
    .foregroundColor(Look.text.ui)
    .font(Look.font(13).ui)
    .preferredColorScheme(.dark)
  }

  private func step(_ title: String, _ text: String) -> some View {
    VStack(alignment: .leading, spacing: 2) {
      Text(title).font(Look.font(13, .semibold).ui)
      Text(text).font(Look.font(12).ui).foregroundColor(Look.mute.ui).fixedSize(horizontal: false, vertical: true)
    }
  }
}

extension AppController {
  @objc func showWelcome() {
    guard mode == .idle, welcomeWindow == nil else { return }
    welcomeModel.refresh(self)
    let win = FloatingPanel(contentRect: .zero, styleMask: [.titled, .closable], backing: .buffered, defer: false)
    win.title = "Meet Loop"
    win.appearance = NSAppearance(named: .darkAqua)
    win.level = panel.level
    win.hidesOnDeactivate = false
    win.isReleasedWhenClosed = false
    win.delegate = self
    let host = NSHostingView(rootView: WelcomeView(model: welcomeModel, onKeys: { [weak self] in self?.onOpenSettings() },
                                                   onStart: { [weak win] in win?.close() }))
    win.contentView = host
    win.setContentSize(host.fittingSize)
    welcomeWindow = win
    win.center()
    NSApp.activate(ignoringOtherApps: true)
    win.makeKeyAndOrderFront(nil)
  }
}
