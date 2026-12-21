import { useCallback, useEffect, useRef } from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { feature } from "topojson-client";
import * as d3Geo from "d3-geo";
import worldCountries from "../map-data/countries-50m";
import { brand, clamp } from "../theme";

const FOREST_CITY: [number, number] = [103.591, 1.336];
const SINGAPORE: [number, number] = [103.819, 1.352];
const JOHOR_CENTER: [number, number] = [103.750, 1.800];
const MALAYSIA_CENTER: [number, number] = [102.500, 4.200];
const MAP_WIDTH = 1920;
const MAP_HEIGHT = 1080;
const ISO3_TO_NUMERIC: Record<string, string> = { MYS: "458", SGP: "702" };
const COUNTRIES = (
  feature(worldCountries as any, (worldCountries as any).objects.countries) as any
).features as any[];

// Real geographic silhouette paths (simplified SVG paths, lat/lng pairs).
// Coordinates are [longitude, latitude] pairs that trace each territory's outline.
const MALAYSIA_PENINSULAR: [number, number][] = [
  [100.300, 6.500], [100.100, 6.000], [100.050, 5.600], [100.200, 5.100],
  [100.900, 4.700], [101.500, 4.100], [101.900, 3.700], [102.300, 3.300],
  [102.700, 3.000], [103.100, 2.700], [103.500, 2.500], [103.800, 2.300],
  [104.100, 2.100], [104.500, 1.900], [104.900, 1.800], [105.300, 1.700],
  [105.600, 1.600], [105.800, 1.500], [105.900, 1.400], [106.000, 1.300],
  [105.900, 1.200], [105.700, 1.100], [105.500, 1.000], [105.200, 0.900],
  [104.900, 0.800], [104.500, 0.700], [104.000, 0.900], [103.600, 1.100],
  [103.400, 1.300], [103.200, 1.450], [102.800, 1.500], [102.300, 1.400],
  [101.900, 1.400], [101.500, 1.500], [101.000, 1.800], [100.500, 2.500],
  [100.300, 3.200], [100.200, 4.000], [100.400, 4.700], [100.700, 5.300],
  [100.900, 5.900], [100.800, 6.400], [100.500, 6.700], [100.300, 6.500],
];

// Johor state outline (southern Malay Peninsula, around Forest City / Iskandar Puteri)
const JOHOR_OUTLINE: [number, number][] = [
  [102.700, 1.900], [103.000, 1.700], [103.400, 1.500], [103.800, 1.350],
  [104.200, 1.250], [104.400, 1.350], [104.500, 1.550], [104.300, 1.850],
  [104.100, 2.200], [103.700, 2.500], [103.300, 2.700], [102.900, 2.800],
  [102.600, 2.600], [102.500, 2.300], [102.700, 1.900],
];

