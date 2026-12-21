import { interpolate, useCurrentFrame } from "remotion";
import { brand, cadGrid, clamp } from "../theme";

export const ThesisStatementCard = ({
  sentence = "A skyline can be finished before a city ever arrives.",
  text,
  highlight = "city ever arrives",
  eyebrow = "THE CENTRAL CONTRADICTION",
}: {
  sentence?: string;
  text?: string;
  highlight?: string;
  eyebrow?: string;
}) => {
  const frame = useCurrentFrame();
  const statement = text || sentence;
  const index = statement.indexOf(highlight);
  const parts = index >= 0 && highlight
    ? [statement.slice(0, index), statement.slice(index, index + highlight.length), statement.slice(index + highlight.length)]
    : [statement];
  const opacity = interpolate(frame, [0, 14], [0, 1], clamp);
  const translateY = interpolate(frame, [0, 24], [52, 0], clamp);
  const rule = interpolate(frame, [4, 30], [0, 360], clamp);

  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden", background: brand.obsidian, color: brand.white, fontFamily: brand.font }}>
      <div style={{ position: "absolute", inset: 0, ...cadGrid }} />
      <div style={{ position: "absolute", top: 0, left: 0, width: 18, height: "100%", background: brand.cyan }} />
      <div style={{ position: "absolute", inset: 0, padding: "92px 120px", boxSizing: "border-box", display: "flex", flexDirection: "column", justifyContent: "center" }}>
        <div style={{ color: brand.cyan, fontSize: 27, fontWeight: 900, letterSpacing: 6, textTransform: "uppercase" }}>{eyebrow}</div>
        <div style={{ width: rule, height: 5, margin: "30px 0 48px", background: brand.cyan }} />
        <div style={{ maxWidth: 1570, fontSize: 86, lineHeight: 1.14, fontWeight: 900, letterSpacing: -3, textTransform: "uppercase", opacity, transform: `translateY(${translateY}px)`, filter: "contrast(1.12) brightness(1.08)" }}>
          {parts.map((part, partIndex) => (
            <span key={partIndex} style={partIndex === 1 && index >= 0 ? { background: brand.cyan, color: brand.obsidian, padding: "0 16px", boxDecorationBreak: "clone" } : {}}>
              {part}
            </span>
          ))}
        </div>
        <div style={{ marginTop: 58, color: brand.muted, fontSize: 25, fontWeight: 800, letterSpacing: 4 }}>EVIDENCE LED</div>
      </div>
    </div>
  );
};
