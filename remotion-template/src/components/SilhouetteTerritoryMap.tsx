import { useCallback, useEffect, useRef } from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { brand, clamp } from "../theme";

// North Sea satellite/bathymetric coordinates
const NORTH_SEA_BEACON: [number, number] = [2.0, 58.0]; // 58°N 02°E - North Sea saturation diving location
const MAP_WIDTH = 1920;
const MAP_HEIGHT = 1080;

// North Sea coastline outline (simplified major landmasses around the North Sea)
const UK_OUTLINE: [number, number][] = [
  [-5.5, 50.0], [-5.0, 51.5], [-4.5, 52.5], [-3.0, 53.5], [-3.5, 54.5],
  [-5.0, 55.5], [-5.5, 56.5], [-5.0, 57.5], [-3.5, 58.5], [-2.0, 57.5],
  [-1.0, 54.5], [0.5, 53.5], [1.5, 52.5], [1.0, 51.5], [0.0, 51.0],
  [-1.5, 50.5], [-3.0, 50.0], [-5.5, 50.0],
];

const NORWAY_OUTLINE: [number, number][] = [
  [5.0, 58.0], [5.5, 59.0], [6.0, 60.0], [6.5, 61.0], [7.0, 62.0],
  [7.5, 61.0], [7.0, 60.0], [6.5, 59.0], [6.0, 58.0], [5.5, 57.5],
  [5.0, 58.0],
];

const DENMARK_OUTLINE: [number, number][] = [
  [8.0, 55.0], [8.5, 55.5], [9.5, 56.0], [10.5, 56.5], [10.0, 57.5],
  [9.0, 57.5], [8.5, 57.0], [8.0, 56.0], [8.0, 55.0],
];

const NETHERLANDS_OUTLINE: [number, number][] = [
  [3.5, 51.5], [4.5, 52.0], [5.5, 52.5], [6.5, 53.0], [7.0, 53.5],
  [6.5, 52.5], [5.5, 52.0], [4.5, 51.5], [3.5, 51.5],
];

// North Sea bathymetric contours (depth shading zones)
const BATHYMETRIC_CONTOURS: [number, number][][] = [
  // 100m contour (shallow shelf)
  [[1.0, 54.0], [2.5, 55.0], [4.0, 56.0], [5.0, 57.0], [5.5, 58.0]],
  // 200m contour (mid shelf)
  [[0.5, 53.5], [2.0, 54.5], [3.5, 55.5], [4.5, 56.5], [5.0, 57.5], [5.2, 58.5]],
  // 300m contour (North Sea center - our diving depth)
  [[0.0, 53.0], [1.5, 54.0], [3.0, 55.0], [4.0, 56.0], [4.5, 57.0], [4.8, 58.0], [5.0, 59.0]],
];

// Simple mercator projection for lat/lng -> canvas pixels (no WebGL dependency)
const mercator = (lon: number, lat: number): [number, number] => {
  const x = ((lon + 180) / 360) * MAP_WIDTH;
  const y =
    (MAP_HEIGHT / 2) -
    (MAP_WIDTH * Math.log(Math.tan((Math.PI / 4) + (lat * Math.PI) / 360))) / (2 * Math.PI);
  return [x, y];
};

// Transform a set of [lon, lat] points into canvas-space points, fit to a box.
function fitPathToBox(points: [number, number][], box: [number, number, number, number]): [number, number][] {
  const [bx, by, bw, bh] = box;
  let minLon = Infinity, maxLon = -Infinity, minLat = Infinity, maxLat = -Infinity;
  for (const [lon, lat] of points) {
    minLon = Math.min(minLon, lon); maxLon = Math.max(maxLon, lon);
    minLat = Math.min(minLat, lat); maxLat = Math.max(maxLat, lat);
  }
  const spanLon = maxLon - minLon || 1;
  const spanLat = maxLat - minLat || 1;
  return points.map(([lon, lat]) => {
    const u = (lon - minLon) / spanLon;
    const v = (lat - minLat) / spanLat;
    return [bx + u * bw, by + (1 - v) * bh];
  });
}

type MapProps = {
  mode?: "beacon" | "route" | "country";
  location?: string;
  region?: string;
  fromLabel?: string;
  toLabel?: string;
  distance?: string;
  relationship?: string;
  lat?: number;
  lng?: number;
  centerLat?: number;
  centerLng?: number;
  iso3?: string;
};

