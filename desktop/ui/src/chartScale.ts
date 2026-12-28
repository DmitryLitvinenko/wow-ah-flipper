export type ScaleMode = "smart" | "log" | "full";

export interface ChartPoint {
  min: number;
  p10: number;
  p25: number;
  median: number;
}

export interface ChartScaleResult {
  scale: "linear" | "log";
  domain: [number, number | "auto"];
  clipped: boolean;
  clippedMax: number;
  peakValue: number;
}

function percentile(sorted: number[], p: number): number {
  if (!sorted.length) return 0;
  const idx = Math.min(sorted.length - 1, Math.max(0, Math.floor((sorted.length - 1) * p)));
  return sorted[idx];
}

export function computeChartScale(
  points: ChartPoint[],
  mode: ScaleMode,
  myBuy?: number,
  myAh?: number
): ChartScaleResult {
  const mins = points.map((p) => Number(p.min || 0)).filter((v) => v > 0);
  const allVals = points
    .flatMap((p) => [p.min, p.p10, p.p25, p.median])
    .map((v) => Number(v || 0))
    .filter((v) => v > 0);

  if (!mins.length || !allVals.length) {
    return {
      scale: "linear",
      domain: [0, "auto"],
      clipped: false,
      clippedMax: 0,
      peakValue: 0,
    };
  }

  const sortedMins = [...mins].sort((a, b) => a - b);
  const sortedMeds = points
    .map((p) => Number(p.median || p.min || 0))
    .filter((v) => v > 0)
    .sort((a, b) => a - b);

  const rawMin = sortedMins[0];
  const rawMax = Math.max(...allVals);

  if (mode === "full") {
    return {
      scale: "linear",
      domain: [0, "auto"],
      clipped: false,
      clippedMax: rawMax,
      peakValue: rawMax,
    };
  }

  if (mode === "log") {
    const low = Math.max(1, Math.floor(rawMin * 0.85));
    const high = Math.max(low + 10, Math.ceil(rawMax * 1.1));
    return {
      scale: "log",
      domain: [low, high],
      clipped: false,
      clippedMax: high,
      peakValue: rawMax,
    };
  }

  // Smart mode: zoom into working range, clipping extreme one-off spikes
  const p90Min = percentile(sortedMins, 0.9);
  const p85Med = percentile(sortedMeds, 0.85);
  let ceiling = Math.max(p90Min * 1.45, p85Med * 1.25, rawMin * 1.3);

  // Keep user's position reference lines visible if they are reasonably close
  for (const refVal of [myBuy, myAh]) {
    if (refVal && refVal > 0 && refVal <= ceiling * 1.65) {
      ceiling = Math.max(ceiling, refVal * 1.1);
    }
  }

  const floor = Math.max(0, Math.floor(rawMin * 0.85));
  const clipped = rawMax > ceiling * 1.25;
  const finalMax = clipped ? Math.ceil(ceiling) : Math.ceil(rawMax * 1.05);

  return {
    scale: "linear",
    domain: [floor, Math.max(floor + 1, finalMax)],
    clipped,
    clippedMax: finalMax,
    peakValue: rawMax,
  };
}
