import { useId } from "react";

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

const FRAME =
  "M19.6875 3.17188C22.5266 3.17188 24.8281 5.47341 24.8281 8.3125V11.0889C24.4436 10.9899 24.0404 10.9375 23.625 10.9375H22.4219V8.3125C22.4219 6.80235 21.1977 5.57812 19.6875 5.57812H5.6875C4.17735 5.57812 2.95312 6.80235 2.95312 8.3125V17.0625C2.95312 18.5727 4.17735 19.7969 5.6875 19.7969H11.8125V21C11.8125 21.4154 11.8649 21.8186 11.9639 22.2031H5.6875C2.84841 22.2031 0.546875 19.9016 0.546875 17.0625V8.3125C0.546875 5.47341 2.84841 3.17188 5.6875 3.17188H19.6875Z";

export function LogoMark({ size = 36 }: { size?: number }) {
  // Remwa Avatars logo v4 (Aaron, 2026-11-19): the content frame with the avatar inset breaking out of
  // its corner, the inset holding Amara (stock avatar AV-01). Files: public/brand/, tools/design/make_logo.py.
  const clip = `inset-${useId().replace(/:/g, "")}`;
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" fill="none" aria-hidden="true" focusable="false">
      <defs>
        <clipPath id={clip}>
          <rect x="13.5625" y="12.6875" width="13.125" height="11.375" rx="3.0625" />
        </clipPath>
      </defs>
      <path d={FRAME} fill="#14181F" />
      <rect x="13.5625" y="12.6875" width="13.125" height="11.375" rx="3.0625" fill="#1F4FD8" />
      <image href="/brand/remwa-inset.webp" x="13.5625" y="12.6875" width="13.125" height="11.375"
        preserveAspectRatio="xMidYMid slice" clipPath={`url(#${clip})`} />
    </svg>
  );
}
