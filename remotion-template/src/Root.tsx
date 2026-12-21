import { Composition } from "remotion";
import { MainDoc } from "./MainDoc";
import { Thumbnail } from "./Thumbnail";
import { durationInFrames, fps } from "./manifest-data";

export const RemotionRoot = () => {
  return (
    <>
      <Composition
        id="MainDoc"
        component={MainDoc}
        width={1920}
        height={1080}
        durationInFrames={Math.max(1, durationInFrames)}
        fps={fps || 30}
      />
      <Composition
        id="Thumbnail"
        component={Thumbnail}
        width={1280}
        height={720}
        durationInFrames={1}
        fps={30}
      />
    </>
  );
};
