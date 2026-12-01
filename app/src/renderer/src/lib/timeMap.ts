// Piecewise-linear mapping between audio time (seconds) and score ticks, built from the
// backend's beat grid (same mapping the backend used to place notes).
export class TimeMap {
  constructor(private times: number[], private ticks: number[]) {}

  static empty(): TimeMap {
    return new TimeMap([0, 0.5], [0, 960])
  }

  tickAt(t: number): number {
    return interp(t, this.times, this.ticks)
  }

  timeAt(tick: number): number {
    return interp(tick, this.ticks, this.times)
  }
}

function interp(x: number, xs: number[], ys: number[]): number {
  const n = xs.length
  if (n < 2) return ys[0] ?? 0
  if (x <= xs[0]) return ys[0] + ((x - xs[0]) * (ys[1] - ys[0])) / (xs[1] - xs[0])
  if (x >= xs[n - 1]) return ys[n - 1] + ((x - xs[n - 1]) * (ys[n - 1] - ys[n - 2])) / (xs[n - 1] - xs[n - 2])
  let lo = 0
  let hi = n - 1
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (xs[mid] <= x) lo = mid
    else hi = mid
  }
  return ys[lo] + ((x - xs[lo]) * (ys[hi] - ys[lo])) / (xs[hi] - xs[lo])
}