// Singapore island outline (simplified)
const SINGAPORE_OUTLINE: [number, number][] = [
  [103.600, 1.460], [103.750, 1.440], [103.900, 1.420], [104.000, 1.400],
  [104.050, 1.350], [104.000, 1.280], [103.900, 1.240], [103.750, 1.220],
  [103.650, 1.240], [103.550, 1.280], [103.500, 1.350], [103.600, 1.460],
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
  location = "FOREST CITY, JOHOR",
  region = "JOHOR STRAIT",
  fromLabel = "FOREST CITY",
  toLabel = "SINGAPORE",
  distance = "",
  relationship = "INTERNATIONAL BORDER",
  lat,
  lng,
  centerLat,
  centerLng,
  iso3 = "MYS",
}: MapProps) => {
  const frame = useCurrentFrame();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const target: [number, number] = [lng ?? FOREST_CITY[0], lat ?? FOREST_CITY[1]];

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

  const drawLandmass = (ctx: CanvasRenderingContext2D, mode: string) => {
    // Real geographic silhouettes (vector paths fitted to canvas regions).
    if (mode === "country") {
      // Peninsular Malaysia silhouette, centered-left.
      const pts = fitPathToBox(MALAYSIA_PENINSULAR, [200, 500, 900, 420]);
      drawSilhouettePath(ctx, pts);
      ctx.fillStyle = "#334155";
      ctx.fill();
      ctx.strokeStyle = brand.cyan;
      ctx.lineWidth = 5;
      ctx.shadowColor = "rgba(0,210,255,.45)";
      ctx.shadowBlur = 16;
      ctx.stroke();
      ctx.shadowBlur = 0;
      return;
    }

    if (mode === "beacon") {
      // Johor state outline, centered on the Johor Strait / Forest City area.
      const pts = fitPathToBox(JOHOR_OUTLINE, [450, 420, 700, 380]);
      drawSilhouettePath(ctx, pts);
      ctx.fillStyle = "#334155";
      ctx.fill();
      ctx.strokeStyle = brand.cyan;
      ctx.lineWidth = 5;
      ctx.shadowColor = "rgba(0,210,255,.45)";
      ctx.shadowBlur = 16;
      ctx.stroke();
      ctx.shadowBlur = 0;
      // Singapore beacon marker (small silhouette to the south-east).
      const sgPts = fitPathToBox(SINGAPORE_OUTLINE, [1080, 700, 260, 160]);
      drawSilhouettePath(ctx, sgPts);
      ctx.fillStyle = "#475569";
      ctx.fill();
      ctx.strokeStyle = brand.cyan;
      ctx.lineWidth = 3;
      ctx.stroke();
      return;
    }

    if (mode === "route") {
      // Johor silhouette (origin) + Singapore silhouette (destination).
      const johorPts = fitPathToBox(JOHOR_OUTLINE, [350, 450, 560, 340]);
      drawSilhouettePath(ctx, johorPts);
      ctx.fillStyle = "#334155";
      ctx.fill();
      ctx.strokeStyle = brand.cyan;
      ctx.lineWidth = 5;
      ctx.shadowColor = "rgba(0,210,255,.45)";
      ctx.shadowBlur = 16;
      ctx.stroke();
      ctx.shadowBlur = 0;

      const sgPts = fitPathToBox(SINGAPORE_OUTLINE, [1050, 560, 320, 200]);
      drawSilhouettePath(ctx, sgPts);
      ctx.fillStyle = "#334155";
      ctx.fill();
      ctx.strokeStyle = brand.cyan;
      ctx.lineWidth = 5;
      ctx.shadowColor = "rgba(0,210,255,.45)";
      ctx.shadowBlur = 16;
      ctx.stroke();
      ctx.shadowBlur = 0;
      return;
    }

    // Default fallback: Johor silhouette.
    const pts = fitPathToBox(JOHOR_OUTLINE, [450, 420, 700, 380]);
    drawSilhouettePath(ctx, pts);
    ctx.fillStyle = "#334155";
    ctx.fill();
    ctx.strokeStyle = brand.cyan;
    ctx.lineWidth = 5;
    ctx.shadowColor = "rgba(0,210,255,.45)";
    ctx.shadowBlur = 16;
    ctx.stroke();
    ctx.shadowBlur = 0;
  };

  const drawBeacon = (ctx: CanvasRenderingContext2D, p: [number, number]) => {
    const pulse = interpolate(frame % 60, [0, 30, 60], [0.85, 1.55, 0.85], clamp);
    ctx.beginPath();
    ctx.arc(p[0], p[1], 32 * pulse, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(0,210,255,.25)";
    ctx.fill();
    ctx.beginPath();
    ctx.arc(p[0], p[1], 11, 0, Math.PI * 2);
    ctx.fillStyle = brand.cyan;
    ctx.fill();
  };

  const drawRouteArc = (ctx: CanvasRenderingContext2D, p1: [number, number], p2: [number, number]) => {
    const reveal = interpolate(frame, [0, 45], [0, 1], clamp);
    const mid: [number, number] = [(p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2 - 150];
    const end: [number, number] = [
      (1 - reveal) * (1 - reveal) * p1[0] + 2 * (1 - reveal) * reveal * mid[0] + reveal * reveal * p2[0],
      (1 - reveal) * (1 - reveal) * p1[1] + 2 * (1 - reveal) * reveal * mid[1] + reveal * reveal * p2[1],
    ];
    ctx.beginPath();
    ctx.moveTo(p1[0], p1[1]);
    ctx.quadraticCurveTo(mid[0], mid[1], end[0], end[1]);
    ctx.strokeStyle = brand.cyan;
    ctx.lineWidth = 8;
    ctx.setLineDash([34, 24]);
    ctx.lineDashOffset = -frame * 2;
    ctx.shadowColor = brand.cyan;
    ctx.shadowBlur = 22;
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.shadowBlur = 0;
    ctx.beginPath();
    ctx.arc(p2[0], p2[1], 12, 0, Math.PI * 2);
    ctx.fillStyle = brand.cyan;
    ctx.fill();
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

    if (mode === "country") {
      const targetCountry = COUNTRIES.find(
        (country) => String(country.id) === (ISO3_TO_NUMERIC[iso3] || iso3),
      ) || COUNTRIES.find((country) => country.properties?.name === location);
      if (!targetCountry) throw new Error(`world-atlas country not found: ${iso3}`);

      const projection = d3Geo.geoMercator().fitExtent(
        [[150, 270], [MAP_WIDTH - 150, MAP_HEIGHT - 100]],
        targetCountry,
      );
      const path = d3Geo.geoPath(projection, ctx);
      ctx.beginPath();
      path(targetCountry);
      ctx.fillStyle = "#334155";
      ctx.fill();
      ctx.strokeStyle = brand.cyan;
      ctx.lineWidth = 6;
      ctx.shadowColor = "rgba(0,210,255,.42)";
      ctx.shadowBlur = 18;
      ctx.stroke();
      ctx.shadowBlur = 0;

      const centroid = projection(d3Geo.geoCentroid(targetCountry));
      if (centroid) {
        const pulse = interpolate(frame % 60, [0, 30, 60], [0.85, 1.4, 0.85], clamp);
        ctx.beginPath();
        ctx.arc(centroid[0], centroid[1], 30 * pulse, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(0,210,255,.22)";
        ctx.fill();
        ctx.beginPath();
        ctx.arc(centroid[0], centroid[1], 10, 0, Math.PI * 2);
        ctx.fillStyle = brand.cyan;
        ctx.fill();
      }
      return;
    }

    // Beacon / route modes — vector coastline silhouettes fitted to the canvas
    // box so no blank/placeholder map ever renders (no external tile dependency).
    drawLandmass(ctx, mode);

    const [cx, cy] = mercator(target[0], target[1]);
    const p1: [number, number] = [cx, cy];
    drawBeacon(ctx, p1);

    if (mode === "route") {
      const [sx, sy] = mercator(SINGAPORE[0], SINGAPORE[1]);
      const p2: [number, number] = [sx, sy];
      drawRouteArc(ctx, p1, p2);
    }
  }, [frame, mode, iso3, location, target[0], target[1]]);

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
        {mode === "country" ? "NATURAL EARTH / WORLD ATLAS" : "CARTOGRAPHY / JOHOR STRAIT"}
      </div>
    </div>
  );
};
