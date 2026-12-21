import { interpolate, useCurrentFrame } from "remotion";

export const TimelineYearRoll = ({
  years = [2020, 2021, 2022, 2023, 2024],
  currentYear = 0,
  eventTitle = "Event",
}: {
  years?: number[];
  currentYear?: number;
  eventTitle?: string;
}) => {
  const frame = useCurrentFrame();
  const activeIndex = Math.min(Math.max(currentYear, 0), years.length - 1);
  const activeYear = years[activeIndex];
  const show = interpolate(frame, [0, 90], [0, 1]);
  const x = interpolate(frame, [0, 90], [0, activeIndex * 280]);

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
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "relative",
          left: x,
          color: "#FACC15",
          fontSize: 96,
          fontWeight: "bold",
          textTransform: "uppercase",
          opacity: show,
          lineHeight: 1,
        }}
      >
        {activeYear}
      </div>
      <div
        style={{
          position: "relative",
          left: x,
          marginTop: 24,
          color: "#FACC15",
          fontSize: 48,
          textTransform: "uppercase",
          opacity: show,
        }}
      >
        {eventTitle}
      </div>
    </div>
  );
};
