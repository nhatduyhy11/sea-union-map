import { useMemo, type CSSProperties } from "react";
import { Pin } from "lucide-react";
import { factionFlagUrl } from "../../../data/factionFlags";
import { rankFactions } from "../../../domain/selectors";
import { useMapData } from "../../../stores/dataset";
import { ResponsiveFactionSummary } from "../../shared/faction/FactionSummary";
import detail from "../NodeDetails/NodeDetails.module.css";
import styles from "./BaseDetails.module.css";
import background from "../../shared/faction/FactionBackground.module.css";
import { InfoHint } from "../../shared/InfoHint";
import { BaseCarousel } from "./components/BaseCarousel";
import { FactionIslandDetails } from "./FactionIslandDetails";
import type { Island } from "../../../types";

export interface BaseDetailsProps {
  island: Island;
  pinned: boolean;
  onTogglePin: (id: string) => void;
}

// Chi tiết căn cứ = thống kê phe sở hữu căn cứ: tóm tắt như BXH Phe + điểm
// phe dồn vào từng tập đảo (chiếm / mất / chưa đủ điểm).
export function BaseDetails({ island, pinned, onTogglePin }: BaseDetailsProps) {
  const { factionBoard } = useMapData();
  const factionId = island.owner ?? island.id;
  const flag = factionFlagUrl(factionId);
  const entry = factionBoard.find((faction) => faction.id === factionId);
  const rank = useMemo(
    () => rankFactions(factionBoard).get(factionId),
    [factionBoard, factionId]
  );
  return (
    <div className={detail.detail}>
      <div className={detail.detailTop}>
        <span className={detail.eyebrow}>
          THÔNG TIN CĂN CỨ PHE
          <InfoHint>
            <p>
              Mọi số đếm đảo ở đây (Đảo chiếm, Đủ điểm, filter và bảng "Điểm phe
              trên các đảo") đều không tính căn cứ phe.
            </p>
            <p>
              Trong game Đảo chiếm có tính cả căn cứ, nên số trên web thấp hơn
              1.
            </p>
          </InfoHint>
        </span>
      </div>
      <BaseCarousel factionId={factionId} />
      <div
        className={flag ? background.detail : undefined}
        style={
          flag
            ? ({ "--faction-flag": `url(${flag})` } as CSSProperties)
            : undefined
        }
      >
        <h2 className={`${detail.title} ${styles.title}`}>{island.name}</h2>
        {entry && (
          <div
            className={`${styles.card} ${rank === 1 ? styles.leading : ""}`}
            style={
              {
                borderColor: entry.color,
                "--tint": entry.color,
              } as CSSProperties
            }
          >
            <ResponsiveFactionSummary entry={entry} rank={rank ?? 0} />
          </div>
        )}
        <FactionIslandDetails factionId={factionId} active />
        <button
          className={`${detail.pinDetail} ${pinned ? detail.isPinned : ""}`}
          onClick={() => onTogglePin(island.id)}
        >
          <Pin size={15} />
          {pinned ? "Bỏ ghim tóm tắt trên map" : "Ghim tóm tắt trên map"}
        </button>
      </div>
    </div>
  );
}
