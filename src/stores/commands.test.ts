import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import {
  closeIsland,
  openIsland,
  resetAll,
  setPanelTab,
  togglePlayerFilter,
} from "./commands";
import { useMapView } from "./mapView";
import { usePanel } from "./panel";
import { useSelection } from "./selection";

afterEach(() => {
  usePanel.setState(usePanel.getInitialState(), true);
  useSelection.setState(useSelection.getInitialState(), true);
  useMapView.setState(useMapView.getInitialState(), true);
});

test("Closing an island opened from the player board returns to that board", () => {
  usePanel.getState().setBoard("player");
  togglePlayerFilter("p1");
  openIsland("1-1", true);
  assert.equal(usePanel.getState().tab, "node");
  assert.equal(useSelection.getState().selected, "1-1");
  assert.equal(useMapView.getState().filter, null);

  closeIsland();
  assert.equal(useSelection.getState().selected, null);
  assert.equal(usePanel.getState().tab, "ranking");
  assert.equal(usePanel.getState().board, "player");
});

test("Closing an island opened normally keeps the base detail tab", () => {
  openIsland("1-1");
  closeIsland();
  assert.equal(usePanel.getState().tab, "node");
  assert.equal(useSelection.getState().selected, null);
});

test("Opening another island normally replaces the player-board return target", () => {
  openIsland("1-1", true);
  openIsland("2-1");
  closeIsland();
  assert.equal(usePanel.getState().tab, "node");
});

test("Explicit tab navigation clears the player-board return target", () => {
  openIsland("1-1", true);
  setPanelTab("ranking");
  setPanelTab("node");
  closeIsland();
  assert.equal(usePanel.getState().tab, "node");
});

test("Reset clears the return target without navigating back to ranking", () => {
  openIsland("1-1", true);
  resetAll();
  closeIsland();
  assert.equal(usePanel.getState().tab, "node");
  assert.equal(useSelection.getState().returnToPlayerBoard, false);
});
