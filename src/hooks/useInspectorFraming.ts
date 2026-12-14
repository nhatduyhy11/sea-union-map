import { useLayoutEffect, type RefObject } from "react";
import { useReactFlow, useStore, type Edge } from "@xyflow/react";
import { iconBoxSize } from "../domain/buildMapNodes";
import { currentMapData } from "../stores/dataset";
import { useSelection } from "../stores/selection";
import type { AppNode } from "../types";

export function useInspectorFraming(
  canvas: RefObject<HTMLDivElement | null>,
  panel: RefObject<HTMLElement | null>
) {
  const selected = useSelection((state) => state.selected);
  const openRequest = useSelection((state) => state.openRequest);
  const width = useStore((state) => state.width);
  const height = useStore((state) => state.height);
  const { setViewport } = useReactFlow<AppNode, Edge>();

  useLayoutEffect(() => {
    if (!selected || !width || !height) return;
    // Đợi layout cập nhật khi panel desktop lấy bớt chiều ngang canvas.
    const frame = requestAnimationFrame(() => {
      const island = currentMapData().ownedIslands.find(
        ({ id }) => id === selected
      );
      const map = canvas.current?.getBoundingClientRect();
      const inspector = panel.current;
      if (!island || !map || !inspector) return;

      let centerY = height / 2;
      let zoom = 1;
      if (getComputedStyle(inspector).position === "fixed") {
        const top = Math.max(map.top, 0);
        const bottom = Math.min(
          map.bottom,
          // Vị trí layout không chịu transform trượt vào của sheet.
          inspector.offsetTop
        );
        // Nếu mở từ BXH nằm dưới map, giữ nguyên cuộn trang. Camera vẫn đến đảo.
        if (bottom > top) {
          centerY = (top + bottom) / 2 - map.top;
          // Chừa chỗ cho viền và nhãn đảo ở trên mép sheet.
          zoom = Math.min(zoom, (bottom - top) / (iconBoxSize(island) + 48));
        }
      }

      void setViewport(
        {
          x: width / 2 - island.position.x * zoom,
          y: centerY - island.position.y * zoom,
          zoom,
        },
        {
          duration: window.matchMedia("(prefers-reduced-motion: reduce)")
            .matches
            ? 0
            : 300,
        }
      );
    });
    return () => cancelAnimationFrame(frame);
  }, [canvas, panel, selected, openRequest, width, height, setViewport]);
}
