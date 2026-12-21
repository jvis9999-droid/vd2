import { Img, interpolate, staticFile, useCurrentFrame } from "remotion";
import { brand, cadGrid, clamp } from "../theme";

type Actor = { name: string; role: string; image?: string };

const imageSrc = (image?: string) => {
  if (!image) return "";
  const value = image.replace(/\\/g, "/").replace(/^public\//, "");
  return /^(https?:|data:|blob:)/.test(value) ? value : "";
};

export const ActorNodeBoard = ({
  actors = [
    { name: "DEVELOPER", role: "LAND OWNER" },
    { name: "INVESTORS", role: "CAPITAL" },
    { name: "RESIDENTS", role: "OCCUPANCY" },
  ],
  title = "THE ACTOR NETWORK",
}: {
  actors?: Actor[];
  title?: string;
}) => {
  const frame = useCurrentFrame();
  const nodes = actors.slice(0, 4);
  const lineReveal = interpolate(frame, [0, 36], [1, 0], clamp);
  const positions = nodes.length === 2
    ? [{ x: 270, y: 390 }, { x: 1230, y: 390 }]
    : nodes.length === 3
      ? [{ x: 150, y: 390 }, { x: 780, y: 390 }, { x: 1410, y: 390 }]
      : [{ x: 180, y: 240 }, { x: 1320, y: 240 }, { x: 180, y: 650 }, { x: 1320, y: 650 }];
  const cardWidth = nodes.length === 3 ? 360 : 420;
  const cardHeight = 260;

  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden", background: brand.obsidian, fontFamily: brand.font, color: brand.white, filter: "contrast(1.14) brightness(1.10)" }}>
      <div style={{ position: "absolute", inset: 0, ...cadGrid }} />
      <div style={{ position: "absolute", top: 64, left: 80, color: brand.cyan, fontSize: 25, fontWeight: 900, letterSpacing: 5 }}>RELATIONSHIP MAP</div>
      <div style={{ position: "absolute", top: 102, left: 80, fontSize: 48, fontWeight: 900 }}>{title}</div>
      <svg viewBox="0 0 1920 1080" style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}>
        {nodes.map((_, index) => {
          const pos = positions[index];
          const x1 = pos.x + cardWidth / 2;
          const y1 = pos.y + cardHeight / 2;
          const middleX = (x1 + 960) / 2;
          return <path key={index} d={`M${x1} ${y1} H${middleX} V540 H960`} fill="none" stroke={brand.cyan} strokeWidth="5" pathLength="1" strokeDasharray="1" strokeDashoffset={lineReveal} opacity={0.72} />;
        })}
        <rect x="930" y="510" width="60" height="60" fill={brand.obsidian} stroke={brand.cyan} strokeWidth="5" transform="rotate(45 960 540)" />
      </svg>
      {nodes.map((actor, index) => {
        const pos = positions[index];
        const opacity = interpolate(frame, [8 + index * 7, 24 + index * 7], [0, 1], clamp);
        const src = imageSrc(actor.image);
        return (
          <div key={`${actor.name}-${index}`} style={{ position: "absolute", left: pos.x, top: pos.y, width: cardWidth, height: cardHeight, display: "flex", flexDirection: "column", alignItems: "center", gap: 16, padding: "20px 18px 14px", boxSizing: "border-box", background: "rgba(19,24,34,.96)", border: "2px solid #334155", borderTop: `5px solid ${brand.cyan}`, boxShadow: "0 18px 50px rgba(0,0,0,.45)", opacity }}>
            <div style={{ width: 128, height: 128, flexShrink: 0, background: brand.cyan, color: brand.obsidian, display: "grid", placeItems: "center", overflow: "hidden", fontSize: 46, fontWeight: 900 }}>
              {src ? <Img src={src} style={{ width: "100%", height: "100%", objectFit: "cover" }} /> : actor.name.split(/\s+/).map((word) => word[0]).join("").slice(0, 3)}
            </div>
            <div style={{ width: "100%", textAlign: "center" }}>
              <div style={{ fontSize: 31, lineHeight: 1.12, fontWeight: 900, textTransform: "uppercase" }}>{actor.name}</div>
              <div style={{ marginTop: 10, color: brand.cyan, fontSize: 20, lineHeight: 1.3, fontWeight: 900, letterSpacing: 2, textTransform: "uppercase" }}>{actor.role}</div>
            </div>
          </div>
        );
      })}
    </div>
  );
};
