import { interpolate, useCurrentFrame } from "remotion";
import { brand, clamp } from "../theme";

export const SplitChecklistPanel = ({
  items = ["OWNERSHIP", "FINANCING", "INSURANCE", "ZONING"],
  rightItems = ["RISK", "COST", "EXCLUSION", "CAP"],
  title = "EVIDENCE CHECK",
  rightLabel = "FIELD EVIDENCE",
}: {
  items?: string[];
  rightItems?: string[];
  title?: string;
  rightLabel?: string;
}) => {
  const frame = useCurrentFrame();
  return (
    <div style={{ position: "absolute", inset: 0, fontFamily: brand.font, color: brand.white, pointerEvents: "none" }}>
      <div style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: "40%", padding: "190px 62px 100px", boxSizing: "border-box", background: "rgba(19,24,34,.94)", borderRight: `3px solid ${brand.cyan}`, boxShadow: "24px 0 70px rgba(0,0,0,.38)" }}>
        <div style={{ color: brand.cyan, fontSize: 26, fontWeight: 900, letterSpacing: 4 }}>{title}</div>
        <div style={{ marginTop: 46, display: "flex", flexDirection: "column", gap: 34 }}>
          {items.slice(0, 5).map((item, index) => {
            const reveal = interpolate(frame, [8 + index * 9, 20 + index * 9], [0, 1], clamp);
            return (
              <div key={`${item}-${index}`} style={{ display: "flex", alignItems: "center", gap: 22, opacity: reveal, transform: `translateX(${interpolate(frame, [8 + index * 9, 20 + index * 9], [-28, 0], clamp)}px)` }}>
                <div style={{ width: 50, height: 50, flexShrink: 0, display: "grid", placeItems: "center", border: `3px solid ${brand.cyan}`, color: brand.cyan, fontSize: 32, fontWeight: 900 }}>✓</div>
                <div style={{ fontSize: 34, lineHeight: 1.2, fontWeight: 850, textTransform: "uppercase" }}>{item}</div>
              </div>
            );
          })}
        </div>
      </div>
      <div style={{ position: "absolute", right: 0, top: 0, bottom: 0, width: "40%", padding: "190px 62px 100px", boxSizing: "border-box", background: "rgba(19,24,34,.94)", borderLeft: `3px solid ${brand.cyan}`, boxShadow: "-24px 0 70px rgba(0,0,0,.38)" }}>
        <div style={{ color: brand.cyan, fontSize: 26, fontWeight: 900, letterSpacing: 4 }}>{rightLabel}</div>
        <div style={{ marginTop: 46, display: "flex", flexDirection: "column", gap: 34 }}>
          {rightItems.slice(0, 5).map((item, index) => {
            const reveal = interpolate(frame, [8 + index * 9, 20 + index * 9], [0, 1], clamp);
            return (
              <div key={`${item}-${index}`} style={{ display: "flex", alignItems: "center", gap: 22, opacity: reveal, transform: `translateX(${interpolate(frame, [8 + index * 9, 20 + index * 9], [28, 0], clamp)}px)` }}>
                <div style={{ width: 50, height: 50, flexShrink: 0, display: "grid", placeItems: "center", border: `3px solid ${brand.cyan}`, color: brand.cyan, fontSize: 32, fontWeight: 900 }}>!</div>
                <div style={{ fontSize: 34, lineHeight: 1.2, fontWeight: 850, textTransform: "uppercase" }}>{item}</div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
