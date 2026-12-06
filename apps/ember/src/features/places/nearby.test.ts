import { describe, expect, it } from "vitest";
import type { Hit } from "./api/PlacesClient";
import { mergeLandmarks } from "./nearby";

const hit = (osm_ref: string, category: string, lat: number): Hit =>
  ({ name: osm_ref, address: "", lat, lon: 121, osm_ref, category, saved_id: null });

describe("mergeLandmarks", () => {
  it("puts sights first, nearest first, without repeats", () => {
    const first = [hit("c", "cafe", 14.501), hit("s2", "attraction", 14.52)];
    const next = [hit("s1", "attraction", 14.505), hit("c", "cafe", 14.501), hit("r", "restaurant", 14.5005)];
    expect(mergeLandmarks(first, next, 14.5, 121).map((h) => h.osm_ref)).toEqual(["s1", "s2", "r", "c"]);
  });

  it("keeps 30 of each group", () => {
    const many = (category: string) => Array.from({ length: 40 }, (_, i) => hit(`${category}${i}`, category, 14.5 + i / 1000));
    const merged = mergeLandmarks([], [...many("attraction"), ...many("cafe")], 14.5, 121);
    expect(merged.filter((h) => h.category === "attraction")).toHaveLength(30);
    expect(merged).toHaveLength(60);
  });
});
