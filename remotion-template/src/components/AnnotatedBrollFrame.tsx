import { Video, Img, interpolate, useCurrentFrame, spring } from "remotion";

export const AnnotatedBrollFrame = ({
  media = "",
  headline = "Headline",
  detail = "Detail",
}: {
  media?: string;
  headline?: string;
  detail?: string;
}) => {
  const frame = useCurrentFrame();
  const isVideo = /\.(mp4|webm|ogg)$/i.test(media);
  const zoom = interpolate(frame, [0, 90], [1, 1.05]);
  const opacity = interpolate(frame, [0, 15, 90], [0, 1, 1]);
  const transform = `scale(${zoom})`;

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
      {isVideo ? (
        <Video
          src={media}
          muted
          loop
          style={{ width: "100%", height: "100%", objectFit: "cover", opacity }}
        />
      ) : (
        <Img
          src={media}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "cover",
            transform,
            opacity,
          }}
        />
      )}
      <div
        style={{
          position: "absolute",
          bottom: 0,
          left: 0,
          right: 0,
          background: "linear-gradient(to top, rgba(13, 15, 18, 0.85), transparent)",
          padding: 60,
          color: "#FFFFFF",
          display: "flex",
          flexDirection: "column",
          justifyContent: "flex-end",
          height: "100%",
        }}
      >
        <div
          style={{
            display: "inline-block",
            background: "#FACC15",
            color: "#0D0F12",
            padding: "6px 16px",
            borderRadius: 4,
            fontSize: 20,
            fontWeight: "bold",
            textTransform: "uppercase",
            letterSpacing: 1,
            marginBottom: 24,
            alignSelf: "flex-start",
          }}
        >
          {headline.toUpperCase()}
        </div>
        <div
          style={{
            fontSize: 36,
            fontWeight: "bold",
            color: "#FACC15",
            lineHeight: 1.25,
            maxWidth: 1400,
            textShadow: "0 2px 4px rgba(0,0,0,0.5)",
          }}
        >
          {detail}
        </div>
      </div>
    </div>
  );
};
