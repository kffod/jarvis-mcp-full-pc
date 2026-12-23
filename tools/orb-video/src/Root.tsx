import { Composition } from 'remotion';
import { Orb, FPS, DURATION } from './Orb';
import { Reel, REEL } from './Reel';

export const Root = () => (
  <>
    <Composition id="Orb" component={Orb} width={720} height={720} fps={FPS} durationInFrames={DURATION} />
    <Composition id="Reel" component={Reel} width={1080} height={1920} fps={REEL.fps} durationInFrames={REEL.duration} />
  </>
);
