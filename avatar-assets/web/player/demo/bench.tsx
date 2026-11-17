import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import { Vector2 } from "three";

/**
 * Phone fps test for Gate P1 ("30 fps on a low-end phone"): open the demo with ?bench. Each LOD
 * plays the idle loop with blinks and changing visemes (the load of a talking avatar), settles for
 * WARM_S, then frame times are taken for MEASURE_S. The result lists fps, the median frame and the
 * slowest 5% of frames, the triangles drawn, the GPU and the pixel ratio.
 */
export const BENCH = new URLSearchParams(location.search).has("bench");
export const BENCH_ORDER = [2, 1, 0];
const WARM_S = 3;
const MEASURE_S = 20;

export interface Sample {
  times: number[];
  triangles: number;
}

/** Records frame times while `sample.current` is set. */
export function FrameRecorder({ sample, device }: { sample: React.RefObject<Sample | null>; device: (text: string) => void }) {
  const gl = useThree((s) => s.gl);
  useEffect(() => {
    const context = gl.getContext();
    const debug = context.getExtension("WEBGL_debug_renderer_info");
    const gpu = debug ? context.getParameter(debug.UNMASKED_RENDERER_WEBGL) : context.getParameter(context.RENDERER);
    const size = gl.getDrawingBufferSize(new Vector2());
    device(`GPU ${gpu}; pixel ratio ${gl.getPixelRatio()}; canvas ${size.x}x${size.y} px; ${navigator.userAgent}`);
  }, [gl, device]);
  useFrame((_, delta) => {
    const s = sample.current;
    if (!s) return;
    s.times.push(delta);
    s.triangles = Math.max(s.triangles, gl.info.render.triangles);
  });
  return null;
}

/** Runs one LOD's measurement after it has loaded; calls `done` with a result line. */
export function useBenchStep(sample: React.RefObject<Sample | null>) {
  const timers = useRef<number[]>([]);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  return (lod: number, done: (line: string) => void) => {
    timers.current.push(window.setTimeout(() => {
      sample.current = { times: [], triangles: 0 };
      timers.current.push(window.setTimeout(() => {
        const s = sample.current!;
        sample.current = null;
        done(describe(lod, s));
      }, MEASURE_S * 1000));
    }, WARM_S * 1000));
  };
}

export function describe(lod: number, s: Sample): string {
  const ms = s.times.map((t) => t * 1000).sort((a, b) => a - b);
  if (!ms.length) return `LOD${lod}: no frames`;
  const total = ms.reduce((a, b) => a + b, 0);
  const at = (q: number) => ms[Math.min(ms.length - 1, Math.floor(q * ms.length))];
  return `LOD${lod}: ${Math.round((ms.length * 1000) / total)} fps, median frame ${at(0.5).toFixed(1)} ms, `
    + `slowest 5% ${at(0.95).toFixed(1)} ms, ${s.triangles.toLocaleString()} triangles drawn`;
}
