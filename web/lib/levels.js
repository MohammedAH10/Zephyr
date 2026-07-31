"use client";

/* Per-frame audio analysis: envelope (word stress) + frequency bands. */

export const Levels = {
  rms: 0,
  bass: 0,
  mid: 0,
  treble: 0,
  centroid: 0,
  env: 0,
};

const BINS = {
  bass: [1, 6], // ~43-260 Hz
  mid: [7, 46], // ~300-2000 Hz
  treble: [47, 170], // ~2000-7400 Hz
};

function bandEnergy(freq, a, b) {
  let sum = 0;
  for (let i = a; i <= b; i++) sum += freq[i];
  return sum / ((b - a + 1) * 255);
}

export function analyze(analyser, levels) {
  const freq = new Uint8Array(analyser.frequencyBinCount);
  const time = new Uint8Array(analyser.fftSize);
  analyser.getByteFrequencyData(freq);
  analyser.getByteTimeDomainData(time);

  let sum = 0;
  for (let i = 0; i < time.length; i++) {
    const v = (time[i] - 128) / 128;
    sum += v * v;
  }
  const rms = Math.sqrt(sum / time.length);

  const bass = bandEnergy(freq, BINS.bass[0], BINS.bass[1]);
  const mid = bandEnergy(freq, BINS.mid[0], BINS.mid[1]);
  const treble = bandEnergy(freq, BINS.treble[0], BINS.treble[1]);

  let weighted = 0;
  let weightSum = 0;
  for (let i = BINS.bass[0]; i <= BINS.treble[1]; i++) {
    weighted += i * freq[i];
    weightSum += freq[i];
  }
  const centroid = weightSum > 0 ? weighted / weightSum / BINS.treble[1] : 0.5;

  const total = Math.min(1, rms * 3.2 + mid * 1.2 + bass * 0.9);
  levels.rms = rms;
  levels.bass = bass;
  levels.mid = mid;
  levels.treble = treble;
  levels.centroid = centroid;
  levels.env += (total - levels.env) * (total > levels.env ? 0.38 : 0.055);
}
