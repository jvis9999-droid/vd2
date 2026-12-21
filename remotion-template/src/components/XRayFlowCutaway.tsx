import { interpolate, useCurrentFrame } from "remotion";
import { brand, cadGrid, clamp } from "../theme";

type Hotspot = {
  x: number;
  y: number;
  label: string;
  value: number;
  suffix: string;
  state: "nominal" | "warn" | "critical";
};

type FlowArrow = {
  fromX: number;
  fromY: number;
  toX: number;
  toY: number;
  color: "cyan" | "amber";
};

type Props = {
  title?: string;
  hotspots?: Hotspot[];
  arrows?: FlowArrow[];
  duration?: number;
};

const arrowColor = (c: "cyan" | "amber") => (c === "amber" ? brand.danger.replace("#FB7185", "#F59E0B") : brand.cyan);

export const XRayFlowCutaway = ({
  title = "X-RAY FLOW CUTAWAY",
  hotspots = [],
  arrows = [],
  duration = 110,
}: Props) => {
  const frame = useCurrentFrame();
  const reveal = interpolate(frame, [0, duration], [0, 1], clamp);

  // Safety amber fallback for the danger brand color mapping
  const AMBER = "#F59E0B";

  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden", background: brand.obsidian, color: brand.white, fontFamily: brand.font }}>
      <div style={{ position: "absolute", inset: 0, ...cadGrid }} />
      <div style={{ position: "absolute", top: 56, left: 72, color: brand.cyan, fontSize: 26, fontWeight: 900, letterSpacing: 5, textTransform: "uppercase", opacity: reveal }}>{title}</div>

      <svg viewBox="0 0 1920 1080" style={{ position: "absolute", inset: 0, width: "100%", height: "100%", opacity: reveal }}>
        {/* Cutaway vessel silhouette (text-free) */}
        <path
          d="M 640 300 L 640 820 L 1280 820 L 1280 300 Z"
          fill="none"
          stroke="#263449"
          strokeWidth="14"
          strokeLinejoin="round"
        />
        <path
          d="M 640 300 Q 640 200 960 200 T 1280 300"
          fill="none"
          stroke="#263449"
          strokeWidth="14"
        />
        <path
          d="M 640 820 Q 640 920 960 920 T 1280 820"
          fill="none"
          stroke="#263449"
          strokeWidth="14"
        />
        {/* Internal divider (cutaway section) */}
        <line x1="960" y1="300" x2="960" y2="820" stroke="#42536A" strokeWidth="8" strokeDasharray="14 10" />
        <rect x="700" y="460" width="260" height="240" fill="rgba(0,210,255,.06)" stroke={brand.cyan} strokeWidth="3" strokeDasharray="8 6" rx="6" />
        <rect x="960" y="460" width="260" height="240" fill="rgba(245,158,11,.06)" stroke={AMBER} strokeWidth="3" strokeDasharray="8 6" rx="6" />

        {/* Flow arrows */}
        {arrows.map((arrow, i) => {
          const dx = arrow.toX - arrow.fromX;
          const dy = arrow.toY - arrow.fromY;
          const dist = Math.sqrt(dx * dx + dy * dy);
          const ux = dx / dist;
          const uy = dy / dist;
          const progress = interpolate(frame, [i * 6, i * 6 + 52], [0, 1], clamp);
          const px = arrow.fromX + ux * dist * progress;
          const py = arrow.fromY + uy * dist * progress;
          const color = arrow.color === "amber" ? AMBER : brand.cyan;
          const tail = Math.min(progress * dist, 60);
          return (
            <g key={`arr-${i}`} opacity={progress > 0.05 ? 1 : 0}>
              <line x1={arrow.fromX} y1={arrow.fromY} x2={px - ux * tail} y2={py - uy * tail} stroke={color} strokeWidth="5" strokeLinecap="round" opacity={0.35} />
              <line x1={px - ux * 18} y1={py - uy * 18} x2={px} y2={py} stroke={color} strokeWidth="7" strokeLinecap="round" filter="drop-shadow(0 0 10px rgba(0,210,255,.6))" />
              <polygon
                points={`${px + ux * 14 - uy * 7},${py + uy * 14 + ux * 7} ${px - ux * 14 - uy * 7},${py - uy * 14 + ux * 7} ${px + ux * 6},${py + uy * 6}`}
                fill={color}
              />
            </g>
          );
        })}

        {/* Hotspot rings + pins */}
        {hotspots.map((h, i) => {
          const pulse = interpolate(frame, [i * 5, i * 5 + 40], [0, 1], clamp);
          const ringR = interpolate(frame, [i * 5, i * 5 + 40], [6, 34], clamp);
          const ringOpacity = interpolate(frame, [i * 5, i * 5 + 20, i * 5 + 40], [0, 0.5, 0], clamp);
          const color = h.state === "critical" ? "#FF4D4D" : h.state === "warn" ? AMBER : brand.cyan;
          const value = interpolate(frame, [i * 5 + 10, i * 5 + 40], [0, h.value], clamp);
          const formatted = value.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 });
          return (
            <g key={`hot-${i}`} opacity={reveal}>
              <circle cx={h.x} cy={h.y} r={ringR} fill="none" stroke={color} strokeWidth="3" opacity={ringOpacity} />
              <circle cx={h.x} cy={h.y} r={9} fill={color} stroke={brand.obsidian} strokeWidth="3" filter="drop-shadow(0 0 12px rgba(255,255,255,.35))" />
              <text
                x={h.x + 16}
                y={h.y - 14}
                fill={color}
                fontFamily={brand.font}
                fontSize="22"
                fontWeight="900"
                letterSpacing="1"
                filter="drop-shadow(0 0 8px rgba(0,0,0,.8))"
              >
                {formatted}{h.suffix}
              </text>
              <text
                x={h.x + 16}
                y={h.y + 10}
                fill={brand.muted}
                fontFamily={brand.font}
                fontSize="15"
                fontWeight="800"
                letterSpacing="0.5"
                filter="drop-shadow(0 0 8px rgba(0,0,0,.8))"
              >
                {h.label}
              </text>
            </g>
          );
        })}
      </svg>

      <div style={{ position: "absolute", bottom: 86, left: 72, right: 72, color: brand.muted, fontSize: 21, fontWeight: 800, letterSpacing: 2, textAlign: "center", textTransform: "uppercase", opacity: reveal }}>
        TEXT-FREE CUTAWAY — CYAN / AMBER FLOW · HOTSPOT RINGS · TELEMETRY TAGS
      </div>
    </div>
  );
};
