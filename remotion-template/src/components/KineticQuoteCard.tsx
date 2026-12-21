import { interpolate, useCurrentFrame } from "remotion";

export const KineticQuoteCard = ({
  quote = "Justice delayed is justice denied.",
  keyWord = "justice",
  attribution = "— Counsel",
}: {
  quote?: string;
  keyWord?: string;
  attribution?: string;
}) => {
  const frame = useCurrentFrame();
  // Cap kinetic text to 6 words for fast, readable punch-card readability.
  const words = String(quote).trim().split(/\s+/);
  const capped = words.slice(0, 6).join(" ");
  const index = capped.indexOf(keyWord);
  const highlighted = index >= 0 && keyWord.length > 0;
  const parts = highlighted
    ? [
        capped.slice(0, index),
        capped.slice(index, index + keyWord.length),
        capped.slice(index + keyWord.length),
      ]
    : [capped];
  const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
  const translateY = interpolate(frame, [0, 20], [54, 0], clamp);
  const opacity = interpolate(frame, [0, 14], [0, 1], clamp);
  const lineWidth = interpolate(frame, [4, 30], [0, 520], clamp);

  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        alignItems: "center",
        padding: "190px 100px 230px",
        boxSizing: "border-box",
        color: "#F0F6FC",
        fontFamily: "Georgia, serif",
        textAlign: "center",
      }}
    >
      <div
        style={{
          width: lineWidth,
          height: 8,
          marginBottom: 42,
          background: "linear-gradient(90deg, transparent, #F59E0B, transparent)",
        }}
      />
      <div
        style={{
          fontSize: 72,
          lineHeight: 1.28,
          fontWeight: 700,
          maxWidth: 1500,
          opacity,
          transform: `translateY(${translateY}px)`,
          textShadow: "0 5px 22px rgba(0,0,0,.95)",
        }}
      >
        {parts.map((part, i) => (
          <span
            key={i}
            style={
              i === 1 && highlighted
                ? {
                    display: "inline-block",
                    background: "#F59E0B",
                    color: "#0D1117",
                    padding: "3px 14px",
                    borderRadius: 4,
                    textShadow: "none",
                    transform: `scale(${interpolate(frame, [10, 24], [0.82, 1], clamp)})`,
                  }
                : {}
            }
          >
            {part}
          </span>
        ))}
      </div>
      <div
        style={{
          marginTop: 42,
          color: "#F59E0B",
          fontFamily: "Arial, Helvetica, sans-serif",
          fontSize: 32,
          fontWeight: 800,
          letterSpacing: 2,
          textTransform: "uppercase",
          opacity: 0.95,
        }}
      >
        {attribution}
      </div>
    </div>
  );
};