export const SilhouetteTerritoryMap = ({
  mode = "beacon",
  location = "NORWEGIAN SECTOR / NORTH SEA",
  region = "NORTH SEA",
  fromLabel = "NORTH SEA",
  toLabel = "SATURATION DIVE SITE",
  distance = "300 METERS DEPTH",
  relationship = "58°N 02°E",
  lat = 58.0,
  lng = 2.0,
  centerLat = 58.0,
  centerLng = 2.0,
  iso3 = "NOR",
}: MapProps) => {
  const frame = useCurrentFrame();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const target: [number, number] = [lng ?? NORTH_SEA_BEACON[0], lat ?? NORTH_SEA_BEACON[1]];

  const drawSilhouettePath = (ctx: CanvasRenderingContext2D, points: [number, number][]) => {
    if (!points.length) return;
    ctx.beginPath();
    const [first] = points;
    ctx.moveTo(first[0], first[1]);
    for (let i = 1; i < points.length; i++) {
      ctx.lineTo(points[i][0], points[i][1]);
    }
    ctx.closePath();
  };

  const drawBathymetricContours = (ctx: CanvasRenderingContext2D) => {
    // Draw depth contour lines as subtle blue-gray shading
    BATHYMETRIC_CONTOURS.forEach((contour, idx) => {
      const pts = fitPathToBox(contour, [200, 200, 1500, 700]);
      ctx.beginPath();
      if (pts.length > 0) {
        ctx.moveTo(pts[0][0], pts[0][1]);
        for (let i = 1; i < pts.length; i++) {
          ctx.lineTo(pts[i][0], pts[i][1]);
        }
        ctx.strokeStyle = idx === 2 ? "rgba(100,150,200,.35)" : "rgba(80,120,170,.25)"; // 300m contour is slightly brighter
        ctx.lineWidth = idx === 2 ? 3 : 2;
        ctx.setLineDash(idx === 2 ? [12, 8] : [6, 6]);
        ctx.stroke();
        ctx.setLineDash([]);
      }
    });
  };

  const drawLandmass = (ctx: CanvasRenderingContext2D, mode: string) => {
    // North Sea satellite view - draw surrounding landmasses with dark blue-gray fill
    // UK
    const ukPts = fitPathToBox(UK_OUTLINE, [100, 100, 500, 800]);
    drawSilhouettePath(ctx, ukPts);
    ctx.fillStyle = "#1a2332";
    ctx.fill();
    ctx.strokeStyle = "rgba(100,150,200,.3)";
    ctx.lineWidth = 2;
    ctx.stroke();

    // Norway
    const norwayPts = fitPathToBox(NORWAY_OUTLINE, [1400, 50, 300, 400]);
    drawSilhouettePath(ctx, norwayPts);
    ctx.fillStyle = "#1a2332";
    ctx.fill();
    ctx.strokeStyle = "rgba(100,150,200,.3)";
    ctx.lineWidth = 2;
    ctx.stroke();

    // Denmark
    const denmarkPts = fitPathToBox(DENMARK_OUTLINE, [1200, 550, 200, 250]);
    drawSilhouettePath(ctx, denmarkPts);
    ctx.fillStyle = "#1a2332";
    ctx.fill();
    ctx.strokeStyle = "rgba(100,150,200,.3)";
    ctx.lineWidth = 2;
    ctx.stroke();

    // Netherlands
    const nlPts = fitPathToBox(NETHERLANDS_OUTLINE, [500, 650, 250, 180]);
    drawSilhouettePath(ctx, nlPts);
    ctx.fillStyle = "#1a2332";
    ctx.fill();
    ctx.strokeStyle = "rgba(100,150,200,.3)";
    ctx.lineWidth = 2;
    ctx.stroke();

    // Add bathymetric depth contours
    drawBathymetricContours(ctx);
  };

  const drawBeacon = (ctx: CanvasRenderingContext2D, p: [number, number]) => {
    // Pulsing red locator ring (Section 10 style - red trajectory with locator circles)
    const pulse = interpolate(frame % 60, [0, 30, 60], [0.85, 1.65, 0.85], clamp);
    ctx.beginPath();
    ctx.arc(p[0], p[1], 38 * pulse, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(255,77,77,.2)"; // Safety Red - pulsing outer ring
    ctx.fill();
    ctx.beginPath();
    ctx.arc(p[0], p[1], 14, 0, Math.PI * 2);
    ctx.fillStyle = "#FF4D4D"; // Safety Red solid core
    ctx.fill();
    // Red coordinate pin
    ctx.beginPath();
    ctx.arc(p[0], p[1], 6, 0, Math.PI * 2);
    ctx.fillStyle = "#FFFFFF";
    ctx.fill();
  };

  const drawRouteArc = (ctx: CanvasRenderingContext2D, p1: [number, number], p2: [number, number]) => {
    // Section 10 curved red geodesic trajectory lines with dashed progression markers
    const reveal = interpolate(frame, [0, 45], [0, 1], clamp);
    const mid: [number, number] = [(p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2 - 120];
    const end: [number, number] = [
      (1 - reveal) * (1 - reveal) * p1[0] + 2 * (1 - reveal) * reveal * mid[0] + reveal * reveal * p2[0],
      (1 - reveal) * (1 - reveal) * p1[1] + 2 * (1 - reveal) * reveal * mid[1] + reveal * reveal * p2[1],
    ];
    ctx.beginPath();
    ctx.moveTo(p1[0], p1[1]);
    ctx.quadraticCurveTo(mid[0], mid[1], end[0], end[1]);
    ctx.strokeStyle = "#FF4D4D"; // Safety Red curved geodesic
    ctx.lineWidth = 6;
    ctx.setLineDash([28, 18]);
    ctx.lineDashOffset = -frame * 1.8;
    ctx.shadowColor = "rgba(255,77,77,.5)";
    ctx.shadowBlur = 16;
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.shadowBlur = 0;
    // Red destination circle marker
    ctx.beginPath();
    ctx.arc(p2[0], p2[1], 10, 0, Math.PI * 2);
    ctx.fillStyle = "#FF4D4D";
    ctx.fill();
    ctx.strokeStyle = "#FFFFFF";
    ctx.lineWidth = 2;
    ctx.stroke();
  };

  const drawOverlay = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    if (canvas.width !== MAP_WIDTH) canvas.width = MAP_WIDTH;
    if (canvas.height !== MAP_HEIGHT) canvas.height = MAP_HEIGHT;
    ctx.clearRect(0, 0, MAP_WIDTH, MAP_HEIGHT);
    ctx.lineJoin = "round";
    ctx.lineCap = "round";

    // North Sea bathymetric satellite view for all modes
    // Draw dark ocean background
    const gradient = ctx.createLinearGradient(0, 0, 0, MAP_HEIGHT);
    gradient.addColorStop(0, "#0a1018");
    gradient.addColorStop(0.5, "#0d1420");
    gradient.addColorStop(1, "#0a1018");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, MAP_WIDTH, MAP_HEIGHT);

    drawLandmass(ctx, mode);

    const [cx, cy] = mercator(target[0], target[1]);
    const p1: [number, number] = [cx, cy];
    drawBeacon(ctx, p1);

    if (mode === "route") {
      // North Sea route: from support vessel location to saturation dive site
      const routeStart: [number, number] = mercator(2.5, 57.0);
      const p2: [number, number] = [cx, cy];
      drawRouteArc(ctx, routeStart, p2);
    }
  }, [frame, mode, target[0], target[1]]);

  useEffect(() => {
    drawOverlay();
  }, [drawOverlay]);

  const title = mode === "route" ? `${fromLabel} → ${toLabel}` : location;
  const subtitle = mode === "country" ? `COUNTRY SILHOUETTE / ${iso3}` : region;

  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden", background: brand.obsidian, color: brand.white, fontFamily: brand.font }}>
      <canvas ref={canvasRef} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", zIndex: 2, pointerEvents: "none" }} />
      <div style={{ position: "absolute", top: 52, left: 76, zIndex: 20, maxWidth: 1500, paddingLeft: 20, borderLeft: `6px solid ${brand.cyan}`, textTransform: "uppercase", textShadow: "0 3px 14px rgba(0,0,0,.95)" }}>
        <div style={{ color: brand.cyan, fontSize: 25, fontWeight: 900, letterSpacing: 4 }}>CARTOGRAPHY / {mode.toUpperCase()}</div>
        <div style={{ marginTop: 8, fontSize: 48, fontWeight: 900 }}>{title}</div>
        {subtitle ? <div style={{ marginTop: 6, color: brand.cyan, fontSize: 27, fontWeight: 900, letterSpacing: 3 }}>{subtitle}</div> : null}
        {distance ? <div style={{ marginTop: 8, fontSize: 29, fontWeight: 900 }}>{distance}</div> : null}
        {relationship ? <div style={{ marginTop: 4, color: "rgba(248,250,252,.82)", fontSize: 21, fontWeight: 800 }}>{relationship}</div> : null}
      </div>
      <div style={{ position: "absolute", zIndex: 20, left: 24, bottom: 20, color: "rgba(248,250,252,.72)", background: "rgba(11,14,20,.78)", padding: "7px 10px", fontSize: 17, fontWeight: 700 }}>
        {mode === "country" ? "BATHYMETRIC / NORTH SEA" : "SATELLITE / NORTH SEA"}
      </div>
    </div>
  );
};
