import { useState, type CSSProperties } from "react";
import { Pin, X } from "lucide-react";
import { bossImageUrl } from "../../../data/nodeBosses";
import { number, millions } from "../../../utils/format";
import { FactionScoreBars } from "../../shared/faction/FactionScoreBars";
import { PlayerTable } from "./PlayerTable";
import styles from "./NodeDetails.module.css";
import type { NodeDetailData } from "../../../domain/selectors/nodeDetails";

export interface NodeDetailsProps {
  details: NodeDetailData;
  pinned: boolean;
  onClose: () => void;
  onTogglePin: (id: string) => void;
}

export function NodeDetails({
  details,
  pinned,
  onClose,
  onTogglePin,
}: NodeDetailsProps) {
  const { island, owner, scores, total, attackers } = details;
  const [selectedFaction, setSelectedFaction] = useState<string | null>(null);
  const visibleAttackers = selectedFaction
    ? attackers.filter((entry) => entry.faction === selectedFaction)
    : attackers;
  // Server cắt bảng người/node ở top-20 — đủ 20 row mà tổng điểm các row chưa
  // sát tổng điểm node (chênh >1%) là còn người ngoài bảng: đếm kèm "(+)".
  // Khi dump thiếu điểm node server, total tự tính từ các row nên luôn khớp.
  const attackerSum = attackers.reduce((sum, entry) => sum + entry.score, 0);
  const attackersTruncated =
    attackers.length === ATTACKER_CAP &&
    total > 0 &&
    Math.abs(attackerSum - total) / total > 0.01;
  // Căn cứ phe render BaseDetails (Sidebar) — ở đây luôn là đảo thường.
  const bossId = island.monsterId;
  const bossImage = bossId ? bossImageUrl(bossId) : undefined;
  return (
    <div
      className={`${styles.detail} ${bossImage ? styles.hasBoss : ""}`}
      style={
        bossImage
          ? ({
              "--boss-bg": `url(${bossImage})`,
            } as CSSProperties)
          : undefined
      }
    >
      <div className={styles.detailTop}>
        <span className={styles.eyebrow}>THÔNG TIN CỨ ĐIỂM</span>
        <button aria-label="Đóng chi tiết" onClick={onClose}>
          <X size={17} />
        </button>
      </div>
      <div className={styles.titleRow}>
        <span
          className={styles.idTag}
          style={
            owner
              ? {
                  background: owner.color,
                  borderColor: owner.color,
                  color: "#1b2329",
                }
              : undefined
          }
        >
          #{island.id}
        </span>
        <h2 className={styles.title}>
          <span>{island.name}</span>
          {"\u00a0"}
          <span className={styles.threshold}>
            ({millions(island.claimThreshold)})
          </span>
        </h2>
      </div>
      <div className={styles.sectionTitle}>
        Điểm các phe<span>{number(total)} tổng</span>
      </div>
      <FactionScoreBars
        scores={scores}
        total={total}
        previousScores={details.previousScores}
        selectedFaction={selectedFaction}
        onFactionClick={(id) =>
          setSelectedFaction((current) => (current === id ? null : id))
        }
      />
      <div className={styles.sectionTitle}>
        Người chơi tấn công
        <span>
          {visibleAttackers.length}
          {attackersTruncated && "(+)"} người
        </span>
      </div>
      <PlayerTable attackers={attackers} faction={selectedFaction} />
      <button
        className={`${styles.pinDetail} ${pinned ? styles.isPinned : ""}`}
        onClick={() => onTogglePin(island.id)}
      >
        <Pin size={15} />
        {pinned ? "Bỏ ghim điểm trên map" : "Ghim điểm trên map"}
      </button>
    </div>
  );
}

// Server trả tối đa 20 người/node (bảng người bị cắt ở 20 row).
const ATTACKER_CAP = 20;
