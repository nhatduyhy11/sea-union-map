import { create } from "zustand";

// Top tabs của bảng xếp hạng — thứ tự UI: Phe trước (aggregate chính),
// rồi Cá nhân, Cứ điểm.
export type RankingBoard = "faction" | "player" | "node";

// State UI của BXH và ô tìm kiếm.
// Query nằm đây (không phải toolbar-local) vì focusIsland cần xoá nó cùng
// lúc mở chi tiết đảo.
//
// filterMode + expansion state của BXH cũng nằm đây (không local component)
// để command reset view chạm được từ một nơi: filterMode là state panel sống
// qua các lần đổi bảng và chỉ áp dụng cho Cá nhân.
// openGuild/selectedMember/openFaction là accordion của BXH (reset khi đổi board / collapse).
interface PanelState {
  board: RankingBoard;
  query: string;
  // Tab Cá nhân: mở một player và lọc canvas, hoặc chọn nhiều thuần đọc. Default bật.
  filterMode: boolean;
  // Guild đang mở (accordion tab Phe, filter mode) — chính là filter canvas.
  openGuild: string | null;
  // Thành viên đang chọn trong guild mở (filter player); null = filter guild.
  selectedMember: string | null;
  // Player đang mở (accordion tab Cá nhân, filter mode) — filter canvas.
  openPlayer: string | null;
  // Faction row đang expand — thuần view, không filter.
  openFaction: string | null;
  setBoard: (board: RankingBoard) => void;
  setQuery: (query: string) => void;
  setFilterMode: (filterMode: boolean) => void;
  setOpenGuild: (guild: string | null) => void;
  setSelectedMember: (member: string | null) => void;
  setOpenPlayer: (player: string | null) => void;
  setOpenFaction: (faction: string | null) => void;
}

export const usePanel = create<PanelState>()((set) => ({
  board: "faction",
  query: "",
  filterMode: true,
  openGuild: null,
  selectedMember: null,
  openPlayer: null,
  openFaction: null,
  setBoard: (board) => set({ board }),
  setQuery: (query) => set({ query }),
  setFilterMode: (filterMode) => set({ filterMode }),
  setOpenGuild: (openGuild) => set({ openGuild }),
  setSelectedMember: (selectedMember) => set({ selectedMember }),
  setOpenPlayer: (openPlayer) => set({ openPlayer }),
  setOpenFaction: (openFaction) => set({ openFaction }),
}));
