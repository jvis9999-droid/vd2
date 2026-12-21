import { interpolate, useCurrentFrame } from "remotion";
import { brand, clamp } from "../theme";

export const TranslucentZoneOverlay = ({
  label = "DESIGNATED ZONE",
  detail = "SITE BOUNDARY",
  x = 49,
  y = 25,
  width = 39,
  height = 46,
}: {
  label?: string;
  detail?: string;
  x?: number;
  y?: number;
  width?: number;
  height?: number;
}) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 16], [0, 1], clamp);
  const scale = interpolate(frame, [0, 26], [1.08, 1], clamp);

  return (
    <div style={{ position: "absolute", inset: 0, pointerEvents: "none", fontFamily: brand.font }}>
      <div style={{
        position: "absolute",
        left: `${x}%`, top: `${y}%`, width: `${width}%`, height: `${height}%`,
        background: "rgba(0,210,255,.17)",
        border: `4px solid ${brand.cyan}`,
        boxShadow: "inset 0 0 70px rgba(0,210,255,.12), 0 0 34px rgba(0,210,255,.18)",
        opacity,
        transform: `scale(${scale})`,
        transformOrigin: "center",
      }}>
        <div style={{ position: "absolute", top: -4, left: -4, width: 54, height: 54, borderTop: `10px solid ${brand.white}`, borderLeft: `10px solid ${brand.white}` }} />
        <div style={{ position: "absolute", right: -4, bottom: -4, width: 54, height: 54, borderRight: `10px solid ${brand.white}`, borderBottom: `10px solid ${brand.white}` }} />
      </div>
      <div style={{
        position: "absolute",
        left: `${Math.max(4, x - 2)}%`,
        top: `${Math.min(82, y + height + 3)}%`,
        padding: "20px 26px",
        background: brand.white,
        color: brand.obsidian,
        borderLeft: `8px solid ${brand.cyan}`,
        boxShadow: "0 12px 38px rgba(0,0,0,.45)",
        opacity,
      }}>
        <div style={{ fontSize: 32, fontWeight: 900, letterSpacing: 2, textTransform: "uppercase" }}>{label}</div>
        <div style={{ marginTop: 5, color: "#475569", fontSize: 22, fontWeight: 800, letterSpacing: 2, textTransform: "uppercase" }}>{detail}</div>
      </div>
    </div>
  );
};
