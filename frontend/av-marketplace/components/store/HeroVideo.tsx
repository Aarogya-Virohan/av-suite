'use client';

import { useEffect, useRef } from 'react';

export function HeroVideo() {
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    // Plays only for people who have not asked for less motion.
    if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) void video.current?.play().catch(() => undefined);
  }, []);
  return <video ref={video} src="/store/hero.mp4" poster="/store/hero.webp" muted loop playsInline preload="metadata" aria-label="A white and aqua spine sculpture with a therapy band around it" />;
}
