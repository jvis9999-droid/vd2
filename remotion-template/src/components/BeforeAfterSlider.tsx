export const BeforeAfterSlider = ({
  beforeImg = "",
  afterImg = "",
}: {
  beforeImg?: string;
  afterImg?: string;
}) => {
  return (
    <div
      style={{
        backgroundColor: "#0D0F12",
        width: "100%",
        height: "100%",
        minHeight: "1080px",
        position: "relative",
        overflow: "hidden",
      }}
    >
      <img
        src={beforeImg}
        alt="Before"
        style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
      />
      <div
        style={{
          position: "absolute",
          left: 0,
          top: 0,
          bottom: 0,
          width: "50%",
          overflow: "hidden",
        }}
      >
        <img
          src={afterImg}
          alt="After"
          style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
        />
      </div>
      <div
        style={{
          position: "absolute",
          left: "50%",
          top: 0,
          bottom: 0,
          width: 6,
          background: "#FACC15",
          transform: "translateX(-50%)",
          pointerEvents: "none",
          boxShadow: "0 0 20px #FACC15",
        }}
      />
    </div>
  );
};
