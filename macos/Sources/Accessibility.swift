import Cocoa

func checkAccessibility(prompt: Bool) -> Bool {
  let key = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
  let opts = [key: prompt] as CFDictionary
  return AXIsProcessTrustedWithOptions(opts)
}

func openAccessibilitySettings() {
  _ = checkAccessibility(prompt: true)
  if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility") {
    NSWorkspace.shared.open(url)
  }
}

func copyAXString(_ el: AXUIElement, _ attr: String) -> String? {
  var val: CFTypeRef?
  guard AXUIElementCopyAttributeValue(el, attr as CFString, &val) == .success,
        let str = val as? String, !str.isEmpty else {
    return nil
  }
  return str
}

func copyAXRect(_ el: AXUIElement) -> CGRect? {
  var posVal: CFTypeRef?
  var sizeVal: CFTypeRef?
  guard AXUIElementCopyAttributeValue(el, "AXPosition" as CFString, &posVal) == .success,
        AXUIElementCopyAttributeValue(el, "AXSize" as CFString, &sizeVal) == .success,
        let pRaw = posVal, let sRaw = sizeVal,
        CFGetTypeID(pRaw) == AXValueGetTypeID(),
        CFGetTypeID(sRaw) == AXValueGetTypeID() else {
    return nil
  }
  let pAx = unsafeBitCast(pRaw, to: AXValue.self)
  let sAx = unsafeBitCast(sRaw, to: AXValue.self)
  var pt = CGPoint.zero
  var sz = CGSize.zero
  guard AXValueGetValue(pAx, .cgPoint, &pt), AXValueGetValue(sAx, .cgSize, &sz) else {
    return nil
  }
  return CGRect(origin: pt, size: sz)
}

func axElement(at pt: CGPoint) -> AXUIElement? {
  var elem: AXUIElement?
  guard AXUIElementCopyElementAtPosition(AXUIElementCreateSystemWide(), Float(pt.x), Float(pt.y), &elem) == .success else { return nil }
  return elem
}

func axElementAttribute(_ el: AXUIElement, _ attribute: String) -> AXUIElement? {
  var value: CFTypeRef?
  guard AXUIElementCopyAttributeValue(el, attribute as CFString, &value) == .success,
        let raw = value, CFGetTypeID(raw) == AXUIElementGetTypeID() else { return nil }
  return unsafeBitCast(raw, to: AXUIElement.self)
}

func findAXAncestor(of element: AXUIElement, matching: (AXUIElement) -> Bool) -> AXUIElement? {
  var candidate = element
  for _ in 0..<8 {
    if matching(candidate) { return candidate }
    guard let parent = axElementAttribute(candidate, "AXParent"), !CFEqual(candidate, parent) else { break }
    candidate = parent
  }
  return nil
}

func isAXPressable(_ el: AXUIElement) -> Bool {
  var names: CFArray?
  guard AXUIElementCopyActionNames(el, &names) == .success,
        let actions = names as? [String] else { return false }
  return actions.contains(kAXPressAction as String)
}

func isAXTextInput(_ el: AXUIElement) -> Bool {
  let role = copyAXString(el, "AXRole")
  return role == kAXTextFieldRole as String || role == kAXTextAreaRole as String || role == kAXComboBoxRole as String
}

func isAXReplayControl(_ el: AXUIElement) -> Bool {
  isAXTextInput(el) || isAXPressable(el)
}

func inspectElement(at pt: CGPoint) -> (app: String?, role: String?, title: String?, id: String?, rect: CGRect?, area: CGRect?, bundleId: String?) {
  guard let hit = axElement(at: pt) else { return (nil, nil, nil, nil, nil, nil, nil) }
  var area: CGRect?
  let el = findAXAncestor(of: hit) { candidate in
    guard isAXReplayControl(candidate), let rect = copyAXRect(candidate), rect.contains(pt) else { return false }
    area = rect
    return true
  } ?? hit
  var pid: pid_t = 0
  AXUIElementGetPid(el, &pid)
  let appEl = AXUIElementCreateApplication(pid)
  let appName = copyAXString(appEl, "AXTitle")
  let bundleId = NSRunningApplication(processIdentifier: pid)?.bundleIdentifier
  let role = copyAXString(el, "AXRole")
  // Never read AXValue so text-field contents are not captured
  let title = copyAXString(el, "AXTitle") ?? copyAXString(el, "AXDescription") ?? copyAXString(el, "AXPlaceholderValue")
  let identifier = copyAXString(el, "AXIdentifier")
  let rect = area ?? copyAXRect(el)
  return (appName, role, title, identifier, rect, area, bundleId)
}

