import { interpolate, useCurrentFrame } from "remotion";
import { brand, clamp } from "../theme";

export const PunchInStatCounter = ({
  fromValue = 0,
  toValue = 0,
  prefix = "",
  suffix = "",
  decimals = 0,
  label = "",
  position = "top-right",
}: {
  fromValue?: number;
  toValue?: number;
  prefix?: string;
  suffix?: string;
  decimals?: number;
  label?: string;
  position?: "top-right" | "center";
}) => {
  const frame = useCurrentFrame();
  const value = interpolate(frame, [0, 46], [fromValue, toValue], clamp);
  const scale = interpolate(frame, [0, 24, 38], [0.72, 1.08, 1], clamp);
  const opacity = interpolate(frame, [0, 10], [0, 1], clamp);
  const formatted = value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  const centered = position === "center";

  return (
    <div style={{ position: "absolute", inset: 0, pointerEvents: "none", fontFamily: brand.font }}>
      <div style={{
        position: "absolute",
        top: centered ? "50%" : 74,
        right: centered ? "auto" : 76,
        left: centered ? "50%" : "auto",
        transform: centered ? `translate(-50%, -50%) scale(${scale})` : `scale(${scale})`,
        transformOrigin: centered ? "center" : "top right",
        minWidth: centered ? 900 : 540,
        padding: "28px 34px",
        boxSizing: "border-box",
        textAlign: centered ? "center" : "right",
        background: "rgba(248,250,252,.96)",
        color: brand.obsidian,
        borderTop: `5px solid ${brand.cyan}`,
        boxShadow: "0 18px 60px rgba(0,0,0,.52)",
        opacity,
      }}>
        <div style={{ color: brand.obsidian, fontSize: centered ? 154 : 108, lineHeight: 1, fontWeight: 900, letterSpacing: -5, textShadow: "none" }}>
          {prefix}{formatted}{suffix}
        </div>
        <div style={{ marginTop: 20, color: brand.cyan, fontSize: 28, fontWeight: 900, letterSpacing: 4, textTransform: "uppercase" }}>{label}</div>
      </div>
    </div>
  );
};
