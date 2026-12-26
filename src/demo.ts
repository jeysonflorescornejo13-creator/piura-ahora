// Geometría sintética destinada exclusivamente al prototipo visual.
export const frameTimes = ['13:00', '13:10', '13:20', '13:30', '13:40', '13:50', '14:00'];
export const lastFrame = frameTimes.length - 1;

const colors = [[218, 222, 236], [159, 169, 212], [112, 116, 177], [76, 63, 135]];
// Cada elipse se describe mediante centro, ancho, alto, intensidad y ángulo.
const clouds = [
  [.60,.29,.14,.076,.92,-.42], [.67,.40,.19,.086,1.08,.44],
  [.73,.55,.14,.098,1.03,-.56], [.72,.70,.09,.12,.95,.70],
  [.46,.23,.09,.052,.90,.38], [.36,.45,.09,.08,.71,.55],
  [.56,.61,.10,.075,.68,-.50], [.27,.73,.12,.04,.52,-.40],
].map(([cx, cy, width, height, peak, angle]) => ({
  cx, cy, width, height, peak, cosine: Math.cos(angle), sine: Math.sin(angle),
}));

export function makeDemoFrame(frame: number): string | undefined {
  const surface = document.createElement('canvas');
  surface.width = 288;
  surface.height = 240;
  const context = surface.getContext('2d');
  if (!context) return;
  const image = context.createImageData(surface.width, surface.height);
  for (let y = 0; y < surface.height; y++) {
    for (let x = 0; x < surface.width; x++) {
      const px = x / surface.width - frame * .010;
      const py = y / surface.height + frame * .004;
      let intensity = 0;
      for (const { cx, cy, width, height, peak, cosine, sine } of clouds) {
        const dx = px - cx;
        const dy = py - cy;
        const u = (dx * cosine - dy * sine) / width;
        const v = (dx * sine + dy * cosine) / height;
        intensity += peak * Math.exp(-(u * u + v * v) * 2.5);
      }
      intensity += .047 * Math.sin(px * 74 + Math.sin(py * 22)) * Math.cos(py * 82);
      intensity += .033 * Math.sin(px * 143 - py * 98);
      if (intensity < .13) continue;
      const band = Math.min(3, Math.floor((intensity - .13) * 4.9));
      const offset = (y * surface.width + x) * 4;
      image.data.set(colors[band], offset);
      image.data[offset + 3] = Math.min(230, Math.round((intensity - .115) * 530));
    }
  }
  context.putImageData(image, 0, 0);
  return surface.toDataURL();
}
