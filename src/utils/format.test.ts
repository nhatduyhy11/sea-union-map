import test from "node:test";
import assert from "node:assert/strict";
import { millions } from "./format";

test("millions keeps at most two decimals and drops trailing zeros", () => {
  assert.equal(millions(2_000_000), "2M");
  assert.equal(millions(15_000_000), "15M");
  assert.equal(millions(12_500_000), "12.5M");
  assert.equal(millions(12_345_678), "12.35M");
  assert.equal(millions(0), "0M");
});
