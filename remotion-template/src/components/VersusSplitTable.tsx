import { Img } from "remotion";

export const VersusSplitTable = ({
  leftImg = "",
  rightImg = "",
  leftLabel = "Before",
  rightLabel = "After",
}: {
  leftImg?: string;
  rightImg?: string;
  leftLabel?: string;
  rightLabel?: string;
}) => {
  return (
    <div
      style={{
        backgroundColor: "#0D0F12",
        width: "100%",
        height: "100%",
        minHeight: "1080px",
        display: "grid",
        gridTemplateColumns: "1fr 1fr",
        gap: 40,
        padding: 60,
        boxSizing: "border-box",
      }}
    >
      <div
        style={{
          border: "4px solid #FACC15",
          borderRadius: 12,
          padding: 20,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          height: "100%",
        }}
      >
        {leftImg ? (
          <Img
            src={leftImg}
            style={{ width: "100%", height: "100%", objectFit: "cover" }}
          />
        ) : null}
        <div style={{ color: "#FFFFFF", textAlign: "center", marginTop: 24, fontSize: 40 }}>
          {leftLabel}
        </div>
      </div>
      <div
        style={{
          border: "4px solid #FACC15",
          borderRadius: 12,
          padding: 20,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          height: "100%",
        }}
      >
        {rightImg ? (
          <Img
            src={rightImg}
            style={{ width: "100%", height: "100%", objectFit: "cover" }}
          />
        ) : null}
        <div style={{ color: "#FFFFFF", textAlign: "center", marginTop: 24, fontSize: 40 }}>
          {rightLabel}
        </div>
      </div>
      <div
        style={{
          gridColumn: "1 / -1",
          background: "rgba(250, 204, 21, 0.2)",
          borderRadius: 12,
          padding: 24,
          marginTop: 60,
          fontSize: 80,
          fontWeight: "bold",
          color: "#FACC15",
          textAlign: "center",
        }}
      >
        VS
      </div>
    </div>
  );
};
