import { interpolate, useCurrentFrame } from "remotion";
import { brand, cadGrid, clamp } from "../theme";

type SilhouetteSpec = {
  label: string;
  value: number;
  suffix: string;
  /** "human" | "car" | "camper" | "bus" | "vessel" | "chamber" */
  kind: "human" | "car" | "camper" | "bus" | "vessel" | "chamber";
  x: number;
  y: number;
  w: number;
  h: number;
};

type Props = {
  title?: string;
  left: SilhouetteSpec;
  right: SilhouetteSpec;
  /** duration in frames for the reveal animation */
  duration?: number;
};

const drawSilhouette = (kind: SilhouetteSpec["kind"], cx: number, cy: number, w: number, h: number) => {
  const r = Math.min(w, h) / 2;
  switch (kind) {
    case "human":
      // head + torso + legs, stylized person
      return (
        <g key="human">
          <circle cx={cx} cy={cy - h * 0.28} r={r * 0.22} fill="none" stroke={brand.white} strokeWidth="5" />
          <path
            d={`M${cx - r * 0.55} ${cy - h * 0.1} L${cx} ${cy - h * 0.55} L${cx + r * 0.55} ${cy - h * 0.1}`}
            fill="none"
            stroke={brand.white}
            strokeWidth="5"
            strokeLinejoin="round"
          />
          <rect x={cx - r * 0.45} y={cy + h * 0.05} width={r * 0.9} height={h * 0.5} fill="none" stroke={brand.white} strokeWidth="5" rx="6" />
          <line x1={cx - r * 0.45} y1={cy + h * 0.3} x2={cx + r * 0.45} y2={cy + h * 0.3} stroke={brand.white} strokeWidth="5" />
        </g>
      );
    case "car":
      return (
        <g key="car">
          <rect x={cx - r * 0.85} y={cy - h * 0.2} width={r * 1.7} height={h * 0.5} fill="none" stroke={brand.white} strokeWidth="5" rx="8" />
          <rect x={cx - r * 0.55} y={cy - h * 0.6} width={r * 1.1} height={h * 0.35} fill="none" stroke={brand.white} strokeWidth="5" rx="4" />
          <circle cx={cx - r * 0.5} cy={cy + h * 0.22} r={r * 0.16} fill="none" stroke={brand.white} strokeWidth="5" />
          <circle cx={cx + r * 0.5} cy={cy + h * 0.22} r={r * 0.16} fill="none" stroke={brand.white} strokeWidth="5" />
        </g>
      );
    case "camper":
      return (
        <g key="camper">
          <rect x={cx - r * 0.95} y={cy - h * 0.18} width={r * 1.9} height={h * 0.5} fill="none" stroke={brand.white} strokeWidth="5" rx="10" />
          <rect x={cx - r * 0.7} y={cy - h * 0.62} width={r * 1.4} height={h * 0.4} fill="none" stroke={brand.white} strokeWidth="5" rx="6" />
          <circle cx={cx - r * 0.6} cy={cy + h * 0.24} r={r * 0.15} fill="none" stroke={brand.white} strokeWidth="5" />
          <circle cx={cx + r * 0.6} cy={cy + h * 0.24} r={r * 0.15} fill="none" stroke={brand.white} strokeWidth="5" />
          <rect x={cx + r * 0.25} y={cy - h * 0.28} width={r * 0.45} height={h * 0.14} fill="none" stroke={brand.white} strokeWidth="4" />
        </g>
      );
    case "bus":
      return (
        <g key="bus">
          <rect x={cx - r * 1.05} y={cy - h * 0.22} width={r * 2.1} height={h * 0.55} fill="none" stroke={brand.white} strokeWidth="6" rx="10" />
          <rect x={cx - r * 0.85} y={cy - h * 0.7} width={r * 1.7} height={h * 0.42} fill="none" stroke={brand.white} strokeWidth="5" rx="6" />
          <circle cx={cx - r * 0.75} cy={cy + h * 0.26} r={r * 0.14} fill="none" stroke={brand.white} strokeWidth="5" />
          <circle cx={cx + r * 0.75} cy={cy + h * 0.26} r={r * 0.14} fill="none" stroke={brand.white} strokeWidth="5" />
          {[-0.55, -0.15, 0.25, 0.65].map((off) => (
            <rect key={off} x={cx + off * r} y={cy - h * 0.02} width={r * 0.22} height={h * 0.18} fill="none" stroke={brand.white} strokeWidth="4" rx="2" />
          ))}
        </g>
      );
    case "chamber":
      // extreme pressure chamber: tall cylinder with end caps and bolts
      return (
        <g key="chamber">
          <rect x={cx - r * 0.45} y={cy - h * 0.9} width={r * 0.9} height={h * 1.8} fill="none" stroke={brand.cyan} strokeWidth="6" rx="10" />
          <rect x={cx - r * 0.55} y={cy - h * 0.95} width={r * 1.1} height={h * 0.12} fill="none" stroke={brand.cyan} strokeWidth="6" />
          <rect x={cx - r * 0.55} y={cy + h * 0.83} width={r * 1.1} height={h * 0.12} fill="none" stroke={brand.cyan} strokeWidth="6" />
          {[-0.3, 0, 0.3].map((off) => (
            <circle key={off} cx={cx + off * r * 0.4} cy={cy - h * 0.9} r={r * 0.06} fill={brand.cyan} />
          ))}
          {[-0.3, 0, 0.3].map((off) => (
            <circle key={`b-${off}`} cx={cx + off * r * 0.4} cy={cy + h * 0.9} r={r * 0.06} fill={brand.cyan} />
          ))}
        </g>
      );
    case "vessel":
      // extreme vessel: horizontal tank with domed ends and flange rings
      return (
        <g key="vessel">
          <rect x={cx - r * 0.95} y={cy - h * 0.35} width={r * 1.9} height={h * 0.7} fill="none" stroke={brand.cyan} strokeWidth="6" rx="12" />
          <path
            d={`M${cx - r * 0.95} ${cy} Q${cx - r * 0.95} ${cy - h * 0.55} ${cx} ${cy - h * 0.55} T${cx + r * 0.95} ${cy - h * 0.55} T${cx + r * 0.95} ${cy}`}
            fill="none"
            stroke={brand.cyan}
            strokeWidth="6"
          />
          <path
            d={`M${cx - r * 0.95} ${cy} Q${cx - r * 0.95} ${cy + h * 0.55} ${cx} ${cy + h * 0.55} T${cx + r * 0.95} ${cy + h * 0.55} T${cx + r * 0.95} ${cy}`}
            fill="none"
            stroke={brand.cyan}
            strokeWidth="6"
          />
          {[-0.65, 0, 0.65].map((off) => (
            <rect key={off} x={cx + off * r * 0.95 - r * 0.08} y={cy - h * 0.42} width={r * 0.16} height={h * 0.14} fill="none" stroke={brand.cyan} strokeWidth="4" />
          ))}
        </g>
      );
    default:
      return <rect key="fallback" x={cx - r * 0.5} y={cy - r * 0.5} width={r} height={r} fill="none" stroke={brand.white} strokeWidth="5" />;
  }
};

