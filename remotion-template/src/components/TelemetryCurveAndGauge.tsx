import { interpolate, useCurrentFrame } from "remotion";
import { brand, cadGrid, clamp } from "../theme";

export const TelemetryCurveAndGauge = ({
  data = [8, 24, 42, 68, 100],
  endLabel = "100% COMPLETE",
  gaugeValue = 100,
  label = "PROJECT TELEMETRY",
}: {
  data?: number[];
  endLabel?: string;
  gaugeValue?: number;
  label?: string;
}) => {
  const frame = useCurrentFrame();
  const values = Array.isArray(data) && data.length > 1 ? data : [0, 100];
  const maxValue = Math.max(1, ...values);
  const points = values.map((value, index) => ({
    x: 150 + (index / (values.length - 1)) * 920,
    y: 750 - (value / maxValue) * 470,
  }));
  const path = points.map((point, index) => `${index ? "L" : "M"}${point.x} ${point.y}`).join(" ");
  const reveal = interpolate(frame, [0, 60], [1, 0], clamp);
  const currentGauge = interpolate(frame, [0, 58], [0, gaugeValue], clamp);
  const circumference = 2 * Math.PI * 154;
  const end = points[points.length - 1];

  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden", background: brand.obsidian, color: brand.white, fontFamily: brand.font, filter: "contrast(1.14) brightness(1.10)" }}>
      <div style={{ position: "absolute", inset: 0, ...cadGrid }} />
      <div style={{ position: "absolute", top: 68, left: 82, color: brand.cyan, fontSize: 25, fontWeight: 900, letterSpacing: 5 }}>{label}</div>
      <svg viewBox="0 0 1920 1080" style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}>
        {[280, 437, 594, 750].map((y) => <line key={y} x1="150" y1={y} x2="1070" y2={y} stroke="#263449" strokeWidth="3" />)}
        <line x1="150" y1="280" x2="150" y2="750" stroke="#42536A" strokeWidth="4" />
        <line x1="150" y1="750" x2="1070" y2="750" stroke="#42536A" strokeWidth="4" />
        <path d={path} fill="none" stroke={brand.cyan} strokeWidth="20" opacity={0.12} filter="drop-shadow(0 0 18px #00D2FF)" />
        <path d={path} fill="none" stroke={brand.cyan} strokeWidth="7" pathLength="1" strokeDasharray="1" strokeDashoffset={reveal} />
        {points.map((point, index) => <circle key={index} cx={point.x} cy={point.y} r="11" fill={brand.obsidian} stroke={brand.cyan} strokeWidth="5" opacity={reveal <= index / values.length ? 1 : 0.35} />)}
        <circle cx={end.x} cy={end.y} r="20" fill={brand.cyan} />
        <rect x={Math.min(875, end.x - 100)} y={Math.max(180, end.y - 105)} width="280" height="68" fill={brand.cyan} />
        <text x={Math.min(895, end.x - 80)} y={Math.max(225, end.y - 60)} fill={brand.obsidian} fontFamily={brand.font} fontSize="27" fontWeight="900">{endLabel}</text>
        <circle cx="1480" cy="550" r="154" fill="none" stroke="#202938" strokeWidth="42" />
        <circle cx="1480" cy="550" r="154" fill="none" stroke={brand.cyan} strokeWidth="42" strokeLinecap="butt" strokeDasharray={circumference} strokeDashoffset={circumference * (1 - currentGauge / 100)} transform="rotate(-90 1480 550)" filter="drop-shadow(0 0 14px rgba(0,210,255,.45))" />
      </svg>
      <div style={{ position: "absolute", left: 1280, top: 440, width: 400, textAlign: "center" }}>
        <div style={{ fontSize: 102, lineHeight: 1, fontWeight: 900, letterSpacing: -4 }}>{Math.round(currentGauge)}%</div>
        <div style={{ marginTop: 24, color: brand.cyan, fontSize: 25, fontWeight: 900, letterSpacing: 4 }}>RADIAL GAUGE</div>
      </div>
      <div style={{ position: "absolute", left: 150, bottom: 100, color: brand.muted, fontSize: 23, letterSpacing: 3 }}>MILESTONE CURVE / NORMALIZED VIEW</div>
    </div>
  );
};
