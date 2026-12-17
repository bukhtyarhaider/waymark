import Foundation

func clamp(_ v: Double, _ lo: Double, _ hi: Double) -> Double {
  return max(lo, min(hi, v))
}

func distCG(_ a: CGPoint, _ b: CGPoint) -> Double {
  return hypot(Double(b.x - a.x), Double(b.y - a.y))
}

func randNormal(_ mean: Double = 0, _ std: Double = 1) -> Double {
  let u1 = Double.random(in: 1e-9...1.0)
  let u2 = Double.random(in: 0.0...1.0)
  let z = sqrt(-2.0 * log(u1)) * cos(2.0 * Double.pi * u2)
  return mean + z * max(std, 1e-6)
}

func cubicBezier(_ p0: Double, _ p1: Double, _ p2: Double, _ p3: Double, _ s: Double) -> Double {
  let inv = 1.0 - s
  return inv * inv * inv * p0 + 3.0 * inv * inv * s * p1 + 3.0 * inv * s * s * p2 + s * s * s * p3
}

func fitModelFromTake(points: [TracePoint], clicks: [RecordedClick], base: MotionModel) -> MotionModel {
  var model = base
  let clickEvents = clicks.filter { $0.isClick }
  guard points.count >= 6, !clickEvents.isEmpty else { return model }
  var speeds: [Double] = []
  var arcs: [Double] = []
  var dwells: [Double] = []
  var prevT = points[0].t

  for c in clickEvents {
    let seg = points.filter { $0.t >= prevT && $0.t <= c.t }
    if seg.count >= 4 {
      var endI = seg.count - 1
      while endI > 1 {
        let dt = max(1.0, seg[endI].t - seg[endI - 1].t)
        let d = hypot(seg[endI].x - seg[endI - 1].x, seg[endI].y - seg[endI - 1].y)
        if (d / dt) * 1000.0 > 65.0 || (c.t - seg[endI - 1].t) > 650.0 { break }
        endI -= 1
      }
      dwells.append(clamp(c.t - seg[endI].t, 25.0, 550.0))
      let core = Array(seg[0...endI])
      if core.count >= 4 {
        let p0 = core[0]
        let p1 = core[core.count - 1]
        let chord = hypot(p1.x - p0.x, p1.y - p0.y)
        let mt = p1.t - p0.t
        if chord >= 24.0 && mt >= 40.0 {
          var len = 0.0
          for k in 1..<core.count {
            len += hypot(core[k].x - core[k - 1].x, core[k].y - core[k - 1].y)
          }
          speeds.append(clamp((len / mt) * 1000.0, 140.0, 3000.0))
          let nx = -(p1.y - p0.y) / chord
          let ny = (p1.x - p0.x) / chord
          var signed = 0.0
          for p in core {
            let perp = (p.x - p0.x) * nx + (p.y - p0.y) * ny
            if abs(perp) > abs(signed) { signed = perp }
          }
          arcs.append(clamp(signed / chord, -0.4, 0.4))
        }
      }
    }
    prevT = c.t
  }

  if !speeds.isEmpty {
    let sorted = speeds.sorted()
    let med = sorted[sorted.count / 2]
    model.medianSpeedPxS = med.rounded()
    let ratio = clamp(680.0 / max(med, 140.0), 0.45, 2.2)
    model.fittsSlopeMs = (base.fittsSlopeMs * 0.4 + 145.0 * ratio * 0.6).rounded()
  }
  if !arcs.isEmpty {
    let mean = arcs.reduce(0.0, +) / Double(arcs.count)
    model.arcMeanRatio = (mean * 1000.0).rounded() / 1000.0
    if arcs.count >= 2 {
      let variance = arcs.reduce(0.0) { $0 + ($1 - mean) * ($1 - mean) } / Double(arcs.count)
      model.arcStdRatio = (clamp(sqrt(variance), 0.045, 0.24) * 1000.0).rounded() / 1000.0
    }
  }
  if !dwells.isEmpty {
    model.preClickDwellMs = (dwells.reduce(0.0, +) / Double(dwells.count)).rounded()
  }
  return model
}
