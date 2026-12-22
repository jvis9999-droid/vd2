export const brand = {
  obsidian: "#0B0E14",
  cyan: "#00D2FF",
  glass: "#131822",
  white: "#F8FAFC",
  slate: "#202938",
  muted: "#94A3B8",
  grid: "rgba(0,210,255,0.075)",
  amber: "#F59E0B",
  danger: "#FF4D4D",
  font: "Inter, Avenir Next, Segoe UI, Helvetica Neue, Arial, sans-serif",
} as const;

export const cadGrid = {
  backgroundImage:
    "linear-gradient(rgba(0,210,255,.075) 1px, transparent 1px), linear-gradient(90deg, rgba(0,210,255,.075) 1px, transparent 1px), radial-gradient(circle at 70% 20%, rgba(0,210,255,.08), transparent 42%)",
  backgroundSize: "48px 48px, 48px 48px, 100% 100%",
} as const;

export const clamp = {
  extrapolateLeft: "clamp",
  extrapolateRight: "clamp",
} as const;