export const ScaleComparisonOverlay = ({
  title = "SCALE COMPARISON",
  left,
  right,
  duration = 90,
}: Props) => {
  const frame = useCurrentFrame();
  const reveal = interpolate(frame, [0, duration], [0, 1], clamp);
  const scale = interpolate(frame, [0, duration * 0.5], [0.85, 1], clamp);

  const badge = (spec: SilhouetteSpec, x: number, y: number) => {
    const value = interpolate(frame, [0, duration], [0, spec.value], clamp);
    const formatted = value.toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: 0 });
    // Section 10: warm gold/amber for primary objects, white for reference objects
    const color = spec.kind === "chamber" || spec.kind === "vessel" ? "#F59E0B" : brand.white;
    return (
      <g key={`badge-${spec.label}`} transform={`translate(${x},${y})`} opacity={reveal}>
        <rect x="-95" y="12" width="160" height="48" fill="rgba(11,14,20,.92)" rx="8" stroke={color} strokeWidth="2" />
        <text x="0" y="40" fill={color} fontFamily={brand.font} fontSize="32" fontWeight="900" textAnchor="middle" letterSpacing="1" style={{ fontVariantNumeric: "tabular-nums" }}>
          {formatted}{spec.suffix}
        </text>
        <text x="0" y="64" fill={brand.muted} fontFamily={brand.font} fontSize="16" fontWeight="800" textAnchor="middle" letterSpacing="2">
          {spec.label}
        </text>
      </g>
    );
  };

  // Crisp white dimension bracket helper (Section 10 style)
  const dimensionBracket = (x: number, y: number, h: number) => (
    <g key={`dim-${x}`}>
      <line x1={x - 20} y1={y - h/2} x2={x - 20} y2={y + h/2} stroke={brand.white} strokeWidth="3" />
      <line x1={x - 30} y1={y - h/2} x2={x - 10} y2={y - h/2} stroke={brand.white} strokeWidth="3" />
      <line x1={x - 30} y1={y + h/2} x2={x - 10} y2={y + h/2} stroke={brand.white} strokeWidth="3" />
    </g>
  );

  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden", background: brand.obsidian, color: brand.white, fontFamily: brand.font }}>
      <div style={{ position: "absolute", inset: 0, ...cadGrid }} />
      <div style={{ position: "absolute", top: 56, left: 72, color: "#F59E0B", fontSize: 28, fontWeight: 900, letterSpacing: 5, textTransform: "uppercase", textShadow: "0 3px 14px rgba(0,0,0,.95)" }}>{title}</div>
      <svg viewBox="0 0 1920 1080" style={{ position: "absolute", inset: 0, width: "100%", height: "100%", opacity: reveal, transform: `scale(${scale})`, transformOrigin: "center" }}>
        {/* Solid high-contrast silhouettes with dimension brackets */}
        <g transform={`translate(${left.x},${left.y}) scale(${scale})`}>
          {drawSilhouette(left.kind, 0, 0, left.w, left.h)}
          {dimensionBracket(left.x - left.w/2 - 40, left.y, left.h)}
        </g>
        <g transform={`translate(${right.x},${right.y}) scale(${scale})`}>
          {drawSilhouette(right.kind, 0, 0, right.w, right.h)}
          {dimensionBracket(right.x - right.w/2 - 40, right.y, right.h)}
        </g>
        {/* Bottom-aligned gold/white numeric badges */}
        {badge(left, left.x, left.y + left.h / 2 + 90)}
        {badge(right, right.x, right.y + right.h / 2 + 90)}
      </svg>
      <div style={{ position: "absolute", bottom: 96, left: 72, right: 72, color: brand.muted, fontSize: 20, fontWeight: 800, letterSpacing: 3, textAlign: "center", textTransform: "uppercase", opacity: reveal }}>
        EXTREME CHAMBER / VESSEL vs FAMILIAR OBJECT — SCALE COMPARISON
      </div>
    </div>
  );
};
