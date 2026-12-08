// Monoline icons for the card captions, paths from Lucide (ISC licence), the set the Figma icons follow.
const PATHS = {
  book: ["M12 7v14", "M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"],
  mic: ["M12 19v3", "M19 10v2a7 7 0 0 1-14 0v-2", "M12 2a3 3 0 0 1 3 3v7a3 3 0 0 1-6 0V5a3 3 0 0 1 3-3z"],
  video: ["m16 13 5.2 3.5a.5.5 0 0 0 .8-.4V7.9a.5.5 0 0 0-.8-.4L16 10.5", "M4 6h10a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2z"],
  user: ["M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2", "M12 3a4 4 0 1 1 0 8 4 4 0 0 1 0-8z"],
  code: ["M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z", "M14 2v4a2 2 0 0 0 2 2h4", "m10 13-2 2 2 2", "m14 17 2-2-2-2"],
  persona: ["M12 3a5 5 0 1 1 0 10 5 5 0 0 1 0-10z", "M20 21a8 8 0 0 0-16 0"],
  captions: ["M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z", "M7 15h4M15 15h2M7 11h2M13 11h4"],
  home: ["M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8", "M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"],
  key: ["m15.5 7.5 2.3 2.3a1 1 0 0 0 1.4 0l2.1-2.1a1 1 0 0 0 0-1.4L19 4", "m21 2-9.6 9.6", "M7.5 10a5.5 5.5 0 1 1 0 11 5.5 5.5 0 0 1 0-11z"],
  logout: ["m16 17 5-5-5-5", "M21 12H9", "M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"],
  up: ["m5 12 7-7 7 7", "M12 19V5"],
  plus: ["M5 12h14", "M12 5v14"],
  check: ["M20 6 9 17l-5-5"],
  lock: ["M5 11h14a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z", "M7 11V7a5 5 0 0 1 10 0v4"],
  play: ["M6 3v18l15-9z"],
  pause: ["M14 4h4v16h-4z", "M6 4h4v16H6z"],
  more: ["M5 11a1 1 0 1 1 0 2 1 1 0 0 1 0-2z", "M12 11a1 1 0 1 1 0 2 1 1 0 0 1 0-2z", "M19 11a1 1 0 1 1 0 2 1 1 0 0 1 0-2z"],
  card: ["M4 5h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z", "M2 10h20"],
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 22 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {PATHS[name].map((d) => <path key={d} d={d} />)}
    </svg>
  );
}

// Remwa Avatars logo v5 (Aaron, 2026-11-24): "the speaking R", a solid R whose bowl's edge is a side
// profile, the eye a cut-out. Same path as tools/design/make_logo.py, which writes the files and favicon.
const MARK =
  "M12 56V12.5C12 10 14 8 16.5 8H36C44.6 8 49.6 12.6 49.6 19.2V22.4L53.6 27.6C54.2 28.4 53.8 29.4 52.8 29.5L49.8 29.8" +
  "C50.6 30.6 50.6 31.6 49.9 32.2C50.6 33 50.5 34 49.8 34.6C49.6 38.6 47 41.2 42.2 41.2H33.4L52 56H40.8L22.6 41.6V56Z" +
  "M41 18.3A2.1 2.1 0 1 0 41 22.5A2.1 2.1 0 1 0 41 18.3Z";

export function LogoMark({ size = 36, color = "#14181F" }: { size?: number; color?: string }) {
  return (
    <svg width={size} height={size} viewBox="9 8 48 48" aria-hidden="true" focusable="false">
      <path d={MARK} fill={color} fillRule="evenodd" />
    </svg>
  );
}
