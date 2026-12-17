import Foundation

let fixture = URL(fileURLWithPath: "tests/fixtures/mac-flow.json")
let flow = try FlowFile.decode(Data(contentsOf: fixture))
precondition(flow.name == "Sample flow")
precondition(flow.take.clicks.count == 4)
precondition(flow.take.clicks[0].markedArea?.selection.width == 40)
precondition(flow.take.clicks[2].clipText == "sample only")
precondition(flow.take.clicks[3].dragEndX == 300)
let encoded = try JSONEncoder().encode(flow)
let restored = try FlowFile.decode(encoded)
precondition(restored.take.clicks.count == flow.take.clicks.count)
precondition(restored.model.medianSpeedPxS == flow.model.medianSpeedPxS)
let profile = SavedProfile(id: "source-id", name: "Legacy profile", createdAt: "fixture", take: flow.take, model: flow.model)
let legacyProfile = try FlowFile.decode(JSONEncoder().encode(profile))
precondition(legacyProfile.name == "Legacy profile")
let legacyTake = try FlowFile.decode(JSONEncoder().encode(flow.take))
precondition(legacyTake.take.clicks.count == 4)
func rejects(_ data: Data) {
  do { _ = try FlowFile.decode(data); preconditionFailure("Invalid flow accepted") } catch { }
}
rejects(Data("{}".utf8))
rejects(try Data(contentsOf: URL(fileURLWithPath: "tests/fixtures/windows-flow.json")))
var object = try JSONSerialization.jsonObject(with: encoded) as! [String: Any]
object["version"] = 999
rejects(try JSONSerialization.data(withJSONObject: object))
object["version"] = 1
var take = object["take"] as! [String: Any]
var steps = take["clicks"] as! [[String: Any]]
steps[0]["markedArea"] = ["selection": ["x": 0, "y": 0, "width": -10, "height": 40]]
take["clicks"] = steps
object["take"] = take
rejects(try JSONSerialization.data(withJSONObject: object))
print("Flow import/export checks passed.")
