import { useEffect, useMemo, useState } from "react";
import { addDays } from "../../data/eventCalendar";
import { buildLiveData } from "../../data/sea-live";
import { hasSnapshot, loadSnapshot } from "../../data/snapshots";
import type { NodeDetailBaseline } from "../../domain/selectors/nodeDetails";
import { factions } from "../../data/factions";
import { nodeDetails, rankFactions } from "../../domain/selectors";
import { useDataset, useMapData } from "../../stores/dataset";
import { useSelection } from "../../stores/selection";
import type { Island } from "../../types";

// Chi tiết đảo đang chọn — Sidebar đọc để quyết định render gì, NodeDetails
// nhận kết quả làm prop.
export function useNodeDetails() {
  const selected = useSelection((state) => state.selected);
  const { contributions, ownedIslands } = useMapData();
  const server = useDataset((state) => state.server);
  const day = useDataset((state) => state.day);
  const round = useDataset((state) => state.round);
  const key = `${server}/${round}/${day}`;
  const [baseline, setBaseline] = useState<{
    key: string;
    data: NodeDetailBaseline;
  } | null>(null);
  useEffect(() => {
    if (!day || day === round) return;
    const previousDay = addDays(day, -1);
    if (!hasSnapshot(previousDay, server)) return;
    let cancelled = false;
    void loadSnapshot(previousDay, server)
      .then((dump) => {
        const data = buildLiveData(dump);
        if (!cancelled) setBaseline({ key, data });
      })
      .catch((error) => console.error(error));
    return () => {
      cancelled = true;
    };
  }, [server, day, round, key]);
  const previous =
    day === round
      ? EMPTY_BASELINE
      : baseline?.key === key
        ? baseline.data
        : undefined;
  return useMemo(
    () =>
      nodeDetails(selected, ownedIslands, contributions, factions, previous),
    [selected, ownedIslands, contributions, previous]
  );
}

const EMPTY_BASELINE: NodeDetailBaseline = { islands: [], contributions: [] };

// Căn cứ mặc định của tab Cứ điểm khi chưa chọn đảo: căn cứ xem gần nhất của
// cụm đang xem; chưa xem căn cứ nào thì căn cứ phe hạng 1 theo điểm phe, chưa
// phe nào có điểm thì Vịnh Thao Thiết (east). Layout luôn có đủ node
// base-<phe> nên luôn tìm được.
const FALLBACK_FACTION = "east";

export function useDefaultBase(): Island {
  const { factionBoard, ownedIslands } = useMapData();
  const server = useDataset((state) => state.server);
  const remembered = useSelection((state) => state.baseByServer[server]);
  return useMemo(() => {
    const findBase = (factionId: string) =>
      ownedIslands.find((node) => node.base && node.owner === factionId);
    const last = remembered && findBase(remembered);
    if (last) return last;
    const ranks = rankFactions(factionBoard.filter((entry) => entry.score > 0));
    const top = [...ranks].find(([, rank]) => rank === 1)?.[0];
    return (top && findBase(top)) || findBase(FALLBACK_FACTION)!;
  }, [factionBoard, ownedIslands, remembered]);
}
