import { describe, expect, it } from "vitest";
import {
  PERSONALIZED_JSON_TEMPLATE,
  parsePersonalizedJson,
} from "../utils/jsonImport";
import type { PersonalizedResourceInput } from "../types";

describe("parsePersonalizedJson regression tests", () => {
  it("parses the built-in template cleanly with prompt_resources and existing resources", () => {
    const existing: PersonalizedResourceInput[] = [
      { resource_id: "r1", kind: "image", label: "Hero.png", local_uri: "file:///hero.png" },
    ];
    const res = parsePersonalizedJson(PERSONALIZED_JSON_TEMPLATE, existing);
    expect(res.ok).toBe(true);
    if (res.ok) {
      expect(res.data.title).toBe("My Awesome Short");
      expect(res.data.aspectRatio).toBe("9:16");
      expect(res.data.styleGuide).toContain("35mm");
      // 1 existing + 1 prompt_resource from template = 2 resources
      expect(res.data.resources).toHaveLength(2);
      expect(res.data.resources[1].kind).toBe("prompt");
      expect(res.data.clips).toHaveLength(2);
      expect(res.data.clips[0].resource_ids).toEqual(["r1"]);
      expect(res.data.clips[1].resource_ids).toEqual(["r1", res.data.resources[1].resource_id]);
    }
  });

  it("maps 1-based resource indices to existing uploaded resources and JSON prompt resources", () => {
    const existing: PersonalizedResourceInput[] = [
      { resource_id: "up_1", kind: "image", label: "Cat.png", local_uri: "file:///cat.png" },
      { resource_id: "up_2", kind: "image", label: "Dave.png", local_uri: "file:///dave.png" },
    ];
    const json = JSON.stringify({
      title: "Cat Boss",
      aspect_ratio: "16:9",
      prompt_resources: [{ label: "Office", prompt: "Mahogany office desk" }],
      clips: [
        { script: "Cat stares at Dave.", duration_seconds: 7, resources: [1, 3], use_previous_frame: false },
        { script: "Dave apologizes.", duration_seconds: 5, resources: [2], use_previous_frame: true },
      ],
    });
    const res = parsePersonalizedJson(json, existing);
    expect(res.ok).toBe(true);
    if (res.ok) {
      expect(res.data.resources).toHaveLength(3);
      expect(res.data.clips[0].resource_ids).toEqual(["up_1", res.data.resources[2].resource_id]);
      expect(res.data.clips[1].resource_ids).toEqual(["up_2"]);
    }
  });

  it("rejects out-of-range resource numbers, >10s durations, and invalid JSON", () => {
    const outOfRange = parsePersonalizedJson(
      JSON.stringify({
        title: "Bad Ref",
        clips: [{ script: "Hello world", duration_seconds: 5, resources: [3] }],
      }),
      [{ resource_id: "up_1", kind: "image", label: "One.png", local_uri: "file:///1.png" }]
    );
    expect(outOfRange.ok).toBe(false);
    if (!outOfRange.ok) expect(outOfRange.error).toMatch(/resource #3/);

    const tooLong = parsePersonalizedJson(
      JSON.stringify({
        title: "Too Long",
        clips: [{ script: "Hello world", duration_seconds: 15 }],
      }),
      []
    );
    expect(tooLong.ok).toBe(false);

    const broken = parsePersonalizedJson("{not valid json", []);
    expect(broken.ok).toBe(false);
  });
});
