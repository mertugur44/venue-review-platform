// The preload and the rendered img must select the same candidate.
export const photoLayout = {
  widths: [320, 480, 640, 720, 800, 1200],
  card: { width: 480, height: 360, sizes: '(max-width: 40rem) 91vw, (width < 64rem) calc(45.5vw - 10px), (width <= 64rem) 29vw, (width < 75rem) calc(31.8vw - 73px), min(21.875rem, calc(23.875vw - 59px))' },
  gallery: { width: 528, height: 320, sizes: '(max-width: 40rem) 65.5vw, (max-width: 64rem) 38.2vw, (width < 70rem) calc(30.33vw - 11px), min(23.44rem, calc(28.44vw - 15px))' },
}
