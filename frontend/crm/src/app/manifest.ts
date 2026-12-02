import type { MetadataRoute } from 'next';
import { BASE_PATH } from '../lib/hub';
import { buildManifest } from '../lib/pwa';

// Next does not add the base path to the URLs inside a manifest, so buildManifest does.
export default function manifest(): MetadataRoute.Manifest {
  return buildManifest(BASE_PATH);
}
