import { describe, expect, it } from "vitest";
import {
  computeElapsedSeconds,
  formatDuration,
  formatElapsedTimer,
  validateCustomVideoBounds,
  validatePersonalizedInput,
} from "../utils/validation";

describe("mobile validation regression tests", () => {
  it("validates custom video length bounds", () => {
    expect(validateCustomVideoBounds(15, 30)).toBeNull();
    expect(validateCustomVideoBounds(40, 20)).toMatch(/cannot be greater/);
    expect(validateCustomVideoBounds(2, 30)).toMatch(/between 5s and 180s/);
  });

  it("enforces max 10s per scene and resource completeness on personalized videos", () => {
    expect(
      validatePersonalizedInput(
        "My Clip",
        [{ script: "Opening shot", duration_seconds: 8, resource_ids: [], use_previous_frame: false }],
        [{ resource_id: "r1", kind: "prompt", label: "Hero", prompt: "Cinematic portrait" }]
      )
    ).toBeNull();

    expect(
      validatePersonalizedInput(
        "Too Long",
        [{ script: "Opening shot", duration_seconds: 12, resource_ids: [], use_previous_frame: false }],
        []
      )
    ).toMatch(/between 1s and 10s/);

    expect(
      validatePersonalizedInput(
        "Deferred Local Media",
        [{ script: "Opening shot", duration_seconds: 5, resource_ids: ["r1"], use_previous_frame: false }],
        [{ resource_id: "r1", kind: "image", label: "Hero", local_uri: "file:///hero.png" }]
      )
    ).toBeNull();

    expect(
      validatePersonalizedInput(
        "Missing Media",
        [{ script: "Opening shot", duration_seconds: 5, resource_ids: ["r1"], use_previous_frame: false }],
        [{ resource_id: "r1", kind: "image", label: "Hero" }]
      )
    ).toMatch(/missing its media file/);
  });

  it("formats durations cleanly", () => {
    expect(formatDuration(25)).toBe("25s");
    expect(formatDuration(75)).toBe("1m 15s");
  });

  it("formats and computes live pipeline elapsed timer accurately", () => {
    expect(formatElapsedTimer(0)).toBe("00:00");
    expect(formatElapsedTimer(65)).toBe("01:05");
    expect(formatElapsedTimer(3661)).toBe("1:01:01");

    const start = "2026-12-07T00:00:00.000Z";
    const end = "2026-12-07T00:02:35.000Z";
    expect(
      computeElapsedSeconds({
        createdAt: start,
        startedAt: start,
        completedAt: end,
      })
    ).toBe(155);

    expect(
      computeElapsedSeconds({
        createdAt: start,
        startedAt: null,
        completedAt: null,
        nowMs: Date.parse("2026-12-07T00:00:42.000Z"),
      })
    ).toBe(42);
  });
});
