import { expect, it } from "vitest";
import { targetSize } from "./photo";

it("keeps small photos and scales the long side to 2048", () => {
  expect(targetSize(800, 600)).toEqual([800, 600]);
  expect(targetSize(4096, 1024)).toEqual([2048, 512]);
  expect(targetSize(1000, 5000)).toEqual([410, 2048]);
});
