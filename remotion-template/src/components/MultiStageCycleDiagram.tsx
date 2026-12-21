import { interpolate, useCurrentFrame } from "remotion";
import { brand, cadGrid, clamp } from "../theme";

type Stage = {
  label: string;
  /** short step tag shown on the node */
  tag: string;
  angle: number; // degrees around the cycle
  counter?: { label: string; fromValue: number; toValue: number; suffix: string; decimals?: number };
};

type Props = {
  title?: string;
  stages: Stage[];
  /** one full cycle duration in frames */
  duration?: number;
};

export const MultiStageCycleDiagram = ({ title = "MULTI-STAGE CYCLE", stages, duration = 150 }: Props) => {
  const frame = useCurrentFrame();
  const cycleProgress = interpolate(frame, [0, duration], [0, 1], clamp);
  const activeIndex = Math.min(stages.length - 1, Math.floor(cycleProgress * stages.length));
  const activeStage = stages[activeIndex];

  const cx = 600;
  const cy = 540;
  const radius = 330;
  const count = stages.length;

  const degToRad = (deg: number) => (deg * Math.PI) / 180;

  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden", background: brand.obsidian, color: brand.white, fontFamily: brand.font }}>
      <div style={{ position: "absolute", inset: 0, ...cadGrid }} />
      <div style={{ position: "absolute", top: 56, left: 72, color: brand.cyan, fontSize: 26, fontWeight: 900, letterSpacing: 5, textTransform: "uppercase" }}>{title}</div>

      <svg viewBox="0 0 1920 1080" style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}>
        {/* Cycle ring */}
        <circle cx={cx} cy={cy} r={radius} fill="none" stroke="#263449" strokeWidth="10" />
        <circle
          cx={cx}
          cy={cy}
          r={radius}
          fill="none"
          stroke={brand.cyan}
          strokeWidth="12"
          strokeDasharray="1"
          strokeDashoffset={interpolate(frame, [0, duration], [2 * Math.PI * radius, 0], clamp)}
          filter="drop-shadow(0 0 14px rgba(0,210,255,.45))"
        />

        {/* Nodes + stage labels */}
        {stages.map((stage, i) => {
          const rad = degToRad(stage.angle - 90);
          const nx = cx + Math.cos(rad) * radius;
          const ny = cy + Math.sin(rad) * radius;
          const active = i === activeIndex;
          const color = active ? brand.cyan : brand.muted;
          const reveal = interpolate(frame, [i * (duration / count), i * (duration / count) + 40], [0, 1], clamp);
          return (
            <g key={stage.tag} opacity={reveal}>
              <line x1={cx + Math.cos(rad) * (radius - 70)} y1={cy + Math.sin(rad) * (radius - 70)} x2={nx} y2={ny} stroke="#42536A" strokeWidth="4" strokeDasharray="6 4" />
              <circle cx={nx} cy={ny} r={active ? 24 : 18} fill={color} stroke={brand.obsidian} strokeWidth={active ? 4 : 2} />
              <text x={nx} y={ny + 6} fill={brand.obsidian} fontFamily={brand.font} fontSize="15" fontWeight="900" textAnchor="middle">{stage.tag}</text>
              <text
                x={nx}
                y={ny - 34}
                fill={active ? brand.cyan : brand.muted}
                fontFamily={brand.font}
                fontSize={active ? 22 : 17}
                fontWeight="900"
                textAnchor="middle"
                letterSpacing="1"
              >
                {stage.label}
              </text>
            </g>
          );
        })}

        {/* Center active stage badge */}
        <circle cx={cx} cy={cy} r={78} fill="rgba(11,14,20,.85)" stroke={brand.cyan} strokeWidth="4" />
        <text x={cx} y={cy - 10} fill={brand.cyan} fontFamily={brand.font} fontSize="26" fontWeight="900" textAnchor="middle" letterSpacing="2">
          ACTIVE STAGE
        </text>
        <text x={cx} y={cy + 16} fill={brand.white} fontFamily={brand.font} fontSize="20" fontWeight="900" textAnchor="middle">
          {activeStage.tag}
        </text>
      </svg>

      {/* Right-hand tabular counter panel */}
      <div style={{ position: "absolute", right: 90, top: 130, width: 420, pointerEvents: "none" }}>
        <div style={{ background: "rgba(19,24,34,.9)", border: `2px solid ${brand.cyan}`, borderLeft: `8px solid ${brand.cyan}`, padding: "22px 26px", boxSizing: "border-box" }}>
          <div style={{ color: brand.cyan, fontSize: 20, fontWeight: 900, letterSpacing: 3, textTransform: "uppercase", marginBottom: 16 }}>{activeStage.label}</div>
          {activeStage.counter ? (
            <>
              <div style={{ color: brand.muted, fontSize: 17, fontWeight: 800, letterSpacing: 1, textTransform: "uppercase", marginBottom: 8 }}>{activeStage.counter.label}</div>
              <div style={{ color: brand.white, fontSize: 56, fontWeight: 900, letterSpacing: -2, lineHeight: 1 }}>
                {interpolate(frame, [0, duration], [0, activeStage.counter.toValue], clamp)
                  .toLocaleString("en-US", { minimumFractionDigits: activeStage.counter.decimals ?? 0, maximumFractionDigits: activeStage.counter.decimals ?? 0 })}
                {activeStage.counter.suffix}
              </div>
            </>
          ) : (
            <div style={{ color: brand.white, fontSize: 34, fontWeight: 900, lineHeight: 1 }}>{activeStage.tag}</div>
          )}
        </div>
        <div style={{ marginTop: 14, color: brand.muted, fontSize: 16, fontWeight: 800, letterSpacing: 1, textAlign: "center", textTransform: "uppercase" }}>
          SYNCHRONIZED TABULAR COUNTER TICKS
        </div>
      </div>

      <div style={{ position: "absolute", bottom: 86, left: 72, right: 72, color: brand.muted, fontSize: 21, fontWeight: 800, letterSpacing: 2, textAlign: "center", textTransform: "uppercase" }}>
        AIRLOCK / PRESSURE EQUALIZATION / SCRUBBER FILTRATION CYCLE
      </div>
    </div>
  );
};
