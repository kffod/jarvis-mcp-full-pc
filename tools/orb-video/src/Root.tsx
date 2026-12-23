import { Composition } from 'remotion';
import { Orb, FPS, DURATION } from './Orb';

export const Root = () => (
  <Composition id="Orb" component={Orb} width={720} height={720} fps={FPS} durationInFrames={DURATION} />
);
