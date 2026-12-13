import { useCallback, useEffect, useRef } from "react";
import { useReactFlow, type Edge } from "@xyflow/react";
import { currentMapData, useMapData } from "../stores/dataset";
import { openIsland } from "../stores/commands";
import { usePanel } from "../stores/panel";
import { useSelection } from "../stores/selection";
import type { AppNode } from "../types";

const FOCUS_OPTIONS = { zoom: 1, duration: 500 } as const;

// Mở chi tiết và dọn ô tìm kiếm. Canvas tự căn đảo theo vùng còn nhìn thấy.
export function useFocusIsland() {
  return useCallback((id: string) => {
    if (!currentMapData().ownedIslands.some((island) => island.id === id))
      return;
    openIsland(id);
    usePanel.getState().setQuery("");
  }, []);
}

// Mở dòng trong BXH Cứ điểm chỉ dời camera để xem nhanh đảo.
export function useFocusIslandOnBoard() {
  const { setCenter } = useReactFlow<AppNode, Edge>();
  return useCallback(
    (id: string) => {
      if (useSelection.getState().selected !== null) return;
      const island = currentMapData().ownedIslands.find(
        (node) => node.id === id
      );
      if (island)
        setCenter(island.position.x, island.position.y, FOCUS_OPTIONS);
    },
    [setCenter]
  );
}

// Preview từ panel: dời camera + hiện popup, giữ nguyên đảo đang chọn.
export function usePreviewIsland() {
  const { setCenter } = useReactFlow<AppNode, Edge>();
  const data = useMapData();
  const previewed = useRef<string | null>(null);
  const clear = useCallback(() => {
    const selection = useSelection.getState();
    if (previewed.current !== null && selection.hovered === previewed.current)
      selection.hover(null);
    previewed.current = null;
  }, []);
  useEffect(() => clear, [data, clear]);
  const preview = useCallback(
    (id: string) => {
      const island = currentMapData().ownedIslands.find(
        (node) => node.id === id
      );
      if (!island) return;
      if (previewed.current === id) return;
      previewed.current = id;
      useSelection.getState().hover(id, true);
      if (useSelection.getState().selected === null)
        setCenter(island.position.x, island.position.y, FOCUS_OPTIONS);
    },
    [setCenter]
  );
  return { preview, clear };
}
