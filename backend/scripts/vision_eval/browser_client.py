"""Drives harness.html in headless Chromium via Playwright. One browser
instance classifies many images (GPU delegate first, falling back to CPU —
see classify_image_bytes), matching how the real app tries GPU then falls
back to CPU after repeated failures (visionSessionTracker.js)."""

import base64
import io

from playwright.sync_api import sync_playwright

import harness_server


class VisionHarness:
    def __init__(self, delegate="CPU"):
        """CPU by default: headless Chromium's software GPU stack is not
        the same as a real user's GPU, and CPU is what the real app itself
        falls back to (see GPU_FAILURE_CPU_FALLBACK_AFTER) — CPU is the
        fairer, more reproducible choice for a benchmark than whatever
        headless-GPU behavior this particular machine happens to have."""
        self.server = harness_server.VisionHarnessServer()
        self.base_url = self.server.start()
        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.launch()
        self.page = self.browser.new_page()
        self.page.goto(f"{self.base_url}/harness.html")
        self.page.wait_for_function("() => window.__harnessLoaded === true", timeout=15000)
        self.page.evaluate("(d) => window.initLandmarker(d)", delegate)

    @staticmethod
    def _to_data_url(image_bytes):
        return "data:image/png;base64," + base64.b64encode(image_bytes).decode()

    def classify(self, image_bytes, scale=None, offset_x_ratio=None, offset_y_ratio=None, occlusion_ratio=None, darkness=None):
        data_url = self._to_data_url(image_bytes)
        # Only send options that were actually set — JS "!== undefined"
        # checks don't catch an explicit null the way Python callers would
        # expect, so sending null for every unset field was silently
        # tripping harness.html's darkness branch on every call. Omitting
        # unset keys entirely removes that whole class of footgun.
        raw = {
            "scale": scale, "offsetXRatio": offset_x_ratio, "offsetYRatio": offset_y_ratio,
            "occlusionRatio": occlusion_ratio, "darkness": darkness,
        }
        options = {k: v for k, v in raw.items() if v is not None}
        return self.page.evaluate("([url, opts]) => window.classifyImage(url, opts)", [data_url, options])

    def close(self):
        self.browser.close()
        self._pw.stop()
        self.server.stop()


def pil_to_png_bytes(pil_image):
    buf = io.BytesIO()
    pil_image.convert("RGB").save(buf, format="PNG")
    return buf.getvalue()
