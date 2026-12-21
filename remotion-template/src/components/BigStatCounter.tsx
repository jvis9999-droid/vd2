import { interpolate, useCurrentFrame } from "remotion";

export const BigStatCounter = ({
  counter = "0",
  subtitle = "",
}: {
  counter?: number | string;
  subtitle?: string;
}) => {
  const frame = useCurrentFrame();
  const value =
    typeof counter === "number"
      ? Math.floor(interpolate(frame, [0, 90], [0, counter]))
      : counter;

  return (
    <div
      style={{
        backgroundColor: "#0D0F12",
        width: "100%",
        height: "100%",
        minHeight: "1080px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        alignItems: "center",
      }}
    >
      <div
        style={{
          fontSize: 96,
          color: "#FACC15",
          fontWeight: "bold",
          textDecoration: "underline",
          textUnderlineOffset: 12,
          textDecorationColor: "#FACC15",
          textDecorationThickness: 4,
          lineHeight: 1,
        }}
      >
        {value}
      </div>
      <div
        style={{ color: "#FFFFFF", marginTop: 24, fontSize: 36 }}
      >
        {subtitle}
      </div>
    </div>
  );
};