// A manually drawn box specifies the target, even for canvas content or
// unnamed controls. Only check ownership, never a child element's identity.
func matchesMarkedApp(_ step: RecordedClick, at point: CGPoint) -> Bool {
  guard step.targetBundleId != nil || step.appName?.isEmpty == false else { return true }
  var pid: pid_t = 0
  guard let element = axElement(at: point), AXUIElementGetPid(element, &pid) == .success,
        pid != ProcessInfo.processInfo.processIdentifier else { return false }
  let app = NSRunningApplication(processIdentifier: pid)
  if let expected = step.targetBundleId { return app?.bundleIdentifier == expected }
  return app?.localizedName == step.appName || copyAXString(AXUIElementCreateApplication(pid), "AXTitle") == step.appName
}

func findAXTarget(in step: RecordedClick) -> (element: AXUIElement, rect: CGRect)? {
  guard step.identifier != nil || step.title != nil,
        let appEl = axElementAttribute(AXUIElementCreateSystemWide(), "AXFocusedApplication") else { return nil }
  let hasArea = step.targetArea != nil
  if hasArea {
    var pid: pid_t = 0
    AXUIElementGetPid(appEl, &pid)
    if let bundleId = step.targetBundleId {
      guard NSRunningApplication(processIdentifier: pid)?.bundleIdentifier == bundleId else { return nil }
    } else {
      guard let appName = step.appName, copyAXString(appEl, "AXTitle") == appName else { return nil }
    }
  }
  let menuTarget = step.role == kAXMenuItemRole as String || step.role == kAXMenuBarItemRole as String
  let rootAttribute = menuTarget ? "AXMenuBar" : "AXFocusedWindow"
  let root = hasArea ? (axElementAttribute(appEl, rootAttribute) ?? appEl) : appEl
  let rootUsesWindows = CFEqual(root, appEl)
  var queue: [(AXUIElement, Int)] = [(root, 0)]
  var visited = 0
  var match: (element: AXUIElement, rect: CGRect)?

  while visited < queue.count && visited < 350 {
    let pair = queue[visited]
    let node = pair.0
    let depth = pair.1
    visited += 1

    let idMatch = step.identifier != nil && copyAXString(node, "AXIdentifier") == step.identifier
    let matches = idMatch || ((!hasArea || step.identifier == nil) && step.title != nil &&
      (copyAXString(node, "AXTitle") ?? copyAXString(node, "AXDescription") ?? copyAXString(node, "AXPlaceholderValue")) == step.title &&
      (step.role == nil || copyAXString(node, "AXRole") == step.role))
    if matches, (!hasArea || isAXReplayControl(node)), let r = copyAXRect(node), r.width > 4, r.height > 4 {
      if !hasArea { return (node, r) }
      if let match = match, !CFEqual(match.element, node) { return nil }
      match = (node, r)
    }

    if depth >= 9 { continue }
    let attr = depth == 0 && rootUsesWindows ? "AXWindows" : "AXChildren"
    var childRef: CFTypeRef?
    if AXUIElementCopyAttributeValue(node, attr as CFString, &childRef) == .success,
       let arr = childRef as? [AnyObject] {
      for item in arr {
        if CFGetTypeID(item) == AXUIElementGetTypeID() {
          queue.append((unsafeBitCast(item, to: AXUIElement.self), depth + 1))
        }
      }
    }
  }
  return visited == queue.count ? match : nil
}
