import { defineConfig } from 'vitest/config';

// Unit tests live next to the code in src/.
export default defineConfig({
  test: {
    include: ['src/**/*.test.{ts,tsx}'],
  },
});
