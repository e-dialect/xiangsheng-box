// Camera coordinates and gesture anchors are CSS pixels relative to the viewport.
// Projected points always stay in the unscaled, aspect-correct stage.
export const MAX_SCALE = 4.5;
export const DETAIL_SCALE = 1.45;
export const DRAG_DISTANCE = 6;

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

export function atlasFrame(width, height, aspect) {
  const stageWidth = Math.min(width, height * aspect);
  return {
    width, height, stageWidth, stageHeight: stageWidth / aspect,
  };
}

export function panCamera(frame, scale, tx, ty) {
  function limit(value, viewport, length) {
    const span = viewport - length * scale;
    // Leave a quarter-screen of travel on both sides, including at 1×.
    // Letterboxing must not consume that allowance or hide a narrow stage.
    const margin = Math.min(viewport / 4, (length * scale) / 2);
    const center = Math.max(0, span / 2);
    return clamp(value, span - center - margin, center + margin);
  }
  return {
    scale,
    tx: limit(tx, frame.width, frame.stageWidth),
    ty: limit(ty, frame.height, frame.stageHeight),
  };
}

export function focusCamera(frame, { x = 0.5, y = 0.5 } = {}, scale = 1) {
  return panCamera(
    frame,
    scale,
    frame.width / 2 - x * frame.stageWidth * scale,
    frame.height / 2 - y * frame.stageHeight * scale,
  );
}

export function resizeCamera(camera, previous, frame) {
  const { scale, tx, ty } = camera;
  return focusCamera(frame, {
    x: (previous.width / 2 - tx) / (previous.stageWidth * scale),
    y: (previous.height / 2 - ty) / (previous.stageHeight * scale),
  }, scale);
}

// A moving pinch midpoint translates and zooms in one operation. Dragging is
// the same transform with a scale ratio of one.
export function zoomCamera(camera, frame, requested, anchor, target = anchor) {
  const scale = clamp(requested, 1, MAX_SCALE);
  const ratio = scale / camera.scale;
  return panCamera(
    frame,
    scale,
    target.x - (anchor.x - camera.tx) * ratio,
    target.y - (anchor.y - camera.ty) * ratio,
  );
}

export function touchAnchor(touches, { left, top }) {
  const [first, second = first] = touches;
  const dx = second.clientX - first.clientX;
  const dy = second.clientY - first.clientY;
  return {
    x: first.clientX + dx / 2 - left,
    y: first.clientY + dy / 2 - top,
    distance: Math.hypot(dx, dy),
  };
}
