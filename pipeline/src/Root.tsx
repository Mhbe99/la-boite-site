import React from 'react';
import {Composition} from 'remotion';
import {Episode, EpisodeProps} from './Episode';

export const FPS = 30;

const defaultProps: EpisodeProps = {
  title: 'Aperçu',
  words: [
    {text: 'Éternel', start: 0.2, end: 0.7},
    {text: 'Incompris', start: 0.75, end: 1.4},
  ],
  durationSec: 3,
  images: [],
  scenes: [],
};

export const Root: React.FC = () => (
  <Composition
    id="Episode"
    component={Episode}
    fps={FPS}
    width={1080}
    height={1920}
    durationInFrames={FPS * 3}
    defaultProps={defaultProps}
    calculateMetadata={({props}) => ({
      durationInFrames: Math.max(1, Math.ceil(props.durationSec * FPS)),
    })}
  />
);
