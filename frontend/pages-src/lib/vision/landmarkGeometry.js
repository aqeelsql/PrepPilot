// Pure geometry/blendshape helpers over one FaceLandmarker detection result.
// No state, no side effects — visionSessionTracker.js owns all accumulation.

// MediaPipe's 478-point face mesh landmark indices used below.
const LEFT_EYE_OUTER_CORNER = 33;
const RIGHT_EYE_OUTER_CORNER = 263;
const NOSE_TIP = 1;

export const blendshapeScore = (blendshapes, categoryName) => {
  const category = blendshapes?.find((entry) => entry.categoryName === categoryName);
  return category ? category.score : 0;
};

// Real head rotation from FaceLandmarker's facial transformation matrix
// (canonical face -> camera space; ~identity rotation when facing the
// camera). Z-Y-X Euler decomposition. Callers only threshold the
// magnitudes, so row- vs column-major `data` doesn't matter: the transpose
// just flips signs in the small-angle range that matters here.
export const headPoseDegrees = (matrix) => {
  const m = matrix?.data;
  if (!m || m.length < 16) return null;
  const r = (row, col) => m[col * 4 + row];
  const toDeg = 180 / Math.PI;
  let pitch = Math.atan2(r(2, 1), r(2, 2)) * toDeg;
  // Fold a 180-degree axis flip back into [-90, 90] so "facing the camera"
  // reads ~0 regardless of the canonical model's forward axis.
  if (pitch > 90) pitch -= 180;
  if (pitch < -90) pitch += 180;
  return {
    yaw: Math.asin(Math.max(-1, Math.min(1, -r(2, 0)))) * toDeg,
    pitch,
  };
};

// Eye-in-head gaze from blendshapes. `horizontal` pairs one eye's "out"
// with the other eye's "in" (both rotate the same way), so its sign is the
// gaze direction and its magnitude how far off-center the eyes are.
export const eyeGaze = (blendshapes) => {
  const s = (name) => blendshapeScore(blendshapes, name);
  return {
    horizontal: (s('eyeLookOutLeft') - s('eyeLookInLeft') + s('eyeLookInRight') - s('eyeLookOutRight')) / 2,
    up: (s('eyeLookUpLeft') + s('eyeLookUpRight')) / 2,
    down: (s('eyeLookDownLeft') + s('eyeLookDownRight')) / 2,
  };
};

// Fallback head-yaw proxy, used only if the transformation matrix is
// missing: how far the nose tip sits off the midpoint between the
// outer eye corners, relative to inter-eye distance, mapped through atan()
// for a monotonic degree-like measure. This is head orientation, NOT gaze —
// looking at the camera with eyes only (no head turn) still reads as "facing
// camera" here, which is the intended proxy behavior for an eye-contact cue.
export const estimateYawDegrees = (landmarks) => {
  const leftEye = landmarks[LEFT_EYE_OUTER_CORNER];
  const rightEye = landmarks[RIGHT_EYE_OUTER_CORNER];
  const nose = landmarks[NOSE_TIP];
  if (!leftEye || !rightEye || !nose) return 0;

  const eyeMidX = (leftEye.x + rightEye.x) / 2;
  const interEyeDist = Math.hypot(rightEye.x - leftEye.x, rightEye.y - leftEye.y) || 1e-6;
  const noseOffsetRatio = (nose.x - eyeMidX) / interEyeDist;
  return Math.atan(noseOffsetRatio) * (180 / Math.PI);
};

// Bounding box of the face mesh in normalized [0,1] video coordinates.
export const faceBoundingBox = (landmarks) => {
  let minX = 1;
  let minY = 1;
  let maxX = 0;
  let maxY = 0;
  for (const point of landmarks) {
    if (point.x < minX) minX = point.x;
    if (point.x > maxX) maxX = point.x;
    if (point.y < minY) minY = point.y;
    if (point.y > maxY) maxY = point.y;
  }
  return {
    centerX: (minX + maxX) / 2,
    centerY: (minY + maxY) / 2,
    width: maxX - minX,
    height: maxY - minY,
  };
};
