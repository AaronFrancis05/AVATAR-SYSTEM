import { ImageResponse } from "next/og";
import { OG_IMAGE, SITE_NAME } from "@/server/seo";

// The link preview for every page (Open Graph, and X falls back to it). The site's warm canvas,
// the ink "speaking R" mark and plain type: no gradient, no badges (MEMORY: design rules).
// next/og's built-in font: it cannot read the site's woff2 files, and fetching Archivo at build
// time would make builds depend on the network.
export const alt = OG_IMAGE.alt;
export const size = { width: OG_IMAGE.width, height: OG_IMAGE.height };
export const contentType = "image/png";

const INK = "#14181F";
const MARK =
  "M12 56V12.5C12 10 14 8 16.5 8H36C44.6 8 49.6 12.6 49.6 19.2V22.4L53.6 27.6C54.2 28.4 53.8 29.4 52.8 29.5L49.8 29.8C50.6 30.6 50.6 31.6 49.9 32.2C50.6 33 50.5 34 49.8 34.6C49.6 38.6 47 41.2 42.2 41.2H33.4L52 56H40.8L22.6 41.6V56ZM41 18.3A2.1 2.1 0 1 0 41 22.5A2.1 2.1 0 1 0 41 18.3Z";

export default function Image() {
  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", background: "#EEEBE5", padding: 48 }}>
        <div
          style={{
            flex: 1, display: "flex", flexDirection: "column", justifyContent: "space-between",
            background: "#F8F6F2", borderRadius: 28, padding: "64px 72px", color: INK,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
            <svg width="64" height="64" viewBox="9 8 48 48">
              <path d={MARK} fill={INK} fillRule="evenodd" />
            </svg>
            <span style={{ fontSize: 40, fontWeight: 700 }}>{SITE_NAME}</span>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
            <span style={{ fontSize: 76, lineHeight: 1.1 }}>
              Avatars that talk with your people.
            </span>
            <span style={{ fontSize: 34, color: "#4A5260" }}>Luganda, Swahili and English, with captions.</span>
          </div>
        </div>
      </div>
    ),
    size,
  );
}
