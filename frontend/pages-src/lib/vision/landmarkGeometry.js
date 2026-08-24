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

// Head-yaw proxy: how far the nose tip sits off the midpoint between the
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
