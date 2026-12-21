import { interpolate, useCurrentFrame } from "remotion";

export const LegalDocHighlight = ({
  sentence = "The plaintiff shall be liable for all damages incurred.",
  highlightIdx = [2, 3],
}: {
  sentence?: string;
  highlightIdx?: number[];
}) => {
  const frame = useCurrentFrame();
  const words = sentence.split(" ");
  const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
  const opacity = interpolate(frame, [0, 14], [0, 1], clamp);
  const translateY = interpolate(frame, [0, 20], [38, 0], clamp);

  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        justifyContent: "center",
        alignItems: "center",
        padding: "190px 150px 230px",
        boxSizing: "border-box",
        fontFamily: "Georgia, serif",
        color: "#F0F6FC",
      }}
    >
      <div
        style={{
          width: "100%",
          padding: "64px 72px",
          boxSizing: "border-box",
          background: "rgba(13,17,23,.86)",
          border: "2px solid rgba(245,158,11,.48)",
          borderLeft: "12px solid #F59E0B",
          boxShadow: "0 18px 60px rgba(0,0,0,.65)",
          opacity,
          transform: `translateY(${translateY}px)`,
        }}
      >
        <div
          style={{
            marginBottom: 32,
            color: "#F59E0B",
            fontFamily: "Arial, Helvetica, sans-serif",
            fontSize: 24,
            fontWeight: 900,
            letterSpacing: 4,
            textTransform: "uppercase",
          }}
        >
          PRIMARY DOCUMENT / EXCERPT
        </div>
        <div style={{ fontSize: 50, lineHeight: 1.55 }}>
          {words.map((word, index) => {
            const highlighted = highlightIdx.includes(index);
            const highlightOpacity = highlighted
              ? interpolate(frame, [10 + index, 24 + index], [0, 1], clamp)
              : 0;
            return (
              <span key={`${word}-${index}`} style={{ marginRight: 14 }}>
                <span
                  style={{
                    backgroundColor: highlighted ? `rgba(245,158,11,${0.72 * highlightOpacity})` : "transparent",
                    color: highlighted ? "#FFFFFF" : "#F0F6FC",
                    padding: highlighted ? "2px 8px" : 0,
                    borderRadius: 3,
                    fontWeight: highlighted ? 700 : 400,
                  }}
                >
                  {word}
                </span>
              </span>
            );
          })}
        </div>
      </div>
    </div>
  );
};
