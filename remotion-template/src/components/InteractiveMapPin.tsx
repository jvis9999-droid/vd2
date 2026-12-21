import { interpolate, useCurrentFrame } from "remotion";

export const InteractiveMapPin = ({
  lat = 33.7447,
  lng = -118.3739,
  location = "Rancho Palos Verdes, CA",
  distance = "0.0 mi",
}: {
  lat?: number;
  lng?: number;
  location?: string;
  distance?: string;
}) => {
  const frame = useCurrentFrame();
  const pulse = interpolate(frame, [0, 45, 90], [1, 1.8, 1]);
  const ringOpacity = interpolate(frame, [0, 45, 90], [1, 0, 1]);
  const scale = interpolate(frame, [0, 30, 90], [1, 1.4, 1]);

  // Map projection: normalize lat/lng to 0-100% within the frame
  const x = ((lng + 180) / 360) * 100;
  const y = ((90 - lat) / 180) * 100;

  return (
    <div
      style={{
        backgroundColor: "rgba(13,17,23,.18)",
        width: "100%",
        height: "100%",
        minHeight: "1080px",
        color: "#FFFFFF",
        position: "relative",
        overflow: "hidden",
      }}
    >
      {/* Dark vector map grid */}
      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          width: "100%",
          height: "100%",
          backgroundImage:
            "linear-gradient(#FACC15 1px, transparent 1px), linear-gradient(90deg, #FACC15 1px, transparent 1px)",
          backgroundSize: "120px 120px",
          opacity: 0.15,
          pointerEvents: "none",
        }}
      />
      {/* Glowing radar rings emanating from pin */}
      <div
        style={{
          position: "absolute",
          left: `${x}%`,
          top: `${y}%`,
          transform: `translate(-50%, -50%) scale(${pulse})`,
          width: 120,
          height: 120,
          border: "2px solid #FACC15",
          borderRadius: "50%",
          opacity: ringOpacity,
          pointerEvents: "none",
          animation: "none",
        }}
      />
      <div
        style={{
          position: "absolute",
          left: `${x}%`,
          top: `${y}%`,
          transform: `translate(-50%, -50%) scale(${pulse * 0.7})`,
          width: 200,
          height: 200,
          border: "1px solid rgba(250, 204, 21, 0.3)",
          borderRadius: "50%",
          opacity: ringOpacity * 0.6,
          pointerEvents: "none",
        }}
      />
      {/* Animated pin marker */}
      <div
        style={{
          position: "absolute",
          left: `${x}%`,
          top: `${y}%`,
          transform: `translate(-50%, -50%) scale(${scale})`,
          width: 40,
          height: 40,
          background: "#FACC15",
          border: "3px solid #0D0F12",
          borderRadius: "50% 50% 50% 0",
          transformOrigin: "bottom",
          boxShadow: "0 0 30px rgba(250, 204, 21, 0.6), 0 0 60px rgba(250, 204, 21, 0.3)",
          zIndex: 10,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: `${x}%`,
          top: `${y}%`,
          transform: "translate(-50%, -150%)",
          fontSize: 32,
          fontWeight: "bold",
          color: "#FACC15",
          whiteSpace: "normal",
          textAlign: "center",
          textShadow: "0 2px 4px rgba(0,0,0,0.8)",
          zIndex: 10,
          width: 200,
        }}
      >
        {location}
      </div>
      <div
        style={{
          position: "absolute",
          left: `${x}%`,
          top: `${y}%`,
          transform: "translate(-50%, -105%)",
          fontSize: 24,
          color: "#FFFFFF",
          opacity: 0.9,
          whiteSpace: "normal",
          textAlign: "center",
          zIndex: 10,
        }}
      >
        {distance}
      </div>
    </div>
  );
};
