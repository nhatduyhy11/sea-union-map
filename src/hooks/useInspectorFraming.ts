import { useLayoutEffect, type RefObject } from "react";
import { useReactFlow, useStore, type Edge } from "@xyflow/react";
import { iconBoxSize } from "../domain/buildMapNodes";
import { currentMapData } from "../stores/dataset";
import { usePanel } from "../stores/panel";
import { FIT_VIEW_OPTIONS } from "./useFitMap";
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
  const { setViewport, setCenter, fitView } = useReactFlow<AppNode, Edge>();

  const factionFocus = usePanel((state) => state.factionFocus);
  useLayoutEffect(() => {
    if (!factionFocus) return;
    const frame = requestAnimationFrame(() => {
      const duration = window.matchMedia("(prefers-reduced-motion: reduce)")
        .matches
        ? 0
        : 300;
      if (factionFocus.factionId === null) {
        void fitView({ ...FIT_VIEW_OPTIONS, duration });
        return;
      }
      const base = currentMapData().ownedIslands.find(
        (node) =>
          node.base && (node.owner ?? node.id) === factionFocus.factionId
      );
      if (base)
        void setCenter(base.position.x, base.position.y, { zoom: 1, duration });
    });
    return () => cancelAnimationFrame(frame);
  }, [factionFocus, fitView, setCenter]);

  useLayoutEffect(() => {
    if (!selected || !width || !height) return;
    // Đợi layout cập nhật khi panel desktop lấy bớt chiều ngang canvas.
    let frame = 0;
    const schedule = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const island = currentMapData().ownedIslands.find(
          ({ id }) => id === selected
        );
        let map = canvas.current?.getBoundingClientRect();
        const inspector = panel.current;
        if (!island || !map || !inspector) return;

        let centerX = width / 2;
        let centerY = height / 2;
        let zoom = 1;
        const style = getComputedStyle(inspector);
        if (
          style.position === "fixed" &&
          style.getPropertyValue("--inspector-edge").trim() === "right"
        ) {
          // Mở drawer từ toolbar/BXH khi map gần như nằm ngoài viewport:
          // đưa map vào màn trước khi căn đảo trong phần bên trái drawer.
          const visibleHeight = Math.max(
            0,
            Math.min(map.bottom, window.innerHeight) - Math.max(map.top, 0)
          );
          if (visibleHeight < Math.min(240, map.height)) {
            window.scrollBy({ top: map.top - 12, behavior: "instant" });
            map = canvas.current!.getBoundingClientRect();
          }
          const left = Math.max(map.left, 0);
          const right = Math.min(map.right, inspector.offsetLeft);
          const top = Math.max(map.top, 0);
          const bottom = Math.min(map.bottom, window.innerHeight);
          if (right > left && bottom > top) {
            centerX = (left + right) / 2 - map.left;
            centerY = (top + bottom) / 2 - map.top;
            const size = iconBoxSize(island) + 48;
            zoom = Math.min(zoom, (right - left) / size, (bottom - top) / size);
          }
        } else if (style.position === "fixed") {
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
            x: centerX - island.position.x * zoom,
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
    };
    schedule();
    // Đổi chiều cao/orientation có thể đổi sheet thành drawer dù canvas
    // vuông không đổi kích thước.
    window.addEventListener("resize", schedule);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", schedule);
    };
  }, [canvas, panel, selected, openRequest, width, height, setViewport]);
}
