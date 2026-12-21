import { interpolate, useCurrentFrame } from "remotion";

export const AnimatedBarChart = ({
  data = [{ label: "Item", value: 1, source: "Source" }],
}: {
  data?: { label: string; value: number; source: string }[];
}) => {
  const frame = useCurrentFrame();
  const rows = Array.isArray(data) && data.length ? data : [{ label: "Item", value: 1, source: "Source" }];
  const maxValue = Math.max(1, ...rows.map((row) => Math.abs(Number(row.value) || 0)));
  const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        padding: "210px 150px 230px",
        boxSizing: "border-box",
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        gap: 42,
        color: "#F0F6FC",
        fontFamily: "Arial, Helvetica, sans-serif",
      }}
    >
      {rows.map((row, index) => {
        const value = Number(row.value) || 0;
        const targetWidth = Math.max(2, (Math.abs(value) / maxValue) * 100);
        const width = interpolate(frame, [index * 7, 42 + index * 7], [0, targetWidth], clamp);
        const color = index === 0 ? "#F59E0B" : index === 1 ? "#EF4444" : "#F0F6FC";
        return (
          <div key={`${row.label}-${index}`} style={{ display: "flex", alignItems: "center", gap: 34 }}>
            <div style={{ width: 250, flexShrink: 0, textAlign: "right" }}>
              <div style={{ fontSize: 34, fontWeight: 900, textTransform: "uppercase" }}>{row.label}</div>
              <div style={{ marginTop: 8, color: "#C9D1D9", fontSize: 24 }}>{row.source}</div>
            </div>
            <div
              style={{
                position: "relative",
                flex: 1,
                height: 92,
                background: "rgba(13,17,23,.78)",
                border: "2px solid rgba(240,246,252,.24)",
                boxShadow: "0 6px 24px rgba(0,0,0,.45)",
              }}
            >
              <div
                style={{
                  width: `${width}%`,
                  height: "100%",
                  background: `linear-gradient(90deg, ${color}BB, ${color})`,
                  boxShadow: `0 0 26px ${color}66`,
                }}
              />
              <div
                style={{
                  position: "absolute",
                  right: 22,
                  top: 14,
                  color: value / maxValue > 0.72 ? "#0D1117" : "#F0F6FC",
                  fontSize: 42,
                  fontWeight: 900,
                  textShadow: value / maxValue > 0.72 ? "none" : "0 3px 10px #000",
                }}
              >
                {value}%
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
};
