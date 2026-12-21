import { Img, interpolate, useCurrentFrame, staticFile } from "remotion";
import { brand, clamp } from "../theme";

export const QrCard = ({
  headline = "SCAN TO DOWNLOAD THE FREE AUDIT",
  subhead = "Pay-what-you-want U.S. homeowner policy exclusion audit",
  url = "gumroad.com/l/sinking-assets-policy-audit",
  qrImage = "assets/qr_code.png",
}: {
  headline?: string;
  subhead?: string;
  url?: string;
  qrImage?: string;
}) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 12], [0, 1], clamp);
  const scale = interpolate(frame, [0, 10], [0.9, 1], clamp);
  const src = staticFile(qrImage);

  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        background: brand.obsidian,
        opacity,
        transform: `scale(${scale})`,
        fontFamily: brand.font,
        color: brand.white,
      }}
    >
      <div
        style={{
          width: 360,
          height: 360,
          background: "#fff",
          border: "10px solid #fff",
          boxSizing: "border-box",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          marginBottom: 30,
        }}
      >
        <Img src={src} style={{ width: "100%", height: "100%", objectFit: "contain" }} />
      </div>
      <div style={{ fontSize: 36, fontWeight: 900, letterSpacing: -1, textAlign: "center", maxWidth: 900, lineHeight: 1.25 }}>
        {headline}
      </div>
      <div style={{ marginTop: 16, fontSize: 26, color: brand.muted, textAlign: "center", maxWidth: 820, lineHeight: 1.4 }}>
        {subhead}
      </div>
      <div style={{ marginTop: 26, color: brand.cyan, fontSize: 24, fontWeight: 800, letterSpacing: 2, textTransform: "uppercase" }}>
        {url}
      </div>
    </div>
  );
};
