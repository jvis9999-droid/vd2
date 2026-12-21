import { getInputProps, Img, staticFile } from "remotion";
import { brand, cadGrid } from "./theme";

const source = (media?: string) => {
  if (!media) return "";
  const value = media.replace(/\\/g, "/").replace(/^public\//, "");
  return /^(https?:|data:|blob:)/.test(value) ? value : staticFile(value);
};

const twoLines = (value: string) => {
  const words = value.trim().split(/\s+/);
  if (words.length < 2) return [value, "INVESTIGATED"];
  const middle = Math.ceil(words.length / 2);
  return [words.slice(0, middle).join(" "), words.slice(middle).join(" ")];
};

export const Thumbnail = () => {
  const input = getInputProps() as any;
  const config = input.thumbnail || {};
  const scenes = Array.isArray(input.scenes) ? input.scenes : [];
  const mediaScene = scenes.find((scene: any) => scene.poster || (scene.media && !/\.(mp4|webm|mov)$/i.test(scene.media))) || {};
  const media = config.image || mediaScene.poster || mediaScene.media;
  const src = source(media);
  const location = String(config.location || input.location || input.title || "LOCATION").toUpperCase();
  const lines = config.headline_lines || twoLines(String(config.headline || input.subtitle || input.title || "THE STORY BEHIND THE SITE"));

  return (
    <div style={{ position: "relative", width: 1280, height: 720, overflow: "hidden", background: brand.obsidian, color: brand.white, fontFamily: brand.font }}>
      {src ? <Img src={src} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover", transform: "scale(1.05)", filter: "contrast(1.08) saturate(.86)" }} /> : <div style={{ position: "absolute", inset: 0, ...cadGrid }} />}
      <div style={{ position: "absolute", inset: 0, background: "linear-gradient(90deg, rgba(11,14,20,.96) 0%, rgba(11,14,20,.76) 50%, rgba(11,14,20,.22) 100%), linear-gradient(0deg, rgba(11,14,20,.95), transparent 62%)" }} />
      <div style={{ position: "absolute", inset: 0, border: "12px solid rgba(0,210,255,.34)" }} />
      <div style={{ position: "absolute", top: 46, left: 52, padding: "14px 22px", background: brand.cyan, color: brand.obsidian, fontSize: 28, fontWeight: 950, letterSpacing: 3 }}>BREAKING {location}</div>
      {config.stat ? <div style={{ position: "absolute", top: 138, right: 54, padding: "20px 26px", textAlign: "right", background: "rgba(11,14,20,.82)", borderTop: `5px solid ${brand.cyan}` }}><div style={{ fontSize: 78, lineHeight: 1, fontWeight: 950 }}>{config.stat}</div><div style={{ marginTop: 10, color: brand.cyan, fontSize: 20, fontWeight: 900, letterSpacing: 3 }}>{config.stat_label || "THE FIGURE"}</div></div> : null}
      <div style={{ position: "absolute", left: 54, right: 54, bottom: 82 }}>
        <div style={{ width: 190, height: 8, marginBottom: 24, background: brand.cyan }} />
        <div style={{ fontSize: 78, lineHeight: 1.02, fontWeight: 950, letterSpacing: -3, textTransform: "uppercase", textShadow: "0 5px 22px rgba(0,0,0,.9)" }}>
          <div>{lines[0]}</div>
          <div style={{ display: "inline-block", marginTop: 10, padding: "0 12px", background: brand.cyan, color: brand.obsidian, textShadow: "none" }}>{lines[1]}</div>
        </div>
      </div>
      <div style={{ position: "absolute", left: 56, bottom: 30, color: "rgba(248,250,252,.76)", fontSize: 18, fontWeight: 800, letterSpacing: 4 }}>FORENSIC DOCUMENTARY</div>
    </div>
  );
};
